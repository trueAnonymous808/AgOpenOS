#!/usr/bin/env python3
"""An imitation of an ISOBUS implement, on the other end of the cable of the program's CAN adapter.

  implement.py can1 [--sections 8] [--width 1.5] [--pool a-real-machine.ddop] [--on 0.5] [--off 0.4] [--dir /run/implement]
                    [--screen own|a-real-machine.iop]

It does what ISO 11783-10 asks of an implement: claims an address, waits for a task controller, hands over the description
of itself (its DDOP), takes the section setpoints in automatic, and reports what its valves really do. The description is
that of a sprayer, or one that a real machine sent once: then it answers for every value that machine has.
With --screen it has pages on a virtual terminal, too (ISO 11783-6): its own, with keys, a number to enter and an alarm, or those
that a real machine sent once, which are only shown.
Written from the standard's messages and not with the library that the task controller is built on: with that one, both ends
would share its mistakes.

What the driver does at the implement's own terminal comes as lines through <dir>/orders:
  auto 0|1          its own switch for section control by the task controller
  allow 0|1         whether it lets the task controller switch that at all
  master 0|1        the main switch of the boom
  own 11110000      the switches of the sections, for work by hand
  stuck 3 0|1|-     a valve that stays shut or open whatever it is told; - repairs it
  alarm             its screen shows an alarm, until its key OK
What happens is written to <dir>/log, a JSON object in a line, with the seconds of CLOCK_MONOTONIC. The sections stand
there from left to right.
"""
import argparse
import collections
import contextlib
import errno
import itertools
import json
import os
import select
import socket
import struct
import time

# What the values are called: ISO 11783-11
WORK, CONTROL, SET_WORK = 141, 160, 289         # the boom or a section works; section control is automatic; the boom shall work
SECTIONS, SET_SECTIONS, BLOCKS = 161, 290, 16   # so many of each: 16 sections in two bits each, as they are and as they shall be
OFFSET_X, OFFSET_Y, WIDTHS = 134, 135, (67, 68, 70)     # in mm; x forward, y to the right
DEVICE, BOOM, SECTION, HITCH = 1, 2, 4, 6       # kinds of elements
# The messages
PROCESS_DATA, MASTER, CLAIM, REQUEST, LANGUAGE = 0xCB00, 0xFE0D, 0xEE00, 0xEA00, 0xFE0F
PARTS, PART, MORE_PARTS, MORE_PART = 0xEC00, 0xEB00, 0xC800, 0xC700      # up to 1785 bytes, and more than that
ANSWER = 0xE800                         # to something that was asked for, or that is not possible
SPEEDS = {0xFE49: "ground", 0xFE48: "wheels", 0xF022: "chosen"}         # what the tractor tells, in mm/s
TO_SCREEN, FROM_SCREEN = 0xE700, 0xE600         # to a virtual terminal, and what it says
EVERYONE = 255
ANSWER_WITHIN = TOLD_WITHIN = 6.0               # seconds, both from the standard
CHANGED_WITHIN = 2.0                            # seconds for the answer to a change of its page
FRAME = struct.Struct("=IB3x8s")


def text(s):
    s = s.encode()
    return bytes([len(s)]) + s


def sprayer(sections, width, version=3, title="Trial sprayer", identity=808):
    """The description of a sprayer: a list of numbered objects that refer to each other."""
    name = identity | 1407 << 21 | 132 << 40 | 6 << 49 | 2 << 60 | 1 << 63      # agriculture, a sprayer, may move to another address
    objects = [b"DVC\0\0" + text(title) + text("1.0") + struct.pack("<Q", name) + text("808")
               + b"%-7d" % (sections * 1000 + round(width * 100)) + b"en\x50\x00\x55\x55\xff" + (b"\0" if version >= 4 else b"")]
    numbers = itertools.count(1)

    def add(kind, body):
        i = next(numbers)
        objects.append(kind + struct.pack("<H", i) + body)
        return i
    millimetres = add(b"DVP", struct.pack("<ifB", 0, 1.0, 0) + text("mm"))

    def fixed(ddi, value, what):
        return add(b"DPT", struct.pack("<Hi", ddi, value) + text(what) + struct.pack("<H", millimetres))

    def live(ddi, settable, what):      # belongs to the smallest description; can tell in intervals and on change
        return add(b"DPD", struct.pack("<HBB", ddi, 3 if settable else 1, 0b01001) + text(what) + b"\xff\xff")

    def element(kind, what, at, parent, children):
        return add(b"DET", bytes([kind]) + text(what) + struct.pack(f"<HHH{len(children)}H", at, parent, len(children), *children))
    whole = element(DEVICE, title, 0, 0, [])
    element(HITCH, "Hitch", 1, whole, [fixed(OFFSET_X, 0, "x"), fixed(OFFSET_Y, 0, "y")])
    blocks = range((sections + 15) // 16)
    boom = element(BOOM, "Boom", 2, whole, [
        live(CONTROL, True, "Section control"), live(SET_WORK, True, "Work wanted"), live(WORK, False, "Work"),
        *(live(SET_SECTIONS + b, True, "Sections wanted") for b in blocks), *(live(SECTIONS + b, False, "Sections") for b in blocks),
        fixed(OFFSET_X, -1500, "x"), fixed(OFFSET_Y, 0, "y"), fixed(WIDTHS[0], round(sections * width * 1000), "Width")])
    for i in range(sections):
        element(SECTION, f"Section {i + 1}", 3 + i, boom, [
            fixed(OFFSET_X, 0, "x"), fixed(OFFSET_Y, round((i - (sections - 1) / 2) * width * 1000), "y"), fixed(WIDTHS[0], round(width * 1000), "Width")])
    return b"".join(objects)


class Element:
    def __init__(self, kind, number, parent, children, title):
        self.kind, self.number, self.parent, self.children, self.title = kind, number, parent, children, title
        self.fixed, self.live = {}, {}          # DDI: its value; DDI: whether it can be set


class Description:
    """What stands in a DDOP of version 3 or 4."""

    def __init__(self, data):
        self.at, self.data = 5, data
        self.title, self.software = self.text(), self.text()
        self.name, = self.take("<Q")
        self.text()
        self.at += 14                   # the two labels
        if data[self.at:self.at + 3] not in (b"DET", b"DPD", b"DPT", b"DVP"):
            self.text()                 # version 4 has a longer one, too
        elements, values = {}, {}
        while self.at < len(data):
            kind, (i,) = data[self.at:self.at + 3], struct.unpack_from("<H", data, self.at + 3)
            self.at += 5
            if kind == b"DET":
                what, title = self.take("<B")[0], self.text()
                number, parent, n = self.take("<HHH")
                elements[i] = Element(what, number, parent, self.take(f"<{n}H"), title)
            elif kind == b"DPD":
                values[i] = self.take("<HBB")[:2]
                self.text()
                self.at += 2
            elif kind == b"DPT":
                values[i] = (*self.take("<Hi"), "fixed")
                self.text()
                self.at += 2
            elif kind == b"DVP":
                self.at += 9
                self.text()
            else:
                raise ValueError(f"{kind} at {self.at - 5}")
        for e in elements.values():
            e.parent = elements.get(e.parent)
            for ddi, value, *is_fixed in (values[c] for c in e.children if c in values):
                (e.fixed if is_fixed else e.live)[ddi] = value if is_fixed else bool(value & 2)
        self.elements = {e.number: e for e in elements.values()}

    def take(self, form):
        got = struct.unpack_from(form, self.data, self.at)
        self.at += struct.calcsize(form)
        return got

    def text(self):
        n = self.data[self.at]
        self.at += 1 + n
        return self.data[self.at - n:self.at].decode(errors="replace")


class Talk:
    """Goes through joining() step by step: each yield there waits for an answer that begins with this byte."""

    joined, steps, waits, until, now = False, None, None, 0.0, 0.0

    def begin(self, when):
        self.steps, self.waits, self.until = self.joining(), None, when
        next(self.steps)

    def go_on(self, answer):
        try:
            self.waits = self.steps.send(answer)
            self.until = self.now + ANSWER_WITHIN if self.waits != "status" else float("inf")
        except StopIteration:
            self.steps, self.waits, self.until = None, None, self.now + 10       # joined, or refused: then once more

    def hurry(self, now):
        self.now = now
        if self.steps and now >= self.until:
            if self.waits is None:
                self.go_on(None)
            else:
                self.note("no answer", to=hex(self.waits) if isinstance(self.waits, int) else self.waits)
                self.begin(now + 5)
        elif not self.steps and not self.joined and now >= self.until:
            self.begin(now)


class Screen(Talk):
    """The pages of an implement on a virtual terminal."""

    MAIN, ALARM = 1000, 2000            # its masks
    AUTO, BOOM, OK = 5001, 5002, 5003   # its keys
    BUTTON, RATE, OPEN, STATE = 6001, 9001, 12001, 11004
    LABEL = b"TRIAL 1"                  # of the pages that the terminal keeps

    def __init__(self, implement, pages=None):
        """pages: those of a real machine, instead of its own."""
        self.of, self.note, self.pages = implement, implement.note, pages
        self.terminal, self.status, self.life, self.size = None, 0.0, 0.0, 200
        self.shown, self.told, self.rate, self.alarm = None, {}, 1200, False
        self.changes = {}               # of the page that wait for their answer: {what: until when}

    def say(self, *data):
        self.of.send(TO_SCREEN, data, self.terminal, 5)

    def alive(self, first=False):
        self.say(0xFF, int(first), 3)
        self.life = self.now

    def lost(self, why):
        if self.joined or self.steps and self.terminal is not None:
            self.note("screen lost", why=why)
        self.of.uploads.pop(TO_SCREEN | (self.terminal or 0), None)
        self.joined, self.terminal, self.shown, self.told, self.changes = False, None, None, {}, {}
        self.begin(self.now)

    def joining(self):
        yield None
        while self.terminal is None:
            yield "status"
        self.of.send(MASTER, [1])
        self.alive(True)
        self.say(0xC7)                  # how large is it?
        answer = yield 0xC7
        self.size = int.from_bytes(answer[4:6], "little")
        self.say(0xC2)
        keys = (yield 0xC2)[7]
        pages = self.pages or self.draw(self.size)
        self.say(0xC0, 0xFF, *struct.pack("<I", len(pages)))
        answer = yield 0xC0
        self.note("screen", address=self.terminal, version=answer[1], size=self.size, keys=keys, pages=len(pages))
        if answer[2]:
            return self.note("refused", at="the memory", answer=answer.hex())
        kept = False
        if not self.pages:
            self.say(0xD1, *self.LABEL)
            kept = not (yield 0xD1)[5]
        if not kept:
            self.of.hand_over(TO_SCREEN, self.terminal, b"\x11" + pages)
            yield "handed over"
            self.say(0x12)
            answer = yield 0x12
            if answer[1]:
                return self.note("refused", at="the pages", answer=answer.hex())
            if not self.pages:
                self.say(0xD0, *self.LABEL)
                if (yield 0xD0)[5]:
                    self.note("refused", at="to keep the pages")
        self.joined, self.told = True, {}
        self.note("on the screen", pages=len(pages), kept=kept)

    def heard(self, source, data):
        self.now = self.of.now
        if data[0] == 0xFE:             # its status, every second
            if self.terminal in (None, source):
                self.status = self.now
                shown = int.from_bytes(data[2:4], "little") if data[1] == self.of.address else None
                if shown != self.shown:
                    self.note("shows", mask=shown)
                    self.shown = shown
                if self.waits == "status":
                    self.terminal = source
                    self.go_on(data)
        elif source != self.terminal:
            return
        elif data[0] == self.waits:
            self.go_on(data)
        elif data[0] in (0x00, 0x01):   # a key, or a button on the page
            what, code, i, on, number = struct.unpack("<BBHHB", data[:7])
            self.note("key", kind="sb"[what], code=code, object=i, mask=on, number=number)
            self.say(*data[:7])         # that it was understood
            if code == 1:
                self.pressed(i)
        elif data[0] == 0x05:           # a number was entered
            i, value = struct.unpack("<xHxI", data)
            self.note("number", object=i, value=value)
            self.say(*data)
            if i == self.RATE:
                self.rate = self.told[self.RATE] = value
        elif data[0] in (0xA8, 0xB3, 0xAD):
            at = 3 if data[0] == 0xB3 else 1
            self.changes.pop(self.MAIN if data[0] == 0xAD else int.from_bytes(data[at:at + 2], "little"), None)
            wrong = data[{0xA8: 3, 0xB3: 5, 0xAD: 3}[data[0]]]
            if wrong:
                self.note("refused", at="a change of the page", answer=data.hex())

    def pressed(self, key):
        if key == self.AUTO:
            self.of.switch(not self.of.automatic_now)
        elif key in (self.BOOM, self.BUTTON):
            self.of.master = 1 - self.of.master
        elif key == self.OK:
            self.alarm = False

    def tick(self, now):
        self.hurry(now)
        if self.terminal is None:
            return
        if now - self.status > 3:
            return self.lost("no status of it for 3 s")
        if now - self.life >= 1:
            self.alive()
        if not self.joined or self.pages:
            return
        for what in [w for w, until in self.changes.items() if now >= until]:       # it, or its answer, was lost: once more
            self.note("no answer", to=f"a change of the page: {what}")
            del self.changes[what]
            self.told.pop(what, None)
            if what == self.STATE:
                self.of.uploads.pop(TO_SCREEN | self.terminal, None)
        for what, value in ((self.MAIN, self.ALARM if self.alarm else self.MAIN), (self.OPEN, sum(self.of.real)), (self.RATE, self.rate),
                            (self.STATE, f"{'Automatic' if self.of.automatic_now else 'By hand'}, boom {'on' if self.of.master else 'off'}")):
            if self.told.get(what) == value or TO_SCREEN | self.terminal in self.of.uploads:
                continue
            self.told[what] = value
            self.changes[what] = now + CHANGED_WITHIN
            if what == self.MAIN:
                self.say(0xAD, *struct.pack("<HH", 0, value))
            elif what in (self.OPEN, self.RATE):
                self.say(0xA8, *struct.pack("<HBI", what, 0xFF, value))
            else:                       # more than one frame
                self.of.hand_over(TO_SCREEN, self.terminal, struct.pack("<BHH", 0xB3, what, len(value)) + value.encode())

    def draw(self, size):
        """Its pages for a terminal of so many points: numbered objects that lie on each other. Laid out on 200 x 200."""
        out, black, white, green, grey, yellow, red = [], 0, 1, 2, 7, 14, 12
        fonts = ((6, 8), (8, 8), (8, 12), (12, 16), (16, 16), (16, 24), (24, 32), (32, 32), (32, 48), (48, 64), (64, 64))

        def at(n):
            return round(n * size / 200)

        def add(i, kind, form, *values, children=()):
            out.append(struct.pack("<HB" + form, i, kind, *values) + b"".join(struct.pack("<Hhh", *c) for c in children))

        def font(i, high, colour):
            k = max((k for k, (w, h) in enumerate(fonts) if h <= at(high) and w <= at(high * 0.7)), default=0)
            add(i, 23, "BBBBB", colour, k, 0, 0, 0)

        def words(i, s, wide, high, f):
            s = s.encode()
            add(i, 11, "HHBHBHBH", at(wide), at(high), white, f, 1, 0xFFFF, 0, len(s))      # without a ground of its own
            out.append(s + b"\0")
        font(23001, 18, black)
        font(23002, 12, black)
        font(23003, 18, red)
        title = self.of.what.title or "Trial"
        words(11001, title, 180, 20, 23001)
        words(11002, "Valves open", 110, 14, 23002)
        words(11003, "l/ha", 40, 14, 23002)
        words(self.STATE, "-".ljust(24), 180, 14, 23002)
        words(11005, "BOOM", 56, 14, 23002)
        words(11006, "The tank is empty", 190, 20, 23003)
        for i, s in ((11007, "AUTO"), (11008, "BOOM"), (11009, "OK")):
            s = s.encode()
            add(i, 11, "HHBHBHBH", 60, 16, white, 23004, 1, 0xFFFF, 0, len(s))
            out.append(s + b"\0")
        add(23004, 23, "BBBBB", black, 2, 0, 0, 0)          # a key is as large as the terminal makes it
        add(self.OPEN, 12, "HHBHBHIifBBBB", at(50), at(14), white, 23002, 1, 0xFFFF, 0, 0, 1.0, 0, 0, 2, 0)
        add(self.RATE, 9, "HHBHBHIIIifBBBBB", at(60), at(18), yellow, 23002, 0, 0xFFFF, self.rate, 500, 4000, 0, 0.1, 1, 0, 2, 1, 0)
        add(self.BUTTON, 6, "HHBBBBBB", at(60), at(30), green, black, 9, 0, 1, 0, children=[(11005, at(4), at(8))])
        for i, name, code in ((self.AUTO, 11007, 1), (self.BOOM, 11008, 2), (self.OK, 11009, 3)):
            add(i, 5, "BBBB", grey, code, 1, 0, children=[(name, 4, 20)])
        for i, keys in ((4001, (self.AUTO, self.BOOM)), (4002, (self.OK,))):
            add(i, 4, f"BBB{len(keys)}H", grey, len(keys), 0, *keys)
        page = [(11001, at(10), at(8)), (11002, at(10), at(50)), (self.OPEN, at(130), at(50)), (self.RATE, at(10), at(80)), (11003, at(80), at(82)),
                (self.STATE, at(10), at(115)), (self.BUTTON, at(10), at(150))]
        add(self.MAIN, 1, "BHBB", white, 4001, len(page), 0, children=page)
        add(self.ALARM, 2, "BHBBBB", yellow, 4002, 0, 0, 1, 0, children=[(11006, at(5), at(80))])
        add(11010, 11, "HHBHBHBH", 60, 16, white, 23004, 1, 0xFFFF, 0, 5)
        out.append(b"TRIAL\0")
        add(0, 0, "BBHBBB", white, 1, self.MAIN, 1, 0, 1, children=[(11010, 0, 0)])
        out.append(b"en")
        return b"".join(out)


class Implement(Talk):
    """Everything but the card: hears frames, says frames, and is told the time."""

    def __init__(self, say, note, describe, width=1.5, on=0.5, off=0.4, from_right=False, says="valves", screen=None):
        """describe(version): the DDOP. width: of a section in m, where that does not say it. from_right: its first section is
        the rightmost. says: "switches" for one that tells how its sections are switched, though the main switch is off. screen: "own" for pages
        on a virtual terminal, or those of a real machine."""
        self.say, self.note, self.describe, self.delay, self.says = say, note, describe, (off, on), says
        self.what = Description(describe(3))
        self.address = 0x86
        self.places(round(width * 1000), from_right)
        n = self.n = len(self.sections)
        self.automatic_now, self.set_work, self.stored = 0, 0, {}
        self.wanted, self.real, self.due = [0] * n, [0] * n, [None] * n
        self.master, self.own, self.stuck, self.allow = 1, [0] * n, {}, 1
        self.reports = {}               # (element, DDI): [seconds between, change that is told, last value, last time]
        self.task_controller = None
        self.status, self.told, self.life = 0.0, None, 0.0      # last heard of it; its last status; ours
        self.uploads, self.speeds = {}, {}                      # what is on its way: {message | to whom: bytes}
        self.screen = Screen(self, None if screen == "own" else screen) if screen else None

    def places(self, width, from_right):
        """The sections from left to right, each as (its element, its middle, its width) in mm."""
        them = [e for e in self.what.elements.values() if e.kind == SECTION]
        widths = [next((e.fixed[w] for w in WIDTHS if e.fixed.get(w)), width) for e in them]
        at, middles = -sum(widths) / 2, []
        for w in widths:
            middles.append(round(at + w / 2))
            at += w
        if from_right:
            middles = [-m for m in middles]
        self.sections = sorted(((e, e.fixed.get(OFFSET_Y, m), w) for e, m, w in zip(them, middles, widths)), key=lambda s: s[1])

    # --- the bus

    def send(self, pgn, data, to=EVERYONE, priority=6):
        size = 3 if pgn == REQUEST else 8       # every other message is filled up
        if pgn & 0xFF00 < 0xF000:
            pgn = pgn & 0x3FF00 | to
        self.say(priority << 26 | pgn << 8 | self.address, bytes(data).ljust(size, b"\xff"))

    def process(self, *data):
        self.send(PROCESS_DATA, data, self.task_controller, 3)

    def about(self, command, element, ddi, *data):
        self.process(command | (element & 15) << 4, element >> 4, *struct.pack("<H", ddi), *data)

    def tell(self, element, ddi):
        self.about(3, element, ddi, *struct.pack("<I", self.get(element, ddi) & 0xFFFFFFFF))

    def claim(self, now):
        self.send(CLAIM, struct.pack("<Q", self.what.name))
        self.note("claims", address=self.address)
        self.lost("it has another address now")
        self.begin(now + 6)             # the first seconds on the bus are for the others
        if self.screen:
            self.screen.now = now
            self.screen.lost("it has another address now")

    def lost(self, why):
        """Without a task controller nobody switches the sections by the map: the boom is shut, and the driver's again."""
        if self.joined:
            self.note("lost", why=why)
        self.switch(0)
        self.joined, self.reports = False, {}
        self.uploads.pop(PROCESS_DATA | (self.task_controller or 0), None)

    def joining(self):
        """The steps to the task controller in their order."""
        yield None
        self.task_controller = None
        while self.task_controller is None:
            yield "status"
        self.send(MASTER, [1])
        self.alive()
        self.process(0x00)
        answer = yield 0x10
        self.note("task controller", address=self.task_controller, version=answer[1], booms=answer[5], sections=answer[6])
        self.send(REQUEST, LANGUAGE.to_bytes(3, "little"), self.task_controller)
        self.process(0x01)              # does it know a description of ours from another day?
        yield 0x11
        self.process(0x21)
        yield 0x31
        what = b"\x61" + self.describe(min(answer[1], 4))
        self.process(0x41, *struct.pack("<I", len(what) - 1))
        if (yield 0x51)[1]:
            return self.note("refused", at="the size", size=len(what) - 1)
        self.hand_over(PROCESS_DATA, self.task_controller, what)
        answer = yield 0x71
        if answer[1]:
            return self.note("refused", at="the description", answer=answer.hex())
        self.process(0x81, 0xFF)
        answer = yield 0x91
        if answer[1]:
            return self.note("refused", at="to work with it", answer=answer.hex())
        self.joined = True
        self.note("joined", title=self.what.title, size=len(what) - 1, sections=self.n)

    def alive(self):
        self.process(0xFF, 0xFF, 0xFF, 0xFF, *(self.told or bytes(4)))
        self.life = self.now

    def heard(self, can_id, data, now):
        self.now = now
        source, pgn, to = can_id & 255, can_id >> 8 & 0x3FFFF, EVERYONE
        if pgn & 0xFF00 < 0xF000:
            pgn, to = pgn & 0x3FF00, pgn & 255
        if to not in (EVERYONE, self.address) or len(data) < 8 and pgn != REQUEST:
            return
        if pgn == REQUEST:
            if int.from_bytes(data[:3], "little") == CLAIM:
                self.send(CLAIM, struct.pack("<Q", self.what.name))
        elif pgn == CLAIM:
            if source == self.address:          # the smaller name keeps the address
                if struct.unpack("<Q", data)[0] < self.what.name:
                    self.address += 1
                    self.claim(now)
                else:
                    self.send(CLAIM, struct.pack("<Q", self.what.name))
        elif pgn in SPEEDS:
            self.speeds[SPEEDS[pgn]] = int.from_bytes(data[:2], "little")
        elif pgn in (PARTS, MORE_PARTS):
            self.parts(source, data)
        elif pgn == FROM_SCREEN and self.screen:
            self.screen.heard(source, data)
        elif pgn == ANSWER and self.screen and source == self.screen.terminal:
            if data[0] == 1 and int.from_bytes(data[5:8], "little") == TO_SCREEN:
                self.screen.now = now
                self.screen.lost("it does not know it any more")
        elif pgn == PROCESS_DATA and data[0] == 0xFE:         # its status, every two seconds
            if self.task_controller in (None, source):
                self.status, self.told = now, data[4:8]
                if self.waits == "status":
                    self.task_controller = source
                    self.go_on(data)
        elif pgn == PROCESS_DATA and source == self.task_controller:
            self.asked(data)

    def hand_over(self, pgn, to, what):
        """More than a frame holds: it asks for the parts."""
        self.uploads[pgn | to] = what
        if len(what) <= 1785:
            self.send(PARTS, struct.pack("<BHBB", 16, len(what), (len(what) + 6) // 7, 255) + pgn.to_bytes(3, "little"), to, 7)
        else:
            self.send(MORE_PARTS, struct.pack("<BI", 20, len(what)) + pgn.to_bytes(3, "little"), to, 7)

    def parts(self, source, data):
        """The other one asks for so many parts, from this one on; or it has them all, or gives up."""
        which = int.from_bytes(data[5:8], "little") | source
        what = self.uploads.get(which)
        if what is None:
            return
        pages = self.screen and self.screen.waits == "handed over" and source == self.screen.terminal
        if pages:
            self.screen.now = self.now
        if data[0] == 17:
            first, part = data[2], PART
        elif data[0] == 21:
            first, part = int.from_bytes(data[2:5], "little"), MORE_PART
            if data[1]:
                self.send(MORE_PARTS, bytes([22, data[1]]) + (first - 1).to_bytes(3, "little") + data[5:8], source, 7)
        else:
            if data[0] == 255:
                self.note("refused", at="the parts", answer=data.hex())
            del self.uploads[which]
            if data[0] in (19, 23) and pages:
                self.screen.go_on(None)
            return
        if pages:                       # it takes its time, but it goes on
            self.screen.until = self.now + ANSWER_WITHIN
        for i in range(data[1]):
            at = (first - 1 + i) * 7
            self.send(part, bytes([first + i if part == PART else i + 1]) + what[at:at + 7], source, 7)

    def asked(self, data):
        if data[0] == self.waits:
            return self.go_on(data)
        if data[0] == 0x00:             # which version we are: of 2017, with one boom
            return self.process(0x10, 4, 0xFF, 0, 0, 1, min(self.n, 255), 0)
        command, element = data[0] & 15, data[0] >> 4 | data[1] << 4
        ddi, value = struct.unpack("<HI", data[2:8])
        if command == 0xD:
            return self.note("not known to it", answer=data.hex())
        if command < 2 or not self.joined:
            return
        settable = self.what.elements[element].live.get(ddi) if element in self.what.elements else None
        if settable is None or not settable and command in (3, 10):
            self.note("asks for what is not there", element=element, ddi=ddi, command=command)
            why = 2 if element not in self.what.elements else 4 if settable is None else 16     # no such element, no such value, not to be set
            return self.about(0xD, element, ddi, why, command)
        if command in (4, 8):
            self.reports.setdefault((element, ddi), [0, 0, None, self.now])[command == 8] = value if command == 8 else value / 1000
        if command in (2, 4):
            self.tell(element, ddi)
        elif command in (3, 10):
            self.set(element, ddi, value)
            if command == 10:
                self.about(0xD, element, ddi, 0, command)

    # --- the boom

    def under(self, element):
        """The numbers of the sections that belong to an element; one without any speaks for all of them."""
        def within(e):
            while e and e.number != element:
                e = e.parent
            return e
        return [i for i, (e, _, _) in enumerate(self.sections) if within(e)] or range(self.n)

    def get(self, element, ddi):
        at = next((i for i, s in enumerate(self.sections) if s[0].number == element), None)
        for first, states in ((SECTIONS, self.shown()), (SET_SECTIONS, self.wanted)):
            if first <= ddi < first + BLOCKS:   # two bits a section, from the left; 3: not there
                states = [states[i] for i in self.under(element)][(ddi - first) * 16:]
                return sum((states[i] if i < len(states) else 3) << 2 * i for i in range(16))
        if ddi == CONTROL:
            return self.automatic_now
        if ddi == SET_WORK:
            return self.set_work
        if ddi == WORK:
            return self.real[at] if at is not None else int(any(self.real))
        if ddi == OFFSET_Y and at is not None:
            return self.sections[at][1]
        if ddi in WIDTHS:
            return self.sections[at][2] if at is not None else sum(s[2] for s in self.sections)
        return self.stored.get((element, ddi), 0)

    def shown(self):
        if self.says == "valves" or self.master:
            return self.real
        return self.wanted if self.automatic_now else self.own

    def set(self, element, ddi, value):
        at = next((i for i, s in enumerate(self.sections) if s[0].number == element), None)
        block = next((ddi - first for first in (SECTIONS, SET_SECTIONS) if first <= ddi < first + BLOCKS), None)
        before = list(self.wanted)
        if ddi == CONTROL:
            if value != self.automatic_now:
                self.note("switched by it", auto=value, allowed=self.allow)
            self.switch(value and self.allow)
        elif ddi == SET_WORK:
            self.set_work = value
        elif ddi == WORK and at is not None:
            self.wanted[at] = int(value == 1)
        elif block is not None:
            for bit, i in enumerate(list(self.under(element))[block * 16:block * 16 + 16]):
                if value >> 2 * bit & 3 < 2:
                    self.wanted[i] = value >> 2 * bit & 1
        else:
            self.stored[element, ddi] = value
        if self.wanted != before:
            self.note("wanted", sections="".join(map(str, self.wanted)), auto=self.automatic_now)

    def switch(self, on):
        """To automatic or back. Nothing that was wanted before counts, and by hand the boom is shut until the driver opens it."""
        on = int(bool(on and self.joined))
        if on != self.automatic_now:
            self.note("automatic" if on else "by hand")
            self.wanted, self.own, self.set_work, self.automatic_now = [0] * self.n, [0] * self.n, 0, on

    def order(self, line):
        """What the driver does at the implement's own terminal."""
        what, *rest = line.split()
        self.note("driver", does=line.strip())
        if what == "auto":
            self.switch(int(rest[0]))
        elif what == "stuck":
            self.stuck.pop(int(rest[0]) - 1, None)
            if rest[1] != "-":
                self.stuck[int(rest[0]) - 1] = int(rest[1])
        elif what == "own":
            self.own = [int(c) for c in rest[0]]
        elif what == "alarm" and self.screen:
            self.screen.alarm = True
        elif what in ("master", "allow"):
            setattr(self, what, int(rest[0]))

    def valves(self, now):
        before = list(self.real)
        boom = not self.automatic_now or self.set_work or not any(SET_WORK in e.live for e in self.what.elements.values())
        for i in range(self.n):
            to = self.stuck.get(i, int(bool(self.master and boom and (self.wanted if self.automatic_now else self.own)[i])))
            if to == self.real[i]:
                self.due[i] = None
            elif self.due[i] is None:
                self.due[i] = now + self.delay[to]
            if self.due[i] is not None and now >= self.due[i]:
                self.real[i], self.due[i] = to, None
        if self.real != before:
            self.note("valves", sections="".join(map(str, self.real)))

    # --- the time

    def tick(self, now):
        self.hurry(now)
        if self.screen:
            self.screen.tick(now)
        if self.task_controller is not None:
            if now - self.status > TOLD_WITHIN:
                self.lost("no status of it for 6 s")
                self.task_controller = None
                self.begin(now)
            elif now - self.life >= 2:
                self.alive()
        self.valves(now)
        for (element, ddi), report in self.reports.items():
            every, change, last, at = report
            value = self.get(element, ddi)
            if change and value != last or every and now - at >= every:
                report[2:] = value, now
                self.tell(element, ddi)


def read_all(card, heard):
    """Every frame that waits. One a round would be too few while others say a lot: what the implement answers would come seconds late."""
    with contextlib.suppress(BlockingIOError):
        while True:
            can_id, size, data = FRAME.unpack(card.recv(16))
            if can_id >> 31:            # the long numbers of the ISOBUS
                heard(can_id & (1 << 29) - 1, data[:size])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("card")
    p.add_argument("--pool", help="the DDOP of a real machine")
    p.add_argument("--sections", type=int, default=8)
    p.add_argument("--width", type=float, default=1.5, help="of a section, in m")
    p.add_argument("--from-right", action="store_true")
    p.add_argument("--says", choices=("valves", "switches"), default="valves")
    p.add_argument("--on", type=float, default=0.5, help="seconds until a valve is open")
    p.add_argument("--off", type=float, default=0.4)
    p.add_argument("--screen", help="own, or the pages of a real machine")
    p.add_argument("--dir", default="/run/implement")
    a = p.parse_args()
    os.makedirs(a.dir, exist_ok=True)
    if not os.path.exists(f"{a.dir}/orders"):
        os.mkfifo(f"{a.dir}/orders")
    orders = os.open(f"{a.dir}/orders", os.O_RDWR | os.O_NONBLOCK)
    log = open(f"{a.dir}/log", "a", buffering=1)

    def note(what, **more):
        log.write(json.dumps({"t": round(time.monotonic(), 3), "what": what, **more}) + "\n")

    def describe(version):
        if a.pool:
            with open(a.pool, "rb") as f:
                return f.read()
        return sprayer(a.sections, a.width, version)

    def plugged_in():
        it = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
        it.bind((a.card,))
        it.setblocking(False)
        return it, socket.if_nametoindex(a.card)
    card, which = plugged_in()
    waiting = collections.deque()

    def say(can_id, data):
        waiting.append(FRAME.pack(can_id | socket.CAN_EFF_FLAG, len(data), data))
    pages = a.screen
    if pages not in (None, "own"):
        with open(pages, "rb") as f:
            pages = f.read()
    it = Implement(say, note, describe, a.width, a.on, a.off, a.from_right, a.says, pages)
    note("power on", title=it.what.title, places=[s[1:] for s in it.sections])
    it.claim(time.monotonic())
    down, spoken = False, 0.0
    while True:
        ready, _, _ = select.select([card, orders], [], [], 0.001 if waiting else 0.01)
        now = time.monotonic()
        if card in ready:
            try:
                read_all(card, lambda can_id, data: it.heard(can_id, data, now))
            except OSError as e:
                if not down:
                    note("the cable", error=errno.errorcode.get(e.errno))
                down = True
                time.sleep(0.1)
        if down:                        # the whole card may have been away: then it is another one now
            with contextlib.suppress(OSError):
                if socket.if_nametoindex(a.card) != which:
                    card.close()
                    card, which = plugged_in()
        if orders in ready:
            for line in os.read(orders, 4096).decode().splitlines():
                it.order(line)
        it.tick(now)
        for _ in range(8):              # at 250 kbit/s a frame takes half a millisecond
            if not waiting:
                break
            try:
                card.send(waiting[0])
                waiting.popleft()
                down = False
                time.sleep(0.0005)
            except OSError as e:
                if e.errno != errno.ENOBUFS:
                    waiting.clear()     # nobody hears it, and later it would be wrong
                break
        if now - spoken > 1 and it.speeds:
            note("speed", **it.speeds)
            it.speeds, spoken = {}, now


if __name__ == "__main__":
    main()
