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

/// <summary>One room at the relay: stays connected, encrypts, refuses what is not from the other terminal or is old.</summary>
public sealed class Link : IAsyncDisposable
{
    public const int MaxFrame = 64 * 1024;
    private const int MaxPlain = 1024 * 1024;

    private readonly Func<Task<Uri?>> _relay;
    private readonly string _room, _me;
    private readonly byte[] _key;
    private readonly Action<string, JsonObject> _got;       // from whom, what
    private readonly Action<bool> _peer;
    private readonly CancellationTokenSource _stop = new();
    private readonly Task _run;
    private Channel<JsonObject> _out = Channel.CreateBounded<JsonObject>(1);
    private volatile bool _connected;
    private string _mine = "";                              // of this connection
    private readonly Dictionary<string, (string Session, long Last, bool Ready)> _theirs = new();
    private long _count;

    public bool Connected => _connected;
    /// <summary>The other one has answered on this connection.</summary>
    public bool Ready { get { lock (_theirs) return _connected && _theirs.Values.Any(t => t.Ready); } }

    public Link(Func<Task<Uri?>> relay, byte[] key, string me, Action<string, JsonObject> got, Action<bool> peer)
    {
        (_relay, _key, _me, _got, _peer) = (relay, key, me, got, peer);
        _room = Secret.Room(key);
        _run = Task.Run(Run);
    }

    /// <summary>False when it was not taken: no link, or the line is slower than what is to be said.</summary>
    public bool Send(JsonObject message) => Ready && _out.Writer.TryWrite(message);
    private void Greet() => _out.Writer.TryWrite(new JsonObject { ["t"] = "hi" });

    public async ValueTask DisposeAsync()
    {
        await _stop.CancelAsync();
        try { await _run; } catch (OperationCanceledException) { }
        _stop.Dispose();
    }

    private async Task Run()
    {
        for (var wait = 2; !_stop.IsCancellationRequested;)
        {
            var since = Environment.TickCount64;
            try { if (await _relay() is { } relay) await Once(relay); }
            catch (Exception e) when (e is WebSocketException or IOException or HttpRequestException or OperationCanceledException or InvalidOperationException or UriFormatException) { }
            if (_connected)
            {
                _connected = false;
                lock (_theirs) _theirs.Clear();
                _peer(false);
            }
            wait = Environment.TickCount64 - since > 60_000 ? 2 : Math.Min(wait * 2, 60);
            // Not all terminals at the same moment when the relay comes back.
            await Task.Delay(TimeSpan.FromSeconds(wait * (0.7 + Random.Shared.NextDouble() * 0.6)), _stop.Token);
        }
    }

    private async Task Once(Uri relay)
    {
        using var socket = new ClientWebSocket();
        socket.Options.KeepAliveInterval = Timeout.InfiniteTimeSpan;      // our own ping: the relay may sleep through it
        using var dead = CancellationTokenSource.CreateLinkedTokenSource(_stop.Token);
        dead.CancelAfter(20_000);
        await socket.ConnectAsync(new Uri(relay, $"/v1/{_room}"), dead.Token);
        dead.CancelAfter(70_000);
        var line = Channel.CreateBounded<JsonObject>(64);
        lock (_theirs) { _theirs.Clear(); _mine = Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(8)); _count = 0; }
        _out = line;
        _connected = true;
        Greet();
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
                else if (size == 7 && Encoding.ASCII.GetString(buffer, 0, size) == "peers 1") Alone();
            }
        }
        finally
        {
            line.Writer.TryComplete();
            await dead.CancelAsync();
            try { await write; } catch (Exception e) when (e is WebSocketException or OperationCanceledException or IOException) { }
        }
    }

    private void Alone()
    {
        lock (_theirs) { if (_theirs.Count == 0) return; _theirs.Clear(); }
        _peer(false);
    }

    private async Task Write(ClientWebSocket socket, ChannelReader<JsonObject> line, CancellationToken stop)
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
            while (line.TryRead(out var message))
            {
                byte[] plain;
                lock (_theirs)
                {
                    message["s"] = _mine;
                    message["n"] = ++_count;
                    message["e"] = new JsonArray([.. _theirs.Values.Select(t => (JsonNode)t.Session)]);
                    plain = Encoding.UTF8.GetBytes(message.ToJsonString());
                }
                var box = Secret.Seal(Secret.Derive(_key, "from " + _me), Pack(plain));
                var frame = new byte[16 + box.Length];
                Convert.FromHexString(_me).CopyTo(frame, 0);
                box.CopyTo(frame, 16);
                if (frame.Length <= MaxFrame) await socket.SendAsync(frame, WebSocketMessageType.Binary, true, stop);
            }
            more = line.WaitToReadAsync(stop).AsTask();
        }
    }

    private void Take(ReadOnlySpan<byte> frame)
    {
        if (frame.Length < 45) return;
        var from = Convert.ToHexStringLower(frame[..16]);
        if (from == _me || Secret.Open(Secret.Derive(_key, "from " + from), frame[16..]) is not { } packed) return;
        JsonObject message;
        bool hi, answer, begins;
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
                var known = _theirs.TryGetValue(from, out var last) && last.Session == session;
                // Only a greeting may come from somebody who does not know this connection yet. What was
                // recorded and is sent again names a connection that is gone, or has an old number.
                if (known ? number <= last.Last : !hi) return;
                if (!hi && !toMe) return;
                begins = toMe && !(known && last.Ready);
                answer = hi && !(known && toMe);
                _theirs[from] = (session, number, toMe || known && last.Ready);
            }
        }
        catch (Exception e) when (e is System.Text.Json.JsonException or InvalidOperationException or FormatException) { return; }
        if (answer) Greet();
        if (begins) _peer(true);
        if (hi) return;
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
