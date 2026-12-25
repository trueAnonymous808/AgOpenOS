// Part of AgOpenOS, compiled into AgOpenWeb by build/publish-app.sh. See docs/DESIGN.md, "Work log" and "Recorder".
using System.Globalization;
using System.Text;
using System.Text.Json;
using AgOpenWeb.Models.Configuration;
using AgOpenWeb.Models.State;
using AgOpenWeb.Models.Tool;
using AgOpenWeb.Services;
using AgOpenWeb.Services.Interfaces;

namespace AgOpenOS.Together;

/// <summary>What the work log needs to know, once a second. Speed in metres a second, areas in square metres.</summary>
public sealed record Work(string? Field, string? Job, string? Kind, bool Sim, double Speed, double Area, bool On, double Width, string Vehicle, string Tool);

/// <summary>Per day, field and job: how long, how far and how much. One small file a day.</summary>
public sealed class WorkLog(string dir)
{
    public sealed class Row
    {
        public string Field { get; set; } = "";
        public string Job { get; set; } = "";
        public string Kind { get; set; } = "";
        public bool Sim { get; set; }
        public string Vehicle { get; set; } = "";
        public string Tool { get; set; } = "";
        public string From { get; set; } = "";
        public string To { get; set; } = "";
        /// <summary>Seconds the machine moved, and of these with a section on.</summary>
        public double Moving { get; set; }
        public double Working { get; set; }
        public double Metres { get; set; }
        public double Area { get; set; }
    }

    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
    private const double Moves = 0.14;          // m/s: half a km/h, as the program's own recorder
    private readonly object _gate = new();
    private string _day = "";
    private List<Row> _rows = [];
    private bool _changed;
    private (Row Row, double Area)? _last;

    public void Step(DateTime now, double seconds, Work w)
    {
        lock (_gate)
        {
            var day = now.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            if (day != _day) { Write(); Load(day); }
            if (w.Field is not { Length: > 0 } || w.Job is null) { _last = null; return; }
            seconds = Math.Clamp(seconds, 0, 5);        // a program that stood still did not work
            bool Same(Row r) => r.Field == w.Field && r.Job == w.Job && r.Sim == w.Sim && r.Vehicle == w.Vehicle && r.Tool == w.Tool;
            var row = _last?.Row is { } l && Same(l) ? l : _rows.Find(Same);
            // The worked area jumps when a job is loaded or cleared: only what can have been worked in this time counts.
            var more = _last is { } last && last.Row == row ? w.Area - last.Area : 0;
            if (more < 0 || more > Math.Max(w.Width, 1) * 20 * Math.Max(seconds, 1)) more = 0;
            var moves = Math.Abs(w.Speed) >= Moves;
            if (row is null)
            {
                if (!moves) return;                     // a field that was only looked at is no work
                _rows.Add(row = new Row { Field = w.Field, Job = w.Job, Sim = w.Sim, Vehicle = w.Vehicle, Tool = w.Tool, From = Clock(now), To = Clock(now) });
            }
            _last = (row, w.Area);
            row.Kind = w.Kind ?? "";
            row.Area += more;
            if (more > 0) _changed = true;
            if (!moves) return;
            row.Moving += seconds;
            if (w.On) row.Working += seconds;
            row.Metres += Math.Abs(w.Speed) * seconds;
            row.To = Clock(now);
            _changed = true;
        }
    }

    private static string Clock(DateTime t) => t.ToString("HH:mm", CultureInfo.InvariantCulture);
    private string PathOf(string day) => Path.Combine(dir, day + ".json");

    private void Load(string day)
    {
        (_day, _rows, _last, _changed) = (day, [], null, false);
        try { _rows = JsonSerializer.Deserialize<List<Row>>(File.ReadAllText(PathOf(day)), Json) ?? []; }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { }
    }

    /// <summary>A full storage costs nothing but the log: it is tried again the next time.</summary>
    public void Write()
    {
        lock (_gate)
        {
            if (!_changed) return;
            try
            {
                Directory.CreateDirectory(dir);
                var part = PathOf(_day) + ".new";
                using (var f = File.Create(part)) { JsonSerializer.Serialize(f, _rows, Json); f.Flush(true); }
                File.Move(part, PathOf(_day), true);
                _changed = false;
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
    }
}

/// <summary>What the program knows, line by line, one file a day. A line that says the same as the last one while the
/// machine stands is written every ten seconds only.</summary>
public sealed class Trace(string dir, long most = Trace.Most)
{
    public const long Most = 150L * 1024 * 1024;
    public const string Header = "time;field;job;simulator;fix;satellites;hdop;age;kmh;east;north;heading;roll;yawRate;wheel;wanted;pwm;engaged;guided;offLineCm"
        + ";line;reverse;uturn;gps;receiver;ntrip;ntripStatus;ntripBytes;steer;steerData;machine;machineData;imu;imuData;sections;areaM2;memoryMB";
    private StreamWriter? _file;
    private string _day = "", _same = "";
    private long _at, _flushed;

    /// <summary>same: what makes a line worth writing at once when it changes.</summary>
    public void Step(DateTime now, long ticks, bool moves, string same, Func<string> line)
    {
        if (!moves && same == _same && ticks - _at < 10_000) return;
        (_same, _at) = (same, ticks);
        try
        {
            var day = now.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            if (_file is null || day != _day)
            {
                Close();
                Directory.CreateDirectory(dir);
                Trim();
                var path = Path.Combine(dir, day + ".csv");
                var begun = File.Exists(path) && new FileInfo(path).Length > 0;
                (_file, _day) = (new StreamWriter(path, true, new UTF8Encoding(false)), day);
                // After a power cut the last line may be half a one.
                _file.WriteLine(begun ? "" : Header);
            }
            _file.WriteLine(now.ToString("HH:mm:ss.f", CultureInfo.InvariantCulture) + ";" + line());
            if (ticks - _flushed >= 5000) { _file.Flush(); _flushed = ticks; }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { Close(); _at = ticks + 50_000; }     // full: again in a minute
    }

    public void Close()
    {
        try { _file?.Dispose(); } catch (IOException) { }
        _file = null;
    }

    private void Trim()
    {
        var files = new DirectoryInfo(dir).GetFiles("*.csv").OrderByDescending(f => f.Name, StringComparer.Ordinal).ToArray();
        long sum = 0;
        foreach (var f in files) if ((sum += f.Length) > most) try { f.Delete(); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    public static string Join(params object?[] parts) => string.Join(';', parts.Select(p => p switch
    {
        null => "",
        bool b => b ? "1" : "0",
        double d => double.IsFinite(d) ? d.ToString("0.###", CultureInfo.InvariantCulture) : "",
        IFormattable f => f.ToString(null, CultureInfo.InvariantCulture),
        _ => p.ToString()!.Replace(';', ',').Replace('\n', ' ').Replace('\r', ' '),
    }));
}

/// <summary>Looks at the program once a second for both. It only reads, so it can not hold up guidance.</summary>
public static class Recorder
{
    public static void Start(ApplicationState state, ConfigurationStore config, IJobService jobs, ICoverageMapService coverage,
        ISectionControlService sections, IAutoSteerService steer, Action<string> log)
    {
        var work = new WorkLog(Path.Combine(AppDataRoot.Documents, "WorkLog"));
        var trace = new Trace(Path.Combine(Path.GetDirectoryName(AppDataRoot.Documents)!, "trace"));
        AppDomain.CurrentDomain.ProcessExit += (_, _) => work.Write();
        new Thread(() =>
        {
            long last = Environment.TickCount64, written = last;
            for (var told = false; ;)
            {
                Thread.Sleep(1000);
                var ticks = Environment.TickCount64;
                try
                {
                    var now = DateTime.Now;
                    work.Step(now, (ticks - last) / 1000.0, See(state, config, jobs, coverage));
                    Note(trace, now, ticks, state, config, jobs, coverage, sections, steer);
                    if (ticks - written > 30_000) { work.Write(); written = ticks; TimeZoneInfo.ClearCachedData(); }     // the zone can be set while it runs
                }
                catch (Exception e)
                {
                    if (!told) log("recorder: " + e);       // once: it would come every second
                    told = true;
                }
                last = ticks;
            }
        }) { IsBackground = true, Name = "recorder", Priority = ThreadPriority.BelowNormal }.Start();
    }

    private static double Speed(VehicleState v) => v.RenderPoseValid ? v.RenderSpeed : v.Speed;

    private static Work See(ApplicationState state, ConfigurationStore config, IJobService jobs, ICoverageMapService coverage) => new(
        state.Field.ActiveField?.Name, jobs.ActiveJob?.TaskName, jobs.ActiveJob?.WorkType, state.Simulator.IsEnabled, Speed(state.Vehicle),
        coverage.TotalWorkedArea, coverage.IsAnyZoneMapping, config.ActualToolWidth, config.ActiveVehicleProfileName ?? "", config.ActiveToolProfileName ?? "");

    private static void Note(Trace trace, DateTime now, long ticks, ApplicationState state, ConfigurationStore config, IJobService jobs,
        ICoverageMapService coverage, ISectionControlService sections, IAutoSteerService steer)
    {
        var (v, c, g, s) = (state.Vehicle, state.Connections, state.Guidance, steer.LastSteerData);
        var on = string.Concat(sections.SectionStates.Take(Math.Clamp(sections.NumSections, 0, ToolConfig.MaxSections)).Select(x => x.IsOn ? '1' : '0'));
        var same = Trace.Join(state.Field.ActiveField?.Name, jobs.ActiveJob?.TaskName, state.Simulator.IsEnabled, v.FixQuality, c.IsAutoSteerEngaged, c.IsGpsDataOk,
            c.IsReceiverLost, c.IsNtripConnected, c.NtripStatus, c.IsAutoSteerConnected, c.IsAutoSteerDataOk, c.IsMachineConnected, c.IsMachineDataOk, c.IsImuConnected,
            c.IsImuDataOk, on);
        trace.Step(now, ticks, Math.Abs(Speed(v)) > 0.14, same, () => Trace.Join(state.Field.ActiveField?.Name, jobs.ActiveJob?.TaskName, state.Simulator.IsEnabled,
            v.FixQuality, v.SatelliteCount, v.Hdop, v.Age, Speed(v) * 3.6, v.Easting, v.Northing, v.Heading, v.Roll, v.ImuYawRate, s.ActualSteerAngle, g.SteerAngle, s.PwmDisplay,
            c.IsAutoSteerEngaged, g.IsGuidanceActive, g.CrossTrackError * 100, g.CurrentLineLabel, g.IsReverse, state.YouTurn.IsExecuting, c.IsGpsDataOk, !c.IsReceiverLost,
            c.IsNtripConnected, c.NtripStatus, c.NtripBytesReceived, c.IsAutoSteerConnected, c.IsAutoSteerDataOk, c.IsMachineConnected, c.IsMachineDataOk,
            c.IsImuConnected, c.IsImuDataOk, on, coverage.TotalWorkedArea, Environment.WorkingSet / 1048576));
    }
}
