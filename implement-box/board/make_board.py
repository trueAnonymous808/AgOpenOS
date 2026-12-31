"""Makes the board from design.py. Needs the Python that comes with KiCad 10.
  python make_board.py place <folder>     the parts, the thick wires, the planes, and <folder>/box.dsn for Freerouting
  python make_board.py finish <folder>    takes <folder>/box.ses in and fills the planes"""
import os
import shutil
import sys
import tempfile

import pcbnew

import design
import footprints

HERE = os.path.dirname(os.path.abspath(__file__))
SHARE = os.environ.get("KICAD10_FOOTPRINT_DIR") or os.path.join(os.path.dirname(sys.executable), "..", "share", "kicad", "footprints")
MM = pcbnew.FromMM
F, B, IN1, IN2 = pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu


NEAR = tempfile.mkdtemp()  # KiCad reads a whole library for one footprint, and that takes a second: here it finds only those needed


def load(library, name):
    near = os.path.join(NEAR, library + ".pretty")
    if not os.path.exists(os.path.join(near, name + ".kicad_mod")):
        os.makedirs(near, exist_ok=True)
        shutil.copy(os.path.join(HERE if library == "box" else SHARE, library + ".pretty", name + ".kicad_mod"), near)
    fp = pcbnew.FootprintLoad(near, name)
    assert fp, name
    fp.SetFPID(pcbnew.LIB_ID(library, name))
    return fp


def at(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


class Maker:
    def __init__(self, path):
        self.board = pcbnew.NewBoard(path)
        self.nets = {}
        b = self.board
        b.SetCopperLayerCount(4)
        for layer, name in ((IN1, "GND"), (IN2, "+12V")):
            b.SetLayerName(layer, name), b.SetLayerType(layer, pcbnew.LT_POWER)
        s = b.GetDesignSettings()
        s.m_TrackMinWidth, s.m_ViasMinSize, s.m_MinThroughDrill, s.m_MinClearance = MM(0.15), MM(0.4), MM(0.2), MM(0.15)
        s.m_CopperEdgeClearance, s.m_HoleToHoleMin, s.m_HoleClearance = MM(0.4), MM(0.25), MM(0.2)
        d = s.m_NetSettings.GetDefaultNetclass()
        d.SetClearance(MM(0.16)), d.SetTrackWidth(MM(0.2)), d.SetViaDiameter(MM(0.6)), d.SetViaDrill(MM(0.3))
        wide = pcbnew.NETCLASS("Supply")
        wide.SetClearance(MM(0.16)), wide.SetTrackWidth(MM(0.45)), wide.SetViaDiameter(MM(0.6)), wide.SetViaDrill(MM(0.3))
        s.m_NetSettings.SetNetclass("Supply", wide)
        for net in ("+12V", "+5V", "+3V3", "GND", "VLOGIC", "SW", "VBUS", "SENSOR12V"):
            s.m_NetSettings.SetNetclassPatternAssignment(net, "Supply")

    def net(self, name):
        if name not in self.nets:
            self.nets[name] = pcbnew.NETINFO_ITEM(self.board, name)
            self.board.Add(self.nets[name])
        return self.nets[name]

    def part(self, p):
        value, footprint, code, _, _ = design.KINDS[p.kind]
        library, name = footprint.split(":")
        fp = load(library, name)
        fp.SetReference(p.ref), fp.SetValue(value)
        fp.SetPosition(at(p.x, p.y))
        fp.SetOrientationDegrees(p.turn)
        nets = dict(p.nets)
        if p.kind == "cpu":
            nets = {pin: p.nets[n] for pin, n in design.CPU_PINS.items() if n in p.nets}
        for pad in fp.Pads():
            if pad.GetNumber() in nets:
                pad.SetNet(self.net(nets[pad.GetNumber()]))
        own = {"cpu": "ESP32-S3-WROOM-1U", "button": "TS-1187A", "high": "PG-TSDSO-14", "usb": "TYPE-C-31-M-12"}.get(p.kind)
        if own:
            fp.Models()[0].m_Filename = "${KIPRJMOD}/box.pretty/" + own + ".wrl"
        fp.Value().SetVisible(False)
        fp.SetField("LCSC", code), fp.GetField("LCSC").SetVisible(False)
        r = fp.Reference()
        r.SetVisible(False)  # these names are on the drawing. On the board stands what the person who joins the cables has to read
        r.SetPosition(at(p.x, p.y)), r.SetTextAngleDegrees(0)
        r.SetTextSize(pcbnew.VECTOR2I(MM(0.8), MM(0.8))), r.SetTextThickness(MM(0.13))
        self.board.Add(fp)
        return fp

    def track(self, net, width, layer, *points):
        for a, b in zip(points, points[1:]):
            t = pcbnew.PCB_TRACK(self.board)
            t.SetStart(at(*a)), t.SetEnd(at(*b)), t.SetWidth(MM(width)), t.SetLayer(layer), t.SetNet(self.net(net)), t.SetLocked(True)
            self.board.Add(t)

    def via(self, net, x, y, size=0.6, drill=0.3):
        v = pcbnew.PCB_VIA(self.board)
        v.SetPosition(at(x, y)), v.SetWidth(MM(size)), v.SetDrill(MM(drill)), v.SetNet(self.net(net)), v.SetLocked(True)
        self.board.Add(v)

    def zone(self, net, layers, corners, priority, clearance=0.25, relief=True):
        z = pcbnew.ZONE(self.board)
        o = z.Outline()
        o.NewOutline()
        for x, y in corners:
            o.Append(MM(x), MM(y))
        ls = pcbnew.LSET()
        for l in layers:
            ls.AddLayer(l)
        z.SetLayerSet(ls), z.SetNet(self.net(net)), z.SetAssignedPriority(priority)
        z.SetLocalClearance(MM(clearance)), z.SetMinThickness(MM(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THT_THERMAL if relief else pcbnew.ZONE_CONNECTION_FULL)
        z.SetThermalReliefGap(MM(0.3)), z.SetThermalReliefSpokeWidth(MM(1.2 if relief else 0.5))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        self.board.Add(z)

    def text(self, words, x, y, size=1.0, layer=pcbnew.F_SilkS, turn=0, thick=None, left=False, white=False):
        """@param white letters left out of a white field"""
        t = pcbnew.PCB_TEXT(self.board)
        t.SetText(words), t.SetPosition(at(x, y)), t.SetLayer(layer), t.SetTextAngleDegrees(turn), t.SetIsKnockout(white)
        t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size))), t.SetTextThickness(MM(thick or size * 0.16)), t.SetMirrored(layer == pcbnew.B_SilkS)
        if left:
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        self.board.Add(t)
        return t

    def shape(self, layer, width, *points, filled=False):
        """Two points make a line, three an arc through the middle one, more of them a closed figure"""
        kind = {2: pcbnew.SHAPE_T_SEGMENT, 3: pcbnew.SHAPE_T_ARC}.get(len(points), pcbnew.SHAPE_T_POLY)
        s = pcbnew.PCB_SHAPE(self.board, kind)
        if kind == pcbnew.SHAPE_T_SEGMENT:
            s.SetStart(at(*points[0])), s.SetEnd(at(*points[1]))
        elif kind == pcbnew.SHAPE_T_ARC:
            s.SetArcGeometry(*(at(*p) for p in points))
        else:
            s.SetPolyPoints(pcbnew.VECTOR_VECTOR2I([at(*p) for p in points])), s.SetFilled(filled)
        s.SetLayer(layer), s.SetWidth(MM(width))
        self.board.Add(s)

    def rounded(self, layer, width, x0, y0, x1, y1, r, gap=None):
        """@param gap (from, to) in the upper line, or in the lower one when it is given as (from, to, "below"), for a title"""
        k = r * (1 - 0.70710678)
        for (a, b), y, side in (((x0 + r, x1 - r), y0, 2), ((x0 + r, x1 - r), y1, 3)):
            if gap and len(gap) == side:
                self.shape(layer, width, (a, y), (gap[0], y)), self.shape(layer, width, (gap[1], y), (b, y))
            else:
                self.shape(layer, width, (a, y), (b, y))
        self.shape(layer, width, (x1, y0 + r), (x1, y1 - r)), self.shape(layer, width, (x0, y1 - r), (x0, y0 + r))
        self.shape(layer, width, (x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0)), self.shape(layer, width, (x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r))
        self.shape(layer, width, (x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1)), self.shape(layer, width, (x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))

    def frame(self, x0, y0, x1, y1, title, below=False, along=3):
        """The parts that belong together, with their title in the line"""
        wide = pcbnew.ToMM(self.text(title, x0 + along, y1 if below else y0, 1.5, left=True).GetBoundingBox().GetWidth())
        self.rounded(pcbnew.F_SilkS, 0.2, x0, y0, x1, y1, 1.5, (x0 + along - 0.6, x0 + along + 0.6 + wide) + (("below",) if below else ()))

    def edge(self):
        self.rounded(pcbnew.Edge_Cuts, 0.1, 0, 0, design.WIDTH, design.HEIGHT, 2.5)
        for i, (x, y) in enumerate(design.HOLES):
            fp = load("MountingHole", "MountingHole_3.2mm_M3")
            fp.SetReference(f"H{i + 1}"), fp.SetPosition(at(x, y)), fp.Reference().SetVisible(False), fp.Value().SetVisible(False)
            fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_BOARD_ONLY)
            self.board.Add(fp)


WHOLE = [(0.5, 0.5), (design.WIDTH - 0.5, 0.5), (design.WIDTH - 0.5, design.HEIGHT - 0.5), (0.5, design.HEIGHT - 0.5)]


def place(folder):
    footprints.write(os.path.join(HERE, "box.pretty"))
    path = os.path.join(folder, "implement-box.kicad_pcb")
    m = Maker(path)
    m.edge()
    for p in design.parts:
        m.part(p)
    # The thick wires of the outputs: from the switch over the lower switch to the terminal
    for c in range(design.CELLS):
        def on(u, v):
            return design.place(c, u, v + design.SIGNS)
        a, b = design.numbers(c)
        for net, pads, neck, tab, pin in ((f"OUT{a}", (8.21, 8.86, 9.51), 8.75, 3.9, 2.54), (f"OUT{b}", (10.81, 11.46, 12.11), 11.6, 16.42, 12.70)):
            for x in pads:
                m.track(net, 0.45, F, on(x, 22.75), on(x, 21.6))
            m.track(net, 0.8, F, on(pads[0], 21.6), on(pads[2], 21.6))
            m.track(net, 1.5, F, on(neck, 21.3), on(neck, 19.6))
            m.track(net, 1.5, F, on(tab, 20.15), on(tab, 10.0), design.place(c, pin, design.PIN_DEPTH + 1.8), design.place(c, pin, design.PIN_DEPTH))
        for u in (9.36, 10.16, 10.96):  # the heat of the switch, and its supply
            for v in (24.2, 25.13, 26.07, 27.0):
                m.via("+12V", *on(u, v), 0.5, 0.3)
        for u in (5.6, 6.8, 18.1, 19.3):
            m.via("GND", *on(u, 21.9))
        m.track("GND", 1.0, F, on(6.2, 20.15), on(6.2, 21.9)), m.track("GND", 0.8, F, on(5.6, 21.9), on(6.8, 21.9))
        m.track("GND", 1.0, F, on(18.72, 20.15), on(18.72, 21.9)), m.track("GND", 0.8, F, on(18.1, 21.9), on(19.3, 21.9))
    # The way in of the 12 V: terminal, fuse, D20. With the cable the wrong way round all that blows the fuse runs through D20
    m.track("BATTERY", 3.0, F, (10.9, 12.54), (23.7, 13.4)), m.track("BATTERY", 3.0, F, (10.9, 17.62), (23.7, 16.8))
    m.track("+12V", 3.0, F, (33.62, 13.4), (39.4, 14.4)), m.track("+12V", 3.0, F, (33.62, 16.8), (39.4, 15.6))
    for y in (12.0, 13.5, 15.0, 16.5, 18.0):
        for x in (36.0, 37.0):
            m.via("+12V", x, y)
    for i in range(7):
        y = 10.5 + 1.5 * i
        m.via("GND", 55.2, y), m.track("GND", 1.0, F, (53.0, y), (55.2, y))
    for i in range(7):
        x = 44.4 + 1.45 * i
        m.via("GND", x, 21.35), m.track("GND", 1.0, F, (x, 19.6), (x, 21.35))
    for y in (13.0, 21.2):
        for d in (-0.7, 0.7):
            m.via("+12V", 56.85, y + d), m.track("+12V", 0.8, F, (59.3, y + d), (56.85, y + d))
            m.via("GND", 67.2, y + d), m.track("GND", 0.8, F, (64.7, y + d), (67.2, y + d))
    # The planes: the ground within, below it the 12 V, and ground wherever there is room on the outer sides
    m.zone("GND", [IN1], WHOLE, 0)
    m.zone("+12V", [IN2], WHOLE, 0)
    names(m)
    b = m.board
    b.BuildConnectivity()
    b.Save(path)
    assert pcbnew.ExportSpecctraDSN(b, os.path.join(folder, "box.dsn"))
    dress(path)
    print(len(design.parts), "parts,", len(m.nets), "wires")


def dress(path):
    """Black, with the layers that JLCPCB makes of 1.6 mm (JLC04161H-7628). KiCad's Python cannot say this, so it is written into the file"""
    layers = [("F.SilkS", "Top Silk Screen", 'color "White"'), ("F.Mask", "Top Solder Mask", 'color "Black") (thickness 0.01'), ("F.Cu", "copper", "thickness 0.035"),
              ("dielectric 1", "prepreg", "thickness 0.2104"), ("In1.Cu", "copper", "thickness 0.0152"), ("dielectric 2", "core", "thickness 1.065"),
              ("In2.Cu", "copper", "thickness 0.0152"), ("dielectric 3", "prepreg", "thickness 0.2104"), ("B.Cu", "copper", "thickness 0.035"),
              ("B.Mask", "Bottom Solder Mask", 'color "Black") (thickness 0.01'), ("B.SilkS", "Bottom Silk Screen", 'color "White"')]
    text = open(path, encoding="utf-8").read()
    if "(stackup" not in text:
        rows = "".join(f'\t\t\t(layer "{name}" (type "{kind}") ({more}))\n' for name, kind, more in layers)
        text = text.replace("\t(setup\n", f"\t(setup\n\t\t(stackup\n{rows}\t\t)\n", 1)
        open(path, "w", encoding="utf-8", newline="\n").write(text)


def names(m):
    """What a person who joins the cables has to read. In front every pin has its name beside it, on the back beneath it"""
    front, back = pcbnew.F_SilkS, pcbnew.B_SilkS
    m.frame(12.9, 8.6, 68.6, 41.4, "POWER 12 V")
    m.frame(12.9, 43.4, 39.2, 57.6, "ISOBUS", along=10)
    m.frame(40.0, 43.4, 68.6, 57.6, "BOARD NUMBER")
    m.frame(12.9, 59.6, 35.0, 86.6, "INPUTS")
    m.frame(10.3, 90.6, 60.4, 101.8, "COMPUTER")
    m.frame(70.3, 13.0, 151.0, 41.4, "VALVES 1-8", below=True)
    m.frame(70.3, 68.6, 151.0, 97.0, "VALVES 9-16")
    for y, words in ((12.54, "+12V"), (17.62, "+12V"), (22.70, "GND"), (27.78, "GND")):
        m.text(words, 13.7, y, 1.4, left=True, white=words != "GND"), m.text(words, 16.4, y, 1.6, back)
    for y, words in ((45.24, "CAN H"), (50.32, "CAN L"), (55.40, "GND")):
        m.text(words, 14.0, y, 1.3, left=True), m.text(words, 16.8, y, 1.5, back)
    for y, words in ((63.08, "12V OUT"), (68.16, "LOWERED"), (73.24, "GND"), (78.32, "INPUT 2"), (83.40, "GND")):
        m.text(words, 13.6, y, 1.15, left=True), m.text(words, 18.4, y, 1.5, back)
    for c in range(design.CELLS):
        a, b = design.numbers(c)
        for u, words in ((2.54, str(a)), (7.62, "GND"), (12.70, str(b)), (17.78, "GND")):
            x, y = design.place(c, u, 15.2)
            m.text(words, x, y, 1.0 if words == "GND" else 1.7, white=words != "GND", thick=None if words == "GND" else 0.3)
            m.text(words, x, y, 1.2 if words == "GND" else 2.2, back)
    m.text("FUSE 20 A", 28.7, 20.6, 1.4)
    for x, words in ((56.4, "12V"), (61.4, "5V"), (66.0, "3.3V")):
        m.text(words, x, 38.4, 1.1)
    for x, words in ((6.0, "USB"),):
        m.text(words, x, 88.4, 1.3)
    for x, words in ((33.0, "RESET"), (43.0, "BOOT"), (53.0, "OK")):
        m.text(words, x, 99.9, 1.2)
    # The number of the board, as the switches have to stand: white is where the knob is
    for i in range(4):
        x = 54.6 + 3.7 * i
        m.text(str(i + 1), x + 0.9, 46.6, 1.3)
        for k in range(2):
            up, u = bool(i >> k & 1), x + 1.8 * k
            m.shape(front, 0.12, (u - 0.65, 48.2), (u + 0.65, 48.2), (u + 0.65, 51.4), (u - 0.65, 51.4))
            y = 48.5 if up else 49.9
            m.shape(front, 0.05, (u - 0.4, y), (u + 0.4, y), (u + 0.4, y + 1.2), (u - 0.4, y + 1.2), filled=True)
    m.text("ON", 52.4, 49.0, 1.0)
    m.text("3 ON = 120 \u03a9", 60.0, 53.4, 1.2), m.text("AT THE CABLE'S END", 60.0, 55.4, 0.9)
    m.text("IMPLEMENT BOX", 35.0, 104.6, 2.6, thick=0.45), m.text("ISOBUS FOR ANY IMPLEMENT    REV 1", 35.0, 107.8, 1.1)
    for i, words in enumerate(("MACHINE", "BOARD", "DATE")):  # white fields to write on
        y = 46.4 + 6.6 * i
        m.text(words, 130.0, y, 1.1, left=True), m.shape(front, 0.1, (130.0, y + 1.2), (151.0, y + 1.2), (151.0, y + 4.8), (130.0, y + 4.8), filled=True)
    # How a valve is joined, and one that a motor turns
    for x, words, other in ((108.6, "1", "GND"), (120.2, "1", "2")):
        m.text(words, x, 53.0, 1.2, white=True), m.text(other, x + 6.0, 53.0, 1.2, white=other != "GND")
        for u in (x, x + 6.0):
            m.shape(front, 0.2, (u, 54.4), (u, 57.0))
        m.shape(front, 0.2, (x, 57.0), (x + 1.4, 57.0)), m.shape(front, 0.2, (x + 4.6, 57.0), (x + 6.0, 57.0))
        if other == "GND":
            m.shape(front, 0.2, (x + 1.4, 56.0), (x + 4.6, 56.0), (x + 4.6, 58.0), (x + 1.4, 58.0)), m.shape(front, 0.2, (x + 1.4, 58.0), (x + 4.6, 56.0))
        else:
            m.shape(front, 0.2, (x + 1.4, 57.0), (x + 3.0, 55.4), (x + 4.6, 57.0)), m.shape(front, 0.2, (x + 4.6, 57.0), (x + 3.0, 58.6), (x + 1.4, 57.0))
            m.text("M", x + 3.0, 57.0, 1.3)
    m.text("20 A FUSE IN THE CABLE TOO,", 45, 34.0, 2.0, back), m.text("CLOSE TO THE BATTERY", 45, 37.5, 2.0, back)
    m.text("A VALVE: BETWEEN ITS NUMBER AND GND", 110, 50.0, 1.8, back), m.text("A MOTOR VALVE: BETWEEN 1 AND 2, 3 AND 4, ...", 110, 53.5, 1.8, back)
    m.text("IMPLEMENT BOX  REV 1", 110, 60.0, 2.4, back)


def pour(m):
    """The copper that fills the outer sides. It comes after the router, which would take all that touches it for joined"""
    for c in range(design.CELLS):
        def on(u, v):
            return design.place(c, u, v + design.SIGNS)
        a, b = design.numbers(c)
        m.zone(f"OUT{a}", [F], [on(0.35, 3.0), on(10.02, 3.0), on(10.02, 22.2), on(7.6, 22.2), on(7.6, 21.9), on(0.35, 21.9)], 5, 0.25, False)
        m.zone(f"OUT{b}", [F], [on(10.30, 3.0), on(19.95, 3.0), on(19.95, 21.9), on(12.75, 21.9), on(12.75, 22.2), on(10.30, 22.2)], 5, 0.25, False)
    m.zone("BATTERY", [F, B], [(8.6, 10.4), (25.8, 10.4), (25.8, 19.8), (8.6, 19.8)], 6, 0.25, False)
    m.zone("+12V", [F, B], [(31.6, 10.4), (41.6, 10.4), (41.6, 19.8), (31.6, 19.8)], 6, 0.25, False)
    m.zone("GND", [F, B], WHOLE, 0)


def finish(folder):
    path = os.path.join(folder, "implement-box.kicad_pcb")
    b = pcbnew.LoadBoard(path)
    assert pcbnew.ImportSpecctraSES(b, os.path.join(folder, "box.ses"))
    m = Maker.__new__(Maker)
    m.board, m.nets = b, {str(name): net for name, net in b.GetNetsByName().items()}
    for t in b.GetTracks():  # the router's first step out of a narrow pad
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetWidth() < MM(0.15):
            t.SetWidth(MM(0.15))
    pour(m)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(path)
    dress(path)


if __name__ == "__main__":
    {"place": place, "finish": finish}[sys.argv[1]](os.path.abspath(sys.argv[2]))
