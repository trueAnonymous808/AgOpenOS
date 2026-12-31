"""Draws the three ways from the tablet to the box: python ways.py -> ways.en.svg, ways.hu.svg"""
import pathlib
from xml.sax.saxutils import escape

WORDS = {
    "en": dict(title="Three ways from the tablet to the box", cab="In the cab", back="At the back of the tractor", implement="On the implement", tablet="Tablet", box="The box",
               one="1  With an ISOBUS plug, like a factory implement", two="2  With a network cable", three="3  With a CAN adapter and a cable of your own",
               adapter=("CAN adapter", "120 ohm on"), later=("later: CAN2 of the AiO", "in its place"), socket=("ISOBUS", "socket"), plug=("ISOBUS", "plug"), switch=("Network", "switch"),
               pair="twisted pair: CAN H and CAN L", lan="network cable, up to 100 m", battery="12 V", fuse="fuse 20 A", power="12 V and ground, 4 mm² or thicker"),
    "hu": dict(title="Három út a táblagéptől a dobozig", cab="A fülkében", back="A traktor hátulján", implement="A munkagépen", tablet="Táblagép", box="A doboz",
               one="1.  ISOBUS-dugóval, mint egy gyári gép", two="2.  Hálózati kábellel", three="3.  CAN-átalakítóval és saját kábellel",
               adapter=("CAN-átalakító", "120 ohm bekapcsolva"), later=("később: az AiO CAN2-je", "ennek a helyén"), socket=("ISOBUS-", "aljzat"), plug=("ISOBUS-", "dugó"), switch=("Hálózati", "elosztó"),
               pair="sodrott érpár: CAN H és CAN L", lan="hálózati kábel, legfeljebb 100 m", battery="12 V", fuse="biztosíték 20 A", power="12 V és test, legalább 4 mm²"),
}
RED, BLACK, GREEN, BLUE, GREY = "#d23b2f", "#23272b", "#2e9e4f", "#2f6fd0", "#7b858f"


def draw(w):
    out = []

    def text(x, y, s, size=17, anchor="middle", colour=BLACK, weight=400):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{colour}" font-weight="{weight}">{escape(s)}</text>')

    def wire(colour, *points, width=5, dash=""):
        out.append(f'<polyline points="{" ".join(f"{x},{y}" for x, y in points)}" fill="none" stroke="{colour}" stroke-width="{width}" stroke-linejoin="round"{f""" stroke-dasharray="{dash}" """ if dash else ""}/>')

    def box(x, y, width, height, words, fill="#ffffff", stroke=BLACK, dash=""):
        out.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2.5"{f""" stroke-dasharray="{dash}" """ if dash else ""}/>')
        for i, s in enumerate(words):
            text(x + width / 2, y + height / 2 + 6 + 21 * (i - (len(words) - 1) / 2), s, 16, colour=stroke if dash else BLACK, weight=600)

    text(40, 48, w["title"], 28, "start", weight=700)
    for x, width, name in ((40, 420, "cab"), (480, 270, "back"), (770, 390, "implement")):
        out.append(f'<rect x="{x}" y="70" width="{width}" height="770" rx="14" fill="#f3f5f7"/>')
        text(x + width / 2, 98, w[name], 18, colour=GREY, weight=600)
    for y, name in ((140, "one"), (420, "two"), (640, "three")):
        text(60, y, w[name], 20, "start", weight=700)

    def power(y, start, below=32):
        """From the battery over the fuse, along below everything else"""
        box(start, y - 19, 76, 38, [w["battery"]], "#fdecea", RED)
        out.append(f'<rect x="{start + 100}" y="{y - 11}" width="46" height="22" rx="4" fill="#ffffff" stroke="{RED}" stroke-width="2.5"/>')
        wire(RED, (start + 76, y), (start + 100, y))
        text(start + 123, y + below, w["fuse"], 15)
        return start + 146

    # 1: the plug
    box(60, 180, 110, 80, [w["tablet"]], "#e8f0fc", BLUE)
    box(230, 180, 200, 80, w["adapter"])
    box(230, 285, 200, 62, w["later"], "#f3f5f7", GREY, "7 6")
    wire(BLUE, (170, 220), (230, 220))
    box(610, 180, 110, 150, w["socket"], "#fff7e0")
    wire(GREEN, (430, 220), (610, 220))
    text(520, 208, "CAN", 15, colour=GREEN, weight=600)
    wire(RED, (power(305, 455, 52), 305), (610, 305))
    box(790, 180, 100, 150, w["plug"], "#fff7e0")
    wire(BLACK, (720, 255), (790, 255), width=16)
    box(990, 180, 150, 150, [w["box"]], "#e9f7ed", GREEN)
    wire(GREEN, (890, 220), (990, 220))
    wire(RED, (890, 305), (990, 305))

    # 2: the network cable
    box(60, 460, 110, 80, [w["tablet"]], "#e8f0fc", BLUE)
    box(230, 460, 120, 80, w["switch"])
    wire(BLUE, (170, 500), (230, 500))
    box(990, 450, 150, 120, [w["box"]], "#e9f7ed", GREEN)
    wire(BLUE, (350, 485), (990, 485))
    text(670, 474, w["lan"], 16, colour=BLUE, weight=600)
    wire(RED, (power(545, 500), 545), (990, 545))
    text(820, 533, w["power"], 15, colour=RED)

    # 3: the adapter
    box(60, 680, 110, 80, [w["tablet"]], "#e8f0fc", BLUE)
    box(230, 680, 200, 80, w["adapter"])
    wire(BLUE, (170, 720), (230, 720))
    box(990, 670, 150, 120, [w["box"]], "#e9f7ed", GREEN)
    wire(GREEN, (430, 705), (990, 705))
    text(710, 694, w["pair"], 16, colour=GREEN, weight=600)
    wire(RED, (power(765, 500), 765), (990, 765))
    text(820, 753, w["power"], 15, colour=RED)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 860" font-family="Segoe UI, Noto Sans, Arial, sans-serif"><rect width="1200" height="860" fill="#ffffff"/>\n' + "\n".join(out) + "\n</svg>\n"


if __name__ == "__main__":
    for language, words in WORDS.items():
        pathlib.Path(__file__).with_name(f"ways.{language}.svg").write_text(draw(words), "utf-8", newline="\n")
