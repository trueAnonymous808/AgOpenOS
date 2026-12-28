// Part of AgOpenOS, compiled into AgOpenWeb by build/publish-app.sh. See docs/TOGETHER.md.
using System.Runtime.CompilerServices;
using AgOpenWeb.Models.Base;
using AgOpenWeb.Models.Configuration;
using AgOpenWeb.Models.Coverage;
using AgOpenWeb.Services.Coverage;
using AgOpenWeb.Services.Interfaces;

namespace AgOpenOS.Together;

/// <summary>AgOpenWeb's worked area, which also tells what this machine paints and takes what others painted.
/// Section control asks it as before, so it switches off where another machine has been.</summary>
public sealed class SharedCoverage(ConfigurationStore config) : CoverageMapService(config), ICoverageMapService
{
    private const double Cell = 0.1;            // CoverageMapService.BITMAP_CELL_SIZE
    private const double PointEvery = 1.0;      // seconds
    private const double PointEach = 15;        // metres
    private static readonly double Turned = Math.Sin(1.5 * Math.PI / 180);

    private readonly record struct Edge(Vec2 L, Vec2 R);
    private sealed class Span { public int Id; public Edge Written, Now; public long At; public bool Seen; }

    private readonly object _own = new();
    private readonly Dictionary<int, Edge> _last = new(), _cycle = new();
    private readonly Dictionary<string, Span> _spans = new();
    private int _version;

    /// <summary>A piece of this machine's strips: span, 0 start or 1 go on, left x y, right x y, in centimetres.
    /// Called on the control thread.</summary>
    public event Action<int[]>? Drawn;
    /// <summary>The worked area was deleted, or a field is being closed.</summary>
    public event Action? Cleared;
    /// <summary>Goes up when the ground was loaded, cleared or got other bounds: then paint the others' strips again.</summary>
    public int Version => Volatile.Read(ref _version);

    [UnsafeAccessor(UnsafeAccessorKind.Field, Name = "_coverageLock")]
    private static extern ref object LockOf(CoverageMapService service);

    [UnsafeAccessor(UnsafeAccessorKind.Field, Name = "_displayPixels")]
    private static extern ref ushort[]? PictureOf(CoverageMapService service);
    [UnsafeAccessor(UnsafeAccessorKind.Field, Name = "_newCellsServer")]
    private static extern ref HashSet<(int CellE, int CellN, int Zone)> NewOf(CoverageMapService service);
    private const int OtherZone = 1000;

    private void Changed() => Interlocked.Increment(ref _version);

    public new void StartMapping(int zoneIndex, Vec2 leftEdge, Vec2 rightEdge, CoverageColor? color = null)
    {
        base.StartMapping(zoneIndex, leftEdge, rightEdge, color);
        lock (_own) _last.TryAdd(zoneIndex, new Edge(leftEdge, rightEdge));
    }

    public new void AddCoveragePoint(int zoneIndex, Vec2 leftEdge, Vec2 rightEdge)
    {
        base.AddCoveragePoint(zoneIndex, leftEdge, rightEdge);
        lock (_own) if (_last.ContainsKey(zoneIndex)) _cycle[zoneIndex] = new Edge(leftEdge, rightEdge);
    }

    public new void StopMapping(int zoneIndex)
    {
        base.StopMapping(zoneIndex);
        lock (_own) _last.Remove(zoneIndex);
    }

    public new void FlushCoverageUpdate()
    {
        base.FlushCoverageUpdate();
        lock (_own) Record();
    }

    public new void ClearAll()
    {
        base.ClearAll();
        lock (_own) _spans.Clear();
        Changed();
        Cleared?.Invoke();
    }

    public new void LoadFromFile(string fieldDirectory) { base.LoadFromFile(fieldDirectory); Changed(); }
    public new void LoadFromFile(string fieldDirectory, string taskName) { base.LoadFromFile(fieldDirectory, taskName); Changed(); }
    public new void SetFieldBounds(double minE, double maxE, double minN, double maxN) { base.SetFieldBounds(minE, maxE, minN, maxN); Changed(); }
    public new void SetFieldBoundsFromPosition(double easting, double northing, double halfSize = 250.0)
    { base.SetFieldBoundsFromPosition(easting, northing, halfSize); Changed(); }

    // Neighbouring sections that paint together are one span: a tool of 16 sections is mostly one strip.
    private void Record()
    {
        foreach (var span in _spans.Values) span.Seen = false;
        if (_cycle.Count > 0)
        {
            var zones = _cycle.Keys.Order().ToArray();
            for (int a = 0, b; a < zones.Length; a = b)
            {
                for (b = a + 1; b < zones.Length && Gap(_cycle[zones[b - 1]].R, _cycle[zones[b]].L) < 0.1;) b++;
                var now = new Edge(_cycle[zones[a]].L, _cycle[zones[b - 1]].R);
                var key = string.Join(',', zones[a..b]);
                if (!_spans.TryGetValue(key, out var span))
                {
                    var id = 0;
                    while (_spans.Values.Any(s => s.Id == id)) id++;
                    // From where these sections were a moment ago, so nothing is left out between two spans.
                    var from = _last.TryGetValue(zones[a], out var l) && _last.TryGetValue(zones[b - 1], out var r)
                        ? new Edge(l.L, r.R) : now;
                    _spans[key] = span = new Span { Id = id };
                    Write(span, 0, from);
                }
                span.Seen = true;
                span.Now = now;
                if (Environment.TickCount64 - span.At >= PointEvery * 1000 && Gap(span.Written.L, now.L) + Gap(span.Written.R, now.R) > 0.3
                    || Gap(span.Written.L, now.L) > PointEach || HasTurned(span.Written, now)) Write(span, 1, now);
            }
            foreach (var (zone, edge) in _cycle) if (_last.ContainsKey(zone)) _last[zone] = edge;
            _cycle.Clear();
        }
        foreach (var (key, span) in _spans.Where(s => !s.Value.Seen).ToArray())
        {
            if (span.Now != default && span.Now != span.Written) Write(span, 1, span.Now);
            _spans.Remove(key);
        }
    }

    private void Write(Span span, int kind, Edge e)
    {
        (span.Written, span.At) = (e, Environment.TickCount64);
        static int Cm(double m) => (int)Math.Round(m * 100);
        Drawn?.Invoke([span.Id, kind, Cm(e.L.Easting), Cm(e.L.Northing), Cm(e.R.Easting), Cm(e.R.Northing)]);
    }

    private static double Gap(Vec2 a, Vec2 b) => Math.Sqrt(Math.Pow(a.Easting - b.Easting, 2) + Math.Pow(a.Northing - b.Northing, 2));

    private static bool HasTurned(Edge a, Edge b)
    {
        double ax = a.R.Easting - a.L.Easting, ay = a.R.Northing - a.L.Northing, bx = b.R.Easting - b.L.Easting, by = b.R.Northing - b.L.Northing;
        var size = Math.Sqrt((ax * ax + ay * ay) * (bx * bx + by * by));
        return size > 1e-6 && Math.Abs(ax * by - ay * bx) / size > Turned;
    }

    /// <summary>Ground worked by another machine, between two places of its tool. Not counted as this machine's work,
    /// and not in the picture of it: the page draws the others' strips in their own colour.</summary>
    public void PaintOther(Vec2 l0, Vec2 r0, Vec2 l1, Vec2 r1)
    {
        if (!IsFieldBoundsSet || BitmapDimensions is not { } grid) return;
        // A broken message must not cost the control loop its time.
        if (Math.Max(Gap(l0, r0), Gap(l1, r1)) > 80 || Math.Max(Gap(l0, l1), Gap(r0, r1)) > 60) return;
        // As wide as the program notes its own strips (RasterizeQuadToBitmap): without these few centimetres the last cell
        // at the edge was missing, and a section exactly over the other's strip came on, or did not go off. And one more:
        // places come rounded to the centimetre.
        var margin = config.Tool.CoverageMarginMeters + 0.01;
        ((l0, r0), (l1, r1)) = (Wider(l0, r0, margin), Wider(l1, r1, margin));
        double low = Math.Min(Math.Min(l0.Northing, r0.Northing), Math.Min(l1.Northing, r1.Northing)),
            high = Math.Max(Math.Max(l0.Northing, r0.Northing), Math.Max(l1.Northing, r1.Northing));
        int first = Math.Max((int)Math.Floor(low / Cell), grid.OriginN), last = Math.Min((int)Math.Floor(high / Cell), grid.OriginN + grid.Height - 1);
        for (var row = first; row <= last;)
        {
            lock (LockOf(this))
            {
                ref var picture = ref PictureOf(this);
                var kept = picture;
                picture = null;
                try
                {
                    for (var n = 0; n < 40 && row <= last; n++, row++)
                    {
                        Row(row, l0, r0, r1, grid);     // two triangles, as the program's own strips
                        Row(row, l0, r1, l1, grid);
                    }
                }
                finally { picture = kept; }
                NewOf(this).RemoveWhere(c => c.Zone == OtherZone);
            }
        }
    }

    private static (Vec2 L, Vec2 R) Wider(Vec2 l, Vec2 r, double by)
    {
        var size = Gap(l, r);
        if (by <= 0 || size < 1e-9) return (l, r);
        double e = (r.Easting - l.Easting) * by / size, n = (r.Northing - l.Northing) * by / size;
        return (new Vec2(l.Easting - e, l.Northing - n), new Vec2(r.Easting + e, r.Northing + n));
    }

    private void Row(int row, Vec2 a, Vec2 b, Vec2 c, (int Width, int Height, int OriginE, int OriginN) grid)
    {
        double y = (row + 0.5) * Cell, min = double.MaxValue, max = double.MinValue;
        void Side(Vec2 p, Vec2 q)
        {
            if ((p.Northing < y) == (q.Northing < y)) return;
            var x = p.Easting + (y - p.Northing) / (q.Northing - p.Northing) * (q.Easting - p.Easting);
            (min, max) = (Math.Min(min, x), Math.Max(max, x));
        }
        Side(a, b); Side(b, c); Side(c, a);
        if (min > max) return;
        // Cells whose middle is inside.
        int from = Math.Max((int)Math.Ceiling(min / Cell - 0.5), grid.OriginE), to = Math.Min((int)Math.Floor(max / Cell - 0.5), grid.OriginE + grid.Width - 1);
        // It takes the cells floor(min) to ceil(max), both included.
        if (from <= to) MarkRectangleCovered((from + 0.5) * Cell, (to - 0.5) * Cell, (row + 0.5) * Cell, (row - 0.5) * Cell, OtherZone);
    }
}
