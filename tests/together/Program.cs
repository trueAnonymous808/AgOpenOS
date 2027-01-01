// Two machines that work together, through a real relay. Prints [ok] and [FAIL] lines, ends with 1 after a failure.
using System.Text.Json.Nodes;
using AgOpenOS.Together;
using AgOpenWeb.Models.Base;
using AgOpenWeb.Models.Configuration;
using AgOpenWeb.Services.Interfaces;

// Its own relay, on a port that is free: Program <python> <relay.py>
// Over brokers as the public ones: Program <python> <broker.py>; over real ones: Program <address> <address>
var servers = new List<System.Diagnostics.Process>();
AppDomain.CurrentDomain.ProcessExit += (_, _) => { foreach (var s in servers) try { s.Kill(true); } catch (InvalidOperationException) { } };
string Serve()
{
    servers.Add(System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(args[0], [args[1], .. args[1].EndsWith("relay.py") ? new[] { "--port", "0" } : []]) { RedirectStandardOutput = true })!);
    return "ws://127.0.0.1:" + servers[^1].StandardOutput.ReadLine()!.Split(' ')[^1];
}
var brokers = !args[1].EndsWith("relay.py");
if (!brokers) Environment.SetEnvironmentVariable("AOW_RELAY", Serve());
else Environment.SetEnvironmentVariable("AOW_PUBLIC", args[0].StartsWith("ws") ? string.Join(' ', args) : $"{Serve()}/mqtt {Serve()}/mqtt");
var top = Directory.CreateTempSubdirectory("aow-together-").FullName;
var failed = 0;

void Check(string what, bool good, object? seen = null)
{
    Console.WriteLine($"[{(good ? "ok" : "FAIL")}] {what}{(good ? "" : " " + seen)}");
    if (!good) failed++;
}
async Task<bool> Until(Func<bool> what, int seconds = 15)
{
    for (var end = Environment.TickCount64 + seconds * 1000; Environment.TickCount64 < end; await Task.Delay(100)) if (what()) return true;
    return false;
}

// The parts that need no link.
Check("code: read as it is typed", Secret.Clean(" abcd-efgh 2345 ") == "ABCDEFGH2345" && Secret.Clean("ABCD-EFGH-1230") is null && Secret.Clean("ABC") is null);
var box = Secret.Seal(new byte[32], [1, 2, 3]);
Check("secret: opened with its key only", Secret.Open(new byte[32], box) is [1, 2, 3] && Secret.Open(Secret.Derive(new byte[32], "x"), box) is null);
box[14] ^= 1;
Check("secret: a changed one is refused", Secret.Open(new byte[32], box) is null);

// The implements' own screens: which one is shown, of those that say what they are in their names.
const string Tc = "A000820000000014", Sprayer = "A00C840AFE000328", Seeder = "A00880FFFE000001";
static string Sets(string? active, params string[] list) => "{\"type\":\"workingSets\",\"active\":" + (active is null ? "null" : $"\"{active}\"") + ",\"list\":["
    + string.Join(',', list.Select(n => n.Split(' ')).Select(n => $"{{\"name\":\"{n[0]}\",\"address\":134,\"state\":\"{(n.Length > 1 ? n[1] : "ready")}\",\"progress\":100}}")) + "]}";
var screens = new Screens();
Check("screens: the task controller's page alone stays", screens.ToShow(0, Sets(Tc, Tc)) is null);
Check("screens: an implement that is not ready yet is waited for", screens.ToShow(0, Sets(Tc, Tc, Sprayer + " transferring")) is null);
Check("screens: then it is shown", screens.ToShow(0, Sets(Tc, Tc, Sprayer)) == Convert.ToUInt64(Sprayer, 16));
Check("screens: who goes back to the task controller's page stays there", screens.ToShow(0, Sets(Tc, Tc, Sprayer)) is null);
Check("screens: another implement does not take the place of the first", screens.ToShow(0, Sets(Sprayer, Tc, Sprayer, Seeder)) is null);
Check("screens: one that went and comes back is shown again", screens.ToShow(0, Sets(Tc, Tc)) is null && screens.ToShow(0, Sets(Tc, Tc, Sprayer)) is not null);
Check("screens: of every terminal for itself", screens.ToShow(1, Sets(Tc, Tc, Sprayer)) is not null);
Check("screens: with none shown, and of other messages, nothing", screens.ToShow(0, Sets(null)) is null && screens.ToShow(0, "{\"type\":\"screen\",\"ws\":null}") is null
    && screens.ToShow(-1, "{\"type\":\"link\"}") is null);

var log = Path.Combine(top, "full.strips");
var kept = new Strips(log);
kept.Reset(5); kept.Rows.Add([0, 0, 1, 2, 3, 4]); kept.Save();
kept.Rows.Add([0, 1, 1, 2, 3, 4]);
var broke = false;
using (File.Open(log, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) try { kept.Save(); } catch (IOException) { broke = true; }
kept.Save();
Check("strips: a storage that takes nothing for a while costs neither the link nor a strip", !broke && new Strips(log) is { Edition: 5, Rows.Count: 2 });

// ---- the work log and the recorder
var logs = Path.Combine(top, "logs");
var days = new WorkLog(logs);
var clock = new DateTime(2026, 12, 25, 23, 58, 0);
var doing = new Work("North", "seeding", "Seeding", false, 0, 500, false, 6, "Red", "Drill");
void Drove(int seconds, double speed, bool on) { for (; seconds > 0; seconds--) { clock = clock.AddSeconds(1); doing = doing with { Speed = speed, On = on, Area = doing.Area + (on ? speed * 6 : 0) }; days.Step(clock, 1, doing); } }
List<WorkLog.Row> Kept(string day) => System.Text.Json.JsonSerializer.Deserialize<List<WorkLog.Row>>(File.ReadAllText(Path.Combine(logs, day + ".json")), new System.Text.Json.JsonSerializerOptions { PropertyNameCaseInsensitive = true })!;
Drove(10, 0, false); days.Write();
Check("work log: a field that is only open is no work", !Directory.Exists(logs));
Drove(10, 2, false); Drove(30, 2, true);
doing = doing with { Area = 90_000 };       // another job's area was loaded
Drove(1, 2, false); Drove(20, 0, false); days.Write();
var day1 = Kept("2026-12-25");
Check("work log: time, way and area", day1 is [{ Field: "North", Moving: 41, Working: 30, Metres: 82, Area: 360, From: "23:58", To: "23:58" }], System.Text.Json.JsonSerializer.Serialize(day1));
days = new WorkLog(logs);
Drove(5, 2, true); days.Write();
Check("work log: goes on after a restart", Kept("2026-12-25") is [{ Moving: 46, Area: 408 }], File.ReadAllText(Path.Combine(logs, "2026-12-25.json")));
Drove(60, 2, true); days.Write();
Check("work log: a day of its own after midnight", Kept("2026-12-26") is [{ Moving: > 0, From: "00:00" }] && Kept("2026-12-25").Count == 1);
File.WriteAllText(Path.Combine(logs, "2026-12-26.json"), "[{\"fie");
days = new WorkLog(logs); Drove(5, 2, true); days.Write();
Check("work log: a damaged file does not stop it", Kept("2026-12-26") is [{ Moving: 5 }]);

var traces = Path.Combine(top, "traces");
Directory.CreateDirectory(traces);
File.WriteAllText(Path.Combine(traces, "2026-01-01.csv"), new string('x', 2000)); File.WriteAllText(Path.Combine(traces, "2026-01-02.csv"), new string('x', 700));
var trace = new Trace(traces, 1000);
for (var i = 0; i < 20; i++) trace.Step(clock, 100_000 + i * 1000, false, i < 15 ? "a" : "b", () => Trace.Join("a;b", null, true, 1.23456, double.NaN));
for (var i = 20; i < 25; i++) trace.Step(clock, 100_000 + i * 1000, true, "b", () => "moves");
trace.Close();
var lines = File.ReadAllLines(Path.Combine(traces, "2026-12-26.csv"));
Check("recorder: at rest only what changes, and every ten seconds", lines.Length == 1 + 3 + 5 && lines[0] == Trace.Header && lines[1].EndsWith(";a,b;;1;1.235;"), string.Join('|', lines));
Check("recorder: the oldest go when it is too much", !File.Exists(Path.Combine(traces, "2026-01-01.csv")) && File.Exists(Path.Combine(traces, "2026-01-02.csv")));

var red = new Rig(top, "red", "Red");
var blue = new Rig(top, "blue", "Blue") { Lat = 0.0002 };       // its field has an origin of its own
// ---- the code
red.Do("set", ("on", true)); blue.Do("set", ("on", true));
var code = (string)red.Do("pair-show")["pair"]!["code"]!;
Check("pairing: a wrong code is refused at once", (string?)blue.Do("pair-enter", ("code", "nonsense"))["error"] == "code");
blue.Do("pair-enter", ("code", code.ToLowerInvariant().Insert(4, "-").Insert(9, " ")));
Check("pairing: both know each other", await Until(() => red.Friend() is not null && blue.Friend() is not null));
Check("pairing: by name", (string?)red.Friend()?["name"] == "Blue" && (string?)blue.Friend()?["name"] == "Red");
Check("pairing: the code is used up", red.Do("status")["pair"]?["code"] is null);
Check("friends: both online", await Until(() => (bool)red.Friend()!["online"]! && (bool)blue.Friend()!["online"]!));

// ---- nobody tells where he is before there is a field
Check("open: nothing is told without a field", red.Friend()!["field"] is null && red.Friend()!["machine"] is null);
red.Open("North"); blue.Open("Nord");
Check("open: the other's field and work", await Until(() => (string?)red.Friend()!["field"] == "Nord" && (string?)blue.Friend()!["work"] == "work red"));
red.At(10, 20);
Check("position: seen by the other, in its own coordinates", await Until(() => blue.Friend()!["machine"] is JsonArray m
    && Math.Abs((double)m[0]! - 10) < 0.02 && Math.Abs((double)m[1]! - (20 - 0.0002 * 110574.4)) < 0.1), blue.Friend()?.ToJsonString());

Check("position: kind, wheels, hitch and sections as they are", await Until(() => blue.Friend() is { } f && f["sections"] is JsonArray { Count: 6 } s && (double)s[2]! == 2 && (double)s[3]! == 0.5
    && f["machine"]!.AsArray() is { Count: 16 } m && (double)m[10]! == 2 && (double)m[12]! == -7.5 && Math.Abs((double)m[14]! - (double)m[1]! + 1) < 0.02 && (double)m[15]! == 3), blue.Friend()?.ToJsonString());
red.Follows = [new Vec3(5, 0, 0), new Vec3(5, 50, 0), new Vec3(5.01, 100, 0), new Vec3(40, 100, 0)];
Check("line: the one it follows, without needless points", await Until(() => blue.Do("status", ("seen", new JsonObject()))["friends"]![0]!["line"] is JsonArray { Count: 6 } l
    && Math.Abs((double)l[0]! - 5) < 0.02 && Math.Abs((double)l[4]! - 40) < 0.02), blue.Do("status", ("seen", new JsonObject()))["friends"]!.ToJsonString());
red.Follows = null;
Check("line: gone when it follows none", await Until(() => blue.Do("status", ("seen", new JsonObject()))["friends"]![0]!["line"] is JsonArray { Count: 0 }));
Check("line: never too many points", Together.Thin([.. Enumerable.Range(0, 5000).Select(i => new Vec3(i, i % 2 * 3, 0))]).Count <= 500);

// ---- work done before joining, and after
var north = blue.Lat * 110574.4;       // metres between the two origins
red.Drive(0, 100, 5);
Check("before joining: the other's ground is untouched", !blue.Covered(0, 50 - north));
Check("joining", blue.Do("join", ("id", blue.FriendId))["error"] is null);
Check("joining: both take part", await Until(() => (bool)red.Friend()!["joined"]! && (bool)blue.Friend()!["joined"]!));
Check("joining: the driver is told who came", red.News == "Blue", red.News);
Check("strips: what was done before arrives", await Until(() => blue.Covered(0, 50 - north)));
Check("strips: all of it, and nothing beside it", await Until(() => blue.Covered(-2.9, 2 - north) && blue.Covered(2.9, 98 - north)) && !blue.Covered(-3.3, 50 - north) && !blue.Covered(3.3, 50 - north) && !blue.Covered(0, 101 - north) && !blue.Covered(0, -1.5 - north));
blue.Drive(20, 60, 5);
Check("strips: the other way too", await Until(() => red.Covered(20, 30 + north)));
(Vec2, double) Ahead(double e) => (new Vec2(e, 41 - north), 0);      // a metre on, straight ahead
var (_, on, _) = ((ICoverageMapService)blue.Ground).GetSegmentCoverageMulti(new Vec2(0, 40 - north), 0, 1.4, Ahead(0), Ahead(0));
Check("sections: section control finds the ground worked", on.CoveragePercent > 0.99, on);
// To its very edge, as sure as ground of its own: a section that fits it exactly has to go off there, and stay off.
double Worked(double e, double half) => ((ICoverageMapService)blue.Ground).GetSegmentCoverageMulti(new Vec2(e, 40 - north), 0, half, Ahead(e), Ahead(e)).LookOff.CoveragePercent;
foreach (var (what, at, half) in new[] { ("the left section", -1.5, 1.5), ("the right section", 1.5, 1.5), ("a tool of one section", 0.0, 3.0) })
    Check($"sections: {what} over the same ground as the other's", Worked(at, half) >= 0.999 && Worked(20 + at, half) >= 0.999, $"the other's {Worked(at, half)}, its own {Worked(20 + at, half)}");
Check("area: another's work is not counted as ours", Math.Abs(((ICoverageMapService)blue.Ground).TotalWorkedArea - 60 * 6) < 12, ((ICoverageMapService)blue.Ground).TotalWorkedArea);
Check("map: the other's ground is not in our own colour", !blue.Pictured(0) && blue.Pictured(20));
var strips = blue.Seen();
Check("map: the page gets the strips", strips > 5, strips);

// ---- no link, and a restart
blue.Restart();
red.Drive(40, 80, 5);
Check("restart: what was missed is made up for", await Until(() => blue.Covered(40, 40 - north), 30));
Check("restart: the old strips are painted again", await Until(() => blue.Covered(0, 50 - north)));

// ---- it goes to another field, and comes back: its strips stay where they are, and go on
red.Close();
await Until(() => blue.Friend()!["field"] is null);
await Task.Delay(1500);
Check("closed field: its strips stay in their place", blue.Covered(0, 50 - north) && !blue.Covered(0, 95));
red.Open("South", 0.0005);
await Until(() => (string?)blue.Friend()!["field"] == "South");
await Task.Delay(1500);
Check("another field: the strips of before stay in their place", blue.Covered(0, 50 - north) && !blue.Covered(0, 95) && !blue.Covered(0, 115));
blue.Restart();
await Until(() => (string?)blue.Friend()?["field"] == "South");
Check("another field: also after a restart", await Until(() => blue.Covered(0, 50 - north)) && !blue.Covered(0, 95) && !blue.Covered(0, 115));
red.Open("North");
await Until(() => (string?)blue.Friend()!["field"] == "North");
red.Drive(-60, 20, 5);
Check("back in the field: what comes now arrives", await Until(() => blue.Covered(-60, 10 - north)));

// ---- a loss of power: the end of what it did was not on its disk yet, but the other one has it
red.Restart(lose: 6);
await Until(() => (bool)red.Friend()!["joined"]!);        // its job is open
red.Drive(-30, 20, 5);
Check("loss of power: what comes after it arrives", await Until(() => blue.Covered(-30, 10 - north), 30));

// ---- a broker that goes away, and one that passes nothing on any more
if (servers.Count == 2)
{
    servers[0].Kill();
    red.Drive(80, 80, 5);
    Check("brokers: the other one takes over", await Until(() => blue.Covered(80, 40 - north)));
    // A third takes the place of the first, then the second falls silent.
    var port = int.Parse(Environment.GetEnvironmentVariable("AOW_PUBLIC")!.Split(' ')[1].Split(':')[2].Split('/')[0]);
    Environment.SetEnvironmentVariable("AOW_PUBLIC", Environment.GetEnvironmentVariable("AOW_PUBLIC")!.Split(' ')[1] + $" {Serve()}/mqtt");
    red.Restart(); blue.Restart();
    Check("brokers: both online again", await Until(() => (bool)red.Friend()!["online"]! && (bool)blue.Friend()!["online"]!, 40));
    await Task.Delay(8000);
    using (var http = new HttpClient()) await http.GetAsync($"http://127.0.0.1:{port}/mute");
    // What is asked for in the moment of silence comes all the same.
    blue.Do("field", ("id", blue.FriendId));
    Check("brokers: a field asked for just then arrives", await Until(() => ((string?)blue.Friend()!["asking"] ?? "").StartsWith("done "), 60), blue.Friend()?.ToJsonString());
    Check("brokers: once only", Directory.GetDirectories(blue.Fields, "North*").Length == 1);
    foreach (var d in Directory.GetDirectories(blue.Fields, "North*")) Directory.Delete(d, true);
    red.Drive(90, 80, 5);
    Check("brokers: one that is silent is left", await Until(() => blue.Covered(90, 40 - north), 100));
}

// ---- sections stay on when that is wished
blue.Do("set", ("switch_off", false));
red.Drive(60, 80, 5);
await Task.Delay(3000);
Check("only drawn: the ground is not marked", !blue.Covered(60, 40 - north) && blue.Seen() > 0);
blue.Do("set", ("switch_off", true));
Check("only drawn: marked once it is switched on", await Until(() => blue.Covered(60, 40 - north)));

// ---- deleting
((ICoverageMapService)red.Ground).ClearAll();
Check("deleted worked area: the joint work ends there", await Until(() => !(bool)red.Friend()!["joined"]!));
Check("deleted worked area: stays with the other", blue.Covered(0, 50 - north));

// ---- a field for the other one
red.Do("set", ("name", "Red 2"));
red.Do("set", ("look", "fendt,plough"));
Check("look: make and tool are told", await Until(() => (string?)blue.Friend()!["look"] == "fendt,plough"));
red.Do("set", ("look", "<b>,plough"));
Check("look: only words", await Until(() => (string?)blue.Friend()!["look"] == ""));
Check("name: a new one is told", await Until(() => (string?)blue.Friend()!["name"] == "Red 2"));
blue.Do("field", ("id", blue.FriendId));
Check("field: arrives", await Until(() => ((string?)blue.Friend()!["asking"] ?? "").StartsWith("done ")), blue.Friend()?.ToJsonString());
Check("field: as it was, without old work", File.ReadAllText(Path.Combine(blue.Fields, "North", "field.txt")) == "North of red" && !Directory.Exists(Path.Combine(blue.Fields, "North", "jobs")));
blue.Do("field", ("id", blue.FriendId));
Check("field: never over one that is here", await Until(() => Directory.Exists(Path.Combine(blue.Fields, "North (2)"))));

// ---- off, and gone
red.Do("set", ("on", false));
Check("off: the other sees it", await Until(() => !(bool)blue.Friend()!["online"]!));
Check("off: the position is gone", blue.Friend()!["machine"] is null);
red.Do("set", ("on", true));
Check("on again", await Until(() => (bool)blue.Friend()!["online"]!, 30));
blue.Do("forget", ("id", blue.FriendId));
Check("forgotten: nothing comes any more", await Until(() => !(bool)red.Friend()!["online"]!) && blue.Friend() is null);

red.Stop(); blue.Stop();
try { Directory.Delete(top, true); } catch (IOException) { }
Console.WriteLine(failed == 0 ? "all good" : $"{failed} failed");
return failed == 0 ? 0 : 1;

internal sealed class Rig : IGuidance
{
    private readonly string _dir, _name;
    private Machine _machine = new(0, 0, 0, 0, 0, 0, 0, 6, 1.8, 2.5, 2, false, -7.5, 0, 0, 3) { Sections = [-3, -0.5, 2, 0.5, 3, 0] };
    private string? _field;
    private readonly Dictionary<string, string> _jobs = new();
    private double? _lat;
    private string _job => _jobs.TryGetValue(_field!, out var j) ? j : _jobs[_field!] = Guid.NewGuid().ToString("N");
    private Together _together;
    private JsonObject _seen = new();
    public SharedCoverage Ground { get; private set; }
    public double Lat { get; init; }
    public string FriendId => (string)Friend()!["id"]!;
    public string? News { get; private set; }

    public Rig(string top, string dir, string name)
    {
        (_dir, _name) = (Path.Combine(top, dir), name);
        Ground = new SharedCoverage(new ConfigurationStore());
        _together = Begin();
    }
    private Together Begin() => new(this, Ground, Path.Combine(_dir, "together"), l => Console.WriteLine($"     {_name}: {l}"));

    public string VehicleName => _name;
    public string Fields => Path.Combine(_dir, "Fields");
    public string? Find(double lat, double lon) => null;
    public Place? Now() => _field is null ? null : new Place(_field, Path.Combine(Fields, _field), _lat ?? Lat, 19, _job, "work " + _name.ToLowerInvariant(), _machine);

    public void Close() => _field = null;
    public void Open(string field, double? lat = null)
    {
        (_field, _lat) = (null, lat);
        Directory.CreateDirectory(Path.Combine(Fields, field, "jobs"));
        File.WriteAllText(Path.Combine(Fields, field, "field.txt"), $"{field} of {_name.ToLowerInvariant()}");
        File.WriteAllText(Path.Combine(Fields, field, "jobs", "old.txt"), "old");
        ((ICoverageMapService)Ground).SetFieldBounds(-100, 100, -100, 150);
        _field = field;
    }
    public void Restart(int lose = 0)
    {
        _together.Dispose();
        if (lose > 0)
        {
            var file = Path.Combine(_dir, "together", _job + ".strips");
            File.WriteAllLines(file, File.ReadAllLines(file).SkipLast(lose));
        }
        Ground = new SharedCoverage(new ConfigurationStore());
        ((ICoverageMapService)Ground).SetFieldBounds(-100, 100, -100, 150);
        _seen = new();
        _together = Begin();
    }
    public void Stop() => _together.Dispose();
    public void At(double e, double n) => _machine = _machine with { E = e, N = n, ToolE = e, ToolN = n - 3, HitchE = e, HitchN = n - 1 };
    public Vec3[]? Follows { get; set; }
    public IReadOnlyList<Vec3>? Line() => Follows;

    // North from 0, with two sections of 3 m, as section control paints: 10 times a second.
    public void Drive(double e, double metres, double speed)
    {
        ICoverageMapService g = Ground;
        Vec2 P(double x, double y) => new(e + x, y);
        g.StartMapping(0, P(-3, 0), P(0, 0)); g.StartMapping(1, P(0, 0), P(3, 0));
        for (var y = 0.0; y <= metres; y += speed / 10 * 4)
        {
            g.AddCoveragePoint(0, P(-3, y), P(0, y)); g.AddCoveragePoint(1, P(0, y), P(3, y));
            g.FlushCoverageUpdate();
            Thread.Sleep(20);
        }
        g.StopMapping(0); g.StopMapping(1);
        g.FlushCoverageUpdate(); g.FlushCoverageUpdate();
    }
    public bool Pictured(double e)
    {
        ICoverageMapService g = Ground;
        var (cell, west) = (g.DisplayDimensions!.Value.CellSize, g.DisplayBoundsWorld!.Value.MinE);
        bool At(int x) => Math.Abs(west + (x + 0.5) * cell - e) < 2;
        return g.GetPaintedDisplayCells().Any(c => At(c.X)) | g.GetNewCoverageBitmapCellsServer(cell).Any(c => At(c.CellX));
    }
    public bool Covered(double e, double n) => Ground.IsPointCovered(e, n);

    public JsonObject Do(string what, params (string, JsonNode?)[] with)
    {
        var ask = new JsonObject { ["do"] = what };
        foreach (var (k, v) in with) ask[k] = v;
        var o = _together.Do(ask);
        if ((string?)o["news"] is { } news) News = news;
        return o;
    }
    public JsonNode? Friend() => Do("status")["friends"]!.AsArray().FirstOrDefault();
    // As the page: tells what it has, and takes the rest.
    public int Seen()
    {
        for (var total = 0; ;)
        {
            var o = Do("status", ("seen", _seen.DeepClone()));
            if (o["friends"]!.AsArray().FirstOrDefault() is not { } f || f["strips"] is not { } s) return total;
            var more = s["rows"]!.AsArray().Count / 6;
            total = (int)s["from"]! + more;
            _seen[(string)f["id"]!] = new JsonArray((string)s["key"]!, total);
            if (more == 0) return total;
        }
    }
}

