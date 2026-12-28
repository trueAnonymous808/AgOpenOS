// Added to AgOpenWeb by AgOpenOS (build/publish-app.sh): the CAN cards of this machine among the gateways that the
// implement's own screen can be connected to. aow-link@.service listens for each of them, on this machine only.
using System;
using System.IO;
using System.Linq;

namespace AgOpenWeb.VirtualTerminal;

internal static class OwnCards
{
    private const string Cards = "/sys/class/net";

    /// <summary>The cards of this machine first, then the gateways found on the network.</summary>
    public static FoundGateway[] And(FoundGateway[] found)
    {
        try
        {
            return Directory.GetFileSystemEntries(Cards, "can*").Select(Path.GetFileName)
                .Select(card => (card, ok: int.TryParse(card.AsSpan(3), out var n), n)).Where(c => c.ok).OrderBy(c => c.n)
                .Select(c => new FoundGateway($"ISOBUS ({c.card})", c.n == 0 ? "127.0.0.1" : $"127.0.0.1:{2323 + c.n}"))
                .Concat(found).ToArray();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return found; }
    }
}
