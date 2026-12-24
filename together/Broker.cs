// Part of AgOpenOS, compiled into AgOpenWeb by build/publish-app.sh. See docs/TOGETHER.md.
using System.Net.WebSockets;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Channels;

namespace AgOpenOS.Together;

public delegate void Heard(ReadOnlySpan<byte> frame);

/// <summary>One connection to each public broker, whatever the number of friends.</summary>
public sealed class Brokers : IDisposable
{
    private readonly Dictionary<Uri, Broker> _all = new();
    public Broker At(Uri uri) { lock (_all) return _all.TryGetValue(uri, out var b) ? b : _all[uri] = new Broker(uri); }
    public void Dispose() { lock (_all) foreach (var b in _all.Values) b.Dispose(); }
}

/// <summary>
/// As much of MQTT 5 over WebSocket as is needed: subscribe and publish, nothing kept, nothing confirmed.
/// What is lost is noticed and sent again by those who use it.
/// </summary>
public sealed class Broker(Uri uri) : IDisposable
{
    private const int KeepAlive = 40, Linger = 5_000;       // seconds; milliseconds without a user before it hangs up

    private sealed record Room(string Topic, Heard Got, Action<Func<byte[], bool>?> Linked) : IDisposable
    {
        public Action? Leave;
        public void Dispose() => Leave?.Invoke();
    }

    private readonly object _gate = new();
    private readonly List<Room> _rooms = new();
    private readonly CancellationTokenSource _stop = new();
    private Channel<byte[]>? _line;                         // while connected
    private bool _runs;
    private ushort _number;

    /// <summary>Linked is given a way to send each time there is a connection, and null when it is gone.</summary>
    public IDisposable Join(string topic, Heard got, Action<Func<byte[], bool>?> linked)
    {
        var room = new Room(topic, got, linked);
        room.Leave = () =>
        {
            lock (_gate) if (_rooms.Remove(room) && _rooms.All(r => r.Topic != topic)) _line?.Writer.TryWrite(Subscription(0xA2, topic, []));
        };
        Channel<byte[]>? line;
        lock (_gate)
        {
            _rooms.Add(room);
            if ((line = _line) is not null) line.Writer.TryWrite(Subscription(0x82, topic, [4]));
            if (!_runs) { _runs = true; _ = Task.Run(Run); }
        }
        if (line is not null) linked(Sender(line, topic));
        return room;
    }

    public void Dispose() => _stop.Cancel();

    private bool Used { get { lock (_gate) return _rooms.Count > 0; } }

    private async Task Run()
    {
        try
        {
            for (var wait = 2; !_stop.IsCancellationRequested;)
            {
                var since = Environment.TickCount64;
                try { await Once(); }
                catch (Exception) { }       // whatever a stranger's server does: it is tried again later
                Room[] all;
                lock (_gate) { _line = null; all = [.. _rooms]; if (all.Length == 0) { _runs = false; return; } }
                foreach (var r in all) r.Linked(null);
                wait = Environment.TickCount64 - since > 60_000 ? 2 : Math.Min(wait * 2, 60);
                await Task.Delay(TimeSpan.FromSeconds(wait * (0.7 + Random.Shared.NextDouble() * 0.6)), _stop.Token);
            }
        }
        catch (OperationCanceledException) { }
    }

    private async Task Once()
    {
        using var socket = new ClientWebSocket();
        socket.Options.AddSubProtocol("mqtt");
        socket.Options.KeepAliveInterval = Timeout.InfiniteTimeSpan;
        using var dead = CancellationTokenSource.CreateLinkedTokenSource(_stop.Token);
        dead.CancelAfter(30_000);
        await socket.ConnectAsync(uri, dead.Token);
        await using var from = WebSocketStream.Create(socket, WebSocketMessageType.Binary);
        // A name for this connection only: nothing that tells who we are.
        var hello = Packet(0x10, Text("MQTT"), [5, 2, 0, KeepAlive * 2, 0], Text("aow" + Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(10))));
        await socket.SendAsync(hello, WebSocketMessageType.Binary, true, dead.Token);
        var (kind, body) = await Read(from, dead.Token);
        if (kind != 2 || body.Length < 2 || body[1] != 0) return;

        var line = Channel.CreateBounded<byte[]>(64);
        Room[] all;
        lock (_gate)
        {
            _line = line;
            all = [.. _rooms];
            foreach (var topic in all.Select(r => r.Topic).Distinct()) line.Writer.TryWrite(Subscription(0x82, topic, [4]));      // 4: not what we send ourselves
        }
        foreach (var r in all) r.Linked(Sender(line, r.Topic));
        var write = Write(socket, line.Reader, dead);
        try
        {
            while (true)
            {
                dead.CancelAfter(KeepAlive * 2000 + 10_000);
                (kind, body) = await Read(from, dead.Token);
                if (kind == 14) return;
                if (kind == 3) Hand(body);
            }
        }
        finally
        {
            line.Writer.TryComplete();
            await dead.CancelAsync();
            try { await write; } catch (Exception e) when (e is WebSocketException or OperationCanceledException or IOException) { }
        }
    }

    private void Hand(byte[] body)
    {
        if (body.Length < 3) return;
        var at = 2 + (body[0] << 8 | body[1]);
        if (at >= body.Length) return;
        var topic = Encoding.UTF8.GetString(body, 2, at - 2);
        int more = 0, shift = 0;
        do { more |= (body[at] & 127) << shift; shift += 7; } while (body[at++] > 127 && at < body.Length && shift < 28);
        if (at + more > body.Length) return;
        Room[] all;
        lock (_gate) all = [.. _rooms.Where(r => r.Topic == topic)];
        foreach (var r in all) r.Got(body.AsSpan(at + more));
    }

    private async Task Write(ClientWebSocket socket, ChannelReader<byte[]> line, CancellationTokenSource dead)
    {
        var (more, idle) = (line.WaitToReadAsync(dead.Token).AsTask(), 0L);
        var ping = Environment.TickCount64;
        while (true)
        {
            if (await Task.WhenAny(more, Task.Delay(Linger, dead.Token)) == more)
            {
                if (!await more) return;
                while (line.TryRead(out var packet)) await socket.SendAsync(packet, WebSocketMessageType.Binary, true, dead.Token);
                more = line.WaitToReadAsync(dead.Token).AsTask();
            }
            dead.Token.ThrowIfCancellationRequested();
            var now = Environment.TickCount64;
            // Always, also while we send: its answer tells that the connection lives.
            if (now - ping > KeepAlive * 1000) { ping = now; await socket.SendAsync(Packet(0xC0), WebSocketMessageType.Binary, true, dead.Token); }
            if (Used) idle = 0;
            else if (idle == 0) idle = now;
            else if (now - idle > Linger) { await dead.CancelAsync(); return; }
        }
    }

    private static Func<byte[], bool> Sender(Channel<byte[]> line, string topic) => frame => line.Writer.TryWrite(Packet(0x30, Text(topic), [0], frame));

    private byte[] Subscription(byte kind, string topic, byte[] options)
    {
        if (++_number == 0) _number = 1;
        return Packet(kind, [(byte)(_number >> 8), (byte)_number, 0], Text(topic), options);
    }

    private static byte[] Text(string s) { var b = Encoding.UTF8.GetBytes(s); return [(byte)(b.Length >> 8), (byte)b.Length, .. b]; }

    private static byte[] Packet(byte kind, params byte[][] parts)
    {
        var size = parts.Sum(p => p.Length);
        using var to = new MemoryStream(size + 5);
        to.WriteByte(kind);
        for (var left = size; ;) { var b = left & 127; left >>= 7; to.WriteByte((byte)(left > 0 ? b | 128 : b)); if (left == 0) break; }
        foreach (var p in parts) to.Write(p);
        return to.ToArray();
    }

    /// <summary>The next packet; of one that is larger than ours can be, only that it was there.</summary>
    private static async Task<(int Kind, byte[] Body)> Read(Stream from, CancellationToken stop)
    {
        var one = new byte[1];
        await from.ReadExactlyAsync(one, stop);
        var (kind, size, shift) = (one[0] >> 4, 0, 0);
        do
        {
            await from.ReadExactlyAsync(one, stop);
            size |= (one[0] & 127) << shift;
            if ((shift += 7) > 28) throw new IOException("not MQTT");
        } while (one[0] > 127);
        if (size <= Way.MaxFrame + 1024) { var body = new byte[size]; await from.ReadExactlyAsync(body, stop); return (kind, body); }
        var skip = new byte[16 * 1024];
        while (size > 0) { var n = Math.Min(size, skip.Length); await from.ReadExactlyAsync(skip.AsMemory(0, n), stop); size -= n; }
        return (0, []);
    }
}
