"""The imitation implement of the trials against a small stand-in for a task controller: python3 -m unittest discover -s tests"""
import collections
import importlib.util
import pathlib
import struct
import unittest

spec = importlib.util.spec_from_file_location("implement", pathlib.Path(__file__).parent / "vm/implement.py")
implement = importlib.util.module_from_spec(spec)
spec.loader.exec_module(implement)
IT, TC = 0x86, 0xF7


class TaskController:
    """Its side of ISO 11783-10, each byte written out; takes a description in both of the bus's ways to send much."""

    def __init__(self, version=3, takes=True, window=16):
        self.version, self.takes, self.window = version, takes, window
        self.out, self.clients, self.values, self.refused = collections.deque(), [], collections.defaultdict(list), []
        self.pool = self.active = None
        self.alive, self.on, self.status = None, True, -9.0

    def say(self, pgn, *data):
        self.out.append((3 << 26 | pgn << 8 | TC, bytes(data).ljust(8, b"\xff")))

    def tick(self, now):
        if self.on and now - self.status >= 2:
            self.status = now
            self.say(0xCBFF, 0xFE, 0xFF, 0xFF, 0xFF, 1, TC, 0, 0)

    def hears(self, can_id, data, now):
        pgn = can_id >> 8 & 0x3FFFF
        assert can_id & 255 == IT
        if not self.on:
            return
        if pgn == 0xFE0D:
            self.clients.append(data[0])
        elif pgn == 0xCB00 | TC:
            self.process(data, now)
        elif pgn == 0xEC00 | TC and data[0] == 16:
            self.expect(int.from_bytes(data[1:3], "little"), data[3])
        elif pgn == 0xC800 | TC and data[0] == 20:
            size = int.from_bytes(data[1:5], "little")
            self.expect(size, (size + 6) // 7)
        elif pgn == 0xC800 | TC and data[0] == 22:
            assert data[1] == self.asked and int.from_bytes(data[2:5], "little") == self.have // 7, data.hex()
        elif pgn in (0xEB00 | TC, 0xC700 | TC):
            packet = self.have // 7 + 1
            assert data[0] == (packet if pgn == 0xEB00 | TC else self.asked - self.left + 1), data.hex()
            self.much += data[1:8]
            self.have += 7
            self.left -= 1
            if not self.left:
                self.more(pgn == 0xC700 | TC)

    def expect(self, size, packets):
        assert packets == (size + 6) // 7
        self.size, self.packets, self.have, self.much = size, packets, 0, b""
        self.more(size > 1785)

    def more(self, big):
        packet = self.have // 7 + 1
        if packet > self.packets:
            size = self.size.to_bytes(4, "little")
            self.say(0xC800 | IT, 23, *size, 0, 0xCB, 0) if big else self.say(0xEC00 | IT, 19, *size[:2], self.packets, 0xFF, 0, 0xCB, 0)
            assert self.much[0] == 0x61 and set(self.much[self.size:]) <= {0xFF}
            self.pool = self.much[1:self.size]
            return self.say(0xCB00 | IT, 0x71, 0)
        self.asked = self.left = min(self.window, self.packets - packet + 1)
        if big:
            self.say(0xC800 | IT, 21, self.asked, *packet.to_bytes(3, "little"), 0, 0xCB, 0)
        else:
            self.say(0xEC00 | IT, 17, self.asked, packet, 0xFF, 0xFF, 0, 0xCB, 0)

    def process(self, data, now):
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
    def begin(self, describe=lambda version: implement.sprayer(8, 1.5, version), tc=None, seconds=12, **kw):
        self.log, self.now, self.frames = [], 100.0, collections.deque()
        self.tc = tc or TaskController()
        self.it = implement.Implement(lambda i, d: self.frames.append((i, d)), lambda what, **m: self.log.append((round(self.now, 2), what, m)), describe, **kw)
        self.it.claim(self.now)
        self.go(seconds)

    def go(self, seconds):
        end = self.now + seconds
        while self.now < end:
            self.now += 0.01
            self.tc.tick(self.now)
            self.it.tick(self.now)
            while self.frames or self.tc.out:
                if self.frames:
                    can_id, data = self.frames.popleft()
                    self.assertEqual(len(data), 3 if can_id >> 16 & 255 == 0xEA else 8)
                    self.tc.hears(can_id, data, self.now)
                if self.tc.out:
                    self.it.heard(*self.tc.out.popleft(), self.now)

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


if __name__ == "__main__":
    unittest.main()
