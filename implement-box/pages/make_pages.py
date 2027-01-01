"""Builds the pages of the box for a terminal (ISO 11783-6), a pool for each language.

    python pages/make_pages.py <template/tools of AgIsoImplementBase> <pages.hpp> [<folder for .iop files>]

The texts are in pages/texts.json: {language: {key: text}}. Everything that a page shows is in the pool, so the box sends numbers
only and needs no language itself. The keys have pictures and no words.
"""
import json
import math
import pathlib
import re
import sys
import unicodedata
import zlib

sys.path.insert(0, sys.argv[1])
import vt_pool as vt  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
FIELDS = {name: tuple(map(int, limits)) for name, *limits in
          re.findall(r"^FIELD\((\w+), (-?\d+), (-?\d+), (-?\d+)\)", (HERE.parent / "src/settings.def").read_text("utf-8"), re.M)}
KINDS = ("sprayer", "spreader", "seeder", "slurry", "other")
STATES = ("off", "working", "lifted", "stopped", "no_speed", "set_up", "no_relays")
HOLDERS = ("by_driver", "by_pressure", "by_shaft", "by_gate")       # as Holds in src/settings.hpp
CHOICES = ("as_terminal", "no", "yes", "mounted", "trailed", "one_relay", "motor", "switch_none", "switch_closed", "switch_open", *HOLDERS, "gives_same", "gives_less")
NOTES = ("unsaved", "relays", "not_kept", "no_sensor", "no_gate_sensor", "no_shaft")
FAULTS = ("no_current", "short", "stays_on",       # what is wrong with the valves that have the sign !
          "faster", "slower", "not_reached", "backwards", "regulator_wire",       # and with the dose
          "not_weighed", "shaft_stands", "shaft_slow", "gate_not_reached", "gate_backwards", "gate_wire")
SECTIONS = FIELDS["Sections"][1]

# The objects that the box speaks of. Where there is one for each section, or for each text, the first one stands here.
MAIN, MACHINE, WIDTHS, VALVES, DOSE, TEST, WEIGH = range(1000, 1007)      # the last one only if the box doses grains
MAIN_KEYS, SETUP_KEYS = 2000, 2001
SOFT_KEY = 5000
KIND, STATE, MODE, NOTE, LOWERED, FAULT = range(6000, 6006)    # pointers: a number tells them which text to show
SPEED, LITRES, PRESSURE, MORE_OUTPUT, LESS_OUTPUT, SLOWEST, FASTEST, ROOM = range(6010, 6018)
KILOS, TURNS, OPENED, GATE_V, GAVE, GAVE_PART = range(6020, 6026)
REGULATOR_ROW, DOSE_ROW, DOSE_HIGH, DOSE_LOW = range(6320, 6324)       # the dose stands under the sections, and those have one line or two
KILO_ROW, HOW, BY_TURNS, BY_OPENING, GATE_ROW, WEIGH_DOT, WEIGH_SIGN, WEIGH_GO, WEIGH_STOP, WEIGH_SHAFT, WEIGH_GATE = range(6324, 6335)
HOLDS_ROWS = 6340       # what there is to set for each of HOLDERS
SECTION, SECTION_ROW, TEST_ROW, WIDTH_ROW = 6100, 6200, 6300, 6400     # a pointer; what is hidden when there is no such section
SECTION_BUTTON, TEST_BUTTON = 6500, 6600
FIELD, TEXT = 7000, 8000
SHUT, OPEN, SWITCHED_OFF, FAULTY, OPEN_GRAINS, OPEN_OTHER = range(9000, 9006)
ROOM_MOST = 100                     # the strip for the speed: 0 is the slowest for this dose, this is the fastest
WEIGH_BUTTON = 6620
KEY_SECTION, KEY_TEST, KEY_WEIGH = 11, 41, 60      # the numbers that their buttons send. After the sections to be tried: less pressure, more pressure

# The colours. All are in the palette that every terminal has. White carries the words, because the sun shines on it; colour says how things stand
INK, WORKS, RESTS, WAITS, WRONG = vt.rgb(0, 1, 1), vt.rgb(0, 2, 1), vt.rgb(2, 2, 2), vt.rgb(3, 2, 0), vt.rgb(4, 0, 0)
LIQUID, LIQUID_EDGE, STEEL, LINE, WARNS = vt.rgb(2, 4, 5), vt.rgb(0, 2, 4), vt.rgb(3, 3, 3), vt.rgb(4, 4, 4), vt.rgb(5, 5, 2)
GROUND_OF = {"working": WORKS, "off": RESTS, "lifted": WAITS, "no_speed": WAITS, "set_up": WAITS, "stopped": WRONG, "no_relays": WRONG}


SIZES = ((vt.F16x24, 16, 24), (vt.F12x16, 12, 16), (vt.F8x12, 8, 12))


def largest(text, w, h, most=vt.F16x24):
    """The largest letters with which a text fits into its place, broken between its words as a terminal does it: some of them want room
    for the space at the end of a line, too."""
    def broad(word):        # in letters; those of Chinese and Japanese are about as broad as high
        return sum(1.5 if unicodedata.east_asian_width(c) in "WF" else 1 for c in word)
    words = [broad(word) for word in text.split(" ")]

    def fits(room, rows, space):
        line, lines = 0, 1
        for i, word in enumerate(words):
            if line and line + 1 + word + (space if i < len(words) - 1 else 0) > room:
                line, lines = 0, lines + 1
            line += word + (1 if line else 0)
            if line > room:
                return False
        return lines <= rows
    for size, across, down in SIZES:
        if size <= most and all(fits(w // across, h // down, space) for space in (0, 1)):
            return size
    raise ValueError(f"does not fit into {w} x {h}: {text}")


class Pool(vt.Pool):
    wide = False        # letters that ISO 8859-1 does not have: only a terminal of version 4 or later knows them

    def text(self, w, h, text, size=vt.F12x16, just=vt.LEFT | vt.MIDDLE, colour=vt.BLACK, object_id=None):
        try:
            data = text.encode("iso-8859-1")
        except UnicodeEncodeError:
            data, self.wide = b"\xff\xfe" + text.encode("utf-16-le"), True
        font = self.font(colour, size)
        see_through_and_wrap = 3
        return self.add(object_id or self.auto(),
                        vt.u8(11) + vt.u16(w) + vt.u16(h) + vt.u8(vt.WHITE) + vt.u16(font) + vt.u8(see_through_and_wrap)
                        + vt.u16(vt.NONE) + vt.u8(just) + vt.u16(len(data)) + data + vt.u8(0), refs=[font])

    def size(self, object_id):
        body = self.objects[object_id][2:]
        if body[0] == 27:       # a pointer is as large as what it points at
            return self.size(int.from_bytes(body[1:3], "little"))
        at = 3 if body[0] == 14 else 1       # a rectangle names its line first
        return int.from_bytes(body[at:at + 2], "little"), int.from_bytes(body[at + 2:at + 4], "little")

    def pointer(self, object_id, value):
        return self.add(object_id, vt.u8(27) + vt.u16(value), refs=[value])       # the one object here without a number of macros

    def button(self, object_id, w, h, code, items, bg=vt.SILVER):
        """What is in it is placed on its face: the terminal keeps 4 dots on every side for the edge."""
        for item, x, y in items:
            across, down = self.size(item)
            if x < 0 or y < 0 or x + across > w - 8 or y + down > h - 8:
                raise ValueError(f"object {item}, {across} x {down} at {x}, {y}, is cut off by the edge of a button of {w} x {h}")
        return self.add(object_id, vt.u8(6) + vt.u16(w) + vt.u16(h) + vt.u8(bg) + vt.u8(vt.BLACK) + vt.u8(code) + vt.u8(0)
                        + vt.u8(len(items)) + vt.u8(0) + vt.children(items), refs=[i for i, _, _ in items])

    def row(self, object_id, w, h, items, hidden=True):
        """A container with a number of ours. It is hidden until the box shows it: nobody sees a section that is not there."""
        return self.add(object_id, vt.u8(3) + vt.u16(w) + vt.u16(h) + vt.u8(1 if hidden else 0) + vt.u8(len(items)) + vt.u8(0) + vt.children(items),
                        refs=[i for i, _, _ in items])


def arc(cx, cy, rx, ry, begin, end, steps):
    """Points of an ellipse, clockwise as one sees it. 0 is on the right, 90 at the bottom."""
    angles = [math.radians(begin + (end - begin) * i / steps) for i in range(steps + 1)]
    return [(round(cx + rx * math.cos(a)), round(cy + ry * math.sin(a))) for a in angles]


# What stands on the throttle of every tractor
TORTOISE = [(0, 21), (4, 19), *arc(18, 20, 14, 16, 180, 360, 10), (33, 15), *arc(37, 12, 4, 5, 200, 430, 6), (33, 20), (31, 22), (31, 27), (24, 27), (23, 23), (13, 23), (12, 27),
            (5, 27), (5, 23)]
HARE = [(0, 11), (3, 9), (7, 10), (15, 6), (25, 7), (31, 9), (33, 7), (23, 1), (26, 0), (37, 5), (42, 8), (43, 11), (38, 13), (35, 16), (41, 21), (43, 25), (38, 25), (31, 20), (23, 18), (14, 19), (8, 25),
        (1, 27), (1, 24), (6, 20), (4, 14)]


def pages(language, languages, keys):
    p, texts = Pool(), languages[language]

    def text(key):
        return TEXT + keys.index(key)

    def block(w, h, colour, items, line=None, object_id=None):
        """Words and signs on a ground of their own."""
        inside = [(p.rect(w, h, colour, line), 0, 0), *items]
        return p.row(object_id, w, h, inside, hidden=False) if object_id else p.container(w, h, inside)

    # How things stand: a band across the page, in a colour that one sees from the corner of the eye, and a sign beside the words
    def sign(points, w=36, h=36):
        return p.polygon(w, h, points, vt.WHITE, vt.WHITE)
    play, square = sign([(4, 0), (35, 18), (4, 35)]), sign([(3, 3), (32, 3), (32, 32), (3, 32)])
    up = sign([(18, 0), (35, 17), (24, 17), (24, 35), (12, 35), (12, 17), (0, 17)])
    watch = p.container(36, 36, [(sign([(18, 0), (35, 34), (0, 34)]), 0, 0), (p.rect(4, 14, WAITS), 16, 11), (p.rect(4, 4, WAITS), 16, 28)])
    cross = sign([(6, 0), (18, 12), (29, 0), (35, 6), (23, 18), (35, 29), (29, 35), (18, 23), (6, 35), (0, 29), (12, 18), (0, 6)])
    signs = {"working": play, "off": square, "lifted": up, "no_speed": watch, "set_up": watch, "stopped": cross, "no_relays": cross}
    for key in keys:
        if key in STATES:
            words = p.text(254, 52, texts[key], largest(texts[key], 254, 52), colour=vt.WHITE)
            block(480, 64, GROUND_OF[key], [(signs[key], 12, 14), (words, 60, 6)], object_id=text(key))
        elif key in KINDS or key in ("automatic", "by_hand"):
            p.text(226, 32, texts[key], largest(texts[key], 226, 32, vt.F12x16), vt.MIDDLE | (vt.LEFT if key in KINDS else vt.RIGHT), vt.WHITE, object_id=text(key))
        elif key == "name":
            pass                # below, those of all languages
        elif key in CHOICES:
            p.text(184, 36, texts[key], largest(texts[key], 184, 36, vt.F12x16), object_id=text(key))
        elif key in NOTES or key in FAULTS:
            words, h = texts[key] if key in NOTES else "! " + texts[key], 38 if key in NOTES else 52
            block(460, h, WARNS, [(p.rect(8, h, WRONG), 0, 0), (p.text(440, h - 4, words, largest(words, 440, h - 4, vt.F12x16)), 16, 2)], object_id=text(key))
        elif key == "obeys":
            p.text(430, 32, texts[key], largest(texts[key], 430, 32, vt.F12x16), colour=RESTS, object_id=text(key))
        elif key in ("test", "weigh"):
            h = 34 if key == "test" else 50
            p.text(460, h, texts[key], largest(texts[key], 460, h, vt.F12x16), object_id=text(key))
        else:
            p.text(252, 40, texts[key], largest(texts[key], 252, 40, vt.F12x16), object_id=text(key))

    # The keys: dark, so that their signs shine
    def key(number, *parts):
        p.key(SOFT_KEY + number, number, [(p.polygon(40, 40, points, colour, colour), 10, 10) for colour, points in parts], bg=INK)
    bright, arrow = vt.rgb(1, 4, 1), [(0, 14), (20, 14), (20, 2), (39, 20), (20, 38), (20, 26), (0, 26)]
    key(1, (bright, [(5, 0), (39, 20), (5, 39)]))                                       # start
    key(2, (vt.rgb(5, 1, 1), [(3, 3), (37, 3), (37, 37), (3, 37)]))                     # stop
    bars = [(vt.WHITE, [(0, y), (39, y), (39, y + 3), (0, y + 3)]) for y in (5, 18, 31)]
    knobs = [(LIQUID, [(x, y), (x + 9, y), (x + 9, y + 11), (x, y + 11)]) for x, y in ((24, 1), (6, 14), (20, 27))]
    key(3, *bars, *knobs)                                                               # the pages for setting it up
    key(4, (vt.WHITE, arrow))                                                           # the next of them
    key(5, (bright, [(0, 22), (8, 14), (16, 24), (32, 2), (39, 9), (17, 38)]))          # save
    key(6, (vt.WHITE, [(39 - x, y) for x, y in arrow]))                                 # back
    for mask, its in ((MAIN_KEYS, (1, 2, 3)), (SETUP_KEYS, (4, 5, 6))):
        p.add(mask, vt.u8(4) + vt.u8(INK) + vt.u8(len(its)) + vt.u8(0) + b"".join(vt.u16(SOFT_KEY + n) for n in its), refs=[SOFT_KEY + n for n in its])

    order = list(FIELDS)
    frame, list_frame = p.rect(114, 40, vt.WHITE, RESTS, 2), p.rect(202, 40, vt.WHITE, RESTS, 2)        # the page is white, too: without it nobody would see a field
    opens = p.polygon(16, 10, [(0, 0), (15, 0), (8, 9)], RESTS, RESTS)

    def number(name, scale=1, decimals=0):
        least, most, first = FIELDS[name]
        return p.input_number(FIELD + order.index(name), 105, 36, first - least, 0, most - least, scale, decimals, offset=least)

    # The page for work. The sections are a boom, seen from behind: a pipe, a nozzle under it, and what comes out
    def face(object_id, pipe, *under):
        nozzle = p.rect(10, 7, INK)
        p.row(object_id, 46, 46, [*under, (nozzle, 18, 8), (p.rect(46, 9, pipe), 0, 0)], hidden=False)
    fan = p.polygon(46, 31, [(18, 0), (27, 0), (45, 30), (0, 30)], LIQUID, LIQUID_EDGE)
    drops = [(p.rect(w, 2, vt.WHITE), x, y) for w, x, y in ((8, 19, 24), (16, 15, 31), (24, 11, 38))]
    no = p.polygon(20, 20, [(3, 0), (10, 7), (16, 0), (19, 3), (12, 10), (19, 16), (16, 19), (10, 12), (3, 19), (0, 16), (7, 10), (0, 3)], WRONG, WRONG)
    face(SHUT, STEEL)
    face(OPEN, vt.GREEN, (fan, 0, 15), *drops)
    grain = p.ellipse(7, 7, vt.rgb(4, 3, 1), vt.rgb(2, 1, 0))
    face(OPEN_GRAINS, vt.GREEN, *[(grain, x, y) for y, row in ((17, (15, 25)), (26, (9, 20, 31)), (35, (3, 14, 26, 37))) for x in row])
    face(OPEN_OTHER, vt.GREEN, (p.polygon(28, 26, [(9, 0), (18, 0), (18, 12), (27, 12), (14, 25), (0, 12), (9, 12)], vt.GREEN, WORKS), 9, 18))
    face(SWITCHED_OFF, WRONG, (no, 13, 21))
    p.row(FAULTY, 46, 46, [(p.polygon(46, 44, [(22, 0), (45, 43), (0, 43)], vt.YELLOW, vt.BLACK, 2), 0, 1), (p.text(16, 24, "!", vt.F16x24, vt.CENTER | vt.MIDDLE), 15, 17)], hidden=False)
    p.pointer(KIND, text("sprayer"))
    p.pointer(STATE, text("off"))
    p.pointer(MODE, text("by_hand"))
    p.pointer(FAULT, vt.NONE)
    boom = []
    for i in range(SECTIONS):
        p.pointer(SECTION + i, SHUT)
        p.button(SECTION_BUTTON + i, 56, 78, KEY_SECTION + i, [(SECTION + i, 1, 1), (p.text(46, 20, str(i + 1), just=vt.CENTER | vt.MIDDLE), 1, 49)], vt.WHITE)
        p.row(SECTION_ROW + i, 56, 78, [(SECTION_BUTTON + i, 0, 0)])
        boom.append((SECTION_ROW + i, 9 + 58 * (i % 8), 112 + 82 * (i // 8)))        # the ninth is under the first
    p.number(SPEED, 96, 40, 0, 0.1, 1, vt.WHITE, vt.F24x32)
    # If the box holds the dose: the one that the driver wants and can change here, the one that the nozzles give, and their pressure. Under
    # them the speeds between which the nozzles can give that dose, and where among them the implement goes now
    wanted = p.container(26, 26, [(p.ellipse(26, 26, vt.WHITE, INK, 3), 0, 0), (p.ellipse(10, 10, INK, INK), 8, 8)])
    given = p.polygon(20, 28, [(10, 0), (16, 11), *arc(10, 18, 9, 9, -20, 200, 8), (4, 11)], LIQUID, LIQUID_EDGE, 2)
    for name in (LITRES, PRESSURE, SLOWEST, FASTEST, ROOM, KILOS, TURNS, OPENED, GATE_V, GAVE, GAVE_PART):
        p.number_variable(name, 0)          # so the box says each of them once, wherever it stands

    def says(variable, w, h, decimals=0, size=vt.F16x24, colour=vt.BLACK, just=vt.RIGHT | vt.MIDDLE):
        return p.number(p.auto(), w, h, 0, 10.0 ** -decimals, decimals, colour, size, just, var=variable)
    strip = p.bar(p.auto(), 236, 24, 0, LIQUID_EDGE, maximum=ROOM_MOST, var=ROOM)
    speeds = [(p.polygon(42, 28, TORTOISE, INK, INK), 0, 54), (says(SLOWEST, 48, 24, 1, vt.F12x16), 46, 56), (strip, 100, 56),
              (says(FASTEST, 48, 24, 1, vt.F12x16, just=vt.LEFT | vt.MIDDLE), 342, 56), (p.polygon(44, 28, HARE, INK, INK), 396, 54)]
    p.row(DOSE_ROW, 462, 86, [
        (wanted, 0, 9), (frame, 32, 2), (number("Dose"), 34, 4), (given, 166, 8), (says(LITRES, 96, 40, size=vt.F24x32), 186, 2), (p.text(48, 36, "l/ha"), 288, 6),
        (says(PRESSURE, 64, 36, 1), 346, 4), (p.text(40, 36, "bar"), 416, 6), *speeds], hidden=False)
    # The same for seed and fertiliser: what the shaft or the gate gives, and how fast that one turns, or how far this one is open
    heap = p.container(21, 27, [(grain, x, y) for x, y in ((7, 1), (3, 10), (11, 10), (0, 19), (7, 19), (14, 19))])
    p.row(BY_TURNS, 110, 36, [(says(TURNS, 48, 36, size=vt.F12x16), 0, 0), (p.text(60, 36, "1/min"), 50, 0)], hidden=False)
    p.row(BY_OPENING, 110, 36, [(says(OPENED, 64, 36), 0, 0), (p.text(16, 36, "%"), 70, 0)], hidden=False)
    p.pointer(HOW, BY_TURNS)
    p.row(KILO_ROW, 462, 86, [
        (wanted, 0, 9), (frame, 32, 2), (number("Amount", 0.1, 1), 34, 4), (heap, 164, 8), (says(KILOS, 96, 40, 1), 186, 2), (p.text(60, 36, "kg/ha"), 288, 6),
        (HOW, 352, 4), *speeds], hidden=False)
    p.pointer(DOSE_HIGH, vt.NONE)
    p.pointer(DOSE_LOW, vt.NONE)
    p.data_mask(MAIN, MAIN_KEYS, [
        (p.rect(480, 38, INK), 0, 64), (KIND, 10, 67), (MODE, 244, 67), (STATE, 0, 0), (SPEED, 318, 12), (p.text(48, 32, "km/h", colour=vt.WHITE), 422, 16),
        *boom, (DOSE_HIGH, 9, 222), (DOSE_LOW, 9, 284), (FAULT, 10, 378),
        (p.polygon(24, 24, [(7, 0), (16, 0), (23, 7), (23, 16), (16, 23), (7, 23), (0, 16), (0, 7)], RESTS, RESTS), 10, 443), (text("obeys"), 42, 439)], bg=vt.WHITE)

    # The pages for setting it up. The terminal sends a number without its offset: 0 is the least that it may be.
    p.pointer(NOTE, vt.NONE)
    p.pointer(LOWERED, vt.NONE)

    def choice(name, *items):
        least, most, first = FIELDS[name]
        if (least, most) != (0, len(items) - 1):
            raise ValueError(f"{name}: {items}")
        return p.input_list(FIELD + order.index(name), 184, 36, first, [i if isinstance(i, int) else text(i) for i in items])

    plain = not p.wide          # an old terminal shows these pages, if only the name of no other language stands in its way
    names = []
    for code, its in languages.items():
        try:
            its["name"].encode("iso-8859-1")
            names.append(p.text(184, 36, its["name"], largest(its["name"], 184, 36, vt.F12x16)))
        except UnicodeEncodeError:
            names.append(p.text(184, 36, code if plain else its["name"], vt.F12x16))
    least, most, first = FIELDS["Language"]
    if (least, most) != (0, len(names)):
        raise ValueError(f"settings.def: {most} languages, but there are {len(names)}")
    language_list = p.input_list(FIELD + order.index("Language"), 184, 36, first, [text("as_terminal"), *names])

    kinds = [p.text(184, 36, texts[key], largest(texts[key], 184, 36, vt.F12x16)) for key in KINDS]       # the others are for the page for work
    titles = ("page_machine", "page_widths", "page_valves", "page_dose", "page_test", "page_weigh")
    p.row(WEIGH_DOT, 12, 12, [(p.rect(12, 12, STEEL), 0, 0)])

    def title(key):
        """The name of the page, and which one of them it is."""
        its = p.text(350, 36, texts[key], largest(texts[key], 350, 36, vt.F16x24), colour=vt.WHITE)
        places = [(WEIGH_DOT if other == "page_weigh" and other != key else p.rect(12, 12, vt.WHITE if other == key else STEEL), 372 + 17 * i, 14) for i, other in enumerate(titles)]
        return [(block(480, 40, INK, [(its, 10, 2), *places]), 0, 0)]

    between = p.hline(460, LINE)

    def lines(rows, pitch, top=42):
        """rows: the label, the field, its unit; None for a list."""
        items = []
        for i, (label, field, unit) in enumerate(rows):
            y = top + pitch * i + (pitch - 40) // 2
            items += [(text(label), 10, y), (list_frame if unit is None else frame, 268, y - 1), (field, 272 if unit is None else 270, y + 1)]
            items += [(opens, 450, y + 15)] if unit is None else [(p.text(70, 36, unit), 390, y + 1)] if unit else []
            items += [(between, 10, top + pitch * (i + 1))] if i < len(rows) - 1 else []
        return items

    def setup(object_id, key, rows, pitch=62, *more):
        p.data_mask(object_id, SETUP_KEYS, [*title(key), *lines(rows, pitch), *more, (NOTE, 10, 436)], bg=vt.WHITE)
    setup(MACHINE, "page_machine", [
        ("language", language_list, None),
        ("kind", choice("Kind", *kinds), None), ("sections", number("Sections"), ""),
        ("connection", choice("Trailed", "mounted", "trailed"), None),
        ("drawbar", number("Drawbar"), "cm"), ("behind", number("Behind"), "cm")])
    setup(VALVES, "page_valves", [
        ("valve", choice("Motor", "one_relay", "motor"), None), ("travel", number("Travel", 0.1, 1), "s"),
        ("main_valve", choice("MainValve", "no", "yes"), None),
        ("opens_after", number("OpensAfter", 0.1, 1), "s"), ("shuts_after", number("ShutsAfter", 0.1, 1), "s"),
        ("work_switch", choice("WorkSwitch", "switch_none", "switch_closed", "switch_open"), None)])
    # Who holds the dose, and under it what that one has to know
    shares, travel = choice("Shares", "gives_same", "gives_less"), number("RegulatorTravel", 0.1, 1)
    for i, rows in enumerate([[], [
            ("end_to_end", travel, "s"),
            ("spacing", number("NozzleSpacing"), "cm"), ("nozzle", number("NozzleGives", 0.01, 2), "l/min"), ("nozzle_at", number("NozzleAt", 0.1, 1), "bar"),
            ("least", number("PressureLeast", 0.1, 1), "bar"), ("most", number("PressureMost", 0.1, 1), "bar"), ("sensor", number("SensorRange"), "bar")], [
            ("impulses", number("Impulses"), ""), ("shaft_least", number("ShaftLeast"), "1/min"), ("shaft_most", number("ShaftMost"), "1/min"), ("shares", shares, None)], [
            ("gate_motor", travel, "s"), ("gate_shut", number("GateShut", 0.01, 2), "V"), ("gate_open", number("GateOpen", 0.01, 2), "V"),
            ("gate_shuts", choice("GateShuts", "no", "yes"), None), ("shares", shares, None)]]):
        its = [item for row in [lines(rows, 48, 0)] for item in row]
        if HOLDERS[i] == "by_gate":
            y = 48 * len(rows) + 4
            its += [(between, 10, 48 * len(rows)), (text("gate_now"), 10, y), (says(GATE_V, 105, 36, 2), 270, y + 1), (p.text(70, 36, "V"), 390, y + 1)]
        p.row(HOLDS_ROWS + i, 480, 340, its)
    setup(DOSE, "page_dose", [("regulator", choice("Regulator", *HOLDERS), None)], 48, (between, 10, 90), *[(HOLDS_ROWS + i, 0, 91) for i in range(len(HOLDERS))])
    rows = title("page_widths")
    for i in range(SECTIONS):
        p.row(WIDTH_ROW + i, 226, 40, [(p.text(34, 36, str(i + 1), vt.F16x24, vt.RIGHT | vt.MIDDLE, LIQUID_EDGE), 0, 2), (frame, 44, 0), (number(f"Width{i + 1}"), 46, 2), (p.text(50, 36, "cm"), 166, 2)])
        rows.append((WIDTH_ROW + i, 10 + 234 * (i // 8), 48 + 48 * (i % 8)))
    p.data_mask(WIDTHS, SETUP_KEYS, [*rows, (NOTE, 10, 436)], bg=vt.WHITE)
    rows = [*title("page_test"), (text("test"), 10, 46)]
    for i in range(SECTIONS):
        p.button(TEST_BUTTON + i, 54, 96, KEY_TEST + i, [(p.rect(44, 9, STEEL), 1, 4), (p.rect(10, 7, INK), 18, 12), (p.text(44, 56, str(i + 1), vt.F16x24, vt.CENTER | vt.MIDDLE), 1, 26)], vt.WHITE)
        p.row(TEST_ROW + i, 54, 96, [(TEST_BUTTON + i, 0, 0)])
        rows.append((TEST_ROW + i, 10 + 58 * (i % 8), 90 + 102 * (i // 8)))
    # The regulating valve, with the numbers of the outputs for its motor
    turns = []
    for i, (words, output) in enumerate((("-", LESS_OUTPUT), ("+", MORE_OUTPUT))):
        p.number(output, 44, 30, 0, 1, 0, size=vt.F12x16, just=vt.CENTER | vt.MIDDLE, colour=RESTS)
        p.button(TEST_BUTTON + SECTIONS + i, 90, 76, KEY_TEST + SECTIONS + i, [(p.text(80, 34, words, vt.F24x32, vt.CENTER | vt.MIDDLE), 1, 1), (output, 19, 36)], vt.WHITE)
        turns.append((TEST_BUTTON + SECTIONS + i, 258 + 102 * i, 0))
    p.row(REGULATOR_ROW, 460, 76, [(text("outputs"), 0, 0), (says(PRESSURE, 64, 36, 1), 0, 40), (p.text(40, 36, "bar"), 72, 40), *turns])
    p.row(GATE_ROW, 460, 76, [(text("gate_outputs"), 0, 0), (says(GATE_V, 64, 36, 2), 0, 40), (p.text(16, 36, "V"), 72, 40), (says(OPENED, 64, 36), 110, 40), (p.text(16, 36, "%"), 182, 40), *turns])
    p.data_mask(TEST, SETUP_KEYS, [*rows, (REGULATOR_ROW, 10, 354), (GATE_ROW, 10, 354), (text("lowered"), 10, 304), (LOWERED, 268, 306), (NOTE, 10, 436)], bg=vt.WHITE)

    # Weighing what the shaft gives with a turn, or the gate in a minute. The arrow lets it run, and it stops by itself, or when it is touched again
    p.row(WEIGH_GO, 36, 36, [(p.polygon(36, 36, [(4, 0), (35, 18), (4, 35)], WORKS, WORKS), 0, 0)], hidden=False)
    p.row(WEIGH_STOP, 36, 36, [(p.polygon(36, 36, [(3, 3), (32, 3), (32, 32), (3, 32)], WRONG, WRONG), 0, 0)], hidden=False)
    p.pointer(WEIGH_SIGN, WEIGH_GO)
    p.button(WEIGH_BUTTON, 120, 56, KEY_WEIGH, [(WEIGH_SIGN, 38, 6)], vt.WHITE)
    so_long = number("TryLong")
    p.row(WEIGH_SHAFT, 480, 340, [*lines([("turns", so_long, "")], 46, 0), (text("turns_now"), 10, 49), (says(TURNS, 105, 36), 270, 50),
                                  *lines([("turn_gives", number("TurnGives", 0.1, 1), "g")], 46, 212), *[(item, x + 10, y + 214) for item, x, y in speeds]])
    gate = [*lines([("seconds", so_long, "s"), ("try_gate", number("TryGate"), "%")], 46, 0)]
    for i in (1, 2):
        y = 216 + 44 * (i - 1)
        gate += [(frame, 10, y), (number(f"GateAt{i}", 0.1, 1), 12, y + 2), (p.text(60, 36, "% ="), 130, y + 2), (frame, 190, y), (number(f"GateGives{i}", 0.1, 1), 192, y + 2), (p.text(80, 36, "kg/min"), 312, y + 2)]
    p.row(WEIGH_GATE, 480, 340, gate)
    p.data_mask(WEIGH, SETUP_KEYS, [
        *title("page_weigh"), (text("weigh"), 10, 44), (WEIGH_SHAFT, 0, 94), (WEIGH_GATE, 0, 94), (between, 10, 187),
        (WEIGH_BUTTON, 10, 194), (p.bar(p.auto(), 220, 24, 0, WORKS, maximum=100, var=GAVE_PART), 144, 210), (says(GAVE, 90, 36, 1), 376, 204),
        *lines([("gave", number("Caught", 0.01, 2), "kg")], 46, 256), (between, 10, 304), (NOTE, 10, 424)], bg=vt.WHITE)        # what may be wrong with the shaft takes more room than elsewhere

    # What the terminal shows of the box beside others: a boom with its nozzles
    spray = p.polygon(18, 22, [(7, 0), (10, 0), (17, 21), (0, 21)], LIQUID, LIQUID_EDGE)
    p.working_set(MAIN, [(p.rect(58, 9, vt.GREEN), 1, 12), *[(spray, x, 24) for x in (1, 21, 41)], *[(p.rect(6, 5, INK), x + 6, 20) for x in (1, 21, 41)]])
    p.objects[0] = p.objects[0][:-2] + language.encode()
    return p.build(), p.wide



def main():
    languages = json.loads((HERE / "texts.json").read_text("utf-8"))
    keys = list(languages["en"])
    out = ["// Made by pages/make_pages.py", "#pragma once", "#include <cstddef>", "#include <cstdint>", "namespace box::pages", "{"]
    for name in ("MAIN MACHINE WIDTHS VALVES DOSE TEST WEIGH KIND STATE MODE NOTE LOWERED SPEED SECTION SECTION_ROW TEST_ROW WIDTH_ROW FIELD "
                 "SHUT OPEN SWITCHED_OFF FAULTY OPEN_GRAINS OPEN_OTHER FAULT LITRES PRESSURE MORE_OUTPUT LESS_OUTPUT SLOWEST FASTEST ROOM ROOM_MOST REGULATOR_ROW DOSE_ROW DOSE_HIGH DOSE_LOW "
                 "KILOS TURNS OPENED GATE_V GAVE GAVE_PART KILO_ROW HOW BY_TURNS BY_OPENING GATE_ROW WEIGH_DOT WEIGH_SIGN WEIGH_GO WEIGH_STOP WEIGH_SHAFT WEIGH_GATE HOLDS_ROWS").split():
        out.append(f"\tconstexpr std::uint16_t {name} = {globals()[name]};")
    out.append(f"\tconstexpr std::uint16_t NOTHING = {vt.NONE};")
    out.append("\tenum Key : std::uint8_t { KEY_START = 1, KEY_STOP, KEY_SETUP, KEY_NEXT, KEY_SAVE, KEY_BACK, " + f"KEY_SECTION = {KEY_SECTION}, KEY_TEST = {KEY_TEST}, KEY_WEIGH = {KEY_WEIGH} }};")
    out += [f"\tconstexpr std::uint16_t TEXT_{k.upper()} = {TEXT + i};" for i, k in enumerate(keys)]
    out.append("\tconstexpr std::uint16_t KINDS[] = { " + ", ".join(f"TEXT_{s.upper()}" for s in KINDS) + " };")
    table = []
    for code, texts in languages.items():
        if set(texts) != set(keys):
            raise ValueError(f"{code}: {set(texts) ^ set(keys)}")
        data, wide = pages(code, languages, keys)
        if len(sys.argv) > 3:
            pathlib.Path(sys.argv[3], f"{code}.iop").write_bytes(data)
        # A terminal keeps the pages under this name. It follows what is in them, so it never shows old ones.
        table.append(f'\t\t{{ "{code}", "{code}{zlib.crc32(data) & 0xFFFFF:05X}", DATA_{code}, sizeof(DATA_{code}), {str(wide).lower()} }},')
        out.append(f"\talignas(4) constexpr std::uint8_t DATA_{code}[] = {{")
        out += ["\t\t" + ",".join(map(str, data[i:i + 32])) + "," for i in range(0, len(data), 32)] + ["\t};"]
        print(code, len(data), "bytes", "(for terminals of version 4 and later)" if wide else "")
    out += ["\tstruct Pages", "\t{", "\t\tconst char *language, *version;", "\t\tconst std::uint8_t *data;", "\t\tstd::uint32_t size;",
            "\t\tbool wide; ///< Has letters that a terminal before version 4 does not know", "\t};",
            "\tconstexpr Pages PAGES[] = {", *table, "\t};", "}", ""]
    pathlib.Path(sys.argv[2]).write_text("\n".join(out), "utf-8", newline="\n")


if __name__ == "__main__":
    main()
