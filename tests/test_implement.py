"""The imitation implement of the trials against a small stand-in for a task controller: python3 -m unittest discover -s tests"""
import collections
import importlib.util
import pathlib
import struct
import sys
import unittest

spec = importlib.util.spec_from_file_location("implement", pathlib.Path(__file__).parent / "vm/implement.py")
implement = importlib.util.module_from_spec(spec)
spec.loader.exec_module(implement)
IT, TC, VT = 0x86, 0xF7, 0x26


class Receiver:
    """Takes much in both of the bus's ways to send it."""

    def __init__(self, address, to_it, from_it, window=16):
        self.address, self.to_it, self.from_it, self.window = address, to_it, from_it, window
        self.out, self.masters, self.on, self.status = collections.deque(), [], True, -9.0
        self.whole, self.left = None, 0          # of what is on its way; how much of what was asked for has yet to come

    def say(self, pgn, *data):
        self.out.append((3 << 26 | pgn << 8 | self.address, bytes(data).ljust(8, b"\xff")))

    def hears(self, can_id, data, now):
        pgn, to, me = can_id >> 8 & 0x3FF00, can_id >> 8 & 255, self.address
        assert can_id & 255 == IT
        if not self.on:
            return
        if pgn == 0xFE00 and to == 0x0D:
            self.masters.append(data[0])
        if to != me:
            return
        if pgn == self.to_it:
            self.told(data, now)
        elif pgn == 0xEC00 and data[0] == 16:
            self.expect(int.from_bytes(data[1:3], "little"), data[3], data[5:8])
        elif pgn == 0xC800 and data[0] == 20:
            size = int.from_bytes(data[1:5], "little")
            self.expect(size, (size + 6) // 7, data[5:8])
        elif pgn == 0xC800 and data[0] == 22:
            assert data[1] == self.asked and int.from_bytes(data[2:5], "little") == self.have // 7, data.hex()
        elif pgn in (0xEB00, 0xC700):
            if self.whole is None:
                return
            packet = self.have // 7 + 1
            if data[0] != (packet if pgn == 0xEB00 else self.asked - self.left + 1):
                self.whole = None                # one is missing: all of it is thrown away
                return self.say((0xEC00 if pgn == 0xEB00 else 0xC800) | IT, 255, 7, 0xFF, 0xFF, 0xFF, *self.to_it.to_bytes(3, "little"))
            self.much += data[1:8]
            self.have += 7
            self.left -= 1
            if not self.left:
                self.more(pgn == 0xC700)

    def expect(self, size, packets, what):
        assert packets == (size + 6) // 7 and int.from_bytes(what, "little") == self.to_it
        self.whole, self.packets, self.have, self.much = size, packets, 0, b""
        self.more(size > 1785)

    def more(self, big):
        packet, what = self.have // 7 + 1, self.to_it.to_bytes(3, "little")
        if packet > self.packets:
            size = self.whole.to_bytes(4, "little")
            self.say(0xC800 | IT, 23, *size, *what) if big else self.say(0xEC00 | IT, 19, *size[:2], self.packets, 0xFF, *what)
            assert set(self.much[self.whole:]) <= {0xFF}
            size, self.whole = self.whole, None
            return self.got(self.much[:size])
        self.asked = self.left = min(self.window, self.packets - packet + 1)
        if big:
            self.say(0xC800 | IT, 21, self.asked, *packet.to_bytes(3, "little"), *what)
        else:
            self.say(0xEC00 | IT, 17, self.asked, packet, 0xFF, 0xFF, *what)


class TaskController(Receiver):
    """Its side of ISO 11783-10, each byte written out."""

    def __init__(self, version=3, takes=True, window=16):
        super().__init__(TC, 0xCB00, 0xCB00, window)
        self.version, self.takes = version, takes
        self.values, self.refused = collections.defaultdict(list), []
        self.pool = self.active = self.alive = None

    def tick(self, now):
        if self.on and now - self.status >= 2:
            self.status = now
            self.say(0xCBFF, 0xFE, 0xFF, 0xFF, 0xFF, 1, TC, 0, 0)

    def got(self, what):
        assert what[0] == 0x61
        self.pool = what[1:]
        self.say(0xCB00 | IT, 0x71, 0)

    def told(self, data, now):
        first = data[0]
        if first == 0x00:
            self.say(0xCB00 | IT, 0x10, self.version, 0xFF, 0, 0, 1, 64, 0)
        elif first in (0x01, 0x21):
            self.say(0xCB00 | IT, first + 0x10)
        elif first == 0x41:
            self.announced = int.from_bytes(data[1:5], "little")
            self.say(0xCB00 | IT, 0x51, 0)
        elif first == 0x81:
            self.active = data[1] == 0xFF and self.takes
            self.say(0xCB00 | IT, 0x91, 0 if self.active else 1, 0xFF, 0xFF, 0xFF, 0xFF, 0)
        elif first & 15 == 3:
            element, (ddi, value) = first >> 4 | data[1] << 4, struct.unpack("<HI", data[2:])
            self.values[element, ddi].append(value)
        elif first & 15 == 13:
            self.refused.append((first >> 4 | data[1] << 4, *struct.unpack("<HBB", data[2:6])))
        elif first == 0xFF:
            self.alive = now

    def about(self, command, element, ddi, value):
        self.say(0xCB00 | IT, command | (element & 15) << 4, element >> 4, *struct.pack("<HI", ddi, value))


class Terminal(Receiver):
    """Its side of ISO 11783-6."""

    def __init__(self, size=480):
        super().__init__(VT, 0xE700, 0xE600, 255)
        self.size, self.kept, self.pages, self.first, self.alive = size, None, None, 0, None
        self.mask, self.numbers, self.texts, self.heard_back = None, {}, {}, []
        self.knows = True

    def tick(self, now):
        if self.on and now - self.status >= 1:
            self.status = now
            shown = (IT, *self.mask.to_bytes(2, "little")) if self.mask else (0xFF, 0xFF, 0xFF)
            self.say(0xE6FF, 0xFE, *shown, 0xFF, 0xFF, 0, 0xFF)

    def got(self, what):
        if what[0] == 0x11:
            self.coming = what[1:]
        else:
            assert what[0] == 0xB3
            i, n = struct.unpack("<HH", what[1:5])
            assert len(what) == 5 + n
            self.texts[i] = what[5:].decode()
            self.say(0xE600 | IT, 0xB3, 0xFF, 0xFF, *what[1:3], 0)

    def show(self, pages):
        self.pages, self.objects = pages, objects(pages)
        self.mask, = struct.unpack_from("<H", self.objects[0][1], 5)

    def told(self, data, now):
        first, rest = data[0], data[1:]
        if first == 0xFF and rest[0]:
            self.knows = True
        if not self.knows:
            return self.say(0xE800 | IT, 1, 0xFF, 0xFF, 0xFF, IT, 0x00, 0xE7, 0x00)
        if first == 0xFF:
            self.first += rest[0]
            self.alive = now
        elif first == 0xC7:
            self.say(0xE600 | IT, 0xC7, 0, 2, 0x0F, *struct.pack("<HH", self.size, self.size))
        elif first == 0xC2:
            self.say(0xE600 | IT, 0xC2, 0, 0xFF, 0xFF, 80, 80, 64, 12)
        elif first == 0xC0:
            self.wants, = struct.unpack("<I", rest[1:5])
            self.say(0xE600 | IT, 0xC0, 5, 0)
        elif first == 0xD1:
            there = self.kept and self.kept[0] == rest
            if there:
                self.show(self.kept[1])
            self.say(0xE600 | IT, 0xD1, 0xFF, 0xFF, 0xFF, 0xFF, 0 if there else 1)
        elif first == 0x12:
            assert len(self.coming) == self.wants
            self.show(self.coming)
            self.say(0xE600 | IT, 0x12, 0)
        elif first == 0xD0:
            self.kept = rest, self.pages
            self.say(0xE600 | IT, 0xD0, 0xFF, 0xFF, 0xFF, 0xFF, 0)
        elif first == 0xA8:
            i, value = struct.unpack("<HxI", rest)
            assert self.objects[i][0] in (9, 12)
            self.numbers[i] = value
            self.say(0xE600 | IT, 0xA8, *rest[:2], 0, *rest[3:])
        elif first == 0xAD:
            assert rest[:2] == b"\0\0"
            self.mask = int.from_bytes(rest[2:4], "little")
            assert self.objects[self.mask][0] in (1, 2)
            self.say(0xE600 | IT, 0xAD, *rest[2:4], 0)
        else:
            assert first in (0, 1, 5), data.hex()
            self.heard_back.append(data)

    def key(self, i, code, button=0):
        self.say(0xE600 | IT, button, code, *struct.pack("<HHB", i, self.mask, 1))


# Of every kind of object: its bytes up to its lists, where the numbers of its children (id, x, y), macros and languages stand
KINDS = {0: (10, 7, 8, 9), 1: (8, 6, 7), 2: (10, 8, 9), 5: (7, 5, 6), 6: (13, 11, 12), 9: (38, None, 37), 12: (29, None, 28), 23: (8, None, 7)}


def objects(pages):
    """The objects of a description, each (its kind, its bytes); wrong when anything is left over or refers to nothing."""
    out, at = {}, 0
    while at < len(pages):
        i, kind = struct.unpack_from("<HB", pages, at)
        assert i not in out, i
        if kind == 11:
            size = 16 + struct.unpack_from("<H", pages, at + 14)[0] + 1
            assert pages[at + size - 1] == 0
            children = []
        elif kind == 4:
            children = struct.unpack_from(f"<{pages[at + 4]}H", pages, at + 6)
            size = 6 + 2 * len(children)
        else:
            head, many, macros, *languages = KINDS[kind]
            assert pages[at + macros] == 0
            n = pages[at + many] if many else 0
            children = [struct.unpack_from("<H", pages, at + head + 6 * k)[0] for k in range(n)]
            size = head + 6 * n + (2 * pages[at + languages[0]] if languages else 0)
        out[i] = kind, pages[at:at + size], children
        at += size
    assert at == len(pages)
    assert all(c in out for _, _, children in out.values() for c in children)
    return out


def pool(*elements, name=0xA00C80F00C400000):
    """A short description: elements as (kind, number, the element it is in, {DDI: its value, "s" to be set, "" only told})."""
    out, i = [b"DVC\0\0\4Test\0" + struct.pack("<Q", name) + b"\0" + bytes(14)], 1000
    for kind, number, parent, values in elements:
        ids = []
        for ddi, v in values.items():
            i += 1
            ids.append(i)
            out.append(b"DPT" + struct.pack("<HHi", i, ddi, v) + b"\0\xff\xff" if isinstance(v, int) else
                       b"DPD" + struct.pack("<HHBB", i, ddi, 3 if v else 1, 9) + b"\0\xff\xff")
        out.append(b"DET" + struct.pack("<HB", number + 1, kind) + b"\0"
                   + struct.pack(f"<HHH{len(ids)}H", number, 0 if parent is None else parent + 1, len(ids), *ids))
    return b"".join(out)


class Joined(unittest.TestCase):
    def begin(self, describe=lambda version: implement.sprayer(8, 1.5, version), tc=None, seconds=12, vt=None, **kw):
        self.log, self.now, self.frames, self.carried, self.lost = [], 100.0, collections.deque(), 0, None
        self.tc, self.vt = tc or TaskController(), vt
        self.it = implement.Implement(lambda i, d: self.frames.append((i, d)), lambda what, **m: self.log.append((round(self.now, 2), what, m)), describe, **kw)
        self.it.claim(self.now)
        self.go(seconds)

    def arrives(self):
        """Every frame does, but the one that is to be lost."""
        self.carried += 1
        return self.carried != self.lost

    def go(self, seconds):
        end = self.now + seconds
        while self.now < end:
            self.now += 0.01
            self.tc.tick(self.now)
            self.it.tick(self.now)
            others = [self.tc, self.vt] if self.vt else [self.tc]
            if self.vt:
                self.vt.tick(self.now)
            while self.frames or any(o.out for o in others):
                if self.frames:
                    can_id, data = self.frames.popleft()
                    self.assertEqual(len(data), 3 if can_id >> 16 & 255 == 0xEA else 8)
                    if self.arrives():
                        for o in others:
                            o.hears(can_id, data, self.now)
                for o in others:
                    if o.out:
                        heard = o.out.popleft()
                        if self.arrives():
                            self.it.heard(*heard, self.now)

    def what(self, name):
        return [m for _, what, m in self.log if what == name]

    def last(self, element, ddi):
        return self.tc.values[element, ddi][-1]

    def valves(self):
        return "".join(map(str, self.it.real))

    def test_a_description_of_any_length_arrives_whole(self):
        for letters in range(7):        # the last part is full, or holds one to six bytes
            with self.subTest(letters=letters):
                self.begin(lambda version: implement.sprayer(8, 1.5, version, "Trial sprayer" + "s" * letters))
                self.assertTrue(self.it.joined)
                self.assertEqual(self.tc.pool, implement.sprayer(8, 1.5, 3, "Trial sprayer" + "s" * letters))

    def test_it_hands_itself_over(self):
        for version in 3, 4:
            self.begin(tc=TaskController(version))
            self.assertTrue(self.tc.active)
            self.assertEqual(self.tc.pool, implement.sprayer(8, 1.5, version))
            self.assertEqual(self.tc.announced, len(self.tc.pool))
            self.assertLess(self.now - self.tc.alive, 2.1)
            self.assertEqual(self.what("joined"), [{"title": "Trial sprayer", "size": len(self.tc.pool), "sections": 8}])

    def test_a_long_description(self):
        self.begin(lambda version: implement.sprayer(40, 0.5, version))
        self.assertGreater(len(self.tc.pool), 1785)
        self.assertEqual(self.tc.pool, implement.sprayer(40, 0.5))
        self.assertTrue(self.it.joined)

    def test_refused_and_once_more(self):
        self.begin(tc=TaskController(takes=False))
        self.assertFalse(self.it.joined)
        self.assertEqual(len(self.what("refused")), 1)
        self.tc.takes = True
        self.go(11)
        self.assertTrue(self.it.joined)

    def test_sections_as_wanted(self):
        self.begin()
        self.tc.about(8, 2, 161, 1)
        self.tc.about(8, 2, 160, 1)
        self.go(0.1)
        self.assertEqual((self.last(2, 161), self.last(2, 160)), (0xFFFF0000, 0))
        self.tc.about(3, 2, 290, 0xFFFF0005)
        self.tc.about(3, 2, 160, 1)             # what was wanted before does not count
        self.go(1)
        self.assertEqual((self.valves(), self.last(2, 160)), ("00000000", 1))
        self.tc.about(3, 2, 290, 0xFFFF0005)    # the two on the left
        self.go(1)
        self.assertEqual(self.valves(), "00000000")
        self.tc.about(3, 2, 289, 1)
        self.go(0.4)
        self.assertEqual(self.valves(), "00000000")
        self.go(0.2)
        self.assertEqual((self.valves(), self.last(2, 161)), ("11000000", 0xFFFF0005))
        self.tc.about(3, 2, 160, 0)
        self.go(1)
        self.assertEqual((self.valves(), self.last(2, 161), self.last(2, 160)), ("00000000", 0xFFFF0000, 0))

    def test_what_is_not_there(self):
        self.begin()
        for command, element, ddi in ((2, 2, 1), (3, 2, 161), (3, 77, 160)):
            self.tc.about(command, element, ddi, 0)
        self.tc.about(2, 2, 161, 0)
        self.go(0.1)
        self.assertEqual(self.tc.refused, [(2, 1, 4, 2), (2, 161, 16, 3), (77, 160, 2, 3)])
        self.assertEqual(self.last(2, 161), 0xFFFF0000)

    def test_in_intervals(self):
        self.begin()
        self.tc.about(4, 2, 141, 1000)
        self.go(5.05)
        self.assertEqual(self.tc.values[2, 141], [0] * 6)

    def test_whatever_frame_is_lost_it_joins(self):
        self.begin(seconds=14)
        for lost in range(1, self.carried, 5):
            with self.subTest(lost=lost):
                self.begin(seconds=0)
                self.lost = lost
                self.go(32)
                self.assertTrue(self.it.joined)
                self.assertEqual(self.tc.pool, implement.sprayer(8, 1.5, 3))

    def test_a_silent_task_controller(self):
        self.begin()
        self.tc.about(3, 2, 160, 1)
        self.tc.about(3, 2, 290, 0xFFFF5555)
        self.tc.about(3, 2, 289, 1)
        self.go(1)
        self.assertEqual(self.valves(), "11111111")
        self.tc.on = False
        self.go(4)
        self.assertEqual(self.valves(), "11111111")
        self.go(3)
        self.assertEqual((self.valves(), self.it.joined, len(self.what("lost"))), ("00000000", False, 1))
        self.tc.on = True
        self.go(5)
        self.assertTrue(self.it.joined)
        self.assertEqual(self.it.automatic_now, 0)

    def test_the_drivers_hand(self):
        self.begin()
        self.it.order("own 11110000")
        self.go(1)
        self.assertEqual(self.valves(), "11110000")
        self.it.order("master 0")
        self.go(1)
        self.assertEqual(self.valves(), "00000000")
        self.it.order("allow 0")
        self.tc.about(3, 2, 160, 1)
        self.go(0.1)
        self.assertEqual(self.it.automatic_now, 0)
        self.it.order("allow 1")
        self.it.order("auto 1")
        self.assertEqual(self.it.automatic_now, 1)

    def test_a_stuck_valve(self):
        self.begin()
        self.tc.about(8, 2, 161, 1)
        self.it.order("stuck 3 1")
        self.go(1)
        self.assertEqual((self.valves(), self.last(2, 161)), ("00100000", 0xFFFF0010))
        self.it.order("stuck 3 -")
        self.go(1)
        self.assertEqual(self.valves(), "00000000")

    def test_each_section_for_itself(self):
        """As the sprayer of John Deere and those of Müller do it: no condensed states, the first section is the one on the right."""
        self.begin(lambda version: pool((1, 0, None, {160: "s", 141: ""}), *((4, 15 + i, 0, {141: "s", 67: "", 135: ""}) for i in range(3))), width=4, from_right=True)
        self.assertTrue(self.it.joined)
        self.tc.about(3, 0, 160, 1)
        self.tc.about(3, 15, 141, 1)
        for ddi in 67, 135:
            self.tc.about(2, 15, ddi, 0)
        self.go(1)
        self.assertEqual((self.valves(), self.last(15, 67), self.last(15, 135)), ("001", 4000, 4000))

    def test_two_booms_in_one(self):
        """As the big ones of Kverneland: the states of all sections stand at the element above the booms."""
        self.begin(lambda version: pool((1, 0, None, {}), (2, 2, 0, {160: "s", 290: "s", 291: "s", 161: "", 162: ""}), (2, 16, 2, {}), (2, 17, 2, {}),
                                        *((4, 300 + i, 16 + i // 10, {67: 500, 135: i * 500 - 4750}) for i in range(20))))
        self.tc.about(3, 2, 160, 1)
        self.tc.about(3, 2, 291, 0xFFFFFF01)
        self.go(1)
        self.assertEqual(self.valves(), "0" * 16 + "1000")
        self.tc.about(2, 2, 162, 0)
        self.go(0.1)
        self.assertEqual(self.last(2, 162), 0xFFFFFF01)

    def test_the_address_is_taken(self):
        self.begin(seconds=1)
        self.it.heard(6 << 26 | 0xEEFF << 8 | IT, struct.pack("<Q", 1), self.now)
        self.assertEqual(self.it.address, IT + 1)
        self.assertEqual(self.frames[-1], (6 << 26 | 0xEEFF << 8 | IT + 1, struct.pack("<Q", self.it.what.name)))


class OnTheScreen(Joined):
    """The same implement with pages on a terminal, beside the task controller; what Joined tries holds with them, too."""

    def begin(self, *args, **kw):
        super().begin(*args, **{"vt": Terminal(), "screen": "own", **kw})
        self.screen = self.it.screen

    def test_its_pages_are_there(self):
        for size in 200, 240, 480, 1000:
            with self.subTest(size=size):
                self.begin(vt=Terminal(size))
                self.assertTrue(self.screen.joined and self.it.joined)
                self.assertEqual(self.vt.pages, self.screen.draw(size))
                self.assertEqual((self.vt.first, self.vt.mask, self.vt.numbers), (1, 1000, {12001: 0, 9001: 1200}))
                self.assertEqual(self.vt.texts[11004], "By hand, boom on")
                self.assertLess(self.now - self.vt.alive, 1.1)

    def test_what_it_does_is_shown(self):
        self.begin()
        self.it.order("own 11110000")
        self.go(1)
        self.assertEqual(self.vt.numbers[12001], 4)
        self.tc.about(3, 2, 160, 1)
        self.go(1)
        self.assertEqual((self.vt.numbers[12001], self.vt.texts[11004]), (0, "Automatic, boom on"))

    def test_keys_and_numbers(self):
        self.begin()
        self.vt.key(5001, 1)
        self.go(0.5)
        self.assertEqual(self.it.automatic_now, 1)
        self.vt.key(5001, 2)            # held, and let go: nothing more
        self.vt.key(5001, 0)
        self.vt.key(6001, 1, 1)
        self.go(0.5)
        self.assertEqual((self.it.automatic_now, self.it.master), (1, 0))
        self.vt.say(0xE600 | IT, 5, *struct.pack("<HBI", 9001, 0xFF, 2500))
        self.go(0.5)
        self.assertEqual((self.screen.rate, self.vt.numbers[9001]), (2500, 1200))      # what was entered is not sent back
        self.assertEqual([(m["kind"], m["code"], m["object"]) for m in self.what("key")], [("s", 1, 5001), ("s", 2, 5001), ("s", 0, 5001), ("b", 1, 6001)])
        self.assertEqual([d[0] for d in self.vt.heard_back], [0, 0, 0, 1, 5])

    def test_an_alarm(self):
        self.begin()
        self.it.order("alarm")
        self.go(1)
        self.assertEqual(self.vt.mask, 2000)
        self.vt.key(5003, 1)
        self.go(1)
        self.assertEqual(self.vt.mask, 1000)

    def test_the_terminal_goes_and_comes_back(self):
        self.begin()
        pages, self.vt.pages, self.vt.on = self.vt.pages, None, False
        self.go(5)
        self.assertFalse(self.screen.joined)
        self.assertTrue(self.it.joined)
        self.screen.rate, self.vt.on = 3000, True
        self.go(5)
        self.assertEqual((self.vt.pages, self.vt.first, self.vt.numbers[9001]), (pages, 2, 3000))
        self.assertEqual([m["kept"] for m in self.what("on the screen")], [False, True])

    def test_an_upload_that_is_broken_off_begins_again(self):
        vt = Terminal()
        expect, broken = vt.expect, []

        def breaks_the_first(size, packets, what):
            if broken:
                return expect(size, packets, what)
            broken.append(size)
            vt.say(0xC800 | IT, 255, 3, 0xFF, 0xFF, 0xFF, *what)
        vt.expect = breaks_the_first
        self.begin(vt=vt, seconds=30)
        self.assertEqual([m["at"] for m in self.what("refused")], ["the parts"])
        self.assertEqual([m["to"] for m in self.what("no answer")], ["handed over"])
        self.assertEqual(self.vt.pages, self.screen.draw(480))
        self.assertTrue(self.screen.joined and self.it.joined)

    def test_whatever_frame_is_lost_its_page_shows_what_is(self):
        self.begin()
        self.carried = 0
        changes = lambda: (self.it.order("own 11110000"), self.it.order("alarm"), self.go(0.5), self.it.order("own 11000000"), self.it.order("master 0"), self.it.order("master 1"), self.it.order("auto 1"))
        changes()
        self.go(1)
        for lost in range(1, self.carried + 1):
            with self.subTest(lost=lost):
                self.begin()
                self.carried, self.lost = 0, lost
                changes()
                self.go(8)
                self.assertTrue(self.screen.joined and self.it.joined)
                self.assertEqual((self.vt.mask, self.vt.numbers[12001], self.vt.texts[11004]), (2000, 0, "Automatic, boom on"))

    def test_the_terminal_does_not_know_it_any_more(self):
        """The link to the terminal was away for as long as the terminal waits, and a little less than the implement does."""
        self.begin()
        pages, self.vt.pages, self.vt.mask, self.vt.knows = self.vt.pages, None, None, False
        self.go(10)
        self.assertTrue(self.screen.joined)
        self.assertEqual((self.vt.pages, self.vt.mask), (pages, 1000))
        self.assertEqual([m["why"] for m in self.what("screen lost")], ["it does not know it any more"])

    def test_large_pages_of_a_real_machine(self):
        pages = bytes(range(256)) * 300
        vt = Terminal()
        vt.show = lambda got: setattr(vt, "pages", got)
        self.begin(vt=vt, screen=pages, seconds=20)
        self.assertEqual(vt.pages, pages)
        self.assertTrue(self.screen.joined)



class Card:
    """A CAN card on which frames wait to be read."""

    def __init__(self, frames):
        self.frames = collections.deque(frames)

    def recv(self, _):
        if not self.frames:
            raise BlockingIOError
        return self.frames.popleft()


class Waiting(unittest.TestCase):
    def test_all_that_waits_is_read_at_once(self):
        """The task controller sends its pages while the implement sends its own: one frame a round, and an answer to the implement
        is read seconds after it came, when the terminal does not wait for it any more."""
        heard = []
        card = Card(implement.FRAME.pack(0x18E72686 | 1 << 31, 8, bytes([i & 255] * 8)) for i in range(300))
        implement.read_all(card, lambda can_id, data: heard.append((can_id, data[0])))
        self.assertEqual(heard, [(0x18E72686, i & 255) for i in range(300)])

    def test_a_frame_of_another_kind_is_left_out(self):
        heard = []
        implement.read_all(Card([implement.FRAME.pack(0x123, 8, bytes(8))]), lambda *what: heard.append(what))
        self.assertEqual(heard, [])


class LostFrames(unittest.TestCase):
    """A card of the virtual machine holds five frames: on a busy computer one is lost now and then, and then a transfer runs out of time. Only that is no fault."""
    ABORT = {"t": 25.513, "what": "refused", "at": "the parts", "answer": "ff03ffffff00e700"}
    SILENT = {"t": 30.717, "what": "no answer", "to": "handed over"}
    WHOLE = {"can0": {"packets": 410, "over_errors": 0, "sent": 8868}, "can1": {"packets": 8868, "over_errors": 0, "sent": 410}}
    ONE_LOST = {"can0": {"packets": 502, "over_errors": 1, "sent": 8880}, "can1": {"packets": 8880, "over_errors": 0, "sent": 503}}

    def setUp(self):
        sys.path.insert(0, str(pathlib.Path(__file__).parent / "vm"))
        self.addCleanup(sys.path.pop, 0)
        import implement_trial
        self.faults = implement_trial.faults

    def test_nothing_was_refused(self):
        self.assertEqual(self.faults([{"what": "speed"}], lambda: self.fail("nobody asks the cards then")), [])

    def test_a_transfer_that_lost_a_frame(self):
        self.assertEqual(self.faults([self.ABORT, self.SILENT], lambda: self.ONE_LOST), [])

    def test_no_frame_was_lost(self):
        self.assertEqual(self.faults([self.ABORT, self.SILENT], lambda: self.WHOLE), [self.ABORT, self.SILENT])

    def test_another_refusal_is_a_fault_all_the_same(self):
        other = [{**self.ABORT, "answer": "ff02ffffff00e700"}, {"what": "refused", "at": "the pages", "answer": "12"}, {"what": "not known to it", "answer": "0d"}, {"what": "no answer", "to": "0x12"}]
        for one in other:
            self.assertEqual(self.faults([self.ABORT, one], lambda: self.ONE_LOST), [self.ABORT, one])

    def test_more_transfers_than_frames(self):
        self.assertEqual(len(self.faults([self.ABORT, self.ABORT], lambda: self.ONE_LOST)), 2)


if __name__ == "__main__":
    unittest.main()
