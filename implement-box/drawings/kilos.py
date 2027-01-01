"""Draws what is joined where when the box holds the kilograms: python kilos.py -> kilos.en.svg, kilos.hu.svg"""
import math
import pathlib
from xml.sax.saxutils import escape

WORDS = {
    "en": dict(title="The box holds the kilograms: what goes where", shaft="1. With a metering shaft: seed drill, belt spreader", gate="2. With a gate: disc spreader", goods=("seed or", "fertiliser"), fertiliser=("fertiliser",),
               sensor="sensor for the turns", motor="motor of the shaft", driver=("Motor driver", "for example Cytron MD13S"), battery=("12 V from the battery,", "with a fuse of its own"), box="Our board", slide="gate", disc="disc",
               actuator="12 V actuator with a position sensor in it", dir="GND and DIR", two="Which two numbers the motor gets stands on page 5."),
    "hu": dict(title="A doboz tartja a kilogrammot: mi hova megy", shaft="1. Adagoló tengellyel: vetőgép, szalagos szóró", gate="2. Tolózárral: tárcsás műtrágyaszóró", goods=("vetőmag vagy", "műtrágya"), fertiliser=("műtrágya",),
               sensor="fordulatjeladó", motor="a tengely motorja", driver=("Motorvezérlő", "például Cytron MD13S"), battery=("12 V az akkumulátorról,", "saját biztosítékkal"), box="A saját panelünk", slide="tolózár", disc="tárcsa",
               actuator="12 V-os mozgató, benne állásérzékelővel", dir="GND és DIR", two="Hogy a motor melyik két számra megy, az 5. lapon látod."),
}
RED, BLACK, GREEN, BLUE, GREY, ORANGE, GRAIN = "#d23b2f", "#23272b", "#2e9e4f", "#2f6fd0", "#7b858f", "#c76a00", "#f3e3bd"


def draw(w):
    out = []

    def text(x, y, s, size=17, anchor="middle", colour=BLACK, weight=400):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{colour}" font-weight="{weight}">{escape(s)}</text>')

    def wire(colour, *points, width=4):
        out.append(f'<polyline points="{" ".join(f"{x},{y}" for x, y in points)}" fill="none" stroke="{colour}" stroke-width="{width}" stroke-linejoin="round"/>')

    def shape(points, fill, stroke=BLACK):
        out.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in points)}" fill="{fill}" stroke="{stroke}" stroke-width="2.5" stroke-linejoin="round"/>')

    def circle(x, y, r, fill, stroke=BLACK):
        out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/>')

    def box(x, y, width, height, words, fill="#ffffff", stroke=BLACK):
        out.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/>')
        for i, s in enumerate(words):
            text(x + width / 2, y + height / 2 + 6 + 21 * (i - (len(words) - 1) / 2), s, 16, weight=600 if i == 0 else 400)

    def board(y, plugs):
        """plugs: their name, and for every wire its place, its name and its colour"""
        out.append(f'<rect x="300" y="{y}" width="840" height="96" rx="12" fill="#1d2023"/>')
        for title, pins in plugs:
            for x, name, colour in pins:
                out.append(f'<rect x="{x - 13}" y="{y + 10}" width="26" height="20" rx="3" fill="{colour}"/>')
                text(x, y + 48, name, 13, colour="#ffffff", weight=600)
            text((pins[0][0] + pins[-1][0]) / 2, y + 78, title, 16, colour="#ffd36b", weight=600)
        text(1040, y + 56, w["box"], 17, colour="#ffffff")

    def hopper(y, words):
        shape([(60, y), (360, y), (290, y + 110), (130, y + 110)], GRAIN)
        for i, s in enumerate(words):
            text(210, y + 48 + 22 * (i - (len(words) - 1) / 2), s, 17)

    text(40, 48, w["title"], 28, "start", weight=700)
    # --- the shaft
    text(40, 92, w["shaft"], 20, "start", weight=600)
    hopper(116, w["goods"])
    for x in (150, 190, 230, 270):
        wire(GREY, (x, 262), (x - 16, 330), width=7)
        circle(x, 246, 17, "#ffffff")
    wire(GREY, (118, 246), (470, 246), width=8)
    shape([(400 + r * math.cos(a), 246 + r * math.sin(a)) for i in range(12) for r, a in ((21, i * math.pi / 6), (29, i * math.pi / 6 + 0.13), (29, i * math.pi / 6 + 0.39), (21, i * math.pi / 6 + 0.52))], "#dfe4e8")
    circle(490, 246, 30, "#fff7e0", ORANGE), text(490, 253, "M", 20, colour=ORANGE, weight=700)
    text(490, 204, w["motor"], 15, colour=ORANGE)
    out.append(f'<rect x="388" y="282" width="24" height="44" rx="4" fill="#e9f7ed" stroke="{GREEN}" stroke-width="2.5"/>')
    text(422, 312, w["sensor"], 15, "start", GREEN)
    box(640, 128, 240, 84, w["driver"], "#fff7e0", ORANGE)
    wire(ORANGE, (640, 150), (580, 150), (580, 236), (519, 236)), wire(ORANGE, (640, 190), (600, 190), (600, 256), (519, 256))
    wire(RED, (880, 155), (1000, 155)), wire(BLACK, (880, 185), (1000, 185))
    for i, s in enumerate(w["battery"]):
        text(1010, 165 + 21 * i, s, 15, "start")
    wire(RED, (392, 326), (392, 350), (350, 350), (350, 392)), wire(GREEN, (400, 326), (400, 372), (430, 372), (430, 392))
    wire(BLACK, (408, 326), (408, 350), (510, 350), (510, 392))
    wire(BLUE, (700, 212), (700, 392)), wire(BLACK, (780, 212), (780, 392))
    text(690, 240, "PWM", 14, "end", BLUE, 600), text(790, 240, w["dir"], 14, "start", weight=600)
    board(386, (("INPUTS", ((350, "12V OUT", RED), (430, "PULSES", GREEN), (510, "GND", GREY))), ("METERING", ((700, "SHAFT", BLUE), (780, "GND", GREY)))))
    wire(GREY, (40, 516), (1160, 516), width=1)
    # --- the gate
    text(40, 556, w["gate"], 20, "start", weight=600)
    hopper(580, w["fertiliser"])
    wire(GREY, (130, 696), (196, 696), width=9), wire(ORANGE, (226, 696), (400, 696), width=9)
    for x in (202, 211, 220):
        wire("#c9a45c", (x, 704), (x, 744), width=3)
    out.append(f'<ellipse cx="210" cy="760" rx="96" ry="13" fill="#dfe4e8" stroke="{BLACK}" stroke-width="2.5"/>')
    text(210, 800, w["disc"], 15), text(330, 680, w["slide"], 15, colour=ORANGE)
    out.append(f'<rect x="400" y="676" width="210" height="40" rx="8" fill="#fff7e0" stroke="{ORANGE}" stroke-width="2.5"/>')
    circle(436, 696, 14, "#ffffff", ORANGE), text(436, 702, "M", 15, colour=ORANGE, weight=700)
    wire(GREEN, (540, 696), (590, 696), width=5), shape([(560, 680), (570, 680), (565, 692)], GREEN, GREEN)
    text(505, 660, w["actuator"], 15)
    wire(ORANGE, (426, 716), (426, 760), (390, 760), (390, 842)), wire(ORANGE, (446, 716), (446, 842))
    wire(RED, (545, 716), (545, 772), (640, 772), (640, 842)), wire(GREEN, (565, 716), (565, 752), (710, 752), (710, 842)), wire(BLACK, (585, 716), (585, 732), (780, 732), (780, 842))
    board(836, (("VALVES", ((390, "5", ORANGE), (446, "6", ORANGE))), ("METERING", ((640, "+5V", RED), (710, "GATE", GREEN), (780, "GND", GREY)))))
    text(40, 964, w["two"], 16, "start", GREY)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 985" font-family="Segoe UI, Noto Sans, Arial, sans-serif"><rect width="1200" height="985" fill="#ffffff"/>\n' + "\n".join(out) + "\n</svg>\n"


if __name__ == "__main__":
    for language, words in WORDS.items():
        pathlib.Path(__file__).with_name(f"kilos.{language}.svg").write_text(draw(words), "utf-8", newline="\n")
