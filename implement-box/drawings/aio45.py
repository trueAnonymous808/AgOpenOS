"""Draws the 23 contacts of the AiO 4.5's plug: python aio45.py -> aio45.en.svg, aio45.hu.svg

Read from the maker's own circuit and board (AiO v4.5 Std, 2024-03-27): https://github.com/AgOpenGPS-Official/Boards"""
import pathlib
from xml.sax.saxutils import escape

RED, BLACK, GREEN, BLUE, ORANGE, PURPLE, GREY = "#c92a1e", "#23272b", "#1f8a43", "#1f63c4", "#c2570c", "#7a3fb0", "#7b858f"
# contact: its kind, and what stands beside it in the plug
PINS = {1: (BLUE, "5V"), 2: (BLUE, "WAS H"), 3: (BLUE, "WAS L"), 4: (BLACK, "GND"), 5: (ORANGE, "LEFT"), 6: (ORANGE, "RIGHT"), 7: (ORANGE, "LOCK"), 8: (PURPLE, "STEER"),
        9: (PURPLE, "WORK"), 10: (PURPLE, "REM"), 11: (GREY, "A12"), 12: (GREY, "A13"), 13: (GREY, "A14"), 14: (PURPLE, "SPD+"), 15: (PURPLE, "SPD\u2212"),
        16: (GREEN, "CAN H"), 17: (GREEN, "CAN L"), 18: (RED, "CYTRON"), 19: (None, ""), 20: (RED, "12V OUT"), 21: (BLACK, "GND"), 22: (RED, "12V IN"), 23: (BLACK, "GND")}
WORDS = {
    "en": dict(title="The plug of the AiO 4.5", sub="AMPSEAL, 23 contacts",
               view=("This is how it looks when you look into the socket of the board, the parts of the board on top.",
                     "The plug on the cable looks the same from the side of its wires."),
               kinds=((RED, "12 V"), (BLACK, "ground"), (GREEN, "CAN"), (ORANGE, "motor, valve"), (BLUE, "angle sensor"), (PURPLE, "switches, speed"), (GREY, "spare")),
               pins={1: "5 V for the steering angle sensor", 2: "signal of the steering angle sensor", 3: "its second signal, only with a differential sensor", 4: "ground, for the steering angle sensor",
                     5: "steering motor or valve; not used with a Keya", 6: "steering motor or valve; not used with a Keya", 7: "12 V out while it steers: lock valve", 8: "switch for steering, joins it to ground",
                     9: "work switch, joins it to ground", 10: "remote switch or pressure sensor, a jumper decides", 11: "spare input, at most 3.3 V, only with its jumper",
                     12: "spare input, at most 3.3 V, only with its jumper", 13: "spare input, at most 3.3 V, only with its jumper", 14: "speed pulses out, +", 15: "speed pulses out, \u2212",
                     16: "CAN bus, for the Keya motor", 17: "CAN bus, for the Keya motor", 18: "12 V in for the Cytron motor driver", 19: "joined to nothing", 20: "12 V out, from the board",
                     21: "ground", 22: "12 V in: the supply of the board", 23: "ground of the supply"},
               names={8: "STEER SW", 9: "WORK SW", 10: "PRES / REM", 1: "5V WAS", 14: "SPEED +", 15: "SPEED \u2212", 18: "CYTRON 12V", 20: "12V OUT", 19: "\u2013"},
               warn=("Not CAN!", "On the AiO 2.5 the second CAN bus was on 18 and 19. On the 4.5 it is not:", "a CAN wire on 18 could get 12 V."),
               last=("All grounds (4, 21, 23) are joined on the board. The colours show what a contact is for,", "not the colours of your wires. From the official circuit of the AiO 4.5; compare it with your board.")),
    "hu": dict(title="Az AiO 4.5 csatlakozója", sub="AMPSEAL, 23 érintkező",
               view=("Így látod, ha a panel aljzatába nézel, és a panelen az alkatrészek felül vannak.",
                     "A kábelen lévő dugó a vezetékek felőli oldaláról ugyanilyen."),
               kinds=((RED, "12 V"), (BLACK, "test"), (GREEN, "CAN"), (ORANGE, "motor, szelep"), (BLUE, "szögérzékelő"), (PURPLE, "kapcsoló, sebesség"), (GREY, "tartalék")),
               pins={1: "5 V a kormányszög-érzékelőnek", 2: "a kormányszög-érzékelő jele", 3: "a második jele, csak differenciális érzékelőnél", 4: "test a kormányszög-érzékelőnek",
                     5: "kormánymotor vagy szelep; Keyánál nem kell", 6: "kormánymotor vagy szelep; Keyánál nem kell", 7: "12 V kimenet, amíg kormányoz: zárszelep", 8: "kormányzás kapcsolója, testre zár",
                     9: "munkakapcsoló, testre zár", 10: "távkapcsoló vagy nyomásérzékelő, átkötő választ", 11: "tartalék bemenet, legfeljebb 3,3 V, átkötővel",
                     12: "tartalék bemenet, legfeljebb 3,3 V, átkötővel", 13: "tartalék bemenet, legfeljebb 3,3 V, átkötővel", 14: "sebességjel kimenet, +", 15: "sebességjel kimenet, \u2212",
                     16: "CAN, a Keya motorhoz", 17: "CAN, a Keya motorhoz", 18: "12 V bemenet a Cytron motorvezérlőnek", 19: "nincs bekötve", 20: "12 V kimenet a panelről",
                     21: "test", 22: "12 V bemenet: a panel tápja", 23: "a táp teste"},
               names={8: "STEER SW", 9: "WORK SW", 10: "PRES / REM", 1: "5V WAS", 14: "SPEED +", 15: "SPEED \u2212", 18: "CYTRON 12V", 20: "12V OUT", 19: "\u2013"},
               warn=("Nem CAN!", "Az AiO 2.5-ön a 18-as és a 19-es volt a második CAN. A 4.5-ösön nem az:", "a 18-asra kötött CAN-vezeték 12 V-ot kaphat."),
               last=("A testek (4, 21, 23) a panelen össze vannak kötve. A színek azt mutatják, mire való az érintkező,", "nem a vezetékeid színét. Az AiO 4.5 hivatalos kapcsolási rajzából; vesd össze a saját paneleddel.")),
}


def draw(w):
    out = []

    def text(x, y, s, size=24, anchor="start", colour=BLACK, weight=400):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{colour}" font-weight="{weight}">{escape(s)}</text>')

    def contact(x, y, n, r):
        colour = PINS[n][0]
        out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{colour or "#ffffff"}"' + ("/>" if colour else f' stroke="{GREY}" stroke-width="2.5" stroke-dasharray="5 4"/>'))
        text(x, y + r * 0.38, str(n), round(r * 1.05), "middle", "#ffffff" if colour else GREY, 700)

    text(50, 72, w["title"], 46, weight=700)
    text(50, 112, w["sub"], 26, colour=GREY)

    # The plug: contacts 4 mm apart, those of the middle row between the others
    out.append('<rect x="50" y="145" width="980" height="430" rx="60" fill="#e9ecef" stroke="#23272b" stroke-width="4"/>')
    out.append('<rect x="86" y="181" width="908" height="358" rx="40" fill="#ffffff" stroke="#23272b" stroke-width="3"/>')
    for n, (_, name) in PINS.items():
        row = 0 if n < 9 else 1 if n < 16 else 2
        x, y = 156 + 109.7 * (n - (1, 9, 16)[row]) + (54.8 if row == 1 else 0), 232 + 112 * row
        contact(x, y, n, 28)
        text(x, y + 51, name, 19, "middle", PINS[n][0] or GREY, 700)
    for i, line in enumerate(w["view"]):
        text(540, 612 + 28 * i, line, 21, "middle", GREY)

    x = 50
    for colour, name in w["kinds"]:
        out.append(f'<circle cx="{x + 11}" cy="686" r="11" fill="{colour}"/>')
        text(x + 30, 693, name, 21)
        x += 56 + 10 * len(name)

    y, step = 722, 56
    for n in PINS:
        if n % 2:
            out.append(f'<rect x="40" y="{y}" width="1000" height="{step}" fill="#f3f5f7"/>')
        middle = y + step / 2
        contact(78, middle, n, 22)
        text(122, middle + 9, w["names"].get(n, PINS[n][1]), 25, weight=700, colour=PINS[n][0] or GREY)
        text(322, middle + 9, w["pins"][n], 25)
        if n == 18:
            text(1024, middle + 9, w["warn"][0], 25, "end", RED, 700)
        y += step
    y += 22
    out.append(f'<rect x="40" y="{y}" width="1000" height="92" rx="12" fill="#fdecea" stroke="{RED}" stroke-width="2.5"/>')
    text(62, y + 39, w["warn"][1], 24, weight=600), text(62, y + 71, w["warn"][2], 24, weight=600)
    for i, line in enumerate(w["last"]):
        text(50, y + 128 + 27 * i, line, 20, colour=GREY)
    height = y + 180
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 {height}" width="1080" height="{height}" font-family="Segoe UI, Roboto, Helvetica, Arial, sans-serif">'
            f'<rect width="1080" height="{height}" fill="#ffffff"/>' + "\n".join(out) + "</svg>\n")


if __name__ == "__main__":
    for language, words in WORDS.items():
        pathlib.Path(__file__).with_name(f"aio45.{language}.svg").write_text(draw(words), "utf-8", newline="\n")
