"""The scenario terminal: a fertiliser spreader's own terminal on a serial cable, worked with on a field (run.py starts it).

The terminal is an imitation of a QUANTRON-E2 that speaks TUVR, with its own reading and writing of the protocol. It does what a
real one did on a bench on 2027-01-01 and 02: it opens sections only while spreading is started at it, keeps in mind what it was told
before that, opens an outer section only together with the one inside of it, says by itself what has changed, and leaves its sections
open when nobody talks to it any more.
"""
import contextlib
import json
import select
import threading
import time
import urllib.request

from implement_trial import begin, inner, painted, soon, sprayed, square, watcher
from screen_trial import Finger

WIDTHS = (3.8, 3.2, 3.2, 3.8)       # m, as that terminal said
LONG = 200                          # m of a pass inside the boundary
MARK = 0x10


def framed(function, data):
    body = bytes([0xAA, function, *data])
    body += (sum(body) & 0xFFFF).to_bytes(2, "little")
    return bytes([MARK]) + (b"\x8f" + body).replace(b"\x10", b"\x10\x10") + b"\x10\x03"


def unframed(data):
    """The whole questions in what came, what is left of the last one, and how many bytes belong to none."""
    found, junk = [], 0
    while True:
        at = data.find(b"\x10\x8e\xaa")
        if at < 0:
            keep = data[-2:] if data[-2:] == b"\x10\x8e" else data[-1:] if data[-1:] == b"\x10" else b""
            return found, keep, junk + len(data) - len(keep)
        junk, data, body, i = junk + at, data[at:], bytearray(), 2
        while i < len(data) - 1 and not (data[i] == MARK and data[i + 1] != MARK):
            body.append(data[i])
            i += 2 if data[i] == MARK else 1
        if i >= len(data) - 1:
            return found, data, junk
        if data[i + 1] == 3 and len(body) >= 4 and sum(body[:-2]) & 0xFFFF == int.from_bytes(body[-2:], "little"):
            found.append((body[1], bytes(body[2:-2])))
        else:
            junk += i + 2
        data = data[i + 2:]


def made(run):
    """The two things on the other end of the cable, on run.py's USB plug."""
    class Line(run.Receiver):
        """Only hears: a CAN adapter that never answers, as the analyzers with a CH340."""
        name = "line"

        def __init__(self, vm):
            self.heard = bytearray()
            super().__init__(vm)

        def run(self):
            while select.select([self.sock], [], []) and (got := self.sock.recv(65536)):
                self.heard += got

    class Quantron(run.Receiver):
        name = "quantron"

        def __init__(self, vm, clock):
            self.clock, self.rest, self.junk = clock, b"", 0
            self.started, self.greeted, self.rate, self.speed = False, 0, 5000, None
            self.wanted, self.open = "0000", "0000"
            self.changes, self.orders, self.heard = [(0.0, "0000")], [], threading.Event()
            super().__init__(vm)

        def run(self):
            with contextlib.suppress(OSError):          # the machine is off
                while select.select([self.sock], [], []) and (got := self.sock.recv(65536)):
                    found, self.rest, junk = unframed(self.rest + got)
                    self.junk += junk
                    for function, data in found:
                        self.take(function, data)

        def say(self, function, data):
            self.sock.sendall(framed(function, data))

        def states(self):
            self.say(0x06, [0x80, 4, 0, int(self.open[::-1], 2)])

        def set(self):
            """What is open now: nothing while it is stopped, and no outer section without the one inside of it."""
            a, b, c, d = (self.started and x == "1" for x in self.wanted)
            now = "".join("01"[x] for x in (a and b, b, c, c and d))
            if now != self.open:
                self.open = now
                self.changes.append((self.clock(), now))
                print(f"     [{self.changes[-1][0]:.1f}] the spreader: {now}", flush=True)
                self.say(0x55, [1, 6, 5, 0, int(now[::-1], 2), 0, 0, 0x80])

        def take(self, function, data):
            self.heard.set()
            if function == 0x00:
                self.say(0, [data[0] if data else 0xFF, self.started, *bytes(6), *(self.rate if self.started else 0).to_bytes(4, "little"), 0, 0])
            elif function == 0x01 and not data:
                self.say(1, b"QuantronE2\0\0\x1f\x02\0\0\x02\x01")
            elif function == 0x04 and len(data) == 2:       # the width of a section, in mm; of one it has not it says an inner one's
                number = int.from_bytes(data, "little")
                self.say(4, [*data, *round(1000 * WIDTHS[number - 1 if 1 <= number <= 4 else 1]).to_bytes(4, "little"), 1])
            elif function == 0x80 and len(data) == 10:
                self.greeted = data[8]
            elif function == 0x81 and len(data) == 5:
                self.speed = int.from_bytes(data[:4], "little") * 0.0036 if data[4] else None
            elif function == 0x05:
                if len(data) == 4 and self.greeted & 1:
                    self.rate = int.from_bytes(data, "little")
                self.say(5, self.rate.to_bytes(4, "little"))
            elif function == 0x06 and not data:
                self.states()
            elif function == 0x06 and len(data) == 4 and self.greeted & 2:
                self.wanted = f"{data[3] & 15:04b}"[::-1]
                self.orders.append((self.clock(), self.wanted))
                self.states()       # first what was open until now
                self.set()
            else:
                self.say(0xE0, [3])

        def key(self, start):
            """Start/Stop at the terminal."""
            self.started = start
            self.set()
    return Line, Quantron


def trial(run, a, out, ports):
    check, wait = run.check, run.wait
    Line, Quantron = made(run)
    vm, tractor, seen, page = begin(run, a, out, ports, "terminal", cards=False)

    def agio(what, arg=""):
        """As the program's own windows ask."""
        ask = urllib.request.Request(f"http://127.0.0.1:{ports[0]}/agio?client={seen.client}&what={what}", arg.encode(), {"Host": f"localhost:{ports[0]}"})
        with urllib.request.urlopen(ask, timeout=20) as r:
            return json.load(r)

    def link():
        return next(x for x in agio("com.look")["links"] if x["use"] == "terminal")

    def there():
        t = seen.now.terminal
        return t and t.answers and t.sections == 4

    # --- a serial CAN adapter, and the program looks on every cable for a terminal
    line = Line(vm)
    line.plug()
    check("terminal: it is switched on, to be found by itself", agio("com.set", "terminal|auto|0|1|auto"), link())
    asked = b"\x10\x8e\xaa"
    soon(run, "the program to ask there", 40, lambda: asked in line.heard)
    check("terminal: the program looks for one on a free cable", asked in line.heard, (link(), bytes(line.heard[:80]), vm.out_of("ls -l /dev/ttyUSB*")))
    found = vm.api("test")["canPorts"]
    vm.job("settings", {"can": found[0]["id"]})
    start = b"\xaa\x55\x12\x05\x02"
    soon(run, "the adapter's first words", 30, lambda: start in line.heard)
    time.sleep(20)
    after = bytes(line.heard).partition(start)[2]
    speed = vm.out_of("stty -F /dev/ttyUSB0 speed; stat -c '%a %G' /dev/ttyUSB0")
    check("terminal: a CAN adapter is left alone, and keeps its speed", start in line.heard and asked not in after and speed.split() == ["2000000", "600", "dialout"], (speed, after[:200], link()))
    vm.job("settings", {"can": ""})
    line.heard.clear()
    soon(run, "the program to ask there again", 40, lambda: asked in line.heard)
    check("terminal: as a CAN adapter no more, the cable is free again", asked in line.heard, (link(), vm.out_of("ls -l /dev/ttyUSB*")))
    line.pull()

    # --- the spreader
    spreader = Quantron(vm, seen.clock)
    t = time.monotonic()
    spreader.plug()
    soon(run, "the terminal to be found", 60, there)
    print(f"     found after {time.monotonic() - t:.1f} s: {seen.now.terminal}", flush=True)
    check("terminal: the QUANTRON is found by itself, with its 4 sections", there() and "TUVR" in seen.now.terminal.name, (seen.now.terminal, link(), vm.out_of("journalctl -b --no-pager -u agopenweb -o cat | grep Serial | tail -n 12")))
    spreader.junk = 0
    soon(run, "the widths of its sections", 30, lambda: seen.now.terminal.widths)
    check("terminal: it says how wide each of its sections is", seen.now.terminal.widths == list(WIDTHS), seen.now.terminal)

    # --- the driver takes them over with one touch, on the implement's page of the sections
    page.send("config.set|tool.numSections:2", "config.set|tool.sectionWidth:0,700", "config.set|tool.sectionWidth:1,700")
    time.sleep(2)
    vm.sh("systemctl stop aow-kiosk", 60)
    page.close()
    finger = Finger(vm)
    vm.sh("systemctl start aow-kiosk")
    soon(run, "the page", 90, lambda: finger.place("#ln-vehicle"), 3)
    time.sleep(8)
    finger.value("""(() => { lnOpen('toolcfg', 'ln-vehicle', () => populateToolCfg(true));
        for (const tab of ['tc-tool', 'tcs-sections']) {
            const e = document.querySelector(`#toolcfg .cfg-tab[data-tab="${tab}"]`);
            e.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true }));
            e.dispatchEvent(new PointerEvent('pointercancel'));
        } return 1; })()""")
    soon(run, "the button", 15, lambda: finger.place("#tc-terminal button"))
    sections = "JSON.stringify(config.tool.sectionWidths.slice(0, config.tool.numSections).map(Math.round))"
    before = finger.value(sections)
    vm.shot("sections")
    check("terminal: the page of the sections offers them", before == "[700,700]" and finger.touch("#tc-terminal button"), (before, finger.wrong))
    soon(run, "the implement to have them", 15, lambda: finger.value(sections) == "[380,320,320,380]")
    vm.shot("taken")
    check("terminal: one touch gives the implement the same sections", finger.value(sections) == "[380,320,320,380]", (finger.value(sections), finger.wrong))
    check("terminal: then there is nothing left to take over", not finger.place("#tc-terminal button"), finger.value("document.querySelector('#tc-terminal').textContent"))
    page = run.in_control(vm, watcher(run, seen))
    soon(run, "the terminal on the other page", 20, there)
    page.send("config.set|tool.lookAheadOn:0.5", "config.set|tool.lookAheadOff:0.4", "profile.save")
    check("terminal: the rate that is set there is shown", soon(run, "the rate", 15, lambda: seen.now.terminal.rate == 500), seen.now.terminal)
    agio("com.rate", "250")
    check("terminal: the rate is set from the tablet", soon(run, "the new rate", 15, lambda: spreader.rate == 2500 and seen.now.terminal.rate == 250), (spreader.rate, seen.now.terminal))

    # --- the field: passes of 14 m; the second lies half over the first, and the edge of no section just on that of worked ground
    page.send("field.new|Spreader")
    time.sleep(3)
    page.send(f"boundary.fromMapPoints|-8,20;80,20;80,{20 + LONG};-8,{20 + LONG}")
    time.sleep(2)
    page.send("field.startJob|Spreader\tSpraying\ttrial\tSpraying Spreader")
    time.sleep(3)
    page.send("section.master")
    began, apart = tractor.metres, (6.6, 14, 14, 14)
    for i, width in enumerate((*apart, 0)):
        tractor.line(LONG + 40)
        if width:
            tractor.arc(width / 2, 180 if i % 2 == 0 else -180)
    starts = [began]
    for width in apart:
        starts.append(starts[-1] + LONG + 40 + 3.14159 * width / 2)

    def at(number, metres):
        """Along a pass, from its beginning; it reaches the boundary after 20 m."""
        tractor.reach(starts[number - 1] + metres)
        return seen.clock()
    at(1, 70)
    # For half a second after an order the program takes it for done: that much is painted once, and no more.
    print(f"     painted before Start: {seen.now.area:.1f} m²", flush=True)
    check("terminal: before Start at the terminal nothing opens, and next to nothing is painted", spreader.open == "0000" and "1" in spreader.wanted and seen.now.area < sum(WIDTHS) * 10 / 3.6, (spreader.open, spreader.wanted, seen.now.area))
    spreader.key(True)
    at(1, 90)
    check("terminal: after Start the sections are open, and the program knows it", spreader.open == "1111" and seen.now.terminal.open == "1111", (spreader.orders[-4:], seen.now.terminal))
    check("terminal: it is told the GPS speed", spreader.speed and abs(spreader.speed - 10) < 0.3, spreader.speed)
    vm.shot("spreading")
    at(1, LONG + 35)
    check("terminal: outside the boundary they are shut", spreader.open == "0000", spreader.changes[-4:])
    t = at(2, 40)
    at(2, 110)
    check("terminal: over worked ground its half stays shut", {v for u, v in spreader.changes if u > t} <= {"1100"} and spreader.open == "1100", spreader.changes[-6:])
    spreader.key(False)
    at(2, 150)
    check("terminal: stopped at the terminal, the program knows it", spreader.open == "0000" and seen.now.terminal.open == "0000", seen.now.terminal)
    spreader.key(True)
    at(2, 165)
    check("terminal: started again it goes on by itself", spreader.open == "1100", (spreader.changes[-4:], spreader.orders[-4:]))

    # --- the cable is pulled while it spreads
    away = at(3, 80)
    check("terminal: on the third pass all are open", spreader.open == "1111", spreader.changes[-4:])
    spreader.pull()
    soon(run, "the program to know it", 15, lambda: not there())
    check("terminal: pulled, the program does not take it for there", not there(), seen.now.terminal)
    time.sleep(6)
    told = seen.since(away - 1)         # what is told bears the time of the tractor's last position, which is a little older
    check("terminal: pulled, the driver is told", any("TUVR" in x or "terminal" in x.lower() for x in told), told)
    back, n = seen.clock(), len(spreader.orders)
    spreader.plug()
    soon(run, "the terminal again", 40, lambda: there() and len(spreader.orders) > n)
    print(f"     {seen.clock() - back:.1f} s after it was plugged in again: {spreader.orders[n:n + 4]}", flush=True)
    check("terminal: plugged in again it is found", there(), (seen.now.terminal, link()))
    check("terminal: and is told to shut first", spreader.orders[n:] and spreader.orders[n][1] == "0000", spreader.orders[n:n + 4])
    known = at(3, 190)
    print("     after that:", spreader.open, [x for x in told if x], seen.since(back), flush=True)

    # --- the ground, but for the time without the cable
    ended = at(3, LONG + 38)
    time.sleep(40)          # it is saved every 30 s
    left = -sum(WIDTHS) / 2
    places = []
    for w in WIDTHS:
        places.append((round((left + w / 2) * 1000), round(w * 1000)))
        left += w
    piece = (-100, 0, 900, (LONG + 40) * 10)
    ground = painted(vm, "Spreader", *piece)
    for name, since, until in (("the first two passes", 0, away - 30), ("after the cable", known - 10, ended)):
        ticks = [x for x in seen.ticks if since <= x.t < until]
        went, truth = (sprayed(ticks, v, places, *piece) for v in ([(0.0, "1111")], spreader.changes))
        more, less = square(inner([g & w & ~t for g, w, t in zip(ground, went, truth)])), square(inner([t & w & ~g for g, w, t in zip(ground, went, truth)]))
        print(f"     {name}: spread {square(truth):.0f} m², painted and not spread {more:.1f}, spread and not painted {less:.1f}", flush=True)
        check(f"terminal: {name}: painted is what was spread", square(truth) > (3000 if since == 0 else 500) and more + less < 0.03 * square(truth), (square(truth), more, less))

    # --- the program dies while it spreads: the terminal leaves its sections open until somebody tells it to shut
    at(4, 80)
    if spreader.open == "0000":
        page.send("section.master")
    at(4, 100)
    check("terminal: on the fourth pass it spreads", "1" in spreader.open, (spreader.changes[-4:], spreader.orders[-4:]))
    n, t = len(spreader.orders), time.monotonic()
    vm.sh("systemctl kill -s KILL agopenweb")
    soon(run, "the word to shut", 60, lambda: len(spreader.orders) > n, 0.1)
    print(f"     the program died: the spreader was told to shut after {time.monotonic() - t:.1f} s", flush=True)
    check("terminal: the program died: the new one shuts the spreader first", spreader.orders[n:] and spreader.orders[n][1] == "0000" and spreader.open == "0000", spreader.orders[n:n + 4])
    vm.program_up()
    page = run.in_control(vm, watcher(run, seen))
    soon(run, "the terminal after that", 40, there)
    check("terminal: and has it again", there(), (seen.now.terminal, link()))

    # --- it is switched off as a driver does it, while it spreads
    page.send("section.manual")
    soon(run, "it to spread", 30, lambda: "1" in spreader.open)
    check("terminal: it spreads again when the driver says so", "1" in spreader.open, (seen.now, spreader.orders[-4:]))
    print("     junk on the cable since it was found:", spreader.junk, flush=True)
    vm.journal(3000)
    vm.off()
    check("terminal: switched off with the sections open, the tablet shuts them first", spreader.orders[-1][1] == "0000" and spreader.open == "0000", (spreader.orders[-4:], spreader.open))
