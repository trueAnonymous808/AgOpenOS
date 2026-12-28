// Part of AgOpenOS, compiled into AgOpenWeb by build/publish-app.sh.
using System.Text.Json;
using AgOpenWeb.Services.Interfaces;

namespace AgOpenOS.Together;

/// <summary>The implements' own screens (the ISOBUS virtual terminal of AgOpenWeb). The task controller on this machine has a page
/// of its own for a terminal, too, and is mostly there first. The driver wants the implement's: one that has just come takes the
/// task controller's place, and never that of another implement or of a page the driver chose afterwards.</summary>
public sealed class Screens
{
    private const ulong TaskController = 130;       // in a NAME the eight bits from the 40th say what somebody does (ISO 11783-5)
    private readonly Dictionary<int, HashSet<string>> _ready = [];

    public static void Start(IVirtualTerminalService terminal, Action<string> log)
    {
        var screens = new Screens();
        terminal.Message += (which, json) =>
        {
            if (screens.ToShow(which, json) is not { } name) return;
            log($"the screen of the implement {name:X16} is shown, not the task controller's");
            _ = Task.Run(() => terminal.Activate(which, name));     // not from within the terminal's own thread
        };
        _ = Task.Run(async () =>
        {
            // The page is told again what there is to connect to when a CAN card comes or goes.
            for (var before = ""; ; await Task.Delay(TimeSpan.FromSeconds(3)))
            {
                string now;
                try { now = string.Join(' ', Directory.GetFileSystemEntries("/sys/class/net", "can*").Order()); }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException) { continue; }
                if (now != before) terminal.RefreshPorts();
                before = now;
            }
        });
    }

    /// <summary>The implement to show instead of the one that is shown, if any. json: a message of a terminal.</summary>
    public ulong? ToShow(int which, string json)
    {
        if (which < 0 || !json.StartsWith("{\"type\":\"workingSets\"", StringComparison.Ordinal)) return null;
        using var message = JsonDocument.Parse(json);
        var active = message.RootElement.GetProperty("active").GetString();
        var ready = message.RootElement.GetProperty("list").EnumerateArray()
            .Where(w => w.GetProperty("state").GetString() == "ready" && !(w.TryGetProperty("selectable", out var s) && s.ValueKind == JsonValueKind.False))
            .Select(w => w.GetProperty("name").GetString()!).ToHashSet();
        var before = _ready.GetValueOrDefault(which) ?? [];
        _ready[which] = ready;
        if (active is null || !IsTaskController(active)) return null;
        return ready.FirstOrDefault(n => !before.Contains(n) && !IsTaskController(n)) is { } come ? Convert.ToUInt64(come, 16) : null;
    }

    private static bool IsTaskController(string name) => (Convert.ToUInt64(name, 16) >> 40 & 0xFF) == TaskController;
}
