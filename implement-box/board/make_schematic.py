"""Draws the schematic from design.py: every part with the names of its wires, grouped by what it does.
  python make_schematic.py <KiCad's folder of symbols> <folder>"""
import os
import re
import sys
import uuid

import design

GRID = 1.27


# ------------------------------------------------------------------------------------------------------------- KiCad's way of writing
def read(text):
    stack, word = [[]], re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')
    at, end = 0, len(text.rstrip())
    while at < end:
        m = word.match(text, at)
        at = m.end()
        if m.group(1):
            stack.append([])
        elif m.group(2):
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(("s", m.group(3)) if m.group(3) is not None else m.group(4))
    return stack[0]


def write(x):
    if isinstance(x, list):
        return "(" + " ".join(write(i) for i in x) + ")"
    return '"%s"' % x[1] if isinstance(x, tuple) else str(x)


def find(x, name):
    return [i for i in x if isinstance(i, list) and i and i[0] == name]


def one(library, name):
    """One symbol out of KiCad's own library"""
    with open(os.path.join(sys.argv[1], library + ".kicad_sym"), encoding="utf-8") as f:
        text = f.read()
    start = text.index(f'\n\t(symbol "{name}"\n') + 1
    return read(text[start:text.index("\n\t)\n", start) + 4])[0]


def some_id(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "implement-box/" + name))


# --------------------------------------------------------------------------------------------------------- the symbols KiCad does not have
# name: (pins on the left, pins on the right), each as number, name, kind
P, I, O, T, W, X = "passive", "input", "output", "tri_state", "power_in", "power_out"
OWN = {
    "BTS7040-2EPA": ([("2", "IN0", I), ("6", "IN1", I), ("3", "DEN", I), ("5", "DSEL", I), ("4", "IS", P), ("1", "GND", P)],
                     [("15", "VS", W), ("12", "OUT0", P), ("13", "OUT0", P), ("14", "OUT0", P), ("8", "OUT1", P), ("9", "OUT1", P), ("10", "OUT1", P),
                      ("7", "NC", "no_connect"), ("11", "NC", "no_connect")]),
    "NCV8403A": ([("1", "G", I)], [("2", "D", P), ("3", "S", P)]),
    "74HCT595": ([("14", "SER", I), ("11", "SRCLK", I), ("12", "RCLK", I), ("10", "~{SRCLR}", I), ("13", "~{OE}", I), ("16", "VCC", W), ("8", "GND", W)],
                 [("15", "QA", T), ("1", "QB", T), ("2", "QC", T), ("3", "QD", T), ("4", "QE", T), ("5", "QF", T), ("6", "QG", T), ("7", "QH", T), ("9", "QH'", O)]),
    "74HC123": ([("1", "1~{A}", I), ("2", "1B", I), ("3", "1~{RD}", I), ("15", "1REXT/CEXT", P), ("14", "1CEXT", P), ("16", "VCC", W), ("8", "GND", W)],
                [("13", "1Q", O), ("4", "1~{Q}", O), ("9", "2~{A}", I), ("10", "2B", I), ("11", "2~{RD}", I), ("7", "2REXT/CEXT", P), ("6", "2CEXT", P),
                 ("5", "2Q", O), ("12", "2~{Q}", O)]),
    "2N7002DW": ([("2", "G1", I), ("5", "G2", I)], [("6", "D1", P), ("1", "S1", P), ("3", "D2", P), ("4", "S2", P)]),
    "74AHCT1G125": ([("2", "A", I), ("1", "~{OE}", I), ("5", "VCC", W), ("3", "GND", W)], [("4", "Y", T)]),
    "TJA1051T-3": ([("1", "TXD", I), ("4", "RXD", O), ("8", "S", I), ("3", "VCC", W), ("5", "VIO", W), ("2", "GND", W)], [("7", "CANH", P), ("6", "CANL", P)]),
    "PESD2CAN": ([("1", "1", P), ("2", "2", P)], [("3", "GND", P)]),
    "LMR51610X": ([("5", "VIN", W), ("4", "EN", I), ("2", "GND", W)], [("1", "CB", P), ("6", "SW", O), ("3", "FB", I)]),
    "TLV62569": ([("4", "VIN", W), ("1", "EN", I), ("2", "GND", W)], [("3", "SW", O), ("5", "FB", I)]),
    "USBLC6-2SC6": ([("1", "IO1", P), ("3", "IO2", P), ("2", "GND", P)], [("6", "IO1", P), ("4", "IO2", P), ("5", "VBUS", P)]),
    "SM8S24A": ([("1", "K", P)], [("2", "A", P)]),
    "BAT54S": ([("3", "COM", P)], [("2", "K", P), ("1", "A", P)]),
}


def own_symbol(name):
    left, right = OWN[name]
    half = max(5.08, round(max(len(re.sub(r"[~{}]", "", n)) for _, n, _ in left + right) * 1.1 / 1.27 + 2) * 1.27)
    rows = max(len(left), len(right))
    top = round((rows - 1) / 2) * 2.54

    def text(kind, words, x, y, hide=False):
        return f'(property "{kind}" "{words}" (at {x} {y} 0) (effects (font (size 1.27 1.27)){" (hide yes)" if hide else ""}))'

    out = [f'(symbol "{name}" (exclude_from_sim no) (in_bom yes) (on_board yes)', text("Reference", "U", 0, top + 5.08), text("Value", name, 0, top + 3.0),
           text("Footprint", "", 0, 0, True), text("Datasheet", "", 0, 0, True), text("Description", "", 0, 0, True),
           f'(symbol "{name}_0_1" (rectangle (start {-half} {top + 1.905}) (end {half} {top - (rows - 1) * 2.54 - 1.905}) (stroke (width 0.254) (type default)) (fill (type background))))',
           f'(symbol "{name}_1_1"']
    for pins, x, turn in ((left, -half - 2.54, 0), (right, half + 2.54, 180)):
        for i, (number, label, kind) in enumerate(pins):
            out.append(f'(pin {kind} line (at {x} {top - i * 2.54} {turn}) (length 2.54) (name "{label}" (effects (font (size 1.27 1.27)))) (number "{number}" (effects (font (size 1.27 1.27)))))')
    return read(" ".join(out) + "))")[0]


# -------------------------------------------------------------------------------------------------------------------------- the drawing
class Sheet:
    def __init__(self):
        self.symbols, self.items, self.power = {}, [], 0

    def symbol(self, lib_id):
        if lib_id not in self.symbols:
            library, name = lib_id.split(":")
            s = own_symbol(name) if library == "box" else one(library, name)
            s = read(write(s))[0]
            s[1] = ("s", lib_id)
            self.symbols[lib_id] = s
        return self.symbols[lib_id]

    def pins(self, lib_id):
        """number: (x, y, turn) as the library has them, y upwards"""
        found = {}
        for unit in find(self.symbol(lib_id), "symbol"):
            for pin in find(unit, "pin"):
                x, y, turn = (float(v) for v in find(pin, "at")[0][1:4])
                found[find(pin, "number")[0][1][1]] = (x, y, int(turn))
        return found

    def put(self, lib_id, ref, value, x, y, footprint="", code="", out_of_board=False):
        side = max(abs(p[1]) for p in self.pins(lib_id).values())
        fields = "".join(f'(property "{k}" "{v}" (at {x:.3f} {yy:.3f} 0) (effects (font (size 1.27 1.27)){" (hide yes)" if hide else ""}))'
                         for k, v, yy, hide in (("Reference", ref, y - side - 5.6, ref.startswith("#")), ("Value", value, y - side - 3.6, ref.startswith("#FLG")),
                                                ("Footprint", footprint, y, True), ("Datasheet", "", y, True), ("LCSC", code, y, True)) if v or k != "LCSC")
        self.items.append(f'(symbol (lib_id "{lib_id}") (at {x:.3f} {y:.3f} 0) (unit 1) (exclude_from_sim no) (in_bom {"no" if out_of_board else "yes"}) (on_board yes) '
                          f'(dnp no) (uuid "{some_id(ref)}") {fields} (instances (project "implement-box" (path "/{some_id("sheet")}" (reference "{ref}") (unit 1)))))')

    def wire(self, x0, y0, x1, y1):
        self.items.append(f'(wire (pts (xy {x0:.3f} {y0:.3f}) (xy {x1:.3f} {y1:.3f})) (stroke (width 0) (type default)) (uuid "{some_id(f"wire{x0:.2f}{y0:.2f}{x1:.2f}{y1:.2f}")}"))')

    def label(self, net, x, y, turn):
        self.items.append(f'(global_label "{net}" (shape passive) (at {x:.3f} {y:.3f} {turn}) (fields_autoplaced yes) (effects (font (size 1.27 1.27)) '
                          f'(justify {"right" if turn in (180, 270) else "left"})) (uuid "{some_id(f"label{net}{x:.2f}{y:.2f}")}"))')

    def words(self, text, x, y, size=2.5):
        self.items.append(f'(text "{text}" (exclude_from_sim no) (at {x:.3f} {y:.3f} 0) (effects (font (size {size} {size}) (thickness {size / 6:.2f}) (bold yes)) (justify left bottom)) (uuid "{some_id("text" + text)}"))')

    def frame(self, x0, y0, x1, y1):
        self.items.append(f'(rectangle (start {x0} {y0}) (end {x1} {y1}) (stroke (width 0.2) (type dash)) (fill (type none)) (uuid "{some_id(f"frame{x0}{y0}")}"))')

    def part(self, p, x, y):
        value, footprint, code, _, lib_id = design.KINDS[p.kind]
        self.put(lib_id, p.ref, value, x, y, footprint, code)
        nets = {pin: p.nets[n] for pin, n in design.CPU_PINS.items() if n in p.nets} if p.kind == "cpu" else p.nets
        if p.kind == "usb":
            nets = {**nets, "SH": "GND"}
        done = set()
        for number, (px, py, turn) in self.pins(lib_id).items():
            ax, ay = x + px, y - py
            if (ax, ay) in done:
                continue
            done.add((ax, ay))
            same = [n for n, q in self.pins(lib_id).items() if q[:2] == (px, py)]
            names = {nets[n] for n in same if n in nets}
            assert len(names) < 2, (p.ref, names)
            if not names:
                self.items.append(f'(no_connect (at {ax:.3f} {ay:.3f}) (uuid "{some_id(f"nc{ax:.2f}{ay:.2f}")}"))')
                continue
            dx, dy, way = {0: (-1, 0, 180), 180: (1, 0, 0), 90: (0, 1, 270), 270: (0, -1, 90)}[turn]
            self.wire(ax, ay, ax + dx * 2.54, ay + dy * 2.54)
            self.label(names.pop(), ax + dx * 2.54, ay + dy * 2.54, way)

    def flag(self, net, x, y):
        self.power += 1
        self.put("power:PWR_FLAG", f"#FLG{self.power:02d}", "PWR_FLAG", x, y, out_of_board=True)
        self.wire(x, y, x, y + 2.54)
        self.label(net, x, y + 2.54, 270)


SECTIONS = [  # title, x, y, width, and the parts in rows
    ("Supply: 12 V of the tractor, 5 V, 3.3 V, and a lamp for each of them", 20, 250, [["J5", "F2", "D20", "C40", "C41", "D21", "C42", "C43", "C56"], ["U1", "C44", "L1", "R20", "R21", "C45", "C46", "R42", "D31"], ["U2", "C47", "L2", "R47", "R48", "C48", "C57", "R43", "D32", "R44", "D33"]]),
    ("ISOBUS, two inputs that a switch joins to GND, and the sensor for the pressure (4 to 20 mA)", 20, 425, [["J6", "F3", "U3", "D23", "C49", "C50", "R22", "R71"], ["J8", "F1", "F4", "R49", "R50", "C87", "D37"], ["D24", "R23", "R45", "D34", "R24", "R78", "D25", "C51"], ["D26", "R25", "R46", "D35", "R26", "R79", "D27", "C52"]]),
    ("The processor", 300, 250, [["U4", "C53", "C54", "R27", "C55", "SW3", "SW2", "R28", "R29", "D28"], ["J7", "U5", "R30", "R31", "D29"]]),
    ("Which board it is, and the resistor for the end of the cable (switch 3)", 300, 425, [["SW1", "R41"]]),
    ("Measuring: the current of every output, and the 12 V", 300, 470, [["R37", "R38", "C68", "D30", "R39", "R40", "C69"]]),
    ("The network (W5500)", 560, 560, [["U6", "J9", "Y1", "C70", "C71", "R60", "R61"], ["L3", "C72", "C73", "C74", "C75", "C76", "C77", "C78", "C79", "C80", "C85"],
                                      ["R62", "R63", "R66", "C84", "C81", "C82", "R64", "R65", "C83", "R67", "R68", "C86", "R69"]]),
    ("Seed and fertiliser: the motor of a metering shaft, or the sensor of a gate (5 V)", 300, 540, [["J10", "D38", "F5", "D40", "F6", "C88", "R72", "R73", "C89", "R74", "R75", "C90"], ["U7", "C91", "R76", "R77", "D39"]]),
    ("The registers that switch the outputs", 560, 250, [["U21", "U22", "U23"], ["U24", "U25", "R35", "R36"], ["C61", "C62", "C63", "C64", "C65"]]),
    ("The outputs speak only while the processor is alive (74HC123, 0.2 s) and wants it (ENABLE)", 560, 440, [["U26", "R70", "R32", "C67", "D36", "C66"], ["Q20", "R33", "R34"]]),
]


def draw():
    s, known, used = Sheet(), {p.ref: p for p in design.parts}, set()

    def row(refs, x, y):
        for ref in refs:
            p = known[ref]
            pins = s.pins(design.KINDS[p.kind][4]).values()
            left, right = min(v[0] for v in pins), max(v[0] for v in pins)
            names = [len(n) for n in p.nets.values()]
            room = 5 + max(names) * 1.15
            wide_l = room if any(v[2] == 0 for v in pins) else 5
            wide_r = room if any(v[2] == 180 for v in pins) else 5
            x += wide_l - left
            x = round(x / GRID) * GRID
            s.part(p, x, round(y / GRID) * GRID)
            used.add(ref)
            x += right + wide_r + 2

    def height(refs):
        return max(max(v[1] for v in s.pins(design.KINDS[known[r].kind][4]).values()) - min(v[1] for v in s.pins(design.KINDS[known[r].kind][4]).values()) for r in refs)

    for c in range(design.CELLS):
        (a, b), x, y, n = design.numbers(c), 15 + (c % 4) * 205, 28 + (c // 4) * 108, c + 1
        s.words(f"Outputs {min(a, b)} and {max(a, b)}" + ("" if c < 4 else "  (not on the board with 8 outputs)"), x, y)
        row([f"RN{a}", f"U{10 + n}", f"Q{a}", f"Q{b}"], x, y + 26)
        row([f"RN{b}", f"RN{16 + n}", f"D{a}", f"D{b}", f"C{a}", f"C{b}"], x, y + 55)
        row([f"R{n}", f"C{20 + n}", f"C{30 + n}"] + ([f"J{c // 2 + 1}"] if c % 2 else []), x, y + 82)
        s.frame(x - 3, y - 6, x + 197, y + 98)
    for title, x, y, rows in SECTIONS:
        s.words(title, x, y)
        down = y + 6
        for refs in rows:
            h = height(refs)
            down += h / 2 + 11
            row(refs, x, down)
            down += h / 2 + 11
    for i, net in enumerate(("+12V", "GND", "+5V", "VLOGIC", "VBUS", "+3V3", "+3V3A", "SHIELD")):
        s.flag(net, 700.0 + round(i * 12 / GRID) * GRID - 700 % GRID, round(545 / GRID) * GRID)
    assert used == set(known), set(known) - used
    return s


if __name__ == "__main__":
    folder = sys.argv[2]
    sheet = draw()
    title = '(title_block (title "Implement box, 16 outputs") (date "2027-01-01") (rev "4") (comment 1 "Drawn from design.py. Nobody has built one yet"))'
    with open(os.path.join(folder, "implement-box.kicad_sch"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f'(kicad_sch (version 20250114) (generator "eeschema") (generator_version "9.0") (uuid "{some_id("sheet")}") (paper "A0") {title}\n(lib_symbols\n'
                + "\n".join(write(x) for x in sheet.symbols.values()) + ")\n" + "\n".join(sheet.items) + '\n(sheet_instances (path "/" (page "1")))\n(embedded_fonts no))\n')
    with open(os.path.join(folder, "box.kicad_sym"), "w", encoding="utf-8", newline="\n") as f:
        f.write('(kicad_symbol_lib (version 20241209) (generator "box") (generator_version "9.0")\n' + "\n".join(write(own_symbol(n)) for n in OWN) + ")\n")
    with open(os.path.join(folder, "sym-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write('(sym_lib_table (version 7)\n  (lib (name "box") (type "KiCad") (uri "${KIPRJMOD}/box.kicad_sym") (options "") (descr "Symbols that KiCad does not have")))\n')
    with open(os.path.join(folder, "fp-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write('(fp_lib_table (version 7)\n  (lib (name "box") (type "KiCad") (uri "${KIPRJMOD}/box.pretty") (options "") (descr "Footprints that KiCad does not have")))\n')
    print(len(design.parts), "parts drawn")
