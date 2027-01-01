"""The implement box's own board: every part, what it is joined to and where it sits. The schematic, the board and the lists for the
maker are all made from this one file (make_schematic.py, make_board.py).

All lengths in mm. The board is made for a box: Kradex ZP240.190.105, with a clear lid. There it lies on five posts without a hole being
drilled, and beside its short edges there is no room for cables. So everything that is joined to it is at the two long edges.

On the right there are the valves: four equal cells of two outputs each along the upper edge, and four along the lower one, which are the
upper ones turned by half a turn. Between them are the registers that switch them. On the left above the supply, along the lower edge the
USB socket, the inputs, the ISOBUS and the network, and between them the processor, its antenna towards the short wall."""
from collections import OrderedDict

WIDTH, HEIGHT = 200.0, 110.0
CELLS = 8
CELL_WIDTH, FIRST_CELL = 20.32, 108.0
SIGNS = 6.0       # between a terminal and the parts behind it: here stand its names, and the lamps
PIN_DEPTH = 10.9  # of the pins of a terminal, from the edge
NOTCH = (79.4, 97.5, 97.0)  # here the plug of the network cable lies: from, to, and how far the board goes


class Part:
    def __init__(self, ref, kind, nets, x, y, turn=0, half=True):
        self.ref, self.kind, self.nets, self.x, self.y, self.turn, self.half = ref, kind, nets, x, y, turn % 360, half


# kind: (value, footprint, number at LCSC/JLCPCB, price of one when 10 are bought in USD on 2026-12-31, symbol)
# Every footprint is one of KiCad's own, but those that begin with "box:"
KINDS = OrderedDict([
    ("cpu", ("ESP32-S3-WROOM-1U-N16", "RF_Module:ESP32-S3-WROOM-1U", "C2980298", 3.9025, "RF_Module:ESP32-S3-WROOM-1")),
    ("high", ("BTS7040-2EPA", "Package_SO:Infineon_PG-TSDSO-14-22", "C534839", 0.9044, "box:BTS7040-2EPA")),
    ("low", ("NCV8403ASTT1G", "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "C266786", 0.8061, "box:NCV8403A")),
    ("shift", ("74HCT595D", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "C282339", 0.1858, "box:74HCT595")),
    ("watch", ("74HC123D", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "C56242458", 0.2029, "box:74HC123")),
    ("gate", ("2N7002DW", "Package_TO_SOT_SMD:SOT-363_SC-70-6", "C5190214", 0.0372, "box:2N7002DW")),
    ("buffer", ("SN74AHCT1G125DBVR", "Package_TO_SOT_SMD:SOT-23-5", "C7484", 0.1424, "box:74AHCT1G125")),
    ("can", ("TJA1051T/3", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "C38695", 0.4473, "box:TJA1051T-3")),
    ("canesd", ("PESD2CAN", "Package_TO_SOT_SMD:SOT-23", "C2687131", 0.0367, "box:PESD2CAN")),
    ("buck", ("LMR51610XDBVR", "Package_TO_SOT_SMD:SOT-23-6", "C20539658", 0.5915, "box:LMR51610X")),
    ("buck33", ("TLV62569DBVR", "Package_TO_SOT_SMD:SOT-23-5", "C141836", 0.0751, "box:TLV62569")),
    ("net", ("W5500", "Package_QFP:LQFP-48_7x7mm_P0.5mm", "C32843", 2.3543, "Interface_Ethernet:W5500")),
    ("rj45", ("HY911105AE", "Connector_RJ:RJ45_Hanrun_HR911105A_Horizontal", "C69427", 2.5902, "Connector:RJ45_Hanrun_HR911105A_Horizontal")),
    ("quartz", ("25 MHz 18 pF", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", "C70593", 0.0962, "Device:Crystal_GND24")),
    ("usbesd", ("USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", "C2687116", 0.0479, "box:USBLC6-2SC6")),
    ("usb", ("TYPE-C-31-M-12", "box:TYPE-C-31-M-12", "C165948", 0.1871, "Connector:USB_C_Receptacle_USB2.0_16P")),
    ("surge", ("SM8S24A", "box:DO-218AB", "C2990538", 0.8946, "box:SM8S24A")),
    ("schottky", ("SS16", "Diode_SMD:D_SMA", "C2481", 0.0220, "Device:D_Schottky")),
    ("diode", ("1N4148WS", "Diode_SMD:D_SOD-323", "C2128", 0.0099, "Device:D")),
    ("clamp", ("BAT54S", "Package_TO_SOT_SMD:SOT-23", "C408389", 0.0186, "box:BAT54S")),
    ("coil", ("22uH 1.8A", "Inductor_SMD:L_Sunlord_SWPA6045S", "C83454", 0.0833, "Device:L")),
    ("coil33", ("2.2uH 3.2A", "Inductor_SMD:L_Changjiang_FNR4030S", "C167869", 0.0543, "Device:L")),
    ("bead", ("600 ohm", "Inductor_SMD:L_0603_1608Metric", "C1002", 0.0086, "Device:FerriteBead")),
    ("led", ("green", "LED_SMD:LED_0603_1608Metric", "C12624", 0.0119, "Device:LED")),
    ("ptc", ("0.16A 48V", "Fuse:Fuse_1206_3216Metric", "C2937118", 0.0440, "Device:Polyfuse")),
    ("ptcs", ("0.05A 60V", "Fuse:Fuse_1206_3216Metric", "C70064", 0.0346, "Device:Polyfuse")),
    ("button", ("push button", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", "C318884", 0.0197, "Switch:SW_Push")),
    ("fuse", ("20A, a mini fuse for cars", "Fuse:Fuseholder_Blade_Mini_Keystone_3568", "C5249699", 1.4221, "Device:Fuse")),
    ("dip", ("DSWB03LHGET", "Button_Switch_THT:SW_DIP_SPSTx03_Slide_9.78x9.8mm_W7.62mm_P2.54mm", "C99420", 0.1778, "Switch:SW_DIP_x03")),
    ("out", ("KF2EDGR-5.08-8P", "box:KF2EDGR-5.08-8P", "C441210", 0.1712, "Connector_Generic:Conn_01x08")),
    ("power", ("KF2EDGR-5.08-4P", "box:KF2EDGR-5.08-4P", "C441206", 0.0854, "Connector_Generic:Conn_01x04")),
    ("isobus", ("KF2EDGR-5.08-3P", "box:KF2EDGR-5.08-3P", "C441205", 0.0630, "Connector_Generic:Conn_01x03")),
    ("inputs", ("KF2EDGR-5.08-6P", "box:KF2EDGR-5.08-6P", "C441208", 0.1248, "Connector_Generic:Conn_01x06")),
    ("r4x4k7", ("4x4.7k", "Resistor_SMD:R_Array_Convex_4x0603", "C1980", 0.0059, "Device:R_Pack04")),
    ("r4x10k", ("4x10k", "Resistor_SMD:R_Array_Convex_4x0603", "C29718", 0.0067, "Device:R_Pack04")),
    ("bulk", ("100uF 50V", "Capacitor_SMD:CP_Elec_6.3x7.7", "C46550415", 0.0839, "Device:C_Polarized")),
    ("c4u7", ("4.7uF 50V", "Capacitor_SMD:C_1206_3216Metric", "C29823", 0.0559, "Device:C")),
    ("c22u", ("22uF 25V", "Capacitor_SMD:C_0805_2012Metric", "C45783", 0.0422, "Device:C")),
    ("c10u", ("10uF 25V", "Capacitor_SMD:C_0805_2012Metric", "C15850", 0.0192, "Device:C")),
    ("c4u7s", ("4.7uF 10V", "Capacitor_SMD:C_0603_1608Metric", "C1705", 0.0078, "Device:C")),
    ("c1u", ("1uF 50V", "Capacitor_SMD:C_0603_1608Metric", "C15849", 0.0087, "Device:C")),
    ("c100n", ("100nF 50V", "Capacitor_SMD:C_0603_1608Metric", "C14663", 0.0039, "Device:C")),
    ("c47n", ("47nF 50V", "Capacitor_SMD:C_0603_1608Metric", "C1622", 0.0057, "Device:C")),
    ("c10n", ("10nF 50V", "Capacitor_SMD:C_0603_1608Metric", "C57112", 0.0045, "Device:C")),
    ("c22n", ("22nF 50V", "Capacitor_SMD:C_0603_1608Metric", "C21122", 0.0056, "Device:C")),
    ("c6n8", ("6.8nF 50V", "Capacitor_SMD:C_0603_1608Metric", "C1631", 0.0045, "Device:C")),
    ("c1n", ("1nF 2kV", "Capacitor_SMD:C_1206_3216Metric", "C9196", 0.0155, "Device:C")),
    ("c27p", ("27pF 50V", "Capacitor_SMD:C_0603_1608Metric", "C1656", 0.0124, "Device:C")),
    ("c100s", ("100nF 16V", "Capacitor_SMD:C_0402_1005Metric", "C1525", 0.0021, "Device:C")),
    ("r10", ("10", "Resistor_SMD:R_0603_1608Metric", "C22859", 0.0014, "Device:R")),
    ("r47", ("47", "Resistor_SMD:R_0603_1608Metric", "C23182", 0.0014, "Device:R")),
    ("r49", ("49.9 1%", "Resistor_SMD:R_0603_1608Metric", "C23185", 0.0018, "Device:R")),
    ("r33", ("33 1% 1W", "Resistor_SMD:R_2512_6332Metric", "C2934070", 0.0347, "Device:R")),
    ("r120", ("120", "Resistor_SMD:R_1206_3216Metric", "C17909", 0.0045, "Device:R")),
    ("r330", ("330", "Resistor_SMD:R_0603_1608Metric", "C23138", 0.0014, "Device:R")),
    ("r1k2", ("1.2k 1%", "Resistor_SMD:R_0603_1608Metric", "C22765", 0.0026, "Device:R")),
    ("r2k2", ("2.2k", "Resistor_SMD:R_0603_1608Metric", "C4190", 0.0015, "Device:R")),
    ("r4k7", ("4.7k", "Resistor_SMD:R_0603_1608Metric", "C23162", 0.0015, "Device:R")),
    ("r5k1", ("5.1k", "Resistor_SMD:R_0603_1608Metric", "C23186", 0.0014, "Device:R")),
    ("r10k", ("10k", "Resistor_SMD:R_0603_1608Metric", "C25804", 0.0014, "Device:R")),
    ("r12k4", ("12.4k 1%", "Resistor_SMD:R_0603_1608Metric", "C22865", 0.0017, "Device:R")),
    ("r20k", ("20k", "Resistor_SMD:R_0603_1608Metric", "C4184", 0.0017, "Device:R")),
    ("r22k", ("22k 1%", "Resistor_SMD:R_0603_1608Metric", "C31850", 0.0019, "Device:R")),
    ("r52k3", ("52.3k 1%", "Resistor_SMD:R_0603_1608Metric", "C23198", 0.0016, "Device:R")),
    ("r100k", ("100k 1%", "Resistor_SMD:R_0603_1608Metric", "C25803", 0.0014, "Device:R")),
    ("r1m", ("1M", "Resistor_SMD:R_0603_1608Metric", "C22935", 0.0016, "Device:R")),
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

# ----------------------------------------------------------------------------------------------------------- on the left above: the supply
# With the cable the wrong way round D20 conducts, and the fuse blows
add("J5", "power", ["GND", "GND", "BATTERY", "BATTERY"], 14.5, PIN_DEPTH, 0)
add("F2", "fuse", ["BATTERY", "+12V"], 38.5, 17.0, 0)
add("D20", "surge", ["+12V", "GND"], 60.8, 18.6, 0)
add("C40", "bulk", ["+12V", "GND"], 76.8, 16.8, 0)
add("C41", "bulk", ["+12V", "GND"], 76.8, 24.6, 0)
# 12 V to 5 V, 1 A. It stands 65 V, and D20 lets 39 V through at the most
add("D21", "schottky", ["VLOGIC", "+12V"], 19.0, 31.0, 180)
add("C42", "bulk", ["VLOGIC", "GND"], 27.6, 31.0, 0)
add("C43", "c4u7", ["VLOGIC", "GND"], 35.2, 31.0, 180)
add("C56", "c100n", ["VLOGIC", "GND"], 39.0, 30.3, 90)
add("U1", "buck", {"1": "BOOST", "2": "GND", "3": "FB", "4": "VLOGIC", "5": "VLOGIC", "6": "SW"}, 43.0, 31.0, 180)
add("C44", "c100n", ["BOOST", "SW"], 43.2, 33.9, 180)
add("L1", "coil", ["SW", "+5V"], 43.0, 38.3, 0)
add("C45", "c22u", ["+5V", "GND"], 49.6, 36.1, 0)
add("C46", "c22u", ["+5V", "GND"], 49.6, 38.3, 0)
add("R20", "r52k3", ["+5V", "FB"], 47.6, 30.05, 180)
add("R21", "r10k", ["FB", "GND"], 47.6, 28.2, 0)
LAMPS = 26.6
# 5 V to 3.3 V: the processor with its radio takes 0.5 A at times, and the network 0.13 A. A plain regulator would get too hot in a closed box
add("U2", "buck33", {"1": "+5V", "2": "GND", "3": "SW33", "4": "+5V", "5": "FB33"}, 59.0, 31.0, 180)
add("C47", "c10u", ["+5V", "GND"], 54.6, 30.05, 180)
add("L2", "coil33", ["SW33", "+3V3"], 65.4, 30.05, 0)
add("C48", "c22u", ["+3V3", "GND"], 70.4, 29.0, 0)
add("C57", "c22u", ["+3V3", "GND"], 70.4, 31.2, 0)
add("R47", "r100k", ["+3V3", "FB33"], 59.0, 34.4, 180)
add("R48", "r22k", ["FB33", "GND"], 59.0, 36.2, 0)
for i, (net, kind) in enumerate((("+12V", "r4k7"), ("+5V", "r2k2"), ("+3V3", "r1k2"), ("STATUS", "r1k2"))):
    add(f"D{31 + i}" if i < 3 else "D28", "led", ["GND", f"LAMP{i + 1}"], 89.4, LAMPS + 4.4 * i, 0)
    add(f"R{42 + i}" if i < 3 else "R29", kind, [net, f"LAMP{i + 1}"], 101.0, LAMPS + 4.4 * i, 180)

# -------------------------------------------------------------------------------- seed and fertiliser: a metering shaft, or a gate that lets through
METERING = 88.5
add("J10", "power", ["SENSOR5V", "GATE", "METERGND", "SHAFT"], METERING, PIN_DEPTH, 0)
# When the ground of the motor's driver is loose, the current of that motor must not go home through this thin wire: F6
add("F6", "ptc", ["METERGND", "GND"], 98.2, 17.9, 90)
# The sensor of the gate gets 5 V. Whoever joins 12 V to it finds D38 in the way, and a short circuit trips F5. What both of them cost is
# measured along with the sensor, so that it does not count
add("D38", "schottky", ["FED", "+5V"], 78.5, 38.4, 180)
# The plug of POWER fits here, too. Then 12 V come in at the ground, and what goes home over F5 goes through D40 and not backwards through the chips
add("D40", "schottky", ["FED", "GND"], 69.3, 38.4, 180)
add("F5", "ptcs", ["FED", "SENSOR5V"], 78.5, 34.4, 0)
add("C88", "c1u", ["SENSOR5V", "GND"], 89.0, 18.4, 0)
# 12 V on one of these two does nothing over 100k, and with a torn wire the processor reads 0
for i, (net, pin) in enumerate((("GATE", "GATE_IN"), ("SENSOR5V", "FED_IN"))):
    x = 7.6 + 5.1 * i
    add(f"R{72 + 2 * i}", "r100k", [pin, net], x, 44.5, 90)
    add(f"R{73 + 2 * i}", "r100k", [pin, "GND"], x + 1.7, 44.5, 90)
    add(f"C{89 + i}", "c100n", [pin, "GND"], x + 3.4, 44.5, 90)
# How much power the motor of the shaft gets, for a driver outside. U7 goes silent together with the registers, and R76 says "none" then
add("U7", "buffer", ["SILENT", "SHAFT_IN", "GND", "POWER", "+5V"], 46.4, 62.0, 0)
add("C91", "c100n", ["+5V", "GND"], 46.4, 64.8, 180)
add("R76", "r10k", ["POWER", "GND"], 95.0, 17.6, 0)
add("R77", "r2k2", ["POWER", "SHAFT"], 95.0, 19.4, 0)
add("D39", "clamp", ["GND", "+5V", "POWER"], 101.4, 18.5, 0)


def below(x, y, x0):
    """What lay behind a terminal at the left edge lies above one at the lower edge: a quarter of a turn. @param x0 from there on"""
    return x0 + y, HEIGHT - x


# ----------------------------------------------------------------------------------------------- the inputs: a switch joins them to GND
# A sensor with a transistor pulls them down to 2 V only, and the processor wants 0.8 V: so they get 12 V, and the processor 0.36 of what is there
IN = 24.74
add("J8", "inputs", ["GND", "INPUT2", "GND", "LOWERED", "PRESSURE", "SENSOR12V"], IN + 25.4, HEIGHT - PIN_DEPTH, 180)
add("F1", "ptc", ["SENSOR12V", "+12V"], *below(26.6, -0.9, IN), 90)
for i, (net, pin) in enumerate((("LOWERED", "IN1"), ("INPUT2", "IN2"))):
    y = 10.16 + 10.16 * i
    add(f"D{34 + i}", "led", [net, f"LIT{i + 1}"], *below(23.5, y, IN), 90)
    add(f"R{23 + 2 * i}", "r4k7", [net, f"PULL{i + 1}"], *below(27.6, y - 3.6, IN), 90)
    add(f"D{24 + 2 * i}", "diode", [f"PULL{i + 1}", "+12V"], *below(32.2, y - 3.6, IN), 90)
    add(f"R{45 + i}", "r4k7", [f"LIT{i + 1}", f"PULL{i + 1}"], *below(27.6, y - 1.6, IN), 90)
    add(f"R{24 + 2 * i}", "r22k", [net, pin], *below(27.6, y + 0.4, IN), 90)
    add(f"R{78 + i}", "r12k4", ["GND", pin], *below(27.6, y + 4.4, IN), 90)
    add(f"C{51 + i}", "c100n" if i == 0 else "c6n8", ["GND", pin], *below(27.6, y + 2.4, IN), 90)  # input 2 counts the impulses of a metering shaft
    add(f"D{25 + 2 * i}", "clamp", ["GND", "+3V3", pin], *below(32.2, y + 1.2, IN), 270)

# The sensor for the pressure lets 4 to 20 mA through from 12V OUT: 0.13 to 0.66 V at R49. Whoever joins 12 V to it trips F4, and until then
# R49 and D37 bear it. Only 1.2k before D37: what leaks through it when it is hot would count with more
add("F4", "ptcs", ["PRESSURE", "LOOP"], *below(26.2, 3.5, IN), 90)
add("R49", "r33", ["LOOP", "GND"], *below(33.0, 3.5, IN), 90)
add("R50", "r1k2", ["LOOP", "BAR"], *below(31.4, 0.2, IN), 90)
add("C87", "c1u", ["GND", "BAR"], *below(31.4, -1.5, IN), 90)
add("D37", "clamp", ["GND", "+3V3", "BAR"], *below(35.2, -0.6, IN), 90)

# ------------------------------------------------------------------------------------------------------------------------- the ISOBUS
# F3: when the ground of the POWER plug is loose, the current of the valves must not go home through the thin wire of the ISOBUS
BUS = 59.5
add("J6", "isobus", ["CANGND", "CANL", "CANH"], BUS + 10.16, HEIGHT - PIN_DEPTH, 180)
add("F3", "ptc", ["CANGND", "GND"], *below(26.6, 11.0, BUS), 90)
add("D23", "canesd", ["CANL", "CANH", "GND"], *below(24.2, 4.56, BUS), 270)
add("U3", "can", ["CANTX", "GND", "+5V", "CANRX", "+3V3", "CANL", "CANH", "GND"], *below(30.8, 4.16, BUS), 270)
add("C49", "c100n", ["+5V", "GND"], *below(32.6, 9.4, BUS), 270)
add("C50", "c100n", ["+3V3", "GND"], *below(32.6, -1.0, BUS), 90)
add("R22", "r120", ["CANH", "TERM"], *below(36.8, 5.2, BUS), 0)
add("R71", "r10k", ["+3V3", "CANTX"], *below(39.4, 5.2, BUS), 0)
add("SW1", "dip", {"1": "NUMBER1", "6": "GND", "2": "NUMBER2", "5": "GND", "3": "TERM", "4": "CANL"}, 49.7, 55.2, 90)

# ------------------------------------------------------------------------------------------------------------------------ the network
# After the reference of WIZnet for a socket with its transformers in it
add("J9", "rj45", {"1": "TD+", "2": "TD-", "3": "RD+", "4": "TCT", "5": "RCT", "6": "RD-", "8": "SHIELD", "SH": "SHIELD", "9": "+3V3", "10": "LINK", "11": "ACT", "12": "+3V3"}, 84.0, 81.0, 0)
add("U6", "net", {"1": "TD-", "2": "TD+", "5": "RXN", "6": "RXP", "10": "EXRES", "20": "TOCAP", "22": "CORE", "23": "GND", "25": "LINKLED", "27": "ACTLED",
                  "28": "+3V3", "29": "GND", "30": "XI", "31": "XO", "32": "NET_CS", "33": "NET_CLOCK", "34": "NET_MISO", "35": "NET_MOSI", "36": "NET_INT",
                  "37": "NET_RESET", **{str(n): "+3V3A" for n in (4, 8, 11, 15, 17, 21)}, **{str(n): "GND" for n in (3, 9, 14, 16, 19, 48)}}, 89.0, 63.5, 90)
add("Y1", "quartz", ["XO", "GND", "XI", "GND"], 89.0, 54.4, 0)
add("C70", "c27p", ["XO", "GND"], 85.4, 54.4, 90)
add("C71", "c27p", ["XI", "GND"], 92.6, 54.4, 270)
add("R60", "r1m", ["XO", "XI"], 89.0, 51.6, 0)
add("C72", "c100n", ["+3V3", "GND"], 94.2, 57.4, 0)
add("C73", "c10u", ["+3V3", "GND"], 94.4, 49.6, 0)
add("C76", "c100n", ["+3V3A", "GND"], 96.8, 60.2, 0)
add("C75", "c10n", ["CORE", "GND"], 96.8, 61.9, 0)
add("C74", "c4u7s", ["TOCAP", "GND"], 96.8, 63.6, 0)
add("C77", "c100n", ["+3V3A", "GND"], 96.8, 65.3, 0)
add("C78", "c100n", ["+3V3A", "GND"], 96.8, 67.0, 0)
add("C85", "c10u", ["+3V3A", "GND"], 97.0, 69.2, 0)
add("L3", "bead", ["+3V3A", "+3V3"], 97.0, 71.4, 0)
add("C79", "c100s", ["+3V3A", "GND"], 87.75, 69.8, 270)
add("C80", "c100s", ["+3V3A", "GND"], 89.75, 69.8, 270)
add("R61", "r12k4", ["EXRES", "GND"], 92.4, 70.4, 270)
add("R66", "r10", ["+3V3A", "TCT"], 80.4, 73.8, 270)
add("C84", "c22n", ["TCT", "GND"], 82.0, 73.8, 90)
add("R62", "r49", ["+3V3A", "TD+"], 86.7, 73.8, 270)
add("R63", "r49", ["+3V3A", "TD-"], 84.0, 73.8, 270)
add("C81", "c6n8", ["RXP", "RD+"], 91.2, 73.8, 270)
add("C82", "c6n8", ["RXN", "RD-"], 89.7, 73.8, 270)
add("R64", "r49", ["RXP", "RCT"], 92.7, 73.8, 270)
add("R65", "r49", ["RXN", "RCT"], 88.2, 73.8, 270)
add("C83", "c10n", ["RCT", "GND"], 94.2, 73.8, 270)
add("R67", "r330", ["LINK", "LINKLED"], 97.0, 73.4, 0)
add("R68", "r330", ["ACT", "ACTLED"], 97.0, 75.2, 0)
add("C86", "c1n", ["SHIELD", "GND"], 101.6, 76.8, 90)
add("R69", "r1m", ["SHIELD", "GND"], 104.0, 76.8, 90)

# ---------------------------------------------------------------------------------------------------------------------- the processor
CPU = {"3V3": "+3V3", "GND": "GND", "EN": "RESET", "IO0": "BOOT", "IO1": "GATE_IN", "IO2": "FED_IN", "IO3": "BAR", "IO4": "IN1", "IO15": "IN2",
       "IO5": "AMPS", "IO6": "AMPS", "IO7": "VOLTS", "IO9": "ALIVE", "IO10": "LATCH", "IO11": "DATA", "IO12": "CLOCK", "IO13": "BACK",
       "IO14": "ENABLE", "IO16": "EIGHT", "IO17": "CANTX", "IO18": "CANRX", "IO19": "USB_N", "IO20": "USB_P", "IO21": "SEL", "IO47": "STATUS",
       "IO35": "NET_MOSI", "IO36": "NET_CLOCK", "IO37": "NET_MISO", "IO38": "NET_CS", "IO39": "NUMBER1", "IO40": "NUMBER2", "IO46": "SHAFT_IN", "IO8": "NET_INT", "IO48": "NET_RESET"}
CPU_PINS = {str(i + 1): n for i, n in enumerate(
    "GND 3V3 EN IO4 IO5 IO6 IO7 IO15 IO16 IO17 IO18 IO8 IO19 IO20 IO3 IO46 IO9 IO10 IO11 IO12 IO13 IO14 IO21 IO47 IO48 IO45 IO0 "
    "IO35 IO36 IO37 IO38 IO39 IO40 IO41 IO42 RXD0 TXD0 IO2 IO1 GND GND".split())}
add("U4", "cpu", CPU, 16.4, 56.0, 90)
# Below it what belongs to its lower row of pins: the supply, the start, the measuring, and which board it is
for ref, kind, nets, x in (("C54", "c100n", ["GND", "+3V3"], 7.4), ("C53", "c10u", ["GND", "+3V3"], 9.4), ("R27", "r10k", ["+3V3", "RESET"], 11.4),
                           ("C55", "c1u", ["GND", "RESET"], 13.1), ("R38", "r4k7", ["SENSE", "AMPS"], 14.8), ("C68", "c10n", ["GND", "AMPS"], 16.5),
                           ("R37", "r1k2", ["GND", "SENSE"], 18.1), ("R39", "r100k", ["+12V", "VOLTS"], 23.7), ("R40", "r10k", ["GND", "VOLTS"], 25.4),
                           ("C69", "c100n", ["GND", "VOLTS"], 27.1), ("R41", "r10k", ["GND", "EIGHT"], 28.8)):  # R41: only on the board with 8 outputs
    add(ref, kind, nets, x, 69.2, 90)
add("D30", "clamp", ["GND", "+3V3", "AMPS"], 20.9, 69.6, 90)
add("R28", "r10k", ["+3V3", "BOOT"], 30.6, 45.6, 180)

USB = {"A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND", "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
       "A5": "CC1", "B5": "CC2", "A6": "USB_P", "B6": "USB_P", "A7": "USB_N", "B7": "USB_N"}
add("J7", "usb", USB, 15.0, 106.35, 0)
add("U5", "usbesd", {"1": "USB_P", "6": "USB_P", "3": "USB_N", "4": "USB_N", "2": "GND", "5": "VBUS"}, 15.0, 94.6, 0)
add("R30", "r5k1", ["CC1", "GND"], 11.6, 97.6, 90)
add("R31", "r5k1", ["CC2", "GND"], 18.4, 97.6, 90)
add("D29", "schottky", ["+5V", "VBUS"], 9.0, 90.4, 90)
add("SW3", "button", {"1": "RESET", "2": "GND"}, 7.6, 78.4, 0)
add("SW2", "button", {"1": "BOOT", "2": "GND"}, 16.4, 78.4, 0)

# ------------------------------------------------------------------------------- the registers, and what lets them speak to the outputs
PINS_OF_REGISTER = ("15", "1", "2", "3", "4", "5", "6", "7")
for i, (x, y, turn, cx, cy) in enumerate(((118.2, 45.8, 270, 121.9, 50.8), (158.8, 45.8, 270, 162.5, 50.8), (138.5, 55.0, 90, 134.9, 50.0),
                                          (158.8, 64.2, 90, 155.1, 59.2), (118.2, 64.2, 90, 114.5, 59.2))):
    wires = {PINS_OF_REGISTER[q]: bit_name(c, wire) for (c, wire), (chip, q) in BITS.items() if chip == i}
    wires.update({"8": "GND", "9": f"CHAIN{i + 1}", "10": "+5V", "11": "CLOCK", "12": "LATCH", "13": "SILENT", "14": "DATA" if i == 0 else f"CHAIN{i}", "16": "+5V"})
    add(f"U{21 + i}", "shift", wires, x, y, turn)
    add(f"C{61 + i}", "c100n", ["+5V", "GND"], cx, cy, 180 if i < 2 else 0)
add("U26", "watch", {"1": "GND", "2": "ALIVE", "3": "+3V3", "13": "AWAKE", "14": "TIMER1", "15": "TIMER2", "16": "+3V3", "8": "GND",
                     "9": "+3V3", "10": "GND", "11": "GND"}, 34.4, 55.4, 0)
add("R70", "r10k", ["ALIVE", "GND"], 34.4, 48.6, 0)
add("C66", "c100n", ["+3V3", "GND"], 41.4, 47.2, 0)
# 0.45 * 100k * 4.7 uF = 0.2 s. With a larger resistor what leaks through a hot D36 would count
add("R32", "r100k", ["+3V3", "TIMER2"], 41.4, 48.9, 0)
add("C67", "c4u7s", ["TIMER2", "TIMER1"], 41.4, 50.6, 0)
add("D36", "clamp", ["GND", "+3V3", "TIMER2"], 41.4, 53.4, 0)  # when the supply goes, C67 has to go empty past the chip and not through it
add("Q20", "gate", {"6": "SILENT", "2": "AWAKE", "1": "BOTH", "3": "BOTH", "5": "ENABLE", "4": "GND"}, 41.4, 56.7, 0)
add("R33", "r10k", ["+5V", "SILENT"], 41.4, 59.0, 180)
add("R34", "r10k", ["ENABLE", "GND"], 41.4, 60.8, 180)
add("R35", "r10k", ["CHAIN5", "BACK"], 34.4, 63.0, 180)
add("R36", "r20k", ["BACK", "GND"], 34.4, 64.8, 0)

ONLY_ON_EIGHT = {"R41"}
HOLES = [(5, 6), (WIDTH - 5, 6), (5, HEIGHT - 6), (WIDTH - 5, HEIGHT - 6), (WIDTH / 2, HEIGHT / 2)]  # over the posts of the box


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
