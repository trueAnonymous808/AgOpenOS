// Part of AgOpenOS, compiled into AgOpenWeb by build/publish-app.sh. See docs/TOGETHER.md.
using System.Buffers.Binary;
using System.IO.Compression;
using System.Net.WebSockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;
using System.Threading.Channels;

namespace AgOpenOS.Together;

/// <summary>What only the two terminals can read.</summary>
public static class Secret
{
    // No I, O, 0 and 1: they are mixed up when somebody reads the code out.
    public const string Letters = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";
    public const int CodeLength = 12;

    public static string NewCode() => RandomNumberGenerator.GetString(Letters, CodeLength);
    public static string? Clean(string? typed)
    {
        var code = new string((typed ?? "").ToUpperInvariant().Where(char.IsLetterOrDigit).ToArray());
        return code.Length == CodeLength && code.All(Letters.Contains) ? code : null;
    }

    public static byte[] FromCode(string code) =>
        Rfc2898DeriveBytes.Pbkdf2(code, "AgOpenOS together, pairing"u8, 300_000, HashAlgorithmName.SHA256, 32);
    public static byte[] Derive(byte[] key, string use, int size = 32) =>
        HKDF.DeriveKey(HashAlgorithmName.SHA256, key, size, info: Encoding.UTF8.GetBytes("AgOpenOS together, " + use));
    public static string Room(byte[] key) => Convert.ToHexStringLower(Derive(key, "room", 16));

    public static byte[] Seal(byte[] key, byte[] plain)
    {
        var box = new byte[12 + plain.Length + 16];
        RandomNumberGenerator.Fill(box.AsSpan(0, 12));
        using var aes = new AesGcm(key, 16);
        aes.Encrypt(box.AsSpan(0, 12), plain, box.AsSpan(12, plain.Length), box.AsSpan(12 + plain.Length));
        return box;
    }

    public static byte[]? Open(byte[] key, ReadOnlySpan<byte> box)
    {
        if (box.Length < 28) return null;
        var plain = new byte[box.Length - 28];
        using var aes = new AesGcm(key, 16);
        try { aes.Decrypt(box[..12], box[12..^16], box[^16..], plain); return plain; }
        catch (CryptographicException) { return null; }
    }
}

/// <summary>Somewhere both terminals can go to: a relay of ours, or a public MQTT broker.</summary>
public sealed record Meeting(Uri Uri, bool Mqtt);

/// <summary>
/// The link to one other terminal. It is at every meeting place at once and speaks through one of them;
/// when that one fails the next is there already. What comes in counts from wherever it comes.
/// </summary>
public sealed class Link : IAsyncDisposable
{
    private readonly Func<Task<Meeting[]>> _where;
    private readonly Brokers _brokers;
    private readonly string _me;
    private readonly byte[] _key;
    private readonly Action<string, JsonObject> _got;       // from whom, what
    private readonly Action<bool> _peer;
    private readonly Action? _moved;
    private readonly CancellationTokenSource _stop = new();
    private readonly object _state = new();
    private readonly Task _run;
    private volatile Way[] _ways = [];
    private Way? _speaks;
    private bool _here;

    public bool Connected => _ways.Any(w => w.Connected);
    /// <summary>The other one has answered.</summary>
    public bool Ready => _ways.Any(w => w.Ready);

    /// <param name="moved">We speak through another place now: what was said last may be lost.</param>
    public Link(Func<Task<Meeting[]>> where, Brokers brokers, byte[] key, string me, Action<string, JsonObject> got, Action<bool> peer, Action? moved = null)
    {
        (_where, _brokers, _key, _me, _got, _peer, _moved) = (where, brokers, key, me, got, peer, moved);
        _run = Task.Run(Run);
    }

    /// <summary>False when it was not taken: no link, or the line is slower than what is to be said.</summary>
    public bool Send(JsonObject message)
    {
        var before = _speaks;
        if (before is not { Ready: true, Fresh: true })
        {
            // Where it was heard a moment ago; only when there is no such place, where it was heard at all.
            if ((_ways.FirstOrDefault(w => w.Ready && w.Fresh) ?? (before is { Ready: true } ? before : _ways.FirstOrDefault(w => w.Ready))) is not { } next) return false;
            _speaks = next;
            if (before is not null && next != before) _moved?.Invoke();
        }
        return _speaks!.Send(message);
    }

    public async ValueTask DisposeAsync()
    {
        await Task.Yield();         // the caller may hold what our listeners wait for
        lock (_state) _here = false;
        await _stop.CancelAsync();
        try { await _run; } catch (OperationCanceledException) { }
        foreach (var w in _ways) await w.DisposeAsync();
        _stop.Dispose();
    }

    private async Task Run()
    {
        while (true)
        {
            var places = await _where();
            var old = _ways;
            if (!old.Select(w => w.Place).SequenceEqual(places))
            {
                _ways = [.. places.Select(p => old.FirstOrDefault(w => w.Place == p) ?? new Way(p, _brokers, _key, _me, _got, Changed, Gone))];
                foreach (var w in old.Except(_ways)) await w.DisposeAsync();
                Changed();
            }
            await Task.Delay(30_000, _stop.Token);
        }
    }

    /// <summary>It said goodbye at one place, so it is gone at all: at another one that may not have come through.</summary>
    private void Gone(string who)
    {
        foreach (var w in _ways) w.Forget(who);
    }

    private void Changed()
    {
        lock (_state)
        {
            if (_stop.IsCancellationRequested || Ready == _here) return;
            _here = !_here;
            _peer(_here);
        }
    }
}

/// <summary>One room at one meeting place: stays connected, encrypts, refuses what is not from the other terminal or is old.</summary>
public sealed class Way : IAsyncDisposable
{
    public const int MaxFrame = 64 * 1024;
    private const int MaxPlain = 1024 * 1024;
    // A broker does not tell when the other one is gone, so both say from time to time that they are there.
    private const int Beat = 20_000, Late = 25_000, Silent = 55_000;

    private readonly string _room, _me;
    private readonly byte[] _key;
    private readonly Action<string, JsonObject> _got;
    private readonly Action _changed;
    private readonly Action<string> _gone;
    private readonly CancellationTokenSource _stop = new();
    private readonly Task _run;
    private readonly Dictionary<string, (string Session, long Last, bool Ready, long At)> _theirs = new();
    private Func<byte[], bool>? _send;                      // while connected
    private string _mine = "";                              // of this connection
    private long _count;

    public Meeting Place { get; }
    public bool Connected { get { lock (_theirs) return _send is not null; } }
    public bool Ready { get { lock (_theirs) return _send is not null && _theirs.Values.Any(t => t.Ready); } }

    /// <summary>No greeting is overdue. A relay of ours tells itself when somebody goes.</summary>
    public bool Fresh { get { lock (_theirs) return !Place.Mqtt || _theirs.Values.Any(t => t.Ready && Environment.TickCount64 - t.At < Late); } }

    public Way(Meeting place, Brokers brokers, byte[] key, string me, Action<string, JsonObject> got, Action changed, Action<string> gone)
    {
        (Place, _key, _me, _got, _changed, _gone) = (place, key, me, got, changed, gone);
        _room = Secret.Room(key);
        _run = Task.Run(() => place.Mqtt ? AtBroker(brokers.At(place.Uri)) : AtRelay());
    }

    public bool Send(JsonObject message)
    {
        lock (_theirs)
        {
            if (_send is null) return false;
            message["s"] = _mine;
            message["n"] = ++_count;
            message["e"] = new JsonArray([.. _theirs.Values.Select(t => (JsonNode)t.Session)]);
            var box = Secret.Seal(Secret.Derive(_key, "from " + _me), Pack(Encoding.UTF8.GetBytes(message.ToJsonString())));
            var frame = new byte[16 + box.Length];
            Convert.FromHexString(_me).CopyTo(frame, 0);
            box.CopyTo(frame, 16);
            return frame.Length > MaxFrame || _send(frame);
        }
    }
    public void Forget(string who) { lock (_theirs) _theirs.Remove(who); }
    private void Greet() => Send(new JsonObject { ["t"] = "hi" });

    public async ValueTask DisposeAsync()
    {
        if (Place.Mqtt) Send(new JsonObject { ["t"] = "bye" });
        await _stop.CancelAsync();
        try { await _run; } catch (OperationCanceledException) { }
        lock (_theirs) _send = null;        // nothing more is said here
        _stop.Dispose();
    }

    private void Up(Func<byte[], bool> send)
    {
        lock (_theirs) { _theirs.Clear(); _mine = Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(8)); _count = 0; _send = send; }
        Greet();
    }

    private void Down()
    {
        lock (_theirs) { _send = null; _theirs.Clear(); }
        _changed();
    }

    // ---------------------------------------------------------------- a broker, with one connection for all links

    private async Task AtBroker(Broker broker)
    {
        using var there = broker.Join("agopenos/v1/" + _room, Take, send => { if (send is null) Down(); else Up(send); });
        while (true)
        {
            await Task.Delay(Beat, _stop.Token);
            lock (_theirs)
                foreach (var (who, _) in _theirs.Where(t => Environment.TickCount64 - t.Value.At > Silent).ToArray()) _theirs.Remove(who);
            _changed();
            Greet();
        }
    }

    // ---------------------------------------------------------------- a relay, with a connection for each link

    private async Task AtRelay()
    {
        for (var wait = 2; !_stop.IsCancellationRequested;)
        {
            var since = Environment.TickCount64;
            try { await Once(); }
            catch (Exception e) when (e is WebSocketException or IOException or HttpRequestException or OperationCanceledException or InvalidOperationException or UriFormatException) { }
            Down();
            wait = Environment.TickCount64 - since > 60_000 ? 2 : Math.Min(wait * 2, 60);
            // Not all terminals at the same moment when the relay comes back.
            await Task.Delay(TimeSpan.FromSeconds(wait * (0.7 + Random.Shared.NextDouble() * 0.6)), _stop.Token);
        }
    }

    private async Task Once()
    {
        using var socket = new ClientWebSocket();
        socket.Options.KeepAliveInterval = Timeout.InfiniteTimeSpan;      // our own ping: the relay may sleep through it
        using var dead = CancellationTokenSource.CreateLinkedTokenSource(_stop.Token);
        dead.CancelAfter(20_000);
        await socket.ConnectAsync(new Uri(Place.Uri, $"/v1/{_room}"), dead.Token);
        dead.CancelAfter(70_000);
        var line = Channel.CreateBounded<byte[]>(64);
        Up(line.Writer.TryWrite);
        var write = Write(socket, line.Reader, dead.Token);
        try
        {
            var buffer = new byte[MaxFrame];
            while (socket.State == WebSocketState.Open)
            {
                var size = 0;
                ValueWebSocketReceiveResult part;
                do
                {
                    if (size == buffer.Length) return;
                    part = await socket.ReceiveAsync(buffer.AsMemory(size), dead.Token);
                    size += part.Count;
                } while (!part.EndOfMessage);
                dead.CancelAfter(70_000);
                if (part.MessageType == WebSocketMessageType.Close) return;
                if (part.MessageType == WebSocketMessageType.Binary) Take(buffer.AsSpan(0, size));
                else if (size == 7 && Encoding.ASCII.GetString(buffer, 0, size) == "peers 1")
                {
                    lock (_theirs) _theirs.Clear();
                    _changed();
                }
            }
        }
        finally
        {
            line.Writer.TryComplete();
            await dead.CancelAsync();
            try { await write; } catch (Exception e) when (e is WebSocketException or OperationCanceledException or IOException) { }
        }
    }

    private static async Task Write(ClientWebSocket socket, ChannelReader<byte[]> line, CancellationToken stop)
    {
        var more = line.WaitToReadAsync(stop).AsTask();
        while (true)
        {
            if (await Task.WhenAny(more, Task.Delay(25_000, stop)) != more)
            {
                stop.ThrowIfCancellationRequested();
                await socket.SendAsync("ping"u8.ToArray(), WebSocketMessageType.Text, true, stop);
                continue;
            }
            if (!await more) return;
            while (line.TryRead(out var frame)) await socket.SendAsync(frame, WebSocketMessageType.Binary, true, stop);
            more = line.WaitToReadAsync(stop).AsTask();
        }
    }

    // ---------------------------------------------------------------- what comes in

    private void Take(ReadOnlySpan<byte> frame)
    {
        if (frame.Length is < 45 or > MaxFrame) return;
        var from = Convert.ToHexStringLower(frame[..16]);
        if (from == _me || Secret.Open(Secret.Derive(_key, "from " + from), frame[16..]) is not { } packed) return;
        JsonObject message;
        bool hi, answer;
        try
        {
            if (Unpack(packed) is not { } plain || JsonNode.Parse(plain) is not JsonObject o) return;
            message = o;
            var session = (string?)o["s"] ?? "";
            var number = (long?)o["n"] ?? 0;
            hi = (string?)o["t"] == "hi";
            var toMe = o["e"] is JsonArray e && e.Any(x => (string?)x == _mine);
            lock (_theirs)
            {
                if (_send is null) return;
                var known = _theirs.TryGetValue(from, out var last) && last.Session == session;
                // Only a greeting may come from somebody who does not know this connection yet. What was
                // recorded and is sent again names a connection that is gone, or has an old number.
                if (known ? number <= last.Last : !hi) return;
                if (!hi && !toMe) return;
                answer = hi && !(known && toMe);
                // A greeting that does not name us any more: it does not hear us here.
                _theirs[from] = (session, number, toMe, Environment.TickCount64);
            }
        }
        catch (Exception e) when (e is System.Text.Json.JsonException or InvalidOperationException or FormatException) { return; }
        if (answer) Greet();
        if ((string?)message["t"] == "bye") _gone(from);
        _changed();
        if (hi || (string?)message["t"] == "bye") return;
        _got(from, message);
    }

    private static byte[] Pack(byte[] plain)
    {
        using var to = new MemoryStream();
        using (var z = new BrotliStream(to, CompressionLevel.Fastest, true)) z.Write(plain);
        return to.ToArray();
    }

    private static byte[]? Unpack(byte[] packed)
    {
        using var from = new BrotliStream(new MemoryStream(packed), CompressionMode.Decompress);
        using var to = new MemoryStream();
        var part = new byte[16 * 1024];
        try
        {
            for (int n; (n = from.Read(part)) > 0;) { to.Write(part, 0, n); if (to.Length > MaxPlain) return null; }
            return to.ToArray();
        }
        catch (Exception e) when (e is InvalidOperationException or IOException or InvalidDataException) { return null; }
    }
}
