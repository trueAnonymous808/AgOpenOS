"""Draws how the bought board is wired: python draw.py -> bought.en.svg, bought.hu.svg. The terminals stand as they do on its case."""
import pathlib
from xml.sax.saxutils import escape

WORDS = {
    "en": dict(title="Implement box on the bought board: the wires", board="Waveshare ESP32-S3-ETH-8DI-8RO-C", plug="ISOBUS plug of the implement", bridge="4 and 5 joined in the plug",
               fuse="Fuse 15 A", lowered="Switch for “lowered”", second="Bridge on board 2 and 4", third="Bridge on board 3 and 4", empty="stays empty", program="only to load the program",
               jumper="Jumper on 120R: only on the last board of the cable", valve="Valve", diode="Diode beside every valve, its ring towards the relay", plus="+12 V over the fuse", minus="Ground",
               motor="Valves with a motor: two relays each, and no diode", opens="odd relay: opens", shuts="even relay: shuts", rest="Relays 3+4, 5+6 and 7+8 the same way",
               plain="Plain valves: one relay each (12 V: open, no current: shut)", main="The main valve comes after the last section"),
    "hu": dict(title="Munkagép-doboz a bolti panellel: a bekötés", board="Waveshare ESP32-S3-ETH-8DI-8RO-C", plug="A munkagép ISOBUS-dugója", bridge="a 4-es és az 5-ös a dugóban összekötve",
               fuse="Biztosíték 15 A", lowered="„Leeresztve” kapcsoló", second="Átkötés a 2. és a 4. panelen", third="Átkötés a 3. és a 4. panelen", empty="üresen marad", program="csak a program betöltéséhez",
               jumper="Átkötő 120R állásban: csak a kábel végén lévő panelen", valve="Szelep", diode="Dióda minden szelep mellé, a csíkja a relé felé", plus="+12 V a biztosítékon át", minus="Test",
               motor="Motoros szelepek: egyenként két relé, dióda nélkül", opens="páratlan relé: nyit", shuts="páros relé: zár", rest="A 3+4., 5+6. és 7+8. relé ugyanígy",
               plain="Egyszerű szelepek: egyenként egy relé (12 V: nyitva, áram nélkül: zárva)", main="A főszelep az utolsó szakasz után jön"),
}
RED, BLACK, YELLOW, GREEN, BLUE, GREY = "#d23b2f", "#23272b", "#d9a400", "#2e9e4f", "#2f6fd0", "#7b858f"
TOP = {name: x for name, x in zip(["G", "H", "L"], (390, 428, 466))} | {"-": 530, "+": 568} | {name: 640 + 38 * i for i, name in enumerate(["DI8", "DI7", "DI6", "DI5", "DI4", "DI3", "DI2", "DI1", "DGND", "COM"])}
Y0, Y1, PLUS, MINUS = 350, 560, 650, 860      # the case, and the two rails below it


def contact(channel, which):
    """NO, COM and NC of a relay stand like this on the case, channel 8 on the left."""
    return 384 + 102 * (8 - channel) + 32 * ("NO", "COM", "NC").index(which)


def draw(w):
    out = []
    def put(s): out.append(s)
    def text(x, y, s, size=17, anchor="middle", colour=BLACK, weight=400): put(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{colour}" font-weight="{weight}">{escape(s)}</text>')
    def wire(colour, *points, width=4, dash=""): put(f'<polyline points="{" ".join(f"{x},{y}" for x, y in points)}" fill="none" stroke="{colour}" stroke-width="{width}" stroke-linejoin="round"{f" stroke-dasharray={chr(34)}{dash}{chr(34)}" if dash else ""}/>')
    def dot(x, y, colour): put(f'<circle cx="{x}" cy="{y}" r="6" fill="{colour}"/>')
    def box(x, y, width, height, fill, stroke="none", r=10): put(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
    def screw(x, y): put(f'<rect x="{x - 14}" y="{y - 14}" width="28" height="28" rx="3" fill="#5fae6e"/><circle cx="{x}" cy="{y}" r="8" fill="#e7ebee"/><path d="M{x - 5} {y + 5}L{x + 5} {y - 5}" stroke="#7b858f" stroke-width="2"/>')
    def relay(x, y):
        put(f'<path d="M{x} {y}v-14h10M{x + 32} {y}v-4l26 -14M{x + 64} {y}v-18h-8" fill="none" stroke="#8fc3ff" stroke-width="2"/>')
    def coil(x, y, diode):
        box(x - 21, y, 42, 58, "#eef3f8", BLUE, 6)
        put(f'<path d="M{x - 21} {y + 58}L{x + 21} {y}" stroke="{BLUE}" stroke-width="2"/>')
        if diode:
            wire(GREY, (x, y - 22), (x + 40, y - 22), (x + 40, y + 80), (x, y + 80), width=2.5)
            put(f'<path d="M{x + 31} {y + 38}h18l-9 -17z" fill="{BLACK}"/><path d="M{x + 31} {y + 20}h18" stroke="{BLACK}" stroke-width="3"/>')

    text(40, 48, w["title"], 28, "start", weight=700)
    # The plug
    box(40, 84, 270, 232, "#f1f3f5", GREY)
    text(175, 112, w["plug"], 17, weight=700)
    pins = {"9  CAN L": (142, GREEN), "8  CAN H": (170, YELLOW), "2  ECU_GND": (198, BLACK), "4  ECU_PWR 12 V": (226, RED), "3  PWR 12 V": (254, RED), "1  GND": (282, BLACK)}
    for name, (y, colour) in pins.items():
        text(60, y + 6, name, 17, "start")
        dot(310, y, colour)
    text(175, 308, w["bridge"], 14, colour=GREY)
    at = {name.split()[0]: y for name, (y, _) in pins.items()}
    wire(GREEN, (310, at["9"]), (TOP["L"], at["9"]), (TOP["L"], Y0))
    wire(YELLOW, (310, at["8"]), (TOP["H"], at["8"]), (TOP["H"], Y0))
    wire(BLACK, (310, at["2"]), (TOP["-"], at["2"]), (TOP["-"], Y0))
    wire(BLACK, (TOP["G"], at["2"]), (TOP["G"], Y0))
    dot(TOP["G"], at["2"], BLACK)
    wire(RED, (310, at["4"]), (TOP["+"], at["4"]), (TOP["+"], Y0))
    # The two rails
    wire(RED, (310, at["3"]), (345, at["3"]), (345, 330), (180, 330), (180, PLUS), (contact(1, "COM"), PLUS), width=6)
    wire(BLACK, (310, at["1"]), (328, at["1"]), (328, 322), (70, 322), (70, MINUS), (contact(1, "NO"), MINUS), width=6)
    box(110, 440, 140, 60, "#fff", RED)
    text(180, 477, w["fuse"], 17, weight=700)
    text(200, PLUS - 14, w["plus"], 15, "start", RED)
    text(90, MINUS - 14, w["minus"], 15, "start")
    # The board
    box(330, Y0 - 20, 900, Y1 - Y0 + 40, "#2a2e33", r=16)
    text(985, 470, w["board"], 23, colour="#fff", weight=700)
    for name, x in TOP.items():
        screw(x, Y0)
        text(x, Y0 + 40, name, 13, colour="#fff")
    text(TOP["H"], Y0 + 62, "CAN", 14, colour="#8fc3ff", weight=700)
    text((TOP["-"] + TOP["+"]) / 2, Y0 + 62, "7~36V", 14, colour="#8fc3ff", weight=700)
    box(1062, Y0 - 14, 70, 28, "#9aa4ad", r=12)
    text(1097, Y0 + 40, "USB", 13, colour="#fff")
    text(TOP["G"] - 14, Y0 + 92, w["jumper"], 14, "start", "#ffd36b")
    # Its inputs
    for name, y, words in (("DI8", 250, w["third"]), ("DI7", 290, w["second"])):
        wire(GREY, (TOP[name], Y0 - 14), (TOP[name], y), (TOP["DGND"], y), width=3, dash="8 6")
        dot(TOP["DGND"], y, GREY)
        text(TOP["DGND"] + 16, y + 5, words, 15, "start", GREY)
    wire(BLUE, (TOP["DI1"], Y0 - 14), (TOP["DI1"], 190), (TOP["DI1"] + 2, 190))
    wire(BLUE, (TOP["DGND"], Y0 - 14), (TOP["DGND"], 190))
    dot(TOP["DI1"], 190, BLUE), dot(TOP["DGND"], 190, BLUE)
    wire(BLUE, (TOP["DI1"], 190), (TOP["DGND"] - 4, 166))
    text(TOP["DGND"] + 16, 186, w["lowered"], 17, "start", BLUE, 700)
    text(TOP["COM"] + 16, Y0 - 22, w["empty"], 13, "start", GREY)
    text(1097, Y0 + 60, w["program"], 13, colour="#c5ccd2")
    # Its relays, with plain valves
    for c in range(8, 0, -1):
        no, com, nc = (contact(c, which) for which in ("NO", "COM", "NC"))
        text(com, Y1 - 48, f"CH{c}", 16, colour="#fff", weight=700)
        relay(no, Y1 - 16)
        wire(RED, (com, Y1), (com, PLUS))
        dot(com, PLUS, RED)
        wire(BLUE, (no, Y1), (no, 735))
        coil(no, 735, True)
        wire(BLACK, (no, 793), (no, MINUS))
        dot(no, MINUS, BLACK)
        text(no - 30, 770, str(c), 17, "end", BLUE, 700)
        for x in (no, com, nc):
            screw(x, Y1)
    text(384, 900, w["plain"], 17, "start", weight=700)
    text(384, 926, w["diode"], 16, "start")
    text(384, 950, w["main"], 16, "start")
    # The other kind of valve
    box(40, 985, 1190, 262, "#f7f8fa", GREY)
    text(64, 1020, w["motor"], 19, "start", weight=700)
    x0, y = 640, 1075
    box(x0 - 40, y - 62, 400, 84, "#2a2e33", r=10)
    wire(BLUE, (x0 + 50, y), (x0 + 50, 1176), (1024, 1176))
    wire(BLUE, (x0 + 240, y), (x0 + 240, 1116), (1050, 1116), (1050, 1130))
    for i, c in enumerate((2, 1)):
        no, com, nc = (x0 + 190 * i + 50 * j for j in range(3))
        text(com, y - 36, f"CH{c}", 16, colour="#fff", weight=700)
        put(f'<path d="M{no} {y - 14}v-8h16M{com} {y - 14}v-2l40 -8M{nc} {y - 14}v-10h-12" fill="none" stroke="#8fc3ff" stroke-width="2"/>')
        wire(RED, (no, y), (no, 1140))
        wire(BLACK, (nc, y), (nc, 1212))
        dot(no, 1140, RED), dot(nc, 1212, BLACK)
        for x in (no, com, nc):
            screw(x, y)
    wire(RED, (330, 1140), (x0 + 190, 1140), width=6)
    wire(BLACK, (330, 1212), (x0 + 290, 1212), width=6)
    text(320, 1146, w["plus"], 15, "end", RED), text(320, 1218, w["minus"], 15, "end")
    put(f'<circle cx="1050" cy="1158" r="30" fill="#eef3f8" stroke="{BLUE}" stroke-width="3"/>')
    text(1050, 1166, "M", 24, colour=BLUE, weight=700)
    text(x0 + 240, y - 70, w["opens"], 15), text(x0 + 50, y - 70, w["shuts"], 15), text(64, 1050, w["rest"], 16, "start")
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1270 1270" font-family="Segoe UI, Noto Sans, Arial, sans-serif">'
            '<rect width="1270" height="1270" fill="#fff"/>' + "".join(out) + "</svg>\n")


for language, words in WORDS.items():
    (pathlib.Path(__file__).parent / f"bought.{language}.svg").write_text(draw(words), "utf-8", newline="\n")
