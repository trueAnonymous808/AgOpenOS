// Part of AgOpenOS, compiled into AgOpenWeb by build/publish-app.sh. See docs/TOGETHER.md.
using System.Globalization;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using AgOpenWeb.Models;
using AgOpenWeb.Models.Base;
using AgOpenWeb.Models.Configuration;
using AgOpenWeb.Models.State;
using AgOpenWeb.Models.Tool;
using AgOpenWeb.Services.Isobus;
using AgOpenWeb.Services;
using AgOpenWeb.Services.Interfaces;

namespace AgOpenOS.Together;

/// <summary>What AgOpenWeb has open and where it is, as this feature sees it.</summary>
public interface IGuidance
{
    /// <summary>Null when no field or no job is open.</summary>
    Place? Now();
    string VehicleName { get; }
    string Fields { get; }
    /// <summary>The name of a field with this origin, when there is one. May take a while.</summary>
    string? Find(double lat, double lon);
    /// <summary>The line it follows now, or null.</summary>
    IReadOnlyList<Vec3>? Line();
}
public sealed record Place(string Field, string Folder, double Lat, double Lon, string Job, string JobName, Machine Machine);
public sealed record Machine(double E, double N, double Heading, double Speed, double ToolE, double ToolN, double ToolHeading,
    double Width, double Track, double Wheelbase, int Type, bool On, double Steer = 0, double HitchE = 0, double HitchN = 0, int Mount = 1)
{
    /// <summary>Of each section: left and right edge from the middle of the tool, and the colour code the map gives it.</summary>
    public double[] Sections { get; init; } = [];
}

public sealed class Guidance(ApplicationState state, ConfigurationStore config, IJobService jobs, ICoverageMapService coverage, IFieldService fields,
    ISectionControlService sections, IAutoSteerService steer) : IGuidance
{
    public string VehicleName => config.Vehicle.Name;
    public string Fields => state.Field.FieldsRootDirectory is { Length: > 0 } f ? f : Path.Combine(AppDataRoot.Documents, "Fields");

    public string? Find(double lat, double lon)
    {
        if (!Directory.Exists(Fields)) return null;
        foreach (var name in fields.GetAvailableFields(Fields))
            try
            {
                var o = fields.PeekField(Path.Combine(Fields, name)).Origin;
                if (Math.Abs(o.Latitude - lat) < 1e-7 && Math.Abs(o.Longitude - lon) < 1e-7) return name;
            }
            catch (Exception) { }       // one that can not be read is not the one
        return null;
    }

    public IReadOnlyList<Vec3>? Line() => state.Guidance.DisplayLine;

    // The same places, angles and colours as the program's own map gets (SceneProjector.BuildTick).
    public Place? Now()
    {
        var (field, job) = (state.Field.ActiveField, jobs.ActiveJob);
        if (field is null || job is null || field.DirectoryPath.Length == 0) return null;
        var v = state.Vehicle;
        var (e, n, heading, speed) = v.RenderPoseValid ? (v.RenderEasting, v.RenderNorthing, v.RenderHeadingRad, v.RenderSpeed)
            : (v.Easting, v.Northing, v.Heading * Math.PI / 180, v.Speed);
        var tool = v.RenderToolReady ? (v.RenderToolEasting, v.RenderToolNorthing, v.RenderToolHeading) : (e, n, heading);
        var spans = sections.SectionStates.Take(Math.Clamp(sections.NumSections, 0, ToolConfig.MaxSections))
            .SelectMany(s => new[] { s.PositionLeft, s.PositionRight, (double)(int)s.ColorCode }).ToArray();
        // As the page has it: 0 front, 1 rear, 2 behind a tank, 3 trailed.
        var mount = RigGeometry.Mount(config.Tool) switch { ToolMount.FrontFixed => 0, ToolMount.RearFixed => 1, ToolMount.TBT => 2, _ => 3 };
        return new Place(field.Name, field.DirectoryPath, state.Field.OriginLatitude, state.Field.OriginLongitude, job.Id.ToString("N"), job.TaskName,
            new Machine(e, n, heading, state.Guidance.IsReverse ? -Math.Abs(speed) : speed, tool.Item1, tool.Item2, tool.Item3, config.ActualToolWidth,
                config.Vehicle.TrackWidth, config.Vehicle.Wheelbase, (int)config.Vehicle.Type, coverage.IsAnyZoneMapping,
                state.Simulator.IsEnabled ? state.Simulator.SteerAngle : steer.LastSteerData.ActualSteerAngle,
                v.RenderHitchEasting, v.RenderHitchNorthing, mount) { Sections = spans });
    }
}

/// <summary>The strips of one machine in one job: in memory, and in a file so that a restart loses nothing.</summary>
public sealed class Strips
{
    private readonly string _file;
    private int _saved;
    public List<int[]> Rows { get; } = new();
    public int Edition { get; private set; }
    /// <summary>Of the field they were made in. Another machine's can be another than ours, and than the one it has open now.</summary>
    public (double Lat, double Lon)? Origin { get; private set; }

    public Strips(string file)
    {
        _file = file;
        if (!File.Exists(file)) return;
        var head = 1;
        foreach (var line in File.ReadLines(file))
        {
            var row = new int[6];
            var part = line.Split(' ');
            if (part is ["edition", var e] && int.TryParse(e, out var edition)) { Edition = edition; continue; }
            if (part is ["origin", var a, var o] && double.TryParse(a, CultureInfo.InvariantCulture, out var lat) && double.TryParse(o, CultureInfo.InvariantCulture, out var lon)) { (Origin, head) = ((lat, lon), 2); continue; }
            // A line cut off by a power cut ends what is trusted.
            if (part.Length != 7 || part[6] != ";" || !Enumerable.Range(0, 6).All(i => int.TryParse(part[i], out row[i]))) break;
            Rows.Add(row);
        }
        _saved = Rows.Count;
        if (File.ReadLines(file).Count() != _saved + head) Rewrite();
    }

    public void MadeIn(double lat, double lon)
    {
        if (Origin == (lat, lon)) return;
        Origin = (lat, lon);
        Rewrite();
    }

    public void Reset(int edition) { Rows.Clear(); Edition = edition; Rewrite(); }

    /// <summary>Another edition of the same rows: whoever has some of them asks for all again.</summary>
    public void Renew()
    {
        Edition = RandomNumberGenerator.GetInt32(1, int.MaxValue - 1000);
        if (Rows.Count > 0) Rewrite();
    }

    public void Save()
    {
        if (_saved == Rows.Count && File.Exists(_file)) return;
        if (_saved <= 0) { Rewrite(); return; }
        Try(() => File.AppendAllLines(_file, Rows.Skip(_saved).Select(Line)));
    }

    private void Rewrite()
    {
        Try(() =>
        {
            Directory.CreateDirectory(Path.GetDirectoryName(_file)!);
            File.WriteAllLines(_file + ".new", [$"edition {Edition}", .. Origin is { } o ? new[] { FormattableString.Invariant($"origin {o.Lat:R} {o.Lon:R}") } : [], .. Rows.Select(Line)]);
            File.Move(_file + ".new", _file, true);
        });
    }

    /// <summary>With a full storage the work goes on in memory. The next time the whole file is written: this one may have half a line.</summary>
    private void Try(Action write)
    {
        try { write(); _saved = Rows.Count; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { _saved = -1; }
    }

    private static string Line(int[] row) => string.Join(' ', row) + " ;";
}

public sealed class Friend
{
    public string Id = "", Name = "", Look = "";     // how it is drawn: "make,kind of tool"
    public byte[] Key = [];
    // Not kept:
    public Link? Link;
    public JsonObject? Field;               // what it has open: name, lat, lon, job, work
    public string? HereAs;                  // our name for that field
    public JsonObject? Machine;
    public long MachineAt;
    public double[] Line = [];               // that it follows: e n e n …, in its field
    public string? LineSent;                 // our line, as it was last sent on this connection
    public int Sent;                        // of our strips, on this connection
    public Strips? Strips;                  // its work, while we work together
    public Dictionary<int, int[]> Open = new();
    public int Painted;
    public LocalPlane? Plane;               // of the field it has open, when that is not ours
    public LocalPlane? StripsPlane;         // the same for its strips
    public string? Asking;                  // the field it is sending us, or why not
    public int Progress;
    public long AskedAt, Missed, AskedAgain;
    public bool Sending;                    // our field, to it
}

public sealed class Together : IDisposable
{
    public const int MaxFriends = 8;
    private const string Address = "https://raw.githubusercontent.com/trueAnonymous808/AgOpenOS/main/relay/address.json";
    // Used when the address list can not be read, or does not name any: public, free, for everybody.
    private static readonly string[] Public = ["wss://broker.hivemq.com:8884/mqtt", "wss://broker.emqx.io:8084/mqtt"];

    private readonly object _gate = new();
    private readonly IGuidance _guidance;
    private readonly SharedCoverage _coverage;
    private readonly string _dir;
    private readonly Action<string> _log;
    private readonly CancellationTokenSource _stop = new();
    private readonly List<Friend> _friends = new();
    private readonly Dictionary<string, Dictionary<string, string>> _with = new();       // our job: friend: its job
    private readonly List<int[]> _drawn = new();
    private readonly string? _fixedRelay = Environment.GetEnvironmentVariable("AOW_RELAY");
    private readonly string? _fixedPublic = Environment.GetEnvironmentVariable("AOW_PUBLIC");         // both for tests
    private string _id = "", _name = "", _relay = "", _look = "";
    private bool _on, _switchOff = true;
    private Place? _place;
    private Strips? _own;
    private long _cleared, _savedAt, _relayAt = long.MinValue / 2;
    private int _version = -1;
    private Meeting[]? _found;
    private readonly Brokers _brokers = new();
    private Pairing? _pairing;
    private string? _news;                  // who began to work with us, shown once

    private sealed class Pairing
    {
        public required string Code;
        public required bool Shows;
        public required long Until;
        public Link? Link;
        public ECDiffieHellman Pair = ECDiffieHellman.Create(ECCurve.NamedCurves.nistP256);
        public Friend? Other;
        public string State = "wait";       // wait, done, late
    }

    public Together(IGuidance guidance, SharedCoverage coverage, string dir, Action<string> log)
    {
        (_guidance, _coverage, _dir, _log) = (guidance, coverage, dir, log);
        Directory.CreateDirectory(dir);
        if (!OperatingSystem.IsWindows()) File.SetUnixFileMode(dir, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
        Load();
        coverage.Drawn += row => { lock (_drawn) if (_drawn.Count < 100_000) _drawn.Add(row); };
        coverage.Cleared += () => Interlocked.Exchange(ref _cleared, Environment.TickCount64);
        _ = Task.Run(Run);
    }

    /// <summary>Beside AgOpenWeb: called once by its backend (build/publish-app.sh puts that in).</summary>
    public static void Start(IServiceProvider sp)
    {
        T Get<T>() => (T)sp.GetService(typeof(T))!;
        try
        {
            if (Get<ICoverageMapService>() is not SharedCoverage coverage) return;
            void Log(string line) => Console.WriteLine("[together] " + line);
            var guidance = new Guidance(Get<ApplicationState>(), Get<ConfigurationStore>(), Get<IJobService>(), coverage, Get<IFieldService>(),
                Get<ISectionControlService>(), Get<IAutoSteerService>());
            Recorder.Start(Get<ApplicationState>(), Get<ConfigurationStore>(), Get<IJobService>(), coverage, Get<ISectionControlService>(), Get<IAutoSteerService>(), Log);
            var dir = Path.Combine(Path.GetDirectoryName(AppDataRoot.Documents)!, "together");
            var together = new Together(guidance, coverage, dir, Log);
            if (sp.GetService(typeof(TaskControllerProcess)) is TaskControllerProcess isobus)
            {
                together.CardCame = (card, again) => CardCameFor(isobus, card, again, Log);
                _ = Task.Run(() => KeepOn(isobus, Get<ISettingsService>(), Log));
            }
            if (sp.GetService(typeof(IVirtualTerminalService)) is IVirtualTerminalService terminal) Screens.Start(terminal, Log);
            if (Environment.GetEnvironmentVariable("AOW_TOGETHER") is { Length: > 0 } socket) _ = Task.Run(() => together.Listen(socket));
        }
        catch (Exception e) { Console.WriteLine("[together] does not start: " + e.Message); }       // guidance goes on without it
    }

    /// <summary>A CAN card was switched on (rootfs/usr/lib/aow/can): its name, and whether that was while the program ran.</summary>
    public Action<string, bool>? CardCame { get; set; }

    private const string SocketCan = "SocketCAN";

    // Left on, the task controller ends by itself when its adapter on the network can not be reached as it starts: at the start
    // of the machine the WiFi mostly comes later. Nobody else starts it again. Two looks in a row: the program may be ending.
    private static async Task KeepOn(TaskControllerProcess isobus, ISettingsService settings, Action<string> log)
    {
        for (int ended = 0, held = 0, wait = 2, said = 0; ; )
        {
            await Task.Delay(TimeSpan.FromSeconds(5));
            try
            {
                var now = isobus.Look(int.MaxValue);
                if (now.Running)
                {
                    ended = 0;
                    if (++held > 12) wait = 2;      // for a minute
                    continue;
                }
                held = 0;
                var card = $"/sys/class/net/can{now.Channel - 1}/operstate";
                bool there = now.Adapter != SocketCan ? now.Address.Length > 0 : File.Exists(card) && File.ReadAllText(card).Trim() == "up";
                if (!settings.Settings.IsobusRuns || !there || !now.Installed || now.Update is "downloading" or "installing") { ended = 0; continue; }
                if (++ended < wait) continue;
                (ended, wait) = (0, Math.Min(wait * 2, 6));         // after 10 s, then 20, then every 30
                isobus.Start();
                if (said++ < 20) log("the ISOBUS task controller had ended and was started again");
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidOperationException) { }     // the next look
        }
    }

    // A task controller that was left on ended when it found no card, or still holds one that is gone.
    private static void CardCameFor(TaskControllerProcess isobus, string card, bool again, Action<string> log)
    {
        var now = isobus.Look(int.MaxValue);
        if (now.Adapter != SocketCan || card != "can" + (now.Channel - 1) || now.Running && !again) return;
        isobus.Stop();
        for (int n = 0; n < 50 && isobus.Look(int.MaxValue).Running; n++) Thread.Sleep(100);     // while the old one ends, Start does nothing
        isobus.Start();
        log(card + " is there: the ISOBUS task controller was started anew" + (isobus.Look(int.MaxValue).Running ? "" : ", but does not run"));
    }

    public void Dispose()
    {
        _stop.Cancel();
        lock (_gate)
        {
            _own?.Save();
            foreach (var f in _friends) { f.Strips?.Save(); _ = f.Link?.DisposeAsync().AsTask(); }
            _ = _pairing?.Link?.DisposeAsync().AsTask();
        }
        _ = Task.Delay(1000).ContinueWith(_ => _brokers.Dispose());      // after the last word
    }

    // ---------------------------------------------------------------- what is kept

    private void Load()
    {
        JsonNode? o = null;
        try { o = JsonNode.Parse(File.ReadAllText(Path.Combine(_dir, "machines.json"))); }
        catch (Exception e) when (e is IOException or JsonException) { }
        _id = (string?)o?["id"] ?? Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(16));
        _name = (string?)o?["name"] ?? "";
        _look = Look((string?)o?["look"]);
        _relay = (string?)o?["relay"] ?? "";
        _on = (bool?)o?["on"] ?? false;
        _switchOff = (bool?)o?["switch_off"] ?? true;
        foreach (var f in o?["friends"]?.AsArray() ?? [])
            _friends.Add(new Friend { Id = (string)f!["id"]!, Name = (string)f["name"]!, Key = Convert.FromBase64String((string)f["key"]!) });
        foreach (var (job, friends) in o?["with"]?.AsObject() ?? [])
            _with[job] = friends!.AsObject().ToDictionary(x => x.Key, x => (string)x.Value!);
        if (o is null) Save();
        try     // the strips of jobs nobody has touched for a month
        {
            foreach (var old in Directory.GetFiles(_dir, "*.strips").Where(f => File.GetLastWriteTimeUtc(f) < DateTime.UtcNow.AddDays(-30))) File.Delete(old);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    private void Save()
    {
        // The last fifty, and the open one in any case: a dictionary is not always in the order it was filled.
        var jobs = _with.Where(j => j.Key != _place?.Job).TakeLast(49).Concat(_with.Where(j => j.Key == _place?.Job));
        var o = new JsonObject
        {
            ["id"] = _id, ["name"] = _name, ["look"] = _look, ["relay"] = _relay, ["on"] = _on, ["switch_off"] = _switchOff,
            ["friends"] = new JsonArray([.. _friends.Select(f => (JsonNode)new JsonObject { ["id"] = f.Id, ["name"] = f.Name, ["key"] = Convert.ToBase64String(f.Key) })]),
            ["with"] = new JsonObject(jobs.Select(j => KeyValuePair.Create(j.Key, (JsonNode?)new JsonObject(j.Value.Select(f => KeyValuePair.Create(f.Key, (JsonNode?)f.Value)))))),
        };
        var file = Path.Combine(_dir, "machines.json");
        try
        {
            using (var to = new FileStream(file + ".new", FileMode.Create)) { to.Write(Encoding.UTF8.GetBytes(o.ToJsonString())); to.Flush(true); }
            File.Move(file + ".new", file, true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { _log("not saved: " + e.Message); }
    }

    private Strips StripsOf(string job, string? friend) => new(Path.Combine(_dir, $"{job}{(friend is null ? "" : "-" + friend)}.strips"));
    private string MyName => _name.Length > 0 ? _name : _guidance.VehicleName is { Length: > 0 } v ? Short(v) : "AgOpenOS";
    private static string Short(string? s) => new([.. (s ?? "").Where(c => !char.IsControl(c)).Take(40)]);
    private static bool IsJob(string? s) => s is { Length: 32 } && s.All(char.IsAsciiHexDigitLower);

    // ---------------------------------------------------------------- where the terminals meet

    /// <summary>The driver's own relay and nothing else; or the common relay, when there is one, and the public brokers.</summary>
    private async Task<Meeting[]> Where()
    {
        var own = _fixedRelay is { Length: > 0 } ? _fixedRelay : _relay;
        if (own.Length > 0) return Places([own]);
        if (_fixedPublic is { Length: > 0 }) return Places([], _fixedPublic.Split(' '));
        var known = _found ?? Places([], Public);
        if (Environment.TickCount64 - _relayAt < 3_600_000) return known;
        _relayAt = Environment.TickCount64;
        using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(15), MaxResponseContentBufferSize = 4096 };
        try
        {
            var o = JsonNode.Parse(await http.GetStringAsync(Address, _stop.Token));
            var brokers = (o?["public"] as JsonArray)?.Select(x => (string?)x ?? "").Take(4).ToArray();
            _found = Places([(string?)o?["relay"] ?? ""], brokers ?? Public);
        }
        catch (Exception e) when (e is JsonException or InvalidOperationException) { }
        // No internet yet: what was found before stays, and it is looked up again soon.
        catch (Exception e) when (e is HttpRequestException or OperationCanceledException) { _relayAt = Environment.TickCount64 - 3_580_000; }
        return _found ?? known;
    }

    private static Meeting[] Places(string[] relays, params string[] brokers) =>
        [.. relays.Select(a => (a, false)).Concat(brokers.Select(a => (a, true))).Select(x => (Uri: ValidRelay(x.a), x.Item2)).Where(x => x.Uri is not null).Select(x => new Meeting(x.Uri!, x.Item2))];

    /// <summary>Also as Cloudflare shows it: https://… or only the name.</summary>
    private static Uri? ValidRelay(string address)
    {
        if (address.StartsWith("https://", StringComparison.OrdinalIgnoreCase)) address = "wss" + address[5..];
        else if (address.Contains('.') && !address.Contains("://")) address = "wss://" + address;
        return Uri.TryCreate(address, UriKind.Absolute, out var u) && u.Scheme is "wss" or "ws" && u is { UserInfo: "" } ? u : null;
    }

    // ---------------------------------------------------------------- all the time

    private async Task Run()
    {
        for (var turn = 0; !_stop.IsCancellationRequested; turn++)
        {
            try
            {
                lock (_gate) Step(turn);
                Paint();
                await Task.Delay(250, _stop.Token);
            }
            catch (OperationCanceledException) { }
            catch (Exception e) { _log(e.ToString()); await Task.Delay(5000); }
        }
    }

    private void Step(int turn)
    {
        var place = _guidance.Now();
        if (place?.Job != _place?.Job) Open(place);
        else if (place is not null && _cleared != 0 && Environment.TickCount64 - Interlocked.Read(ref _cleared) > 3000)
        {
            // The job is still open: its worked area was deleted by the driver, not closed.
            Interlocked.Exchange(ref _cleared, 0);
            _own!.Reset(_own.Edition + 1);
            if (_with.TryGetValue(place.Job, out var with) && with.Count > 0) { with.Clear(); Save(); }
            foreach (var f in _friends) { Leave(f); Tell(f); }
        }
        _place = place;
        lock (_drawn)
        {
            if (_own is not null) _own.Rows.AddRange(_drawn);
            _drawn.Clear();
        }
        foreach (var f in _friends)
        {
            if (_on && f.Link is null) Connect(f);
            if (!_on && f.Link is not null) Disconnect(f);
            if (f.Asking == "busy" && Environment.TickCount64 - f.AskedAt > 60_000) f.Asking = "failed";
            else if (f.Asking == "busy" && Environment.TickCount64 - Math.Max(f.AskedAt, f.AskedAgain) > 8_000)
            {
                // The question or a piece was lost on the way. What comes twice does no harm.
                f.AskedAgain = Environment.TickCount64;
                f.Link?.Send(new JsonObject { ["t"] = "want" });
            }
            if (turn % 4 != 0 || f.Link is not { Ready: true } || place is null || !Near(f)) continue;
            var at = Position(place);
            if (f.Sent < int.MaxValue) at["rows"] = f.Sent;
            f.Link.Send(at);
            if (turn % 12 == 0) PushLine(f);
            Push(f);
        }
        if (_pairing is { } p)
        {
            if (p.State == "wait" && Environment.TickCount64 > p.Until) EndPairing("late");
            else if (p.State == "wait" && turn % 8 == 0) AskPair(p);
            else if (p.State != "wait" && Environment.TickCount64 > p.Until) EndPairing(null);
        }
        if (Environment.TickCount64 - _savedAt < 10_000) return;
        _savedAt = Environment.TickCount64;
        _own?.Save();
        foreach (var f in _friends) f.Strips?.Save();
    }

    private void Open(Place? place)
    {
        _own?.Save();
        Interlocked.Exchange(ref _cleared, 0);
        foreach (var f in _friends) Leave(f);
        _own = place is null ? null : StripsOf(place.Job, null);
        // After a loss of power the others can have more of our strips than we have ourselves. Counted on
        // from there, what we do now would never fit to what they have.
        _own?.Renew();
        lock (_drawn) _drawn.Clear();
        _place = place;
        if (place is not null && _with.TryGetValue(place.Job, out var with))
            foreach (var f in _friends) if (with.TryGetValue(f.Id, out var job)) f.Strips = StripsOf(job, f.Id);
        foreach (var f in _friends) { SetPlane(f); f.LineSent = null; Tell(f); }
    }

    private static void Leave(Friend f)
    {
        f.Strips?.Save();
        (f.Strips, f.Painted) = (null, 0);
        f.Open.Clear();
    }

    private void Connect(Friend f) => f.Link = new Link(Where, _brokers, f.Key, _id, (from, m) => Got(f, from, m), here =>
    {
        lock (_gate)
        {
            (f.Machine, f.Field, f.Sent, f.Line, f.LineSent) = (null, null, int.MaxValue, [], null);
            if (f.Asking == "busy") f.Asking = "failed";     // the rest of the field does not come any more
            if (here) Tell(f);
        }
    }, () => { lock (_gate) { f.LineSent = null; Tell(f); } });

    private static void Disconnect(Friend f)
    {
        if (f.Asking == "busy") f.Asking = "failed";
        _ = f.Link?.DisposeAsync().AsTask();
        (f.Link, f.Machine, f.Field, f.Line, f.LineSent) = (null, null, null, [], null);
    }

    // Close enough to be the same ground: only then does the machine tell where it is.
    private bool Near(Friend f) => _place is { } p && f.Field is { } o
        && Math.Abs((double)o["lat"]! - p.Lat) < 0.05 && Math.Abs((double)o["lon"]! - p.Lon) < 0.08;

    private void SetPlane(Friend f)
    {
        LocalPlane? Of((double Lat, double Lon)? o) => _place is { } p && o is { } x && x != (p.Lat, p.Lon) ? new LocalPlane(new Wgs84(x.Lat, x.Lon), new SharedFieldProperties()) : null;
        (double, double)? open = f.Field is { } field ? ((double)field["lat"]!, (double)field["lon"]!) : null;
        f.Plane = Of(open);
        // It may have another field open than the one its strips are from, or none.
        if (f.Strips is { } s && open is { } here && (string?)f.Field!["job"] == JobOf(f) && s.Origin != here) { s.MadeIn(here.Item1, here.Item2); f.Painted = 0; f.Open.Clear(); }
        f.StripsPlane = Of(f.Strips?.Origin);
    }

    /// <summary>Its job that belongs to our open one.</summary>
    private string? JobOf(Friend f) => _place is { } p && _with.TryGetValue(p.Job, out var with) ? with.GetValueOrDefault(f.Id) : null;

    private LocalPlane Here => new(new Wgs84(_place!.Lat, _place.Lon), new SharedFieldProperties());

    private static Vec2 Convert2(LocalPlane? from, LocalPlane here, double e, double n) =>
        from is null ? new Vec2(e, n) : new Vec2(here.ConvertWgs84ToGeoCoord(from.ConvertGeoCoordToWgs84(new GeoCoord(n, e))));

    // ---------------------------------------------------------------- what is said

    private static JsonObject Position(Place p) => new()
    {
        ["t"] = "at",
        ["m"] = new JsonArray([.. new[] { p.Machine.E, p.Machine.N, p.Machine.Heading, p.Machine.Speed, p.Machine.ToolE, p.Machine.ToolN, p.Machine.ToolHeading,
            p.Machine.Width, p.Machine.Track, p.Machine.Wheelbase, p.Machine.Type, p.Machine.On ? 1 : 0,
            p.Machine.Steer, p.Machine.HitchE, p.Machine.HitchN, p.Machine.Mount }.Select(Number)]),
        ["parts"] = new JsonArray([.. p.Machine.Sections.Select(Number)]),
    };
    private static JsonNode Number(double x) => Math.Round(double.IsFinite(x) ? x : 0, 3);

    /// <summary>The line we follow, when it is another one than was sent. At most every three seconds.</summary>
    private void PushLine(Friend f)
    {
        var line = new JsonArray([.. Thin(_guidance.Line()?.ToArray() ?? []).SelectMany(p => new[] { Number(p.Easting), Number(p.Northing) })]);
        var text = line.ToJsonString();
        if (text != f.LineSent && f.Link!.Send(new JsonObject { ["t"] = "line", ["p"] = line })) f.LineSent = text;
    }

    /// <summary>The points that give the line its shape: none left out is more than 5 cm off, or more when there would be too many.</summary>
    public static List<Vec3> Thin(Vec3[] line, int most = 500)
    {
        for (var off = 0.05; ; off *= 2)
        {
            var keep = new bool[line.Length];
            var todo = new Stack<(int, int)>();
            if (line.Length > 0) { keep[0] = keep[^1] = true; todo.Push((0, line.Length - 1)); }
            while (todo.TryPop(out var part))
            {
                var (a, b) = part;
                var (dx, dy, far, at) = (line[b].Easting - line[a].Easting, line[b].Northing - line[a].Northing, off, -1);
                var length = Math.Sqrt(dx * dx + dy * dy);
                for (var i = a + 1; i < b; i++)
                {
                    var (x, y) = (line[i].Easting - line[a].Easting, line[i].Northing - line[a].Northing);
                    // Off the piece, not only off the line through it: a line may turn back.
                    var along = length > 0 ? Math.Clamp((x * dx + y * dy) / length, 0, length) / length : 0;
                    var d = Math.Sqrt((x - along * dx) * (x - along * dx) + (y - along * dy) * (y - along * dy));
                    if (d > far) (far, at) = (d, i);
                }
                if (at < 0) continue;
                keep[at] = true;
                todo.Push((a, at)); todo.Push((at, b));
            }
            var left = line.Where((_, i) => keep[i]).ToList();
            if (left.Count <= most) return left;
        }
    }

    /// <summary>Who we are, what is open here, whose work we take part in and how much of it we have.</summary>
    private void Tell(Friend f)
    {
        var o = new JsonObject { ["t"] = "open", ["name"] = MyName, ["look"] = _look };
        if (_place is { } p)
        {
            o["field"] = new JsonObject { ["name"] = p.Field, ["lat"] = p.Lat, ["lon"] = p.Lon, ["job"] = p.Job, ["work"] = p.JobName };
            if (f.Strips is { } s && _with.TryGetValue(p.Job, out var with) && with.TryGetValue(f.Id, out var job))
                o["with"] = new JsonObject { ["job"] = job, ["edition"] = s.Edition, ["have"] = s.Rows.Count };
        }
        f.Link?.Send(o);
    }

    private void Push(Friend f)
    {
        if (_own is null || f.Sent >= _own.Rows.Count) return;
        var rows = _own.Rows.Skip(f.Sent).Take(1000).ToArray();
        var sent = f.Link!.Send(new JsonObject
        {
            ["t"] = "strips", ["job"] = _place!.Job, ["edition"] = _own.Edition, ["from"] = f.Sent,
            ["rows"] = new JsonArray([.. rows.SelectMany(r => r).Select(x => (JsonNode)x)]),
        });
        if (sent) f.Sent += rows.Length;
    }

    private void Got(Friend f, string from, JsonObject m)
    {
        if (from != f.Id) return;
        lock (_gate)
        {
            try
            {
                switch ((string?)m["t"])
                {
                    case "open": Opened(f, m); break;
                    case "at":
                        var x = m["m"]!.AsArray().Select(v => (double)v!).ToArray();
                        var parts = m["parts"]!.AsArray().Select(v => (double)v!).ToArray();
                        if (x.Length != 16 || parts.Length % 3 != 0 || parts.Length > 3 * ToolConfig.MaxSections || x.Concat(parts).Any(v => !double.IsFinite(v) || Math.Abs(v) > 1e6)) break;
                        (f.Machine, f.MachineAt) = (m, Environment.TickCount64);
                        // It has sent more than we got: something was lost on the way, so it hears from where to go on.
                        if (f.Strips is { } have && (int?)m["rows"] > have.Rows.Count && Environment.TickCount64 - f.Missed > 5000) { f.Missed = Environment.TickCount64; Tell(f); }
                        break;
                    case "line":
                        var line = m["p"]!.AsArray().Select(v => (double)v!).ToArray();
                        if (line.Length % 2 == 0 && line.Length <= 1000 && line.All(v => double.IsFinite(v) && Math.Abs(v) < 1e6)) f.Line = line;
                        break;
                    case "strips": Take(f, m); break;
                    case "join":
                        if (_place is null || (string?)m["yours"] != _place.Job || !IsJob((string?)m["mine"])) break;
                        if (Join(f, (string)m["mine"]!)) _news = f.Name;
                        break;
                    case "leave": if (_place is not null) Part(f); break;
                    case "want": SendField(f); break;
                    case "field": Field(f, m); break;
                }
            }
            catch (Exception e) when (e is InvalidOperationException or FormatException or NullReferenceException or OverflowException) { _log($"not understood from {f.Name}: {e.Message}"); }
        }
    }

    private void Opened(Friend f, JsonObject m)
    {
        f.Look = Look((string?)m["look"]);
        if (Short((string?)m["name"]) is { Length: > 0 } name && name != f.Name) { f.Name = name; Save(); }
        var had = (string?)f.Field?["job"];
        f.Field = null;
        if (m["field"] is JsonObject o && IsJob((string?)o["job"]) && Math.Abs((double)o["lat"]!) <= 90 && Math.Abs((double)o["lon"]!) <= 180)
            f.Field = new JsonObject { ["name"] = Short((string?)o["name"]), ["lat"] = (double)o["lat"]!, ["lon"] = (double)o["lon"]!, ["job"] = (string)o["job"]!, ["work"] = Short((string?)o["work"]) };
        var found = f.Field;
        f.HereAs = null;
        if (found is not null)
            _ = Task.Run(() => { var name = _guidance.Find((double)found["lat"]!, (double)found["lon"]!); lock (_gate) if (f.Field == found) f.HereAs = name; });
        SetPlane(f);
        (f.Line, f.LineSent) = ([], null);
        // It has just opened the job we take part in: only now it can hear that, and how much of it we have.
        if (f.Strips is not null && found is not null && (string?)found["job"] is { } job && job != had && job == JobOf(f)) Tell(f);
        // It takes part in ours: go on from what it has, or from the start when it knows an older edition.
        f.Sent = int.MaxValue;
        if (_own is null || m["with"] is not JsonObject w || (string?)w["job"] != _place?.Job) return;
        if (f.Strips is null && f.Field is not null && Join(f, (string)f.Field["job"]!)) _news = f.Name;
        f.Sent = (int)w["edition"]! == _own.Edition ? Math.Clamp((int)w["have"]!, 0, _own.Rows.Count) : 0;
    }

    private void Take(Friend f, JsonObject m)
    {
        if (f.Strips is not { } s || _place is null || !_with[_place.Job].TryGetValue(f.Id, out var job) || (string?)m["job"] != job) return;
        var (edition, start) = ((int)m["edition"]!, (int)m["from"]!);
        var rows = m["rows"]!.AsArray();
        if (edition != s.Edition && start == 0) { s.Reset(edition); f.Painted = 0; f.Open.Clear(); }
        if (edition != s.Edition || start != s.Rows.Count) { Tell(f); return; }
        if (rows.Count % 6 != 0 || s.Rows.Count > 2_000_000) return;
        for (var i = 0; i < rows.Count; i += 6)
        {
            var row = Enumerable.Range(i, 6).Select(k => (int)rows[k]!).ToArray();
            if (row[0] is < 0 or > 255 || row[1] is not (0 or 1) || row.Skip(2).Any(v => Math.Abs((long)v) > 5_000_000)) return;
            s.Rows.Add(row);
        }
    }

    private bool Join(Friend f, string job)
    {
        if (_place is null) return false;
        if (!_with.TryGetValue(_place.Job, out var with)) _with[_place.Job] = with = new();
        if (f.Strips is not null && with.TryGetValue(f.Id, out var now) && now == job) return false;
        Leave(f);
        with[f.Id] = job;
        Save();
        f.Strips = StripsOf(job, f.Id);
        SetPlane(f);
        Tell(f);
        return true;
    }

    private void Part(Friend f)
    {
        if (_place is not null && _with.TryGetValue(_place.Job, out var with) && with.Remove(f.Id)) Save();
        Leave(f);
        f.Sent = int.MaxValue;
        Tell(f);
    }

    // ---------------------------------------------------------------- paint

    private void Paint()
    {
        var todo = new List<(Vec2, Vec2, Vec2, Vec2)>();
        int version;
        lock (_gate)
        {
            if (_place is null || !_coverage.IsFieldBoundsSet) return;
            if (_version != _coverage.Version)
            {
                _version = _coverage.Version;
                foreach (var f in _friends) { f.Painted = 0; f.Open.Clear(); }
            }
            if (!_switchOff) return;
            version = _version;
            var here = Here;
            foreach (var f in _friends)
            {
                if (f.Strips is not { Origin: not null } s) continue;
                for (; f.Painted < s.Rows.Count && todo.Count < 400; f.Painted++)
                {
                    var row = s.Rows[f.Painted];
                    if (row[1] == 1 && f.Open.TryGetValue(row[0], out var b))
                    {
                        Vec2 P(int[] r, int i) => Convert2(f.StripsPlane, here, r[i] / 100.0, r[i + 1] / 100.0);
                        todo.Add((P(b, 2), P(b, 4), P(row, 2), P(row, 4)));
                    }
                    f.Open[row[0]] = row;
                }
            }
        }
        foreach (var (l0, r0, l1, r1) in todo)
        {
            if (_coverage.Version != version) return;       // another field meanwhile: all of it again, there
            _coverage.PaintOther(l0, r0, l1, r1);
        }
    }

    // ---------------------------------------------------------------- the first time: a code

    private void BeginPairing(string code, bool shows)
    {
        EndPairing(null);
        var p = _pairing = new Pairing { Code = code, Shows = shows, Until = Environment.TickCount64 + (shows ? 600_000 : 60_000) };
        // Slow on purpose, so not while others wait for us.
        _ = Task.Run(() =>
        {
            var key = Secret.FromCode(code);
            lock (_gate) if (_pairing == p) p.Link = new Link(Where, _brokers, key, _id, (from, m) => Paired(p, key, from, m), _ => { lock (_gate) if (_pairing == p) AskPair(p); });
        });
    }

    private void EndPairing(string? state)
    {
        if (_pairing is not { } p) return;
        _ = p.Link?.DisposeAsync().AsTask();
        p.Link = null;
        if (state is null) { p.Pair.Dispose(); _pairing = null; }
        else (p.State, p.Until) = (state, Environment.TickCount64 + 60_000);
    }

    private void AskPair(Pairing p) => p.Link?.Send(new JsonObject
    {
        ["t"] = "pair", ["name"] = MyName, ["key"] = Convert.ToBase64String(p.Pair.ExportSubjectPublicKeyInfo()), ["ok"] = p.Other?.Id,
    });

    private void Paired(Pairing p, byte[] code, string from, JsonObject m)
    {
        lock (_gate)
        {
            if (_pairing != p || p.State != "wait" || (string?)m["t"] != "pair") return;
            if (p.Other is null)
            {
                try
                {
                    using var theirs = ECDiffieHellman.Create();
                    theirs.ImportSubjectPublicKeyInfo(Convert.FromBase64String((string?)m["key"] ?? ""), out _);
                    var ids = string.CompareOrdinal(_id, from) < 0 ? _id + from : from + _id;
                    var key = HKDF.DeriveKey(HashAlgorithmName.SHA256, p.Pair.DeriveRawSecretAgreement(theirs.PublicKey), 32, code, Encoding.UTF8.GetBytes(ids));
                    p.Other = new Friend { Id = from, Name = Short((string?)m["name"]), Key = key };
                }
                catch (Exception e) when (e is CryptographicException or FormatException or InvalidOperationException) { return; }
            }
            if (p.Other.Id != from) return;     // a third one with the same code
            AskPair(p);
            if ((string?)m["ok"] != _id) return;
            // Both have it.
            if (_friends.FirstOrDefault(f => f.Id == from) is { } old) { Disconnect(old); Leave(old); _friends.Remove(old); }
            _friends.Add(p.Other);
            _on = true;
            Save();
            if (_place is not null) Open(_place);
            _log("paired with a machine");
            _news = null;
            p.State = "done";
            p.Until = Environment.TickCount64 + 60_000;
            // Our last word is still on its way.
            _ = Task.Delay(3000).ContinueWith(_ => { lock (_gate) if (_pairing == p) { _ = p.Link?.DisposeAsync().AsTask(); p.Link = null; } });
        }
    }

    // ---------------------------------------------------------------- a field for the other one

    private const int MaxField = 12 * 1024 * 1024, Piece = 36 * 1024;
    private readonly Dictionary<string, (string Name, SortedDictionary<int, byte[]> Got, int Of)> _coming = new();

    private void SendField(Friend f)
    {
        if (_place is not { } p || f.Sending) return;
        f.Sending = true;
        _ = Task.Run(async () =>
        {
            try
            {
                var files = new JsonObject();
                long size = 0;
                foreach (var file in Directory.EnumerateFiles(p.Folder, "*", SearchOption.TopDirectoryOnly).Order())
                {
                    var info = new FileInfo(file);
                    // The boundary, the lines and the like. Pictures and old work stay here.
                    if (info.LinkTarget is not null || info.Name.StartsWith('.') || info.Length > 4 * 1024 * 1024 || (size += info.Length) > MaxField) continue;
                    files[info.Name] = Convert.ToBase64String(await File.ReadAllBytesAsync(file));
                }
                var all = Encoding.UTF8.GetBytes(files.ToJsonString());
                using var packed = new MemoryStream();
                using (var z = new System.IO.Compression.BrotliStream(packed, System.IO.Compression.CompressionLevel.Optimal, true)) z.Write(all);
                var pieces = packed.ToArray().Chunk(Piece).ToArray();
                for (var i = 0; i < pieces.Length; i++)
                {
                    var tries = 0;
                    while (!(f.Link?.Send(new JsonObject { ["t"] = "field", ["name"] = p.Field, ["i"] = i, ["of"] = pieces.Length, ["data"] = Convert.ToBase64String(pieces[i]) }) ?? false))
                        if (++tries > 100) return; else await Task.Delay(200);
                    await Task.Delay(150);      // positions of others go on in between
                }
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { _log("the field was not sent: " + e.Message); }
            finally { lock (_gate) f.Sending = false; }
        });
    }

    private void Field(Friend f, JsonObject m)
    {
        if (f.Asking != "busy") return;        // only what was asked for, and once
        var (i, of) = ((int)m["i"]!, (int)m["of"]!);
        if (of is < 1 or > MaxField / Piece * 2 || i < 0 || i >= of) return;
        if (!_coming.TryGetValue(f.Id, out var c) || c.Of != of) _coming[f.Id] = c = (Short((string?)m["name"]), new(), of);
        c.Got[i] = Convert.FromBase64String((string)m["data"]!);
        (f.Progress, f.AskedAt) = (100 * c.Got.Count / of, Environment.TickCount64);
        if (c.Got.Count < of) return;
        _coming.Remove(f.Id);
        try
        {
            var name = Store(c.Name, c.Got.Values.SelectMany(x => x).ToArray());
            (f.Asking, f.HereAs) = ("done " + name, name);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or FormatException or InvalidOperationException or InvalidDataException or NullReferenceException)
        { _log("the field was not stored: " + e.Message); f.Asking = "failed"; }
    }

    private string Store(string name, byte[] packed)
    {
        using var z = new System.IO.Compression.BrotliStream(new MemoryStream(packed), System.IO.Compression.CompressionMode.Decompress);
        using var all = new MemoryStream();
        var part = new byte[64 * 1024];
        for (int n; (n = z.Read(part)) > 0;) { all.Write(part, 0, n); if (all.Length > MaxField * 2) throw new IOException("too large"); }
        var files = JsonNode.Parse(all.ToArray())!.AsObject();
        name = new string([.. name.Select(c => "/\\:*?\"<>|".Contains(c) ? '_' : c)]).Trim(' ', '.');
        if (name.Length == 0) name = "Field";
        Directory.CreateDirectory(_guidance.Fields);
        var to = Path.Combine(_guidance.Fields, name);
        for (var i = 2; Directory.Exists(to) || File.Exists(to); i++) to = Path.Combine(_guidance.Fields, $"{name} ({i})");       // never over one that is here
        var aside = Path.Combine(_dir, "incoming");
        if (Directory.Exists(aside)) Directory.Delete(aside, true);
        Directory.CreateDirectory(aside);
        foreach (var (file, data) in files)
        {
            if (file.Length is 0 or > 120 || file.StartsWith('.') || file != Path.GetFileName(file) || file.Any(c => char.IsControl(c) || "/\\:".Contains(c))) throw new IOException("a name that is none");
            File.WriteAllBytes(Path.Combine(aside, file), Convert.FromBase64String((string)data!));
        }
        Directory.Move(aside, to);
        return Path.GetFileName(to);
    }

    // ---------------------------------------------------------------- our own page

    public JsonObject Do(JsonObject ask)
    {
        lock (_gate)
        {
            var f = _friends.FirstOrDefault(x => x.Id == (string?)ask["id"]);
            switch ((string?)ask["do"])
            {
                case "isobus":
                    if (CardCame is { } came && (string?)ask["card"] is { } card) { var again = (bool?)ask["again"] ?? false; _ = Task.Run(() => came(card, again)); }
                    return new JsonObject { ["ok"] = true };
                case "status": return Status(ask["seen"] as JsonObject);
                case "set":
                    if (ask["on"] is { } on) _on = (bool)on;
                    if (ask["switch_off"] is { } off) { _switchOff = (bool)off; _version = -1; }
                    if (ask["name"] is { } name) _name = Short((string?)name).Trim();
                    if (ask["look"] is { } look) _look = Look((string?)look);
                    if (ask["relay"] is { } relay)
                    {
                        var address = ((string?)relay ?? "").Trim();
                        if (address.Length > 0 && ValidRelay(address) is null) return Error("relay");
                        if (address != _relay) foreach (var x in _friends) Disconnect(x);
                        _relay = address;
                    }
                    Save();
                    foreach (var x in _friends) Tell(x);
                    break;
                case "pair-show":
                    if (_friends.Count >= MaxFriends) return Error("many");
                    if (_pairing is not { Shows: true, State: "wait" }) BeginPairing(Secret.NewCode(), true);
                    break;
                case "pair-enter":
                    if (_friends.Count >= MaxFriends) return Error("many");
                    if (Secret.Clean((string?)ask["code"]) is not { } code) return Error("code");
                    BeginPairing(code, false);
                    break;
                case "pair-end": EndPairing(null); break;
                case "forget":
                    if (f is null) return Error("gone");
                    Part(f);
                    Disconnect(f);
                    _friends.Remove(f);
                    foreach (var with in _with.Values) with.Remove(f.Id);
                    Save();
                    break;
                case "join":
                    if (_place is null) return Error("closed");
                    if (f?.Field is null || !Near(f)) return Error("gone");
                    Join(f, (string)f.Field["job"]!);
                    f.Link?.Send(new JsonObject { ["t"] = "join", ["mine"] = _place.Job, ["yours"] = (string)f.Field["job"]! });
                    break;
                case "leave":
                    if (f is null) return Error("gone");
                    f.Link?.Send(new JsonObject { ["t"] = "leave" });
                    Part(f);
                    break;
                case "field":
                    if (f?.Field is null || f.Link?.Send(new JsonObject { ["t"] = "want" }) != true) return Error("gone");
                    _coming.Remove(f.Id);
                    (f.Asking, f.Progress, f.AskedAt) = ("busy", 0, Environment.TickCount64);
                    break;
                case "field-seen": if (f is not null) f.Asking = null; break;
                default: return Error("unknown");
            }
            return Status(null);
        }
    }

    /// <summary>Two words and a comma, or nothing.</summary>
    private static string Look(string? s) => s is { Length: < 40 } && s.Split(',') is { Length: 2 } p && p.All(w => w.Length > 0 && w.All(char.IsAsciiLetterLower)) ? s : "";

    private static JsonObject Error(string what) => new() { ["error"] = what };

    private JsonObject Status(JsonObject? seen)
    {
        var friends = new JsonArray();
        var here = _place is null ? null : Here;
        foreach (var f in _friends)
        {
            var o = new JsonObject
            {
                ["id"] = f.Id, ["name"] = f.Name, ["look"] = f.Look, ["online"] = f.Link?.Ready ?? false, ["joined"] = f.Strips is not null,
                ["asking"] = f.Asking, ["progress"] = f.Progress,
            };
            if (f.Field is { } field)
                (o["field"], o["work"], o["near"], o["here"]) = ((string)field["name"]!, (string)field["work"]!, Near(f), f.HereAs);
            if (here is not null && f.Machine is not null && Environment.TickCount64 - f.MachineAt < 60_000)
            {
                var x = f.Machine["m"]!.AsArray().Select(v => (double)v!).ToArray();
                var (at, tool) = (Convert2(f.Plane, here, x[0], x[1]), Convert2(f.Plane, here, x[4], x[5]));
                var hitch = Convert2(f.Plane, here, x[13], x[14]);
                (x[0], x[1], x[4], x[5], x[13], x[14]) = (at.Easting, at.Northing, tool.Easting, tool.Northing, hitch.Easting, hitch.Northing);
                o["machine"] = new JsonArray([.. x.Select(v => (JsonNode)Math.Round(v, 3))]);
                o["sections"] = f.Machine["parts"]!.DeepClone();
                if (seen is not null)
                    o["line"] = new JsonArray([.. f.Line.Chunk(2).Select(p => Convert2(f.Plane, here, p[0], p[1])).SelectMany(p => new[] { Number(p.Easting), Number(p.Northing) })]);
                o["age"] = (Environment.TickCount64 - f.MachineAt) / 1000.0;
            }
            if (here is not null && f.Strips is { Origin: not null } s && seen is not null)
            {
                // From where the page has it; another job or edition begins anew.
                var key = $"{_place!.Job} {_with[_place.Job][f.Id]} {s.Edition} {(f.StripsPlane is null ? 0 : 1)}";
                var from = seen[f.Id] is JsonArray { Count: 2 } a && (string?)a[0] == key ? Math.Clamp((int)a[1]!, 0, s.Rows.Count) : 0;
                var rows = new JsonArray();
                foreach (var row in s.Rows.Skip(from).Take(3000))
                {
                    var (l, r) = (Convert2(f.StripsPlane, here, row[2] / 100.0, row[3] / 100.0), Convert2(f.StripsPlane, here, row[4] / 100.0, row[5] / 100.0));
                    rows.Add(row[0]); rows.Add(row[1]);
                    foreach (var v in new[] { l.Easting, l.Northing, r.Easting, r.Northing }) rows.Add(Math.Round(v, 2));
                }
                o["strips"] = new JsonObject { ["key"] = key, ["from"] = from, ["rows"] = rows };
            }
            friends.Add(o);
        }
        var news = _news;
        _news = null;
        var p = _pairing;
        return new JsonObject
        {
            ["on"] = _on, ["name"] = MyName, ["look"] = _look, ["switch_off"] = _switchOff, ["relay"] = _relay, ["has_relay"] = (_fixedRelay ?? "") != "" || _relay != "" || _found is not { Length: 0 },
            ["linked"] = _friends.Any(f => f.Link?.Connected ?? false) || (p?.Link?.Connected ?? false), ["friends"] = friends, ["news"] = news,
            ["place"] = _place is null ? null : new JsonObject { ["field"] = _place.Field, ["work"] = _place.JobName },
            ["pair"] = p is null ? null : new JsonObject
            {
                ["state"] = p.State, ["code"] = p.Shows && p.State == "wait" ? p.Code : null, ["left"] = Math.Max(0, (p.Until - Environment.TickCount64) / 1000),
                ["with"] = p.Other?.Name,
            },
        };
    }

    /// <summary>One JSON line in, one out. The directory and the group decide who may ask.</summary>
    public async Task Listen(string path)
    {
        try
        {
            if (File.Exists(path)) File.Delete(path);
            using var socket = new Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified);
            socket.Bind(new UnixDomainSocketEndPoint(path));
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(path, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.GroupRead | UnixFileMode.GroupWrite);
            socket.Listen(8);
            while (!_stop.IsCancellationRequested)
            {
                var one = await socket.AcceptAsync(_stop.Token);
                _ = Task.Run(async () =>
                {
                    try
                    {
                        using var stream = new NetworkStream(one, true);
                        using var limit = new CancellationTokenSource(10_000);
                        using var read = new StreamReader(stream);
                        if (await read.ReadLineAsync(limit.Token) is not { Length: < 100_000 } line) return;
                        JsonObject answer;
                        try { answer = Do(JsonNode.Parse(line)!.AsObject()); }
                        catch (Exception e) when (e is JsonException or InvalidOperationException or NullReferenceException or FormatException) { answer = Error("unknown"); }
                        await stream.WriteAsync(Encoding.UTF8.GetBytes(answer.ToJsonString() + "\n"), limit.Token);
                    }
                    catch (Exception e) when (e is IOException or OperationCanceledException or SocketException) { }
                });
            }
        }
        catch (OperationCanceledException) { }
        catch (Exception e) { _log("no way in for the System page: " + e.Message); }
    }
}
