"""Builds the pages of the box for a terminal (ISO 11783-6), a pool for each language.

    python pages/make_pages.py <template/tools of AgIsoImplementBase> <pages.hpp> [<folder for .iop files>]

The texts are in pages/texts.json: {language: {key: text}}. Everything that a page shows is in the pool, so the box sends numbers
only and needs no language itself. The keys have pictures and no words.
"""
import json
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
CHOICES = ("as_terminal", "no", "yes", "mounted", "trailed", "one_relay", "motor", "switch_none", "switch_closed", "switch_open")
NOTES = ("unsaved", "relays", "not_kept", "no_sensor")
FAULTS = ("no_current", "short", "stays_on",       # what is wrong with the valves that have the sign !
          "faster", "slower", "not_reached", "backwards", "regulator_wire")       # and with the dose
SECTIONS = FIELDS["Sections"][1]

# The objects that the box speaks of. Where there is one for each section, or for each text, the first one stands here.
MAIN, MACHINE, WIDTHS, VALVES, DOSE, TEST = range(1000, 1006)
MAIN_KEYS, SETUP_KEYS = 2000, 2001
SOFT_KEY = 5000
KIND, STATE, MODE, NOTE, LOWERED, FAULT = range(6000, 6006)    # pointers: a number tells them which text to show
SPEED, LITRES, PRESSURE, MORE_OUTPUT, LESS_OUTPUT = range(6010, 6015)
REGULATOR_ROW, DOSE_ROW = 6320, 6321
SECTION, SECTION_ROW, TEST_ROW, WIDTH_ROW = 6100, 6200, 6300, 6400     # a pointer; what is hidden when there is no such section
SECTION_BUTTON, TEST_BUTTON = 6500, 6600
FIELD, TEXT = 7000, 8000
SHUT, OPEN, SWITCHED_OFF, FAULTY = range(9000, 9004)
KEY_SECTION, KEY_TEST = 11, 41      # the numbers that their buttons send. After the sections to be tried: less pressure, more pressure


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


def pages(language, languages, keys):
    p, texts = Pool(), languages[language]

    def text(key):
        return TEXT + keys.index(key)
    for key in keys:
        if key in KINDS or key in STATES or key in ("automatic", "by_hand"):
            p.text(460, 36, texts[key], largest(texts[key], 460, 36), object_id=text(key))
        elif key == "name":
            pass                # below, those of all languages
        elif key in CHOICES:
            p.text(200, 36, texts[key], largest(texts[key], 200, 36, vt.F12x16), object_id=text(key))
        elif key in NOTES:
            p.text(460, 34, texts[key], largest(texts[key], 460, 34, vt.F12x16), colour=vt.ALARM_RED, object_id=text(key))
        elif key in FAULTS:
            words = "! " + texts[key]
            p.text(460, 48, words, largest(words, 460, 48, vt.F12x16), colour=vt.ALARM_RED, object_id=text(key))
        elif key in ("obeys", "test"):
            p.text(460, 34, texts[key], largest(texts[key], 460, 34, vt.F12x16), object_id=text(key))
        else:
            p.text(252, 40, texts[key], largest(texts[key], 252, 40, vt.F12x16), object_id=text(key))

    # The keys
    def key(number, points, colour):
        p.key(SOFT_KEY + number, number, [(p.polygon(40, 40, points, colour, vt.BLACK, 2), 10, 10)])
    key(1, [(4, 0), (38, 20), (4, 39)], vt.GREEN)                                       # start
    key(2, [(4, 4), (36, 4), (36, 36), (4, 36)], vt.RED)                                # stop
    p.key(SOFT_KEY + 3, 3, [(p.rect(36, 6, vt.GREY, vt.BLACK), 12, y) for y in (14, 28, 42)])       # the pages for setting it up
    key(4, [(0, 14), (20, 14), (20, 2), (39, 20), (20, 38), (20, 26), (0, 26)], vt.SILVER)          # the next of them
    key(5, [(0, 22), (8, 14), (16, 24), (32, 2), (39, 9), (17, 38)], vt.GREEN)          # save
    key(6, [(39, 14), (19, 14), (19, 2), (0, 20), (19, 38), (19, 26), (39, 26)], vt.SILVER)         # back
    p.soft_key_mask(MAIN_KEYS, [SOFT_KEY + n for n in (1, 2, 3)])
    p.soft_key_mask(SETUP_KEYS, [SOFT_KEY + n for n in (4, 5, 6)])

    order = list(FIELDS)

    def number(name, scale=1, decimals=0):
        least, most, first = FIELDS[name]
        return p.input_number(FIELD + order.index(name), 110, 36, first - least, 0, most - least, scale, decimals, offset=least)

    # The page for work
    for face, colour in ((SHUT, vt.SILVER), (OPEN, vt.LIME), (SWITCHED_OFF, vt.RED)):
        p.rect(44, 32, colour, vt.BLACK, 2, object_id=face)
    p.row(FAULTY, 44, 32, [(p.rect(44, 32, vt.YELLOW, vt.BLACK, 2), 0, 0), (p.text(40, 28, "!", vt.F16x24, vt.CENTER | vt.MIDDLE), 2, 2)], hidden=False)
    p.pointer(KIND, text("sprayer"))
    p.pointer(STATE, text("off"))
    p.pointer(MODE, text("by_hand"))
    p.pointer(FAULT, vt.NONE)
    boom = []
    for i in range(SECTIONS):
        p.pointer(SECTION + i, SHUT)
        p.button(SECTION_BUTTON + i, 54, 68, KEY_SECTION + i, [(SECTION + i, 1, 2), (p.text(44, 24, str(i + 1), just=vt.CENTER | vt.MIDDLE), 1, 35)], vt.PANEL)
        p.row(SECTION_ROW + i, 54, 68, [(SECTION_BUTTON + i, 0, 0)])
        boom.append((SECTION_ROW + i, 10 + 58 * (i % 8), 166 + 74 * (i // 8)))        # the ninth is under the first
    p.number(SPEED, 100, 36, 0, 0.1, 1)
    # If the box holds the dose: the one that the driver wants and can change here, the one that the nozzles give, and their pressure
    p.number(LITRES, 80, 36, 0, 1, 0)
    p.number(PRESSURE, 64, 36, 0, 0.1, 1)
    p.row(DOSE_ROW, 460, 40, [(number("Dose"), 0, 0), (p.text(52, 36, "l/ha"), 118, 0), (LITRES, 180, 0), (p.text(52, 36, "l/ha"), 268, 0),
                              (PRESSURE, 340, 0), (p.text(40, 36, "bar"), 412, 0)])
    p.data_mask(MAIN, MAIN_KEYS, [
        (KIND, 10, 10), (DOSE_ROW, 10, 10), (STATE, 10, 60), (MODE, 10, 110), *boom,
        (text("speed"), 10, 340), (SPEED, 268, 340), (p.text(80, 36, "km/h"), 378, 340), (FAULT, 10, 382), (text("obeys"), 10, 436)])

    # The pages for setting it up. The terminal sends a number without its offset: 0 is the least that it may be.
    p.pointer(NOTE, vt.NONE)
    p.pointer(LOWERED, vt.NONE)

    def choice(name, *items):
        least, most, first = FIELDS[name]
        if (least, most) != (0, len(items) - 1):
            raise ValueError(f"{name}: {items}")
        return p.input_list(FIELD + order.index(name), 200, 36, first, [i if isinstance(i, int) else text(i) for i in items])

    plain = not p.wide          # an old terminal shows these pages, if only the name of no other language stands in its way
    names = []
    for code, its in languages.items():
        try:
            its["name"].encode("iso-8859-1")
            names.append(p.text(200, 36, its["name"], vt.F12x16))
        except UnicodeEncodeError:
            names.append(p.text(200, 36, code if plain else its["name"], vt.F12x16))
    least, most, first = FIELDS["Language"]
    if (least, most) != (0, len(names)):
        raise ValueError(f"settings.def: {most} languages, but there are {len(names)}")
    language_list = p.input_list(FIELD + order.index("Language"), 200, 36, first, [text("as_terminal"), *names])

    kinds = [p.text(200, 36, texts[key], largest(texts[key], 200, 36, vt.F12x16)) for key in KINDS]       # the others are for the page for work
    touch = p.rect(210, 40, vt.WHITE, vt.BLACK)         # a list has no ground of its own: with one it looks like the fields for numbers

    def title(key):
        return p.text(460, 34, texts[key], largest(texts[key], 460, 34, vt.F16x24)), 10, 4

    def setup(object_id, key, rows, pitch=62):
        """rows: the label, the field, its unit; None for a list."""
        items = [title(key)]
        for i, (label, field, unit) in enumerate(rows):
            y = 46 + pitch * i
            items += [(text(label), 10, y), *([(touch, 263, y - 2)] if unit is None else []), (field, 268, y), *([(p.text(70, 36, unit), 390, y)] if unit else [])]
        p.data_mask(object_id, SETUP_KEYS, [*items, (NOTE, 10, 436)])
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
    setup(DOSE, "page_dose", [
        ("regulator", choice("Regulator", "no", "yes"), None), ("end_to_end", number("RegulatorTravel", 0.1, 1), "s"),
        ("spacing", number("NozzleSpacing"), "cm"), ("nozzle", number("NozzleGives", 0.01, 2), "l/min"), ("nozzle_at", number("NozzleAt", 0.1, 1), "bar"),
        ("least", number("PressureLeast", 0.1, 1), "bar"), ("most", number("PressureMost", 0.1, 1), "bar"), ("sensor", number("SensorRange"), "bar")], 48)
    rows = [title("page_widths")]
    for i in range(SECTIONS):
        p.row(WIDTH_ROW + i, 226, 40, [(p.text(34, 36, str(i + 1), vt.F16x24), 0, 0), (number(f"Width{i + 1}"), 40, 0), (p.text(60, 36, "cm"), 160, 0)])
        rows.append((WIDTH_ROW + i, 10 + 234 * (i // 8), 46 + 48 * (i % 8)))
    p.data_mask(WIDTHS, SETUP_KEYS, [*rows, (NOTE, 10, 436)])
    rows = [title("page_test"), (text("test"), 10, 46)]
    for i in range(SECTIONS):
        p.button(TEST_BUTTON + i, 54, 96, KEY_TEST + i, [(p.text(44, 86, str(i + 1), vt.F16x24, vt.CENTER | vt.MIDDLE), 1, 1)])
        p.row(TEST_ROW + i, 54, 96, [(TEST_BUTTON + i, 0, 0)])
        rows.append((TEST_ROW + i, 10 + 58 * (i % 8), 98 + 102 * (i // 8)))
    # The regulating valve, with the numbers of the outputs for its motor
    turns = []
    for i, (sign, output) in enumerate((("-", LESS_OUTPUT), ("+", MORE_OUTPUT))):
        p.number(output, 44, 30, 0, 1, 0, size=vt.F12x16, just=vt.CENTER | vt.MIDDLE)
        p.button(TEST_BUTTON + SECTIONS + i, 90, 76, KEY_TEST + SECTIONS + i, [(p.text(80, 34, sign, vt.F16x24, vt.CENTER | vt.MIDDLE), 1, 1), (output, 19, 36)])
        turns.append((TEST_BUTTON + SECTIONS + i, 258 + 102 * i, 0))
    p.row(REGULATOR_ROW, 460, 76, [(text("outputs"), 0, 0), (PRESSURE, 0, 40), (p.text(40, 36, "bar"), 72, 40), *turns])
    p.data_mask(TEST, SETUP_KEYS, [*rows, (REGULATOR_ROW, 10, 354), (text("lowered"), 10, 310), (LOWERED, 268, 310), (NOTE, 10, 436)])

    # What the terminal shows of the box beside others: a boom with its nozzles
    p.working_set(MAIN, [(p.polygon(56, 40, [(0, 14), (55, 14), (55, 24), (48, 24), (48, 39), (40, 39), (40, 24), (15, 24), (15, 39), (7, 39), (7, 24), (0, 24)],
                                    vt.GREEN, vt.BLACK, 2), 2, 8)])
    p.objects[0] = p.objects[0][:-2] + language.encode()
    return p.build(), p.wide


def main():
    languages = json.loads((HERE / "texts.json").read_text("utf-8"))
    keys = list(languages["en"])
    out = ["// Made by pages/make_pages.py", "#pragma once", "#include <cstddef>", "#include <cstdint>", "namespace box::pages", "{"]
    for name in ("MAIN MACHINE WIDTHS VALVES DOSE TEST KIND STATE MODE NOTE LOWERED SPEED SECTION SECTION_ROW TEST_ROW WIDTH_ROW FIELD "
                 "SHUT OPEN SWITCHED_OFF FAULTY FAULT LITRES PRESSURE MORE_OUTPUT LESS_OUTPUT REGULATOR_ROW DOSE_ROW").split():
        out.append(f"\tconstexpr std::uint16_t {name} = {globals()[name]};")
    out.append(f"\tconstexpr std::uint16_t NOTHING = {vt.NONE};")
    out.append("\tenum Key : std::uint8_t { KEY_START = 1, KEY_STOP, KEY_SETUP, KEY_NEXT, KEY_SAVE, KEY_BACK, " + f"KEY_SECTION = {KEY_SECTION}, KEY_TEST = {KEY_TEST} }};")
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
