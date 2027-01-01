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
        for net in ("+12V", "+5V", "+3V3", "+3V3A", "GND", "VLOGIC", "SW", "SW33", "VBUS", "SENSOR12V", "SENSOR5V", "FED", "METERGND"):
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
        own = {"cpu": "ESP32-S3-WROOM-1U", "button": "TS-1187A", "high": "PG-TSDSO-14", "rj45": "HY911105AE"}.get(p.kind)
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

    def keep_out(self, corners, only_vias=False):
        """No track, no via and no copper area there"""
        z = pcbnew.ZONE(self.board)
        o = z.Outline()
        o.NewOutline()
        for x, y in corners:
            o.Append(MM(x), MM(y))
        z.SetIsRuleArea(True), z.SetLayerSet(pcbnew.LSET.AllCuMask(4))
        z.SetDoNotAllowTracks(not only_vias), z.SetDoNotAllowVias(True), z.SetDoNotAllowZoneFills(not only_vias), z.SetDoNotAllowPads(False), z.SetDoNotAllowFootprints(False)
        self.board.Add(z)

    def text(self, words, x, y, size=1.0, layer=pcbnew.F_SilkS, turn=0, thick=None, left=False, white=False):
        """@param white letters left out of a white field"""
        t = pcbnew.PCB_TEXT(self.board)
        t.SetText(words), t.SetPosition(at(x, y)), t.SetLayer(layer), t.SetTextAngleDegrees(turn), t.SetIsKnockout(white)
        t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size))), t.SetTextThickness(MM(thick or size * 0.16)), t.SetMirrored(layer == pcbnew.B_SilkS)
        if left:
            t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        self.board.Add(t)
        box = t.GetBoundingBox()  # a hole would leave a gap in the letters
        x0, y0, x1, y1 = (pcbnew.ToMM(v) for v in (box.GetLeft(), box.GetTop(), box.GetRight(), box.GetBottom()))
        self.keep_out([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], only_vias=True)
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

    def rounded(self, layer, width, x0, y0, x1, y1, r, above=None, below=None):
        """@param above (from, to): there the upper line has a gap, for a title or a part. @param below the same for the lower one"""
        k = r * (1 - 0.70710678)
        for (a, b), y, gap in (((x0 + r, x1 - r), y0, above), ((x0 + r, x1 - r), y1, below)):
            if gap:
                self.shape(layer, width, (a, y), (gap[0], y)), self.shape(layer, width, (gap[1], y), (b, y))
            else:
                self.shape(layer, width, (a, y), (b, y))
        self.shape(layer, width, (x1, y0 + r), (x1, y1 - r)), self.shape(layer, width, (x0, y1 - r), (x0, y0 + r))
        self.shape(layer, width, (x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0)), self.shape(layer, width, (x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r))
        self.shape(layer, width, (x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1)), self.shape(layer, width, (x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))

    def frame(self, x0, y0, x1, y1, title, below=False, along=3, gap=None):
        """The parts that belong together, with their title in the line. @param gap in the other line"""
        wide = pcbnew.ToMM(self.text(title, x0 + along, y1 if below else y0, 1.5, left=True).GetBoundingBox().GetWidth())
        name = (x0 + along - 0.6, x0 + along + 0.6 + wide)
        self.rounded(pcbnew.F_SilkS, 0.2, x0, y0, x1, y1, 1.5, gap if below else name, name if below else gap)

    def edge(self):
        a, b, y = design.NOTCH
        self.rounded(pcbnew.Edge_Cuts, 0.1, 0, 0, design.WIDTH, design.HEIGHT, 2.5, below=(a, b))
        self.shape(pcbnew.Edge_Cuts, 0.1, (a, design.HEIGHT), (a, y)), self.shape(pcbnew.Edge_Cuts, 0.1, (a, y), (b, y)), self.shape(pcbnew.Edge_Cuts, 0.1, (b, y), (b, design.HEIGHT))
        for i, (x, y) in enumerate(design.HOLES):
            fp = load("MountingHole", "MountingHole_4.3mm_M4")
            fp.SetReference(f"H{i + 1}"), fp.SetPosition(at(x, y)), fp.Reference().SetVisible(False), fp.Value().SetVisible(False)
            fp.SetAttributes(pcbnew.FP_EXCLUDE_FROM_POS_FILES | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_BOARD_ONLY)
            self.board.Add(fp)


# All of the board but for what lies under the socket of the network: beneath its transformers no copper
WHOLE = [(0.5, 0.5), (design.WIDTH - 0.5, 0.5), (design.WIDTH - 0.5, design.HEIGHT - 0.5), (98.6, design.HEIGHT - 0.5), (98.6, 83.0), (78.4, 83.0),
         (78.4, design.HEIGHT - 0.5), (0.5, design.HEIGHT - 0.5)]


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
            m.via("GND", *on(u, 21.9)), m.via("GND", *on(u, 23.0)), m.track("GND", 0.8, F, on(u, 21.9), on(u, 23.0))
        m.track("GND", 1.0, F, on(6.2, 20.15), on(6.2, 21.9)), m.track("GND", 0.8, F, on(5.6, 21.9), on(6.8, 21.9))
        m.track("GND", 1.0, F, on(18.72, 20.15), on(18.72, 21.9)), m.track("GND", 0.8, F, on(18.1, 21.9), on(19.3, 21.9))
    # The way in of the 12 V: terminal, fuse, D20. With the cable the wrong way round all that blows the fuse runs through D20
    depth = design.PIN_DEPTH
    m.track("BATTERY", 3.0, F, (24.66, depth), (29.74, depth), (38.5, 17.0)), m.track("BATTERY", 3.0, F, (24.66, depth), (31.0, 17.0), (38.5, 20.4))
    m.track("+12V", 3.0, F, (48.42, 17.0), (54.2, 18.0)), m.track("+12V", 3.0, F, (48.42, 20.4), (54.2, 19.2))
    for y in (15.6, 17.1, 18.6, 20.1, 21.6):
        for x in (50.8, 51.8):
            m.via("+12V", x, y)
    for i in range(7):
        y = 14.1 + 1.5 * i
        m.via("GND", 70.0, y), m.track("GND", 1.0, F, (67.8, y), (70.0, y))
    for i in range(7):
        x = 59.2 + 1.45 * i
        m.via("GND", x, 24.95), m.track("GND", 1.0, F, (x, 23.2), (x, 24.95))
    for y in (16.8, 24.6):
        for d in (-0.7, 0.7):
            m.via("+12V", 71.65, y + d), m.track("+12V", 0.8, F, (74.1, y + d), (71.65, y + d))
            m.via("GND", 82.0, y + d), m.track("GND", 0.8, F, (79.5, y + d), (82.0, y + d))
    # The two regulators: what switches stays short, and every part has its own way down to the ground
    for x, y, *ways in ((17.0, 31.0, (15.0, 30.3), (15.0, 31.7)),):
        for way in ways:
            m.via("+12V", *way), m.track("+12V", 0.8, F, (x, y), way)
    for x, y, *ways in ((30.3, 31.0, (30.3, 28.7), (30.3, 33.3)), (33.7, 31.0, (33.7, 28.7), (33.7, 33.3)), (39.0, 29.5, (38.5, 28.2), (39.5, 28.2)), (44.14, 31.0, (45.5, 31.0), (46.4, 31.4)),
                        (50.55, 36.1, (52.1, 35.7), (52.1, 36.6)), (50.55, 38.3, (52.1, 37.9), (52.1, 38.8)), (53.65, 30.05, (53.65, 28.3), (52.2, 30.05)),
                        (60.14, 31.0, (61.4, 31.1)), (61.4, 31.1, (61.7, 32.5)), (71.35, 29.0, (72.9, 28.6), (72.9, 29.5)), (71.35, 31.2, (72.9, 30.8), (72.9, 31.7))):
        for way in ways:
            m.via("GND", *way), m.track("GND", 0.45, F, (x, y), way)
    m.track("VLOGIC", 0.45, F, (41.86, 30.05), (41.86, 31.0))
    m.track("+5V", 1.2, F, (48.65, 36.1), (48.65, 33.2), (54.2, 33.2), (55.55, 31.85), (55.55, 30.05))
    m.track("+5V", 0.45, F, (55.55, 30.05), (57.86, 30.05))
    m.track("SW33", 0.6, F, (60.14, 30.05), (63.9, 30.05))
    m.track("FB33", 0.2, F, (57.86, 31.95), (57.86, 34.06), (58.2, 34.4), (58.2, 36.2))
    m.track("+5V", 0.3, F, (57.86, 30.05), (59.0, 30.05), (59.0, 31.95), (60.14, 31.95))
    m.track("GND", 0.4, F, (52.24, 47.58), (53.4, 46.42))  # to one of the little switches, with other wires close to it on two sides
    # The network: the two pairs without a turn, and without a change to the other side
    m.track("TD-", 0.2, F, (86.25, 67.66), (86.25, 69.6), (85.1, 70.75), (85.1, 78.3), (85.26, 78.46)), m.track("TD-", 0.2, F, (84.0, 74.6), (85.1, 74.6))
    m.track("TD+", 0.2, F, (86.75, 67.66), (86.75, 69.8), (85.6, 70.95), (85.6, 76.6), (86.54, 77.54), (86.54, 78.7), (85.44, 79.8), (85.2, 79.8), (84.0, 81.0)), m.track("TD+", 0.2, F, (86.7, 74.6), (85.6, 74.6))
    # Where the case of the socket lies on the board, only paint is between them: there runs what is joined to the case, and nothing else
    m.track("SHIELD", 0.4, F, (80.69, 84.31), (82.7, 82.3), (94.8, 82.3), (96.19, 83.69), (96.19, 84.31), (96.19, 81.77), (92.88, 78.46))
    m.track("RXN", 0.2, F, (88.25, 67.66), (88.25, 68.5), (88.45, 68.7), (88.45, 72.75), (88.2, 73.0), (89.7, 73.0))
    m.track("RXP", 0.2, F, (88.75, 67.66), (88.75, 68.5), (88.95, 68.7), (88.95, 70.95), (91.0, 73.0), (92.7, 73.0))
    m.track("RD-", 0.2, F, (89.7, 74.6), (89.7, 77.0), (90.34, 77.64), (90.34, 78.46))
    m.track("RD+", 0.2, F, (91.2, 74.6), (91.2, 76.4), (91.61, 76.81), (91.61, 78.9), (90.79, 79.72), (87.82, 79.72), (86.54, 81.0))
    m.track("EXRES", 0.2, F, (90.75, 67.66), (90.75, 68.6), (91.75, 69.6), (92.4, 69.6))
    m.keep_out([(82.4, 83.0), (95.0, 83.0), (95.0, 91.0), (82.4, 91.0)])  # under its transformers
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
    low = design.HEIGHT - 13.0
    m.frame(10.0, 13.0, 83.6, 42.4, "POWER 12 V", below=True, along=14)
    m.frame(85.4, 13.0, 106.4, 21.5, "METERING", below=True)
    m.frame(85.4, 23.4, 106.4, 42.4, "LAMPS", below=True)
    m.frame(46.0, 44.4, 75.6, 59.0, "BOARD NUMBER")
    m.frame(2.4, 73.4, 20.8, low, "COMPUTER", gap=(9.4, 20.0))
    m.frame(22.0, 72.2, 53.1, low, "INPUTS", along=11)
    m.frame(55.9, 65.8, 73.9, low, "ISOBUS")
    m.frame(76.6, 45.6, 106.0, low, "NETWORK", gap=(78.4, 98.4))
    m.frame(107.9, 13.0, 189.4, 41.4, "VALVES 1-8", below=True, along=20)
    m.frame(107.9, 68.6, 189.4, 97.0, "VALVES 9-16", along=20)
    for x, words in ((14.5, "GND"), (19.58, "GND"), (24.66, "+12V"), (29.74, "+12V"), *((design.METERING + 5.08 * i, name) for i, name in enumerate(("+5V", "GATE", "GND", "SHAFT")))):
        m.text(words, x, 15.2, 1.1 if len(words) < 5 else 0.95, white=words == "+12V"), m.text(words, x, 15.2, 1.2 if len(words) < 5 else 1.0, back)
    for first, names_ in ((design.IN, ("12V OUT", "PRESSURE", "LOWERED", "GND", "PULSES", "GND")), (design.BUS, ("CAN H", "CAN L", "GND"))):
        for i, words in enumerate(names_):  # upwards, or they would not fit between their neighbours
            m.text(words, first + 5.08 * i, 92.4, 1.1, turn=90), m.text(words, first + 5.08 * i, 92.2, 1.3, back, turn=90)
    for c in range(design.CELLS):
        a, b = design.numbers(c)
        for u, words in ((2.54, str(a)), (7.62, "GND"), (12.70, str(b)), (17.78, "GND")):
            x, y = design.place(c, u, 15.2)
            m.text(words, x, y, 1.0 if words == "GND" else 1.7, white=words != "GND", thick=None if words == "GND" else 0.3)
            m.text(words, x, y, 1.2 if words == "GND" else 2.2, back)
    m.text("FUSE 20 A", 43.5, 24.2, 1.4)
    for i, words in enumerate(("12 V", "5 V", "3.3 V", "OK")):
        m.text(words, 92.0, design.LAMPS + 4.4 * i, 1.6, left=True)
    for x, words in ((7.6, "RESET"), (16.4, "BOOT")):
        m.text(words, x, 82.6, 1.2)
    m.text("USB", 15.0, 91.4, 1.2)
    m.text("ANTENNA", 2.8, 51.4, 1.4, turn=90)
    m.text("192.168.5.140", 102.8, 88.2, 1.3, turn=90)
    # The number of the board, as the switches have to stand: white is where the knob is
    for i in range(4):
        x = 60.8 + 3.7 * i
        m.text(str(i + 1), x + 0.9, 47.8, 1.3)
        for k in range(2):
            up, u = bool(i >> k & 1), x + 1.8 * k
            m.shape(front, 0.12, (u - 0.65, 49.4), (u + 0.65, 49.4), (u + 0.65, 52.6), (u - 0.65, 52.6))
            y = 49.7 if up else 51.1
            m.shape(front, 0.05, (u - 0.4, y), (u + 0.4, y), (u + 0.4, y + 1.2), (u - 0.4, y + 1.2), filled=True)
    m.text("ON", 58.6, 50.2, 1.0)
    m.text("3 ON = 120 \u03a9", 66.4, 54.6, 1.2), m.text("AT THE CABLE'S END", 66.4, 56.6, 0.9)
    m.text("IMPLEMENT BOX", 59.2, 5.0, 3.2, thick=0.55), m.text("ISOBUS FOR ANY IMPLEMENT    REV 4", 59.2, 9.2, 1.3)
    for i, words in enumerate(("MACHINE", "BOARD", "DATE")):  # white fields to write on
        y = 46.4 + 6.6 * i
        m.text(words, 168.0, y, 1.1, left=True), m.shape(front, 0.1, (168.0, y + 1.2), (189.0, y + 1.2), (189.0, y + 4.8), (168.0, y + 4.8), filled=True)
    # How a valve is joined, and one that a motor turns
    for x, words, other in ((146.6, "1", "GND"), (158.2, "1", "2")):
        m.text(words, x, 53.0, 1.2, white=True), m.text(other, x + 6.0, 53.0, 1.2, white=other != "GND")
        for u in (x, x + 6.0):
            m.shape(front, 0.2, (u, 54.4), (u, 57.0))
        m.shape(front, 0.2, (x, 57.0), (x + 1.4, 57.0)), m.shape(front, 0.2, (x + 4.6, 57.0), (x + 6.0, 57.0))
        if other == "GND":
            m.shape(front, 0.2, (x + 1.4, 56.0), (x + 4.6, 56.0), (x + 4.6, 58.0), (x + 1.4, 58.0)), m.shape(front, 0.2, (x + 1.4, 58.0), (x + 4.6, 56.0))
        else:
            m.shape(front, 0.2, (x + 1.4, 57.0), (x + 3.0, 55.4), (x + 4.6, 57.0)), m.shape(front, 0.2, (x + 4.6, 57.0), (x + 3.0, 58.6), (x + 1.4, 57.0))
            m.text("M", x + 3.0, 57.0, 1.3)
    # On the back only where no part is on the front: under one there are holes
    m.text("IMPLEMENT BOX  REV 4", 59.2, 4.0, 2.2, back)
    m.text("20 A FUSE IN THE CABLE TOO,", 59.2, 7.6, 1.6, back), m.text("CLOSE TO THE BATTERY", 59.2, 10.2, 1.6, back)
    m.text("PLAIN VALVE: ITS NUMBER AND GND", 167.5, 53.6, 1.4, back), m.text("MOTOR VALVE: 1 AND 2, 3 AND 4, ...", 167.5, 56.2, 1.4, back)


def pour(m):
    """The copper that fills the outer sides. It comes after the router, which would take all that touches it for joined"""
    for c in range(design.CELLS):
        def on(u, v):
            return design.place(c, u, v + design.SIGNS)
        a, b = design.numbers(c)
        m.zone(f"OUT{a}", [F], [on(0.35, 3.0), on(10.02, 3.0), on(10.02, 22.2), on(7.6, 22.2), on(7.6, 21.9), on(0.35, 21.9)], 5, 0.25, False)
        m.zone(f"OUT{b}", [F], [on(10.30, 3.0), on(19.95, 3.0), on(19.95, 21.9), on(12.75, 21.9), on(12.75, 22.2), on(10.30, 22.2)], 5, 0.25, False)
    m.zone("BATTERY", [F, B], [(22.6, 8.9), (32.0, 8.9), (33.6, 14.8), (40.6, 14.8), (40.6, 22.6), (31.0, 22.6), (22.6, 13.6)], 6, 0.25, False)
    m.zone("+12V", [F, B], [(46.4, 14.0), (57.4, 14.0), (57.4, 23.4), (46.4, 23.4)], 6, 0.25, False)
    m.zone("VLOGIC", [F], [(19.6, 28.4), (42.2, 28.4), (42.2, 31.35), (39.8, 31.35), (39.8, 33.4), (19.6, 33.4)], 7, 0.2, False)
    m.zone("SW", [F], [(40.0, 31.65), (42.3, 31.65), (42.3, 33.1), (43.0, 33.1), (43.0, 34.7), (42.0, 34.9), (42.0, 40.9), (39.0, 40.9), (39.0, 34.0)], 7, 0.2, False)
    m.zone("+5V", [F], [(44.2, 35.0), (49.5, 35.0), (49.5, 41.0), (44.2, 41.0)], 7, 0.2, False)
    m.zone("+3V3", [F], [(66.0, 27.6), (70.3, 27.6), (70.3, 36.0), (66.0, 36.0)], 7, 0.2, False)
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
