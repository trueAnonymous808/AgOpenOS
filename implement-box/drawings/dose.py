"""Draws what is joined where when the box holds the dose: python dose.py -> dose.en.svg, dose.hu.svg"""
import pathlib
from xml.sax.saxutils import escape

WORDS = {
    "en": dict(title="The box holds the dose: what goes where", tank=("Tank",), pump=("Pump",), regulator=("Regulating valve", "with its motor"), back="what is too much goes back", sensor=("Pressure sensor", "4 to 20 mA"),
               valves="Valves of the sections", nozzles="Nozzles", box="Our board", example="An example with four sections. Which two numbers the motor gets stands on page 5.", second="The second wire of every valve goes to a GND beside its number.",
               water="liquid", motor="motor", ground="GND"),
    "hu": dict(title="A doboz tartja a dózist: mi hova megy", tank=("Tartály",), pump=("Szivattyú",), regulator=("Szabályzószelep", "a motorjával"), back="ami sok, visszafolyik", sensor=("Nyomásmérő", "4–20 mA"),
               valves="Szakaszszelepek", nozzles="Fúvókák", box="A saját panelünk", example="Példa négy szakasszal. Hogy a motor melyik két számra megy, az 5. lapon látod.", second="Minden szakaszszelep másik vezetéke a száma melletti GND-re megy.",
               water="folyadék", motor="motor", ground="GND"),
}
RED, BLACK, GREEN, BLUE, GREY, ORANGE = "#d23b2f", "#23272b", "#2e9e4f", "#2f6fd0", "#7b858f", "#c76a00"


def draw(w):
    out = []

    def text(x, y, s, size=17, anchor="middle", colour=BLACK, weight=400):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{colour}" font-weight="{weight}">{escape(s)}</text>')

    def wire(colour, *points, width=4):
        out.append(f'<polyline points="{" ".join(f"{x},{y}" for x, y in points)}" fill="none" stroke="{colour}" stroke-width="{width}" stroke-linejoin="round"/>')

    def pipe(*points):
        wire("#9cc3f5", *points, width=16)

    def box(x, y, width, height, words, fill="#ffffff", stroke=BLACK):
        out.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/>')
        for i, s in enumerate(words):
            text(x + width / 2, y + height / 2 + 6 + 21 * (i - (len(words) - 1) / 2), s, 16, weight=600)

    def pin(x, name, colour):
        out.append(f'<rect x="{x - 15}" y="540" width="30" height="24" rx="3" fill="{colour}"/>')
        text(x, 558, name, 15, colour="#ffffff", weight=700)

    text(40, 48, w["title"], 28, "start", weight=700)
    # The way of the liquid
    pipe((150, 190), (1120, 190))
    pipe((330, 190), (330, 330), (110, 330), (110, 230))
    for i in range(4):
        x = 800 + 100 * i
        pipe((x, 190), (x, 330))
        for d in (-26, 0, 26):
            wire(BLUE, (x + d, 352), (x + d - 9, 378), width=2), wire(BLUE, (x + d, 352), (x + d + 9, 378), width=2)
        out.append(f'<rect x="{x - 42}" y="330" width="84" height="18" rx="4" fill="{GREY}"/>')
    box(50, 140, 120, 100, w["tank"], "#e8f0fc", BLUE)
    box(200, 155, 105, 70, w["pump"], "#e8f0fc", BLUE)
    box(235, 236, 200, 64, w["regulator"], "#fff7e0", ORANGE)
    text(210, 362, w["back"], 15, "middle", BLUE)
    out.append(f'<circle cx="640" cy="190" r="30" fill="#e9f7ed" stroke="{GREEN}" stroke-width="2.5"/>')
    wire(GREEN, (640, 190), (654, 172), width=4)
    text(640, 122, w["sensor"][0], 16, weight=600), text(640, 143, w["sensor"][1], 15)
    for i in range(4):
        x = 800 + 100 * i
        out.append(f'<rect x="{x - 22}" y="228" width="44" height="44" rx="6" fill="#ffffff" stroke="{BLACK}" stroke-width="2.5"/>')
        text(x, 257, str(i + 1), 18, weight=700)
    text(950, 160, w["valves"], 16, weight=600), text(742, 372, w["nozzles"], 15, "end", BLUE)
    # The wires
    wire(ORANGE, (385, 300), (385, 540)), wire(ORANGE, (425, 300), (425, 540))
    wire(RED, (625, 216), (625, 540)), wire(GREEN, (655, 216), (655, 440), (690, 440), (690, 540))
    for i in range(4):
        x = 800 + 100 * i
        wire(BLACK, (x + 22, 250), (x + 52, 250), (x + 52, 440 + 14 * i), (852 + 62 * i, 440 + 14 * i), (852 + 62 * i, 540))
    out.append(f'<rect x="340" y="528" width="800" height="100" rx="12" fill="#1d2023"/>')
    for x, name in ((385, "5"), (425, "6")):
        pin(x, name, ORANGE)
    for x, name, colour in ((625, "+", RED), (690, "\u2212", GREEN)):
        pin(x, name, colour)
    for i in range(4):
        pin(852 + 62 * i, str(i + 1), GREY)
    text(405, 588, "VALVES", 15, colour="#ffffff", weight=600)
    text(612, 588, "12V OUT", 15, colour="#ffffff", weight=600), text(703, 588, "PRESSURE", 15, colour="#ffffff", weight=600)
    text(945, 588, "VALVES", 15, colour="#ffffff", weight=600)
    text(740, 616, w["box"], 16, colour="#ffffff")
    text(40, 660, w["example"], 16, "start", GREY), text(40, 684, w["second"], 16, "start", GREY)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 705" font-family="Segoe UI, Noto Sans, Arial, sans-serif"><rect width="1200" height="705" fill="#ffffff"/>\n' + "\n".join(out) + "\n</svg>\n"


if __name__ == "__main__":
    for language, words in WORDS.items():
        pathlib.Path(__file__).with_name(f"dose.{language}.svg").write_text(draw(words), "utf-8", newline="\n")
