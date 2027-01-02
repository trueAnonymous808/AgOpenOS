"""The scenarios implement and machines of run.py: implements on the ISOBUS, from their description to the ground that is painted
on the map.

The implement is implement.py, on the other end of the cable of the CAN adapter; the task controller and the guidance program
are the real ones. A tractor of the imagination drives over a field, and at its end the painted ground is laid over the ground
that the valves really sprayed: both are known to 10 cm. The clocks are one: the program and the implement run in one machine.
"""
import base64
import collections
import contextlib
import gzip
import itertools
import json
import math
import pathlib
import struct
import threading
import time
import urllib.request
import zlib

CELL = 0.1          # m, of the program's painted ground
SPEED = 10 / 3.6    # m/s
HERE = pathlib.Path(__file__).resolve().parent


class Words:
    """Reads what WireCodec.cs writes: one letter a value, s for a text."""

    def __init__(self, data):
        self.data, self.at = data, 1

    def take(self, kinds):
        out = []
        for k in kinds:
            if k == "s":
                n, = struct.unpack_from("<i", self.data, self.at)
                out.append(self.data[self.at + 4:self.at + 4 + n].decode(errors="replace"))
                self.at += 4 + n
            else:
                out += struct.unpack_from("<" + k, self.data, self.at)
                self.at += struct.calcsize("<" + k)
        return out


Tick = collections.namedtuple("Tick", "t east north heading speed sections auto")       # of the tool; seconds of the guest's clock
State = collections.namedtuple("State", "automatic sections clients reported area terminal")     # the ISOBUS button of the program
Terminal = collections.namedtuple("Terminal", "name answers sections open rate widths")     # on a serial cable; rate in kg/ha, below 0 when it says none; widths in m


def tick(data):
    w = Words(data)
    speed = w.take("qddffB")[4]
    sections = w.take("B" * w.take("i")[0])
    w.take("fBss")
    east, north, heading, _ = w.take("ddfB")
    auto = w.take("BBBBBBB")[3]
    w.take("fBf" + "B" * 6 + "fBf" + "ffff" + "ddf")
    return Tick(w.take("d")[0] / 1000, east, north, heading, speed, tuple(sections), auto)


def state(data):
    w = Words(data)
    area = w.take("isfiBBBBBsssBBBBsd")[-1]
    w.take("ddffBffBffffBBifffffBsssBsdsBBBsBffBBfsB")
    if w.take("B")[0]:
        w.take("fiiiiB")
        for _ in range(w.take("i")[0]):
            w.take("iiff")
    if w.take("B")[0]:
        w.take("ffffffii")
        for _ in range(w.take("B")[0]):
            w.take("ssf")
        w.take("iiiisi")
    w.take("B")
    isobus = (0, 0, 0, 0)
    if w.take("B")[0]:
        *isobus, low, high = w.take("BBBII")
        isobus.append(high << 32 | low)
    if w.take("B")[0]:
        w.take("dddd")
    w.take("Bs")
    if w.take("B")[0]:
        w.take("BBBBBiifsss")
    for _ in range(w.take("B")[0]):
        w.take("sBBfff")
    if w.take("B")[0]:
        w.take("BBBii")
    w.take("fffB")
    terminal = None
    if w.take("B")[0]:
        name, answers, sections, low, high, rate = w.take("sBBIIf")
        w.take("fBfffffffB")
        widths = [round(x, 3) for x in w.take("f" * w.take("B")[0])]
        terminal = Terminal(name, answers, sections, f"{low:032b}"[::-1][:sections], rate, widths)
    return State(*isobus, area, terminal)


class Seen:
    """What the program showed, over all its pages of this trial."""

    def __init__(self):
        self.ticks, self.states, self.told, self.wrong = [], [], [], []
        self.terminal = {}          # of the implement's own screen: the last message of each kind
        self.client, self.came = "", 0.0        # the page's name to the program; when its last word of the tractor came

    def take(self, data):
        try:
            if data[0] == 2:
                self.ticks.append(tick(data))
                self.came = time.monotonic()
            elif data[0] == 7:
                self.client = Words(data).take("s")[0]
            elif data[0] == 5:
                now = state(data)
                at = self.ticks[-1].t if self.ticks else 0
                if not self.states or self.states[-1][1][:4] != now[:4]:
                    print(f"     [{at:.1f}] the program: {now}", flush=True)
                self.states.append((at, now))
            elif data[0] in (23, 25):
                text = Words(data).take("s")[0]
                self.told.append((self.ticks[-1].t if self.ticks else 0, text))
                print(f"     [{self.told[-1][0]:.1f}] the driver reads: {text}", flush=True)
            elif data[0] == 26:
                message = json.loads(Words(data[1:]).take("s")[0])
                if message["type"] == "workingSets" and message != self.terminal.get("workingSets"):
                    print("     the screen:", json.dumps(message)[:300], flush=True)
                self.terminal[message["type"]] = message
        except (struct.error, IndexError, ValueError) as e:
            self.wrong.append((data[:1].hex(), len(data), repr(e)))

    @property
    def now(self):
        return self.states[-1][1] if self.states else State(0, 0, 0, 0, 0, None)

    def clock(self):
        """The guest's, for what happens at this end of a cable."""
        return self.ticks[-1].t + time.monotonic() - self.came if self.ticks else 0.0

    def since(self, t):
        return [text for at, text in self.told if at >= t]


def watcher(run, seen):
    """A page of run.py that also reads what it is told."""
    class Watcher(run.Page):
        def _drain(self):
            self.much = b""
            super()._drain()

        def _weigh(self, got):
            super()._weigh(got)
            self.much += got
            while len(self.much) > 9:
                size, head = self.much[1] & 127, 2
                if size > 125:
                    head = 4 if size == 126 else 10
                    size = int.from_bytes(self.much[2:head], "big")
                if len(self.much) < head + size:
                    break
                if self.much[0] == 0x82 and size:
                    seen.take(self.much[head:head + size])
                self.much = self.much[head + size:]
    return Watcher


class Tractor:
    """Drives along lines and arcs, ten positions a second, and stands at the end of what it was told."""

    def __init__(self, run, module):
        self.run, self.module, self.legs = run, module, collections.deque()
        self.east = self.north = self.course = self.speed = self.metres = 0.0
        self.top, self.gone = SPEED, False
        threading.Thread(target=self.drive, daemon=True).start()

    def line(self, metres):
        self.legs.append([metres, 0.0])

    def arc(self, radius, degrees):
        """To the right; to the left with fewer than 0 degrees."""
        self.legs.append([abs(math.radians(degrees)) * radius, math.copysign(1 / radius, degrees)])

    def left(self):
        return sum(leg[0] for leg in list(self.legs))

    def drive(self):
        then = time.monotonic()
        while not self.gone:
            time.sleep(max(0, then + 0.1 - time.monotonic()))
            step, then = time.monotonic() - then, time.monotonic()
            self.speed = min(self.speed + 1.5 * step, self.top, math.sqrt(2 * 1.5 * self.left()))
            go = self.speed * step if self.left() > 0.05 else self.left()
            self.metres += go
            while go > 0 and self.legs:
                leg = self.legs[0]
                part = min(go, leg[0], 0.05)
                self.east += math.sin(self.course) * part
                self.north += math.cos(self.course) * part
                self.course += leg[1] * part
                leg[0] -= part
                go -= part
                if leg[0] < 1e-6:
                    self.legs.popleft()
            for s in self.run.sentences(self.east, self.north, math.degrees(self.course) % 360, self.speed * 3.6):
                with contextlib.suppress(OSError):
                    self.module.send("192.168.5.255", s)

    def reach(self, metres, seconds=600):
        """Waits until it has come so far, over all."""
        self.run.wait(f"{metres:.0f} m", seconds, lambda: self.metres >= metres - 0.1, 0.05)


class Implement:
    """implement.py in the guest: its start, the hands of the driver on it, and what it writes down."""

    def __init__(self, vm, args, place="/run/implement"):
        self.vm, self.args, self.place, self.at, self.log = vm, args, place, 0, []

    def put(self, path, data):
        text = base64.b64encode(gzip.compress(data, mtime=0)).decode()
        self.vm.sh("rm -f /run/put")
        for i in range(0, len(text), 3000):
            self.vm.sh(f"printf %s {text[i:i + 3000]} >>/run/put")
        self.vm.sh(f"base64 -d /run/put | gzip -d >{path}")

    def start(self):
        self.vm.sh(f"(setsid python3 /run/implement.py can1 --dir {self.place} {self.args} >>/run/implement.out 2>&1 &)")

    def stop(self):
        self.vm.sh("pkill -f '^python3 /run/implement.py' || true")

    def order(self, line):
        self.vm.sh(f"echo '{line}' >{self.place}/orders")

    def read(self):
        text = self.vm.out_of(f"tail -c +{self.at + 1} {self.place}/log 2>/dev/null | head -c 600000 | gzip | base64 -w 0; echo", 60)
        got = gzip.decompress(base64.b64decode(text))
        got = got[:got.rfind(b"\n") + 1]
        self.at += len(got)
        for line in got.splitlines():
            self.log.append(json.loads(line))
            if self.log[-1]["what"] not in ("speed", "wanted", "valves"):
                print("     the implement:", line.decode()[:200], flush=True)
        return self.log

    def last(self, *what):
        return next((x for x in reversed(self.read()) if x["what"] in what), None)

    def since(self, t, what):
        return [x for x in self.read() if x["t"] >= t and x["what"] == what]

    def valves(self):
        """When and to what they changed: from the left, a letter a section."""
        n = next(len(x["places"]) for x in self.log if x["what"] == "power on")
        out = [(0.0, "0" * n)]
        for x in self.log:
            if x["what"] == "valves":
                out.append((x["t"], x["sections"]))
            elif x["what"] == "power on" and x is not self.log[0]:      # it came back without power: all shut
                out.append((x["t"], "0" * n))
        return out


GROUND = """
import base64, pathlib, struct, sys, zlib
e0, n0, w, h = map(int, sys.argv[2:])
rows = [0] * h
for p in pathlib.Path("/data/agopenweb/AgOpenWeb/Fields", sys.argv[1]).glob("**/coverage/d/*.tile"):
    d = p.read_bytes()
    x, y = struct.unpack_from("<ii", d, 8)
    b = d[32:] if d[6] == 0 else b"".join(d[i + 2:i + 3] * int.from_bytes(d[i:i + 2], "little") for i in range(32, len(d), 3))
    for r in range(1024):
        row = y * 1024 + r - n0
        if 0 <= row < h:
            v, s = int.from_bytes(b[r * 128:r * 128 + 128], "little"), x * 1024 - e0
            rows[row] |= (v << s if s > 0 else v >> -s) & (1 << w) - 1
print(base64.b64encode(zlib.compress(b"".join(r.to_bytes((w + 7) // 8, "little") for r in rows), 9)).decode())
"""


def painted(vm, field, east, north, width, height):
    """The painted cells of a piece of the field, a number a row, its lowest bit in the west."""
    text = base64.b64encode(GROUND.encode()).decode()
    vm.sh(f"echo {text} | base64 -d >/run/ground.py")
    data = zlib.decompress(base64.b64decode(vm.out_of(f"python3 /run/ground.py '{field}' {east} {north} {width} {height}", 120)))
    n = (width + 7) // 8
    return [int.from_bytes(data[i:i + n], "little") for i in range(0, len(data), n)]


def sprayed(ticks, valves, places, east, north, width, height):
    """What the open valves went over, in the same way."""
    rows, k, lines = [0] * height, 0, []
    for middle, broad in places:
        lines.append([middle / 1000 + (i + 0.5) * CELL - broad / 2000 for i in range(round(broad / 1000 / CELL))])
    for a, b in itertools.pairwise(ticks):
        while k + 1 < len(valves) and valves[k + 1][0] <= a.t:
            k += 1
        far = math.hypot(b.east - a.east, b.north - a.north)
        if not far or far > 2 or "1" not in valves[k][1]:
            continue
        for step in range(steps := math.ceil(far / (CELL / 2))):
            f = step / steps
            e, n = a.east + (b.east - a.east) * f, a.north + (b.north - a.north) * f
            c, s = math.cos(a.heading), math.sin(a.heading)
            for line, opened in zip(lines, valves[k][1]):
                if opened == "1":
                    for x in line:
                        row, column = math.floor((n - s * x) / CELL) - north, math.floor((e + c * x) / CELL) - east
                        if 0 <= row < height and 0 <= column < width:
                            rows[row] |= 1 << column
    return rows


def as_known(valves, log, cut, shut):
    """The valves as this end of the cable can know them, and by how many seconds that differs. Each end says every 2 s that it
    is there and gives the other up 6 s after the last word that it heard; which one that was, the other does not know. So after a
    cut the implement shuts at another moment than the one at which the program has to take it for shut, and nobody can help that."""
    lost = next((x["t"] for x in log if x["what"] == "lost" and x["t"] > cut), None)
    if lost is None or shut is None:
        return valves, math.inf
    k = next((k for k, (t, v) in enumerate(valves) if t >= lost and "1" not in v), None)
    if k is None:
        return valves, math.inf
    return [*valves[:k], (valves[k][0] + shut - lost, valves[k][1]), *valves[k + 1:]], shut - lost


def inner(rows):
    """Without the cells at the edges: there the two may differ by the width of a cell."""
    thin = [r & r >> 1 & r << 1 for r in rows]
    return [0, *(a & b & c for a, b, c in zip(thin, thin[1:], thin[2:])), 0]


def square(rows):
    return sum(r.bit_count() for r in rows) * CELL * CELL


def soon(run, what, seconds, fn, every=1.0):
    """The same as wait, but without an end of the trial."""
    with contextlib.suppress(TimeoutError):
        return run.wait(what, seconds, fn, every)


def unplug(vm, both=False):
    """Takes the adapter out, and the implement's, too, if both; when that was, on the clock of the guest."""
    if vm.cards:
        out = "; ".join(f"d=$(readlink -f /sys/class/net/{c}/device); echo 1 >$d/remove" for c in (("can0", "can1") if both else ("can0",)))
    else:
        out = "ip link del can0"            # one end is never without the other
    return float(vm.out_of(f"{out}; cut -d' ' -f1 /proc/uptime", 60))


def plug_in(vm):
    vm.sh("echo 1 >/sys/bus/pci/rescan" if vm.cards else "ip link add can0 type vxcan peer name can1", 60)


def cards_lost(vm):
    """The frames that a card had no room for, and those that Linux threw away, by themselves: {card: {what: how many}}."""
    out = {}
    for card in json.loads(vm.out_of("ip -s -s -j link show | cat")):
        if card.get("ifname") in ("can0", "can1"):
            rx, tx = card["stats64"]["rx"], card["stats64"]["tx"]
            out[card["ifname"]] = {**{k: rx[k] for k in ("packets", "errors", "dropped", "over_errors", "fifo_errors") if k in rx}, "sent": tx["packets"], "not sent": tx["dropped"] + tx["errors"]}
    return out


def faults(log, lost):
    """What the two should not have had to say to each other. A card of the virtual machine holds five frames, and on a busy computer one is lost now and then: then a transfer runs out of time (reason 3),
    and it is made once more. That alone is no fault, and only as often as the cards themselves (lost: cards_lost) say that they had no room."""
    odd = [x for x in log if x["what"] in ("not known to it", "asks for what is not there", "refused", "no answer")]
    late = [x for x in odd if x["what"] == "refused" and x.get("at") == "the parts" and str(x.get("answer")).startswith("ff03")]
    if not late or any(x not in late and not (x["what"] == "no answer" and x.get("to") == "handed over") for x in odd):
        return odd
    cards = lost()
    print("     a transfer ran out of time:", odd, cards, flush=True)
    return odd if sum(c.get("over_errors", 0) for c in cards.values()) < len(late) else []


def begin(run, a, out, ports, name, cards=True, weak=False):
    """A machine with the program on it, its tractor, and a page that has the control. Without cards the two ends of the cable are a
    pair that Linux makes itself: it loses nothing, while a card of the virtual machine has room for five frames only and
    loses one now and then when much comes at once and its processor is late. No upload of a hundred thousand bytes gets through that.
    weak: all processors of the machine together do as much as one of this computer. Only without cards, then: measured like that, the
    cards lost 12 frames of a field and 127 of a trial of the screen, and the pair none, whoever went first."""
    stick = run.prepare_stick(a.image, out)
    disk = run.install(out, stick, ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    tractor = Tractor(run, run.Module(wires, "192.168.5.126"))
    vm = run.boot(out, disk, ports, name, module=wires, can=cards)
    vm.cards = cards
    if not cards:
        vm.sh("modprobe vxcan && ip link add can0 type vxcan peer name can1")       # the system switches them on, as any card
    vm.program_up()
    run.program_settings(vm, simulatorEnabled=False, isobusRuns=True)
    seen = Seen()
    page = run.in_control(vm, watcher(run, seen))
    vm.sh("systemctl start aow-kiosk")          # it only looks on
    if weak:
        run.wait("the first right to the processor", 90, lambda: vm.out_of("cat /sys/fs/cgroup/guidance.slice/cpu.weight") == "1000", 1)
        run.weaken(vm)
    return vm, tractor, seen, page


def task_controller(vm):
    """What it says of itself."""
    return vm.out_of("curl -s -m 5 -X POST -d '' 'http://127.0.0.1:5174/agio?what=iso.look'")


def trial(run, a, out, ports, name="implement", **how):
    """The scenario implement, and implementweak."""
    check, wait = run.check, run.wait
    vm, tractor, seen, page = begin(run, a, out, ports, name, **how)
    # A tool of 8 sections; what is on its way to the valves is not late with the look ahead of their own time.
    page.send("config.set|tool.numSections:8", *(f"config.set|tool.sectionWidth:{i},150" for i in range(8)),
              "config.set|tool.lookAheadOn:0.5", "config.set|tool.lookAheadOff:0.4", "profile.save")
    sprayer = Implement(vm, "--sections 8 --width 1.5 --on 0.5 --off 0.4")
    sprayer.put("/run/implement.py", (HERE / "implement.py").read_bytes())

    def clock():
        return float(vm.out_of("python3 -c 'import time; print(time.monotonic())'"))

    def is_automatic(on=1, seconds=40):
        """The implement, and the button of the program."""
        soon(run, "automatic" if on else "by hand", seconds, lambda: seen.now.automatic == on and (sprayer.last("automatic", "by hand", "lost") or {}).get("what") == ("automatic" if on else "by hand"))
        what = sprayer.last("automatic", "by hand", "lost")
        return seen.now.automatic == on and what and what["what"] == ("automatic" if on else "by hand"), (seen.now, what)

    # --- it joins
    clocks = abs(clock() - wait("where the tool is", 30, lambda: seen.ticks and seen.ticks[-1]).t)
    check("implement: one clock for all", clocks < 3 and not seen.wrong, (clocks, seen.wrong[:3]))
    sprayer.start()
    joined = soon(run, "the sprayer to join", 60, lambda: sprayer.last("joined"))
    check("implement: the task controller takes the sprayer", joined, (sprayer.log[-12:], vm.out_of("cat /run/implement.out"), task_controller(vm)))
    soon(run, "its name", 30, lambda: any("Trial sprayer" in t for _, t in seen.told))
    name = [t for _, t in seen.told if "Trial sprayer" in t]
    check("implement: the driver reads its name, sections and width", any("8 sections" in t and "12" in t for t in name), seen.told)
    soon(run, "its sections", 10, lambda: seen.now.sections == 8)
    check("implement: the program knows its 8 sections", seen.now.sections == 8, seen.now)
    page.send("field.new|Implement")
    time.sleep(3)
    # Section 1 is outside all along the first pass, and all of it before 20 m and after 340 m.
    page.send("boundary.fromMapPoints|-4.6,20;80,20;80,340;-4.6,340")
    time.sleep(2)
    page.send("field.startJob|Implement\tSpraying\ttrial\tSpraying Implement")
    time.sleep(3)
    page.send("section.master")
    check("implement: with a field open it is in automatic", *is_automatic())
    check("implement: standing, every valve is shut", (sprayer.last("valves") or {"sections": "0" * 8})["sections"] == "0" * 8, sprayer.last("valves"))

    # --- the field: six passes of 360 m. The second lies over the first with sections 1 to 4 and 0.3 m of section 5, which
    # has ground of its own to spray, too: with the edge of a section on that of the worked ground it could be either.
    apart = (5.7, 12, 12, 12, 12)
    def turn(passes, way):
        tractor.arc(passes / 2, way * 180)
    began, marks = tractor.metres, {}
    for width, way in zip((*apart, 0), itertools.cycle((1, -1))):
        tractor.line(360)
        if width:
            turn(width, way)
    starts = [began]
    for width in apart:
        starts.append(starts[-1] + 360 + math.pi * width / 2)

    def at(number, metres):
        """Along a pass, from its beginning."""
        tractor.reach(starts[number - 1] + metres)
        return seen.ticks[-1].t

    marks["fresh ground"] = at(1, 0)
    marks["beside worked ground"] = at(2, 0)
    at(3, 0)
    vm.shot("two-passes")
    marks["a valve that does not open"] = at(3, 60)
    sprayer.order("stuck 3 0")
    at(3, 120)
    sprayer.order("stuck 3 -")
    marks["the button in the program"] = at(3, 150)
    page.send("isobus.sectionControl")
    check("implement: the button puts it to manual", *is_automatic(0, 8))
    at(3, 200)
    sprayer.order("own 11110000")       # by hand, at its own terminal
    at(3, 250)
    page.send("isobus.sectionControl")
    check("implement: the button puts it to automatic", *is_automatic(1, 8))
    at(4, 0)
    marks["its own switch"] = at(4, 60)
    sprayer.order("auto 0")
    check("implement: switched off at its own terminal, the button shows it", *is_automatic(0, 8))
    back = at(4, 120)
    sprayer.order("auto 1")
    check("implement: switched on at its own terminal, the button shows it", *is_automatic(1, 8))
    at(4, 160)
    wanted = [x["sections"] for x in sprayer.since(back, "wanted")]
    check("implement: switched on at its own terminal, it is told the sections at once", "1" * 8 in wanted, (wanted, sprayer.log[-6:]))
    marks["the cable of the implement"] = pulled = at(4, 170)
    vm.sh("ip link set can1 down")
    soon(run, "the driver to be told", 25, lambda: any("lost" in t for t in seen.since(pulled)))
    check("implement: pulled off, the driver is told", any("lost" in t for t in seen.since(pulled)), seen.since(pulled))
    at(4, 240)
    here = clock()
    vm.sh("ip link set can1 up")
    soon(run, "it to join again", 60, lambda: sprayer.since(here, "joined"))
    check("implement: plugged in again it joins", sprayer.since(here, "joined"), sprayer.log[-8:])
    check("implement: plugged in again it goes on in automatic", *is_automatic())
    at(5, 0)
    marks["the task controller dies"] = gone = at(5, 60)
    old = vm.out_of("pidof AOG-TaskController || true")
    silent = float(vm.out_of("kill -KILL $(pidof AOG-TaskController); cut -d' ' -f1 /proc/uptime"))
    new = soon(run, "another one", 60, lambda: (p := vm.out_of("pidof AOG-TaskController || true")) and p != old and p)
    check("implement: the task controller is started again by itself", new, (old, new, task_controller(vm)))
    soon(run, "it to join again", 60, lambda: sprayer.since(gone, "joined"))
    check("implement: after that it joins again", sprayer.since(gone, "joined"), sprayer.log[-8:])
    check("implement: after that it goes on in automatic", *is_automatic())
    told = seen.since(gone)
    check("implement: after that nobody tells the driver that it refused", not any("did not switch" in t for t in told), told)
    at(6, 0)
    marks["the adapter"] = away = at(6, 60)
    print("     the cards:", cards_lost(vm), flush=True)
    pulled_out = unplug(vm)
    time.sleep(5)
    plug_in(vm)
    soon(run, "it to join again", 90, lambda: sprayer.since(away, "joined"))
    check("implement: with the adapter plugged in again it joins", sprayer.since(away, "joined"), (sprayer.log[-8:], task_controller(vm), vm.out_of("ip -br link show type can")))
    check("implement: with the adapter plugged in again it goes on in automatic", *is_automatic())
    told = seen.since(away)
    check("implement: the adapter pulled, the driver is told", any("ISOBUS" in t or "lost" in t for t in told), told)
    tractor.reach(starts[-1] + 360, 900)
    vm.shot("all-passes")

    # --- the ground
    time.sleep(45)          # it is saved every 30 s
    sprayer.read()
    piece = (-100, 0, 800, 3600)
    ground, truth = painted(vm, "Implement", *piece), sprayed(seen.ticks, sprayer.valves(), sprayer.log[0]["places"], *piece)
    # When the implement is to be taken for shut: the task controller has given it up; 6 s after the task controller's last word.
    known, shuts = sprayer.valves(), {
        "the cable of the implement": next((t for t, now in seen.states if t > pulled and not now.sections), None),
        "the task controller dies": silent + 6, "the adapter": pulled_out + 6}
    for name, shut in shuts.items():
        known, off = as_known(known, sprayer.log, marks[name], shut)
        print(f"     {name}: the implement is to be taken for shut {off:+.1f} s from when it shut", flush=True)
        check(f"implement: {name}: the two ends give each other up at nearly the same time", abs(off) < 2.5, (off, shut))
    known = sprayed(seen.ticks, known, sprayer.log[0]["places"], *piece)
    names = [*marks, ""]
    ends = [*(marks[n] for n in names[1:-1]), seen.ticks[-1].t]
    for name, end in zip(names, ends):
        part = [t for t in seen.ticks if marks[name] <= t.t < end]
        went = sprayed(part, [(0.0, "1" * 8)], sprayer.log[0]["places"], *piece)
        too_much = [g & w & ~t for g, w, t in zip(ground, went, truth)]
        missing = [t & w & ~g for g, w, t in zip(ground, went, truth)]
        both = square([t & w for t, w in zip(truth, went)])
        more, less = square(inner(too_much)), square(inner(missing))
        print(f"     {name}: sprayed {both:.0f} m², painted and not sprayed {more:.1f}, sprayed and not painted {less:.1f}", flush=True)
        if name in shuts:
            more, less = (square(inner(x)) for x in ([g & w & ~t for g, w, t in zip(ground, went, known)], [t & w & ~g for g, w, t in zip(ground, went, known)]))
            print(f"     {name}: of what can be known, painted and not sprayed {more:.1f}, sprayed and not painted {less:.1f}", flush=True)
        check(f"implement: {name}: painted is what was sprayed", more + less < 25, f"sprayed {both:.0f} m2, painted and not sprayed {more:.1f}, sprayed and not painted {less:.1f}")
    # What it has to spray on the first two passes: sections 2 to 8 inside the boundary, then the four beside them.
    strip = [t >> 100 - 45 & (1 << 45 + 60) - 1 for t in truth]
    check("implement: the first pass is sprayed from end to end", square(strip[205:3395]) > 0.98 * 10.5 * 319, square(strip[205:3395]))
    outside = square(inner([t if not 195 <= i < 3405 else 0 for i, t in enumerate(truth)])) + square(inner([t & (1 << 100 - 47) - 1 for t in truth]))
    check("implement: nothing is sprayed outside the boundary", outside < 10, outside)
    second = marks["beside worked ground"]      # to the south: what was sprayed on the first is on its right
    before = [v for t, v in sprayer.valves() if t < second + 20][-1]
    twice = [before, *(v for t, v in sprayer.valves() if second + 20 <= t < second + 110)]
    check("implement: over worked ground its valves stay shut", set(twice) == {"11110000"}, twice[:20])
    changes = [x for x in sprayer.log if x["what"] == "valves"]
    check("implement: the valves do not chatter", len(changes) < 90, len(changes))
    area = seen.now.area
    check("implement: the worked hectares are the sprayed ones", abs(area - square(ground)) < 0.05 * square(ground), (area, square(ground), square(truth)))
    odd = faults(sprayer.log, lambda: cards_lost(vm))
    check("implement: neither asks for what the other does not know", not odd, odd[:6])

    # --- a tool with other sections, and the program anew
    t = seen.ticks[-1].t
    page.send("config.set|tool.numSections:6")
    soon(run, "a word about the sections", 15, lambda: any("8 sections" in x and "6" in x for x in seen.since(t)))
    check("implement: a tool with other sections: the driver is told", any("8 sections" in x and "6" in x for x in seen.since(t)), seen.since(t))
    page.send("config.set|tool.numSections:8", "profile.save")
    time.sleep(3)
    page.close()
    t = clock()
    vm.sh("p=$(systemctl show -p MainPID --value agopenweb); systemctl kill -s KILL agopenweb; while [ -e /proc/$p ]; do sleep 0.1; done")    # or the old one still answers
    vm.program_up()
    page = run.in_control(vm, watcher(run, seen))
    soon(run, "it to join again", 90, lambda: sprayer.since(t, "joined") or not sprayer.since(t, "lost") and seen.now.sections == 8)
    soon(run, "its sections", 60, lambda: seen.now.sections == 8 and seen.ticks[-1].t > t)
    check("implement: the program started again knows it again", seen.now.sections == 8, (seen.now, sprayer.log[-8:], task_controller(vm)))
    check("implement: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    pathlib.Path(f"{out}/task-controller.log").write_text(task_controller(vm))
    sprayer.stop()
    tractor.gone = True
    page.close()
    pathlib.Path(f"{out}/implement.log").write_text("\n".join(map(json.dumps, sprayer.log)))
    pathlib.Path(f"{out}/ticks.log").write_text("\n".join(map(str, seen.ticks[::10])))
    vm.journal(6000)
    vm.off()


# What real machines sent of themselves, collected and freed of their numbers by others; see its README.
COLLECTION = "https://raw.githubusercontent.com/gunicsba/AgIsoObjectPoolCollection/2b3c54a515de14404c181096e977f9fcd71eec85/ddop/"
MACHINES = (        # the file, its sections; together they have every way that there is to switch sections
    ("combined/AMAZONE_PRECEA_4500_6sec_2booms", 6), ("seeder/KUHN_ESPRO_2sec_DDI290_hu", 2), ("seeder/SKY_EASYDRILL_E2_1sec", 1),
    ("sprayer/AGL_SPRAYER_7sec", 7), ("sprayer/JD_740_SPRAYER_9sec", 9), ("sprayer/ME_ECO_SPRITZE_SC_BOX_9sec", 9),
    ("sprayer/ME_SPRITZE_SPR_MIDI_3_11sec", 11), ("spreader/KVERNELAND_EDW2_ISO_2015_2sec", 2), ("spreader/SULKY_ISOLINK_SPREADER_12sec", 12),
    ("unsorted/MFG89_PSD_MB_DEMO_12sec", 12), ("unsorted/MFG89_PWRW_II_ISO_SIM_16sec", 16), ("unsorted/MFG89_ESA_FC_DEMO_2sec", 2))
TRACTOR = "tractor/JD_6R150_TRACTOR"        # has no sections: no implement


def machines(run, a, out, ports):
    """The scenario machines: every one is joined, and its sections are switched one by one, standing."""
    check = run.check

    def description(name):
        for again in range(5):
            try:
                with urllib.request.urlopen(COLLECTION + name + ".ddop", timeout=30) as r:
                    return r.read()
            except OSError as e:
                problem = e
                time.sleep(5 * again)
        raise problem
    pools = {name: description(name) for name in (*(m[0] for m in MACHINES), TRACTOR)}
    vm, tractor, seen, page = begin(run, a, out, ports, "machines", cards=False)      # so an upload that is broken off is the program's fault
    Implement(vm, "").put("/run/implement.py", (HERE / "implement.py").read_bytes())
    page.send("field.new|Machines")
    time.sleep(3)
    page.send("field.startJob|Machines\tSpraying\ttrial\tSpraying Machines")
    time.sleep(3)

    def by_hand(want):
        """The sections of the program, each on or not by the driver's finger."""
        def one_more():
            now = seen.ticks[-1].sections
            if len(now) != len(want):       # the tool of the one before
                return False
            wrong = [i for i, on in enumerate(want) if (now[i] == 1) != (on == "1")]
            page.send(*(f"section.toggle|{i}" for i in wrong))
            return not wrong
        return soon(run, f"the sections {want}", 15, one_more, 0.7)

    def machine(number, name, sections):
        short = name.partition("/")[2]
        it = Implement(vm, f"--pool /run/{number}.ddop --width 1 --on 0.2 --off 0.2", f"/run/implement-{number}")
        it.put(f"/run/{number}.ddop", pools[name])
        t = seen.ticks[-1].t
        if sections:
            page.send(f"config.set|tool.numSections:{sections}", *(f"config.set|tool.sectionWidth:{i},100" for i in range(sections)))
        it.start()
        soon(run, "it to join", 45, lambda: it.last("joined"))
        check(f"machines: {short} is taken", it.last("joined"), it.log[-8:])
        soon(run, "its sections", 15, lambda: seen.now.sections == sections)
        time.sleep(3)
        check(f"machines: {short} has its {sections} sections", seen.now.sections == sections, (seen.now, seen.since(t)))
        if sections:
            soon(run, "automatic", 10, lambda: seen.now.automatic)
            check(f"machines: {short} is in automatic", seen.now.automatic and it.last("automatic", "by hand")["what"] == "automatic", (seen.now, it.log[-5:]))
            bad = []
            for want in dict.fromkeys(("1" + "0" * (sections - 1), "0" * (sections - 1) + "1", ("110" * 6)[:sections], "0" * sections)):
                by_hand(want)
                bits = sum(int(c) << i for i, c in enumerate(want))
                soon(run, f"the valves {want}", 6, lambda: it.read() and it.valves()[-1][1] == want and seen.now.reported == bits, 0.5)
                if it.valves()[-1][1] != want or seen.now.reported != bits:
                    bad.append((want, it.valves()[-1][1], f"{seen.now.reported:b}"[::-1], seen.ticks[-1].sections))
            check(f"machines: {short} opens the sections that are wanted, and tells so", not bad, bad)
        odd = faults(it.read(), lambda: cards_lost(vm))
        check(f"machines: {short}: neither asks for what the other does not know", not odd, odd[:6])
        it.stop()
        soon(run, "it to be gone", 20, lambda: seen.now.sections == 0)
        pathlib.Path(f"{out}/{short}.log").write_text("\n".join(map(json.dumps, it.log)))
    for number, (name, sections) in enumerate((*MACHINES, (TRACTOR, 0))):
        try:
            machine(number, name, sections)
        except Exception as e:      # noqa: BLE001  the others are worth a try
            check(f"machines: {name} to its end", False, f"{type(e).__name__}: {e}")
            vm.sh("pkill -f '^python3 /run/implement.py' || true")
            time.sleep(8)
    check("machines: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    pathlib.Path(f"{out}/task-controller.log").write_text(task_controller(vm))
    tractor.gone = True
    page.close()
    vm.journal(6000)
    vm.off()
