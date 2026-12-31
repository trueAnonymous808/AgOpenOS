"""The implement box's own board: every part, what it is joined to and where it sits. The schematic, the board and the lists for the
maker are all made from this one file (make_schematic.py, make_board.py).

All lengths in mm. On the right there are the valves: four equal cells of two outputs each along the upper edge, and four along the lower
one, which are the upper ones turned by half a turn. Between them are the registers that switch them. On the left, from above: the supply,
the ISOBUS, the inputs, the USB socket, each with its terminal at the edge."""
from collections import OrderedDict

WIDTH, HEIGHT = 160.0, 110.0
CELLS = 8
CELL_WIDTH, FIRST_CELL = 20.32, 70.0
SIGNS = 6.0       # between a terminal and the parts behind it: here stand its names, and the lamps
PIN_DEPTH = 10.9  # of the pins of a terminal, from the edge


class Part:
    def __init__(self, ref, kind, nets, x, y, turn=0, half=True):
        self.ref, self.kind, self.nets, self.x, self.y, self.turn, self.half = ref, kind, nets, x, y, turn % 360, half


# kind: (value, footprint, number at LCSC/JLCPCB, price of one when 10 are bought in USD on 2026-12-31, symbol)
# Every footprint is one of KiCad's own, but those that begin with "box:"
KINDS = OrderedDict([
    ("cpu", ("ESP32-S3-WROOM-1U-N16", "RF_Module:ESP32-S3-WROOM-1U", "C2980298", 3.9025, "RF_Module:ESP32-S3-WROOM-1")),
    ("high", ("BTS7040-2EPA", "Package_SO:Infineon_PG-TSDSO-14-22", "C534839", 0.9044, "box:BTS7040-2EPA")),
    ("low", ("NCV8402ASTT1G", "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "C77755", 0.3441, "box:NCV8402A")),
    ("shift", ("74HCT595D", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "C282339", 0.1858, "box:74HCT595")),
    ("watch", ("74HC123D", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "C56242458", 0.2029, "box:74HC123")),
    ("gate", ("2N7002DW", "Package_TO_SOT_SMD:SOT-363_SC-70-6", "C5190214", 0.0372, "box:2N7002DW")),
    ("can", ("TJA1051T/3", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "C38695", 0.4473, "box:TJA1051T-3")),
    ("canesd", ("PESD2CAN", "Package_TO_SOT_SMD:SOT-23", "C2687131", 0.0367, "box:PESD2CAN")),
    ("buck", ("LMR16006XDDCR", "Package_TO_SOT_SMD:SOT-23-6", "C87080", 0.4391, "box:LMR16006X")),
    ("ldo", ("AMS1117-3.3", "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "C6186", 0.2016, "box:AMS1117-3.3")),
    ("usbesd", ("USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", "C2687116", 0.0479, "box:USBLC6-2SC6")),
    ("usb", ("TYPE-C-31-M-12", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "C165948", 0.1871, "Connector:USB_C_Receptacle_USB2.0_16P")),
    ("surge", ("SM8S24A", "box:DO-218AB", "C2990538", 0.8946, "box:SM8S24A")),
    ("schottky", ("SS16", "Diode_SMD:D_SMA", "C2481", 0.0220, "Device:D_Schottky")),
    ("diode", ("1N4148WS", "Diode_SMD:D_SOD-323", "C2128", 0.0099, "Device:D")),
    ("clamp", ("BAT54S", "Package_TO_SOT_SMD:SOT-23", "C408389", 0.0186, "box:BAT54S")),
    ("coil", ("22uH 1.2A", "Inductor_SMD:L_Changjiang_FNR4030S", "C167883", 0.0556, "Device:L")),
    ("led", ("green", "LED_SMD:LED_0603_1608Metric", "C12624", 0.0119, "Device:LED")),
    ("ptc", ("0.16A 48V", "Fuse:Fuse_1206_3216Metric", "C2937118", 0.0440, "Device:Polyfuse")),
    ("button", ("push button", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", "C318884", 0.0197, "Switch:SW_Push")),
    ("fuse", ("20A, a mini fuse for cars", "Fuse:Fuseholder_Blade_Mini_Keystone_3568", "C5249699", 1.4221, "Device:Fuse")),
    ("dip", ("DSWB03LHGET", "Button_Switch_THT:SW_DIP_SPSTx03_Slide_9.78x9.8mm_W7.62mm_P2.54mm", "C99420", 0.1778, "Switch:SW_DIP_x03")),
    ("out", ("KF2EDGR-5.08-8P", "box:KF2EDGR-5.08-8P", "C441210", 0.1712, "Connector_Generic:Conn_01x08")),
    ("power", ("KF2EDGR-5.08-4P", "box:KF2EDGR-5.08-4P", "C441206", 0.0854, "Connector_Generic:Conn_01x04")),
    ("isobus", ("KF2EDGR-5.08-3P", "box:KF2EDGR-5.08-3P", "C441205", 0.0630, "Connector_Generic:Conn_01x03")),
    ("inputs", ("KF2EDGR-5.08-5P", "box:KF2EDGR-5.08-5P", "C441207", 0.1082, "Connector_Generic:Conn_01x05")),
    ("r4x4k7", ("4x4.7k", "Resistor_SMD:R_Array_Convex_4x0603", "C1980", 0.0059, "Device:R_Pack04")),
    ("r4x10k", ("4x10k", "Resistor_SMD:R_Array_Convex_4x0603", "C29718", 0.0067, "Device:R_Pack04")),
    ("bulk", ("100uF 50V", "Capacitor_SMD:CP_Elec_6.3x7.7", "C46550415", 0.0839, "Device:C_Polarized")),
    ("c4u7", ("4.7uF 50V", "Capacitor_SMD:C_1206_3216Metric", "C29823", 0.0559, "Device:C")),
    ("c22u", ("22uF 25V", "Capacitor_SMD:C_0805_2012Metric", "C45783", 0.0422, "Device:C")),
    ("c10u", ("10uF 25V", "Capacitor_SMD:C_0805_2012Metric", "C15850", 0.0192, "Device:C")),
    ("c1u", ("1uF 50V", "Capacitor_SMD:C_0603_1608Metric", "C15849", 0.0087, "Device:C")),
    ("c100n", ("100nF 50V", "Capacitor_SMD:C_0603_1608Metric", "C14663", 0.0039, "Device:C")),
    ("c47n", ("47nF 50V", "Capacitor_SMD:C_0603_1608Metric", "C1622", 0.0057, "Device:C")),
    ("c10n", ("10nF 50V", "Capacitor_SMD:C_0603_1608Metric", "C57112", 0.0045, "Device:C")),
    ("r47", ("47", "Resistor_SMD:R_0603_1608Metric", "C23182", 0.0014, "Device:R")),
    ("r120", ("120", "Resistor_SMD:R_1206_3216Metric", "C17909", 0.0045, "Device:R")),
    ("r1k2", ("1.2k 1%", "Resistor_SMD:R_0603_1608Metric", "C22765", 0.0026, "Device:R")),
    ("r2k2", ("2.2k", "Resistor_SMD:R_0603_1608Metric", "C4190", 0.0015, "Device:R")),
    ("r4k7", ("4.7k", "Resistor_SMD:R_0603_1608Metric", "C23162", 0.0015, "Device:R")),
    ("r5k1", ("5.1k", "Resistor_SMD:R_0603_1608Metric", "C23186", 0.0014, "Device:R")),
    ("r10k", ("10k", "Resistor_SMD:R_0603_1608Metric", "C25804", 0.0014, "Device:R")),
    ("r20k", ("20k", "Resistor_SMD:R_0603_1608Metric", "C4184", 0.0017, "Device:R")),
    ("r56k", ("56k 1%", "Resistor_SMD:R_0603_1608Metric", "C23206", 0.0018, "Device:R")),
    ("r100k", ("100k", "Resistor_SMD:R_0603_1608Metric", "C25803", 0.0014, "Device:R")),
    ("r470k", ("470k", "Resistor_SMD:R_0603_1608Metric", "C23178", 0.0016, "Device:R")),
])

parts = []


def add(ref, kind, nets, x, y, turn=0, half=True):
    """@param nets by pin number, or by pin name for the processor and the USB socket. @param half on the board with 8 outputs too"""
    if not isinstance(nets, dict):
        nets = {str(i + 1): n for i, n in enumerate(nets)}
    parts.append(Part(ref, kind, nets, x, y, turn, half))


def place(cell, u, v):
    """From the place in a cell (along the edge, away from the edge) to the one on the board"""
    left = FIRST_CELL + CELL_WIDTH * (cell % 4)
    return (left + u, v) if cell < 4 else (left + CELL_WIDTH - u, HEIGHT - v)


def numbers(cell):
    """The two outputs of a cell. They are counted from the left on both edges, and the lower cells are turned"""
    return (2 * cell + 1, 2 * cell + 2) if cell < 4 else (2 * cell + 2, 2 * cell + 1)


# One register to the left and one to the right for each edge, and one in the middle that serves both. Every output goes to the wire that
# lies in the same order from left to right, so that as few of them as possible cross: output 0 to 7 (QA to QH) of register 0 to 4.
def bits():
    across = [(place(c, u, 0)[0], c, w) for c in range(CELLS) for u, w in ((3.9, "LA"), (8.9, "IA"), (9.7, "DE"), (11.4, "IB"), (6.4, "LB"))]
    upper = [(c, w) for x, c, w in sorted(across) if c < 4]
    lower = [(c, w) for x, c, w in sorted(across) if c >= 4]
    outputs = [(0, q) for q in range(7, -1, -1)] + [(2, q) for q in range(4)] + [(1, q) for q in range(7, -1, -1)]
    outputs_below = [(4, q) for q in range(8)] + [(2, q) for q in range(4, 8)] + [(3, q) for q in range(8)]
    return OrderedDict(sorted(zip(upper + lower, outputs + outputs_below)))


BITS = bits()


def bit_name(cell, wire):
    a, b = numbers(cell)
    return {"LA": f"LOW{a}", "LB": f"LOW{b}", "IA": f"ON{a}", "IB": f"ON{b}", "DE": f"DIAG{cell + 1}"}[wire]


# ---------------------------------------------------------------------------------------------------------------- the eight cells
for c in range(CELLS):
    (a, b), t, h = numbers(c), (0 if c < 4 else 180), c < 4

    def cell(ref, kind, nets, u, v, turn):
        add(ref, kind, nets, *place(c, u, v + SIGNS), turn + t, h)

    n = c + 1
    cell(f"U{10 + n}", "high", {"1": f"QGND{n}", "2": f"CON{a}", "3": f"CDIAG{n}", "4": "SENSE", "5": f"CSEL{n}", "6": f"CON{b}",
                               "8": f"OUT{b}", "9": f"OUT{b}", "10": f"OUT{b}", "12": f"OUT{a}", "13": f"OUT{a}", "14": f"OUT{a}", "15": "+12V"}, 10.16, 25.6, 90)
    cell(f"Q{a}", "low", [f"GATE{a}", f"OUT{a}", "GND"], 3.9, 17.0, 90)
    cell(f"Q{b}", "low", [f"GATE{b}", f"OUT{b}", "GND"], 16.42, 17.0, 90)
    cell(f"D{a}", "led", [f"LED{a}", f"OUT{a}"], 5.08, 11.6, 180)
    cell(f"D{b}", "led", [f"LED{b}", f"OUT{b}"], 15.24, 11.6, 0)
    cell(f"C{a}", "c10n", ["GND", f"OUT{a}"], 9.05, 17.35, 90)
    cell(f"C{b}", "c10n", ["GND", f"OUT{b}"], 11.27, 17.35, 90)
    cell(f"RN{a}", "r4x4k7", {"1": f"ON{a}", "2": f"DIAG{n}", "3": "SEL", "4": f"ON{b}",
                              "8": f"CON{a}", "7": f"CDIAG{n}", "6": f"CSEL{n}", "5": f"CON{b}"}, 10.16, 31.6, 90)
    cell(f"RN{b}", "r4x4k7", {"1": f"LOW{a}", "2": "GND", "3": "GND", "4": f"LOW{b}",
                              "8": f"GATE{a}", "7": f"LED{a}", "6": f"LED{b}", "5": f"GATE{b}"}, 5.2, 31.6, 90)
    # While the registers are silent nothing drives these four: the resistors keep them off, not only what leaks away in the switches
    cell(f"RN{16 + n}", "r4x10k", {"1": f"ON{b}", "2": f"ON{a}", "3": f"LOW{b}", "4": f"LOW{a}", "5": "GND", "6": "GND", "7": "GND", "8": "GND"}, 14.6, 31.6, 90)
    cell(f"C{20 + n}", "c100n", ["+12V", "GND"], 14.6, 26.0, 270)
    cell(f"C{30 + n}", "c47n", ["+12V", f"QGND{n}"], 5.9, 25.2, 180)
    cell(f"R{n}", "r47", [f"QGND{n}", "GND"], 5.9, 27.9, 180)

for j in range(4):
    first = 2 * j if j < 2 else 2 * j + 1       # the cell with pin 1
    outputs = [n for c in ((first, first + 1) if j < 2 else (first, first - 1)) for n in numbers(c)]
    add(f"J{j + 1}", "out", [net for n in outputs for net in (f"OUT{n}", "GND")], *place(first, 2.54, PIN_DEPTH), 0 if j < 2 else 180, j < 2)

# ----------------------------------------------------------------------------------------------- on the left, from above: the supply
# With the cable the wrong way round D20 conducts, and the fuse blows
add("J5", "power", ["GND", "GND", "BATTERY", "BATTERY"], PIN_DEPTH, 27.78, 90)
add("F2", "fuse", ["BATTERY", "+12V"], 23.7, 13.4, 0)
add("D20", "surge", ["+12V", "GND"], 46.0, 15.0, 0)
add("C40", "bulk", ["+12V", "GND"], 62.0, 13.0, 0)
add("C41", "bulk", ["+12V", "GND"], 62.0, 21.2, 0)
add("D21", "schottky", ["VLOGIC", "+12V"], 46.0, 38.65, 0)
add("C42", "bulk", ["VLOGIC", "GND"], 37.4, 37.75, 180)
add("C43", "c4u7", ["VLOGIC", "GND"], 44.5, 35.65, 180)
add("U1", "buck", {"1": "BOOST", "2": "GND", "3": "FB", "5": "VLOGIC", "6": "SW"}, 44.6, 32.65, 0)
add("C44", "c100n", ["BOOST", "SW"], 49.0, 32.7, 90)
add("D22", "schottky", ["SW", "GND"], 45.4, 29.05, 180)
add("L1", "coil", ["SW", "+5V"], 45.5, 24.95, 180)
add("C45", "c22u", ["+5V", "GND"], 40.6, 23.9, 180)
add("C46", "c22u", ["+5V", "GND"], 40.6, 26.1, 180)
add("C47", "c10u", ["+5V", "GND"], 39.9, 28.4, 180)
add("R20", "r56k", ["+5V", "FB"], 40.7, 31.6, 0)
add("R21", "r10k", ["FB", "GND"], 40.7, 33.4, 180)
add("U2", "ldo", {"1": "GND", "2": "+3V3", "3": "+5V"}, 33.2, 26.7, 180)
add("C48", "c22u", ["+3V3", "GND"], 26.4, 26.7, 90)
for i, (net, kind) in enumerate((("+12V", "r4k7"), ("+5V", "r2k2"), ("+3V3", "r1k2"))):
    add(f"D{31 + i}", "led", ["GND", f"LAMP{i + 1}"], 56.4 + 5 * i, 35.2, 90)
    add(f"R{42 + i}", kind, [net, f"LAMP{i + 1}"], 56.4 + 5 * i, 31.6, 270)

# ------------------------------------------------------------------------------------------------------------------------- the ISOBUS
add("J6", "isobus", ["GND", "CANL", "CANH"], PIN_DEPTH, 55.40, 90)
add("D23", "canesd", ["CANL", "CANH", "GND"], 24.2, 49.8, 180)
add("U3", "can", ["CANTX", "GND", "+5V", "CANRX", "+3V3", "CANL", "CANH", "GND"], 30.8, 49.4, 180)
add("C49", "c100n", ["+5V", "GND"], 29.0, 54.6, 180)
add("C50", "c100n", ["+3V3", "GND"], 32.6, 54.6, 0)
add("R22", "r120", ["CANH", "TERM"], 36.8, 50.4, 270)
add("SW1", "dip", {"1": "NUMBER1", "6": "GND", "2": "NUMBER2", "5": "GND", "3": "TERM", "4": "CANL"}, 43.3, 54.2, 90)

# ---------------------------------------------------------------------------------------------- the inputs: a switch joins them to GND
add("J8", "inputs", ["GND", "INPUT2", "GND", "LOWERED", "SENSOR12V"], PIN_DEPTH, 83.40, 90)
add("F1", "ptc", ["SENSOR12V", "+12V"], 26.6, 62.0, 0)
for i, (net, pin, y) in enumerate((("LOWERED", "IN1", 68.16), ("INPUT2", "IN2", 78.32))):
    add(f"D{34 + i}", "led", [net, f"LIT{i + 1}"], 23.5, y, 0)
    add(f"R{23 + 2 * i}", "r2k2", [net, f"PULL{i + 1}"], 27.4, y - 3.6, 0)
    add(f"D{24 + 2 * i}", "diode", [f"PULL{i + 1}", "+5V"], 32.0, y - 3.6, 0)
    add(f"R{45 + i}", "r2k2", [f"LIT{i + 1}", f"PULL{i + 1}"], 27.4, y - 1.6, 0)
    add(f"R{24 + 2 * i}", "r10k", [net, pin], 27.4, y + 0.4, 0)
    add(f"C{51 + i}", "c100n", ["GND", pin], 27.4, y + 2.4, 0)
    add(f"D{25 + 2 * i}", "clamp", ["GND", "+3V3", pin], 32.0, y + 1.2, 180)

# ---------------------------------------------------------------------------------------------------------------------- the processor
CPU = {"3V3": "+3V3", "GND": "GND", "EN": "RESET", "IO0": "BOOT", "IO1": "NUMBER1", "IO2": "NUMBER2", "IO4": "IN1", "IO15": "IN2",
       "IO5": "AMPS", "IO6": "AMPS", "IO7": "VOLTS", "IO9": "ALIVE", "IO10": "LATCH", "IO11": "DATA", "IO12": "CLOCK", "IO13": "BACK",
       "IO14": "ENABLE", "IO16": "EIGHT", "IO17": "CANTX", "IO18": "CANRX", "IO19": "USB_N", "IO20": "USB_P", "IO21": "SEL", "IO47": "STATUS"}
CPU_PINS = {str(i + 1): n for i, n in enumerate(
    "GND 3V3 EN IO4 IO5 IO6 IO7 IO15 IO16 IO17 IO18 IO8 IO19 IO20 IO3 IO46 IO9 IO10 IO11 IO12 IO13 IO14 IO21 IO47 IO48 IO45 IO0 "
    "IO35 IO36 IO37 IO38 IO39 IO40 IO41 IO42 RXD0 TXD0 IO2 IO1 GND GND".split())}
add("U4", "cpu", CPU, 54.5, 69.5, 0)
add("C54", "c100n", ["GND", "+3V3"], 41.0, 60.1, 0)
add("C53", "c10u", ["GND", "+3V3"], 40.8, 62.3, 0)
add("R27", "r10k", ["+3V3", "RESET"], 41.0, 64.5, 0)
add("C55", "c1u", ["GND", "RESET"], 41.0, 66.3, 0)
add("SW3", "button", {"1": "RESET", "2": "GND"}, 33.0, 95.6, 0)
add("SW2", "button", {"1": "BOOT", "2": "GND"}, 43.0, 95.6, 0)
add("R28", "r10k", ["+3V3", "BOOT"], 43.6, 82.5, 0)
add("D28", "led", ["GND", "SIGN"], 53.0, 95.6, 0)
add("R29", "r1k2", ["STATUS", "SIGN"], 57.2, 95.6, 180)

USB = {"A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND", "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
       "A5": "CC1", "B5": "CC2", "A6": "USB_P", "B6": "USB_P", "A7": "USB_N", "B7": "USB_N"}
add("J7", "usb", USB, 3.65, 95.2, 270)
add("U5", "usbesd", {"1": "USB_P", "6": "USB_P", "3": "USB_N", "4": "USB_N", "2": "GND", "5": "VBUS"}, 15.4, 95.2, 270)
add("R30", "r5k1", ["CC1", "GND"], 12.4, 92.4, 0)
add("R31", "r5k1", ["CC2", "GND"], 12.4, 98.6, 0)
add("D29", "schottky", ["+5V", "VBUS"], 22.6, 95.2, 180)

# ------------------------------------------------------------------------------- the registers, and what lets them speak to the outputs
PINS_OF_REGISTER = ("15", "1", "2", "3", "4", "5", "6", "7")
for i, (x, y, turn, cx, cy) in enumerate(((80.2, 45.8, 270, 83.9, 50.8), (120.8, 45.8, 270, 124.5, 50.8), (100.5, 55.0, 90, 96.9, 50.0),
                                          (120.8, 64.2, 90, 117.1, 59.2), (80.2, 64.2, 90, 76.5, 59.2))):
    wires = {PINS_OF_REGISTER[q]: bit_name(c, wire) for (c, wire), (chip, q) in BITS.items() if chip == i}
    wires.update({"8": "GND", "9": f"CHAIN{i + 1}", "10": "+5V", "11": "CLOCK", "12": "LATCH", "13": "SILENT", "14": "DATA" if i == 0 else f"CHAIN{i}", "16": "+5V"})
    add(f"U{21 + i}", "shift", wires, x, y, turn)
    add(f"C{61 + i}", "c100n", ["+5V", "GND"], cx, cy, 180 if i < 2 else 0)
add("U26", "watch", {"1": "GND", "2": "ALIVE", "3": "+3V3", "13": "AWAKE", "14": "TIMER1", "15": "TIMER2", "16": "+3V3", "8": "GND",
                     "9": "+3V3", "10": "GND", "11": "GND"}, 52.4, 85.6, 90)
add("C66", "c100n", ["+3V3", "GND"], 43.6, 84.5, 0)
add("C67", "c1u", ["TIMER2", "TIMER1"], 43.6, 86.5, 0)
add("R32", "r470k", ["TIMER2", "+3V3"], 43.6, 88.5, 0)
add("Q20", "gate", {"6": "SILENT", "2": "AWAKE", "1": "BOTH", "3": "BOTH", "5": "ENABLE", "4": "GND"}, 61.6, 84.7, 0)
add("R33", "r10k", ["+5V", "SILENT"], 61.6, 87.1, 0)
add("R34", "r10k", ["ENABLE", "GND"], 61.6, 89.1, 180)
add("R35", "r10k", ["CHAIN5", "BACK"], 67.6, 74.0, 90)
add("R36", "r20k", ["BACK", "GND"], 67.6, 78.0, 270)

# ------------------------------------------------------------------------------------------------------ measuring, and which board it is
add("R37", "r1k2", ["SENSE", "GND"], 67.6, 68.0, 90)
add("R38", "r4k7", ["SENSE", "AMPS"], 41.0, 69.5, 0)
add("C68", "c10n", ["GND", "AMPS"], 41.0, 71.3, 0)
add("D30", "clamp", ["GND", "+3V3", "AMPS"], 40.6, 74.1, 0)
add("R39", "r100k", ["+12V", "VOLTS"], 41.0, 76.9, 0)
add("R40", "r10k", ["GND", "VOLTS"], 41.0, 78.7, 0)
add("C69", "c100n", ["GND", "VOLTS"], 41.0, 80.5, 0)
add("R41", "r10k", ["GND", "EIGHT"], 36.4, 80.5, 0)  # only on the board with 8 outputs

ONLY_ON_EIGHT = {"R41"}
HOLES = [(x, y) for x in (4.4, 64.4, WIDTH - 4.4) for y in (4.4, HEIGHT - 4.4)]


def fitted(outputs):
    """@returns the parts that are on the board with 8 or with 16 outputs"""
    return [p for p in parts if ((p.half and p.ref != "J3" and p.ref != "J4") if outputs == 8 else p.ref not in ONLY_ON_EIGHT)]


if __name__ == "__main__":
    refs = [p.ref for p in parts]
    assert len(refs) == len(set(refs)), [r for r in refs if refs.count(r) > 1]
    joined = {}
    for p in parts:
        for pin, net in p.nets.items():
            joined.setdefault(net, []).append(f"{p.ref}.{pin}")
    for net, pins in sorted(joined.items()):
        if len(pins) < 2:
            print("Only one end:", net, pins)
    for outputs in (8, 16):
        print(outputs, "outputs:", len(fitted(outputs)), "parts, %.2f USD" % sum(KINDS[p.kind][3] for p in fitted(outputs)))
