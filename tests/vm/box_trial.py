"""The scenarios box and boxfield of run.py: a plain implement with the box of implement-box/ on it, new and set up, and at work.

The box is its real program, on the other end of the cable of the CAN adapter; its relays and its switch stand in files. All that
a driver sets, he sets on the terminal of the guidance program. What the valves would have sprayed is worked out from the relays.

chip and chipfield: the same with the firmware for the board, in an imitation of its processor on this side of the cable.
"""
import contextlib
import functools
import http.server
import itertools
import json
import math
import pathlib
import re
import shutil
import subprocess
import threading
import time

from implement_trial import HERE, Implement, begin, inner, painted, soon, sprayed, square, task_controller
from screen_trial import HERE_IT_IS, Finger, Terminal

START, STOP, SETUP, NEXT, SAVE, BACK = range(5001, 5007)
SECTION_BUTTON, TEST_BUTTON = 6500, 6600
FIELDS = {name: (7000 + i, int(least)) for i, (name, least) in enumerate(
    re.findall(r"^FIELD\((\w+), (-?\d+)", (HERE.parents[1] / "implement-box/src/settings.def").read_text("utf-8"), re.M))}
TEXTS = json.loads((HERE.parents[1] / "implement-box/pages/texts.json").read_text("utf-8"))
EN = TEXTS["en"]
OPENS, SHUTS = 0.5, 0.4         # seconds from a relay to the ground
NONE = "0" * 8


class Box(Implement):
    def __init__(self, vm):
        super().__init__(vm, "", "/run/box")

    def start(self):
        self.vm.sh("(setsid /run/box/implement-box can1 --dir /run/box --serial 4711 >>/run/box/out 2>&1 &)")

    def stop(self, how="TERM"):
        self.vm.sh(f"pkill -{how} -x implement-box || true")

    def powered(self):
        return self.last("power on")

    def relays(self):
        return (self.last("relays", "power on") or {}).get("on", NONE)

    def changes(self, since):
        return [(x["t"], x.get("on", NONE)) for x in self.read() if x["what"] in ("relays", "power on") and x["t"] >= since]

    def valves(self, since=0.0):
        """When the material began and ended to reach the ground, from the left a letter a section."""
        n, events = len(self.powered()["places"]), []
        for i in range(n):
            now, due = "0", None
            for t, on in [*((t, on[i]) for t, on in self.changes(since)), (math.inf, None)]:
                if due and due[0] <= t:
                    events.append((due[0], i, due[1]))
                    now, due = due[1], None
                if on == now:
                    due = None
                elif on and not due:
                    due = (t + (OPENS if on == "1" else SHUTS), on)
        state, out = ["0"] * n, [(0.0, "0" * n)]
        for t, i, on in sorted(events):
            state[i] = on
            out.append((t, "".join(state)))
        return out


class Chip(Box):
    """The firmware beside the image: whole.bin, what the chip holds in its flash. box_link.py in the guest is its cable."""

    def __init__(self, vm, image, out, port):
        super().__init__(vm)
        self.flash, self.port, self.said, self.it = pathlib.Path(out) / "flash.bin", port, pathlib.Path(out) / "chip.log", None
        data = (image.parent / "whole.bin").read_bytes()
        self.flash.write_bytes(data.ljust(16 << 20, b"\xff"))
        self.put("/run/box_link.py", (HERE / "box_link.py").read_bytes())

    def start(self):
        self.stop()
        with self.said.with_suffix(".qemu.log").open("ab") as said:
            self.it = subprocess.Popen(
                [shutil.which("qemu-system-xtensa"), "-machine", "esp32s3", "-display", "none", "-monitor", "none",
                 "-drive", f"file={self.flash},if=mtd,format=raw", "-chardev", f"file,id=said,path={self.said},append=on", "-serial", "chardev:said", "-serial", f"tcp:127.0.0.1:{self.port},server=on,wait=on"],
                stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT)
        time.sleep(1)               # it listens, and begins when the cable is there
        self.vm.sh(f"(setsid python3 /run/box_link.py 192.168.5.2 {self.port} can1 /run/box >>/run/box/out 2>&1 &)")

    def stop(self, how="KILL"):
        if self.it:
            self.it.kill()
            self.it.wait()
            self.it = None

    def fared(self, check):
        """What it said of itself, and how near it came to its limits."""
        said = self.said.read_text("utf-8", "replace")
        wrong = re.findall(r"^.*(?:Guru Meditation|abort\(\)|assert failed|stack overflow|Task watchdog|Failed to create|bad_alloc).*$", said, re.M)
        check("chip: it never fell over", not wrong, wrong[:3])
        left = [int(n) for n in re.findall(r"Memory never used: (\d+)", said)]
        stacks = {}
        for name, n in re.findall(r"Stack never used: (\S+) (\d+)", said):
            stacks[name] = min(int(n), stacks.get(name, 1 << 20))
        print("     memory never used:", min(left, default=None), "stacks never used:", stacks, flush=True)
        check("chip: its memory is enough, with a third to spare", min(left, default=0) > 100_000, left[-3:])
        check("chip: so is every stack of its threads", stacks and min(stacks.values()) > 400, stacks)


def begun(run, a, out, ports, name):
    vm, tractor, seen, page = begin(run, a, out, ports, name, cards=False)
    page.claims = False
    terminal = Terminal(vm, seen)
    shown, own = terminal.shown, terminal.own
    where = pathlib.Path(a.image).resolve().parent
    it = Chip(vm, pathlib.Path(a.image).resolve(), out, ports[0] + 30) if name.startswith("chip") else Box(vm)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(where)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    vm.sh("mkdir -p /run/box && mount -t tmpfs tmpfs /run/box")
    if not isinstance(it, Chip):
        vm.sh(f"curl -sf -o /run/box/implement-box http://192.168.5.2:{server.server_port}/implement-box && chmod +x /run/box/implement-box", 60)

    def key(number, kind="s", held=0.3):
        page.send(f"vt.key|0,{kind},{number},p")
        time.sleep(held)
        page.send(f"vt.key|0,{kind},{number},r")

    def reads(text, seconds=8):
        """Whether the driver reads this on the page."""
        return bool(soon(run, text, seconds, lambda: own() and text in shown(), 0.3))

    def put(**values):
        for name, value in values.items():
            number, least = FIELDS[name]
            page.send(f"vt.number|0,{number},{round(value) - least}")
            time.sleep(0.5)

    def saved(since, seconds=60):
        """The tick: the box begins anew, and its page comes back."""
        key(SAVE)
        new = soon(run, "the box to begin anew", 10, lambda: it.since(since, "power on"))
        soon(run, "it to be gone", 10, lambda: not own(), 0.2)
        soon(run, "its page", seconds, lambda: own() and shown())
        time.sleep(1)
        return new

    page.send("config.set|tool.numSections:6", *(f"config.set|tool.sectionWidth:{i},200" for i in range(6)),
              "config.set|tool.lookAheadOn:0.5", "config.set|tool.lookAheadOff:0.4", "profile.save")
    soon(run, "the card to be offered", 20, lambda: terminal("link").get("gateways"))
    page.send(f"vt.gateway|{HERE_IT_IS}")
    time.sleep(2)

    def ended():
        it.stop()
        if isinstance(it, Chip):
            it.fared(run.check)
        server.shutdown()
        with contextlib.suppress(Exception):
            pathlib.Path(f"{out}/task-controller.log").write_text(task_controller(vm))
        pathlib.Path(f"{out}/ticks.log").write_text("\n".join(map(str, seen.ticks)))
        pathlib.Path(f"{out}/box.log").write_text("\n".join(map(json.dumps, it.log)))
        tractor.gone = True
        vm.journal(6000)
        vm.off()
    return vm, tractor, seen, page, terminal, it, key, reads, put, saved, ended


def trial(run, a, out, ports, name="box"):
    vm, tractor, seen, page, terminal, it, key, reads, put, saved, ended = begun(run, a, out, ports, name)
    check, clock, shown, own = run.check, terminal.clock, terminal.shown, terminal.own

    # --- new: nothing is set
    it.start()
    check("box: a new one shows its page by itself, and says that it has to be set up", reads(EN["set_up"], 60),
          (terminal.told(), shown(), vm.out_of("cat /run/box/out"), it.log[-3:]))
    check("box: it knows that it was never set up", it.powered() and not it.powered()["ready"], it.log[:2])
    key(START)
    key(TEST_BUTTON, "b", 1)
    time.sleep(2)
    check("box: before that nothing switches a relay", it.relays() == NONE and EN["set_up"] in shown(), (it.log[-3:], shown()))

    # --- it is set up
    t = clock()
    key(SETUP)
    check("box: the page for the implement", reads(EN["page_machine"]), shown())
    put(Sections=6)
    key(NEXT)
    check("box: the page for the widths has a line for each section", reads(EN["page_widths"]) and shown().count("cm") == 6, shown())
    put(**{f"Width{i}": 200 for i in range(1, 7)})
    key(NEXT)
    check("box: the page for the valves", reads(EN["page_valves"]), shown())
    put(MainValve=1, Motor=1)
    check("box: more relays than it has: it says so", reads(EN["relays"]), shown())
    key(SAVE)
    time.sleep(2)
    check("box: and does not save that", not it.since(t, "power on") and reads(EN["relays"]), it.log[-3:])
    put(Motor=0, OpensAfter=5, ShutsAfter=4, WorkSwitch=1)
    check("box: it says that it is not saved yet", reads(EN["unsaved"]), shown())
    saved(t)
    now = it.powered()
    check("box: saved, it is an implement of six sections", now["t"] > t and now["ready"] and now["places"] == [[-5000 + 2000 * i, 2000] for i in range(6)], now)
    check("box: it is switched off then", reads(EN["off"], 30), shown())
    soon(run, "its sections", 40, lambda: seen.now.sections == 6)
    check("box: the program knows its six sections", seen.now.sections == 6, (seen.now, task_controller(vm)))
    soon(run, "its name", 20, lambda: any("6 sections" in x and "12" in x for x in seen.since(t)))
    check("box: the driver reads its sections and its width", any("6 sections" in x and "12" in x for x in seen.since(t)), seen.since(t))

    # --- its valves are tried, one by one
    key(SETUP)
    key(NEXT)
    key(NEXT)
    key(NEXT)
    check("box: the page for trying the valves", reads(EN["page_test"]) and "No" in shown(), shown())
    it.order("contact 1")
    check("box: it shows that the implement is lowered", reads("Yes"), shown())
    t = clock()
    key(TEST_BUTTON + 2, "b", 2)
    time.sleep(1)
    went = it.changes(t)
    check("box: while its number is held, its valve and the main valve are open", [on for _, on in went] == ["00100010", NONE], went)
    check("box: for as long as it is held", len(went) == 2 and abs(went[1][0] - went[0][0] - 2) < 0.4, went)
    key(BACK)
    check("box: back on its page", reads(EN["off"]), shown())

    it.order("broken 1")
    check("box: relays that do not answer: it says so", reads(EN["no_relays"]), shown())
    key(START)
    time.sleep(1)
    it.order("broken 0")
    check("box: and does not start: they answer again, and it is off", reads(EN["off"]), shown())

    # --- its power is cut
    it.stop("KILL")
    soon(run, "it to be gone", 20, lambda: not own())
    t = clock()
    it.start()
    check("box: without power for a while, it has kept what was set", reads(EN["off"], 60) and it.powered()["t"] > t and it.powered()["ready"] and it.powered()["places"] == now["places"], (it.log[-3:], shown()))
    time.sleep(3)
    check("box: and opens nothing", not [on for _, on in it.changes(t) if on != NONE], it.changes(t))

    # --- valves with motors, and another language: the names of them all stand on its page
    t = clock()
    key(SETUP)
    reads(EN["page_machine"])
    put(Sections=4, Language=1 + list(TEXTS).index("hu"))
    key(NEXT)
    key(NEXT)
    reads(EN["page_valves"])
    put(MainValve=0, Motor=1, Travel=10)
    saved(t)
    hu = TEXTS["hu"]
    check("box: its pages are in the language that was chosen", reads(hu["off"], 30) and hu["sprayer"] in shown(), shown())
    time.sleep(1)
    check("box: motors: where they stood nobody knows, so they shut once, all the way", [on for _, on in it.changes(t)][-2:] == ["01010101", NONE], it.changes(t))
    key(SETUP)
    key(NEXT)
    key(NEXT)
    key(NEXT)
    reads(hu["page_test"])
    t = clock()
    key(TEST_BUTTON + 1, "b", 2)
    time.sleep(2)
    went = it.changes(t)
    check("box: a motor runs one way, stops, and runs back", [on for _, on in went] == ["00100000", NONE, "00010000", NONE], went)
    ran = [round(b[0] - a_[0], 2) for a_, b in zip(went, went[1:])]
    check("box: and as long as was set", len(ran) == 3 and abs(ran[0] - 1) < 0.1 and abs(ran[2] - 1) < 0.1, ran)
    key(BACK)
    odd = vm.out_of("cat /run/box/out | grep -i -v '^$' | tail -20 | cat")
    print("     the box's own words:", odd[-1500:], flush=True)

    # --- what it looks like
    page.close()
    finger = Finger(vm)
    vm.sh("systemctl restart aow-kiosk", 60)         # it runs already, but without the way in for the finger
    soon(run, "the page", 90, lambda: finger.place("#ln-vt"), 3)
    time.sleep(5)
    if not finger.place(".vt-card"):
        finger.touch("#ln-vt")
        time.sleep(3)

    def soft(n):
        finger.touch(f"[...document.querySelectorAll('.vt-keys canvas')][{n}]")
        time.sleep(1.5)
    vm.shot("main")
    soft(2)
    for name in ("machine", "widths", "valves", "test"):
        vm.shot(name)
        soft(0)
    soft(2)
    check("box: with a finger, too", finger.place(".vt-card"), finger.wrong)
    check("box: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    ended()


def field(run, a, out, ports, name="boxfield"):
    vm, tractor, seen, page, terminal, it, key, reads, put, saved, ended = begun(run, a, out, ports, name)
    check, clock, shown, own = run.check, terminal.clock, terminal.shown, terminal.own

    # --- set up as in trial()
    it.start()
    check("box: a new one shows its page", reads(EN["set_up"], 60), (terminal.told(), shown(), vm.out_of("cat /run/box/out"), it.log[-3:]))
    t = clock()
    key(SETUP)
    reads(EN["page_machine"])
    put(Sections=6)
    key(NEXT)
    reads(EN["page_widths"])
    put(**{f"Width{i}": 200 for i in range(1, 7)})
    key(NEXT)
    reads(EN["page_valves"])
    put(MainValve=1, OpensAfter=5, ShutsAfter=4, WorkSwitch=1)
    saved(t)
    it.order("contact 1")
    check("box: it is set up, and switched off", reads(EN["off"], 30) and it.powered()["ready"], (shown(), it.log[-3:]))
    soon(run, "its sections", 40, lambda: seen.now.sections == 6)

    # --- the field: four passes of 300 m. The second lies over the first with sections 1 to 3 and 0.3 m of the fourth.
    page.send("field.new|Box")
    time.sleep(3)
    page.send("boundary.fromMapPoints|-7,20;60,20;60,280;-7,280")
    time.sleep(2)
    page.send("field.startJob|Box\tSpraying\ttrial\tSpraying Box")
    time.sleep(3)
    page.send("section.master")
    check("box: with a field open the map switches its sections", reads(EN["automatic"], 40) and seen.now.automatic == 1, (seen.now, shown()))
    first = clock()
    key(START)
    check("box: the driver starts it", reads(EN["working"]), shown())
    time.sleep(1)
    check("box: standing, every valve is shut", it.relays() == NONE, it.relays())
    apart, starts = (5.7, 12, 12), [tractor.metres]
    for width, way in zip((*apart, 0), itertools.cycle((1, -1))):
        tractor.line(300)
        if width:
            tractor.arc(width / 2, way * 180)
            starts.append(starts[-1] + 300 + math.pi * width / 2)

    def at(number, metres):
        tractor.reach(starts[number - 1] + metres)
        return seen.ticks[-1].t
    marks = {"fresh ground": at(1, 0), "beside worked ground": at(2, 0)}
    marks["lifted"] = at(3, 0)
    at(3, 60)
    up = clock()
    it.order("contact 0")
    check("box: lifted, it says so", reads(EN["lifted"], 4), shown())
    at(3, 110)
    down = clock()
    late = next((t - up for t, on in it.changes(up) if on == NONE), 99)
    check("box: lifted, it shuts at once and stays shut", late < 0.5 and it.relays() == NONE, (late, it.changes(up)[:4]))
    it.order("contact 1")
    at(3, 130)
    check("box: lowered again it works on", it.relays() != NONE and it.changes(down)[0][0] - down < 1.5, (it.relays(), it.changes(down)[:3]))
    marks["the cable"] = pulled = at(3, 180)
    cut = clock()
    vm.sh("ip link set can1 down")
    at(3, 215)
    gone = next((t - cut for t, on in it.changes(cut) if on == NONE), 99)
    check("box: pulled off the bus it shuts by itself", gone < 4 and it.relays() == NONE, (gone, it.changes(cut)[:4]))
    soon(run, "the driver to be told", 15, lambda: any("lost" in x for x in seen.since(pulled)))
    lost = next((t for t, x in seen.told if t >= pulled and "lost" in x), math.inf)
    # 6 s after its last word, says ISO 11783-10. Until then the program can not know that it is shut.
    check("box: and the driver is told, 6 s after its last word", lost - cut < 7, (lost - cut, seen.since(pulled)))
    blind = [x for x in seen.ticks if cut + gone + SHUTS <= x.t < lost]
    back = clock()
    vm.sh("ip link set can1 up")
    marks["shut until it is started"] = at(4, 0)
    check("box: plugged in again it is there, and switched off", reads(EN["off"], 30), (shown(), terminal.told()))
    at(4, 90)
    check("box: it opens nothing by itself", not it.changes(back) and seen.now.sections == 6, (it.changes(back), seen.now))
    marks["started again"] = at(4, 100)
    again = clock()
    key(START)
    soon(run, "its valves", 10, lambda: it.relays() == "11111110", 0.2)
    check("box: the driver starts it: it works on by the map", it.relays() == "11111110", (it.relays(), shown(), seen.now))
    at(4, 150)
    touched = clock()
    key(SECTION_BUTTON + 5, "b")
    soon(run, "five valves", 5, lambda: it.relays() == "11111010", 0.2)
    check("box: a section is switched off by hand", it.relays() == "11111010", it.changes(touched))
    key(SECTION_BUTTON + 5, "b")
    soon(run, "six valves", 5, lambda: it.relays() == "11111110", 0.2)
    check("box: and on again", it.relays() == "11111110", it.changes(touched))
    at(4, 200)
    marks["its key for stop"] = seen.ticks[-1].t
    halt = clock()
    key(STOP)
    soon(run, "it to be shut", 5, lambda: it.relays() == NONE, 0.1)
    quick = next((t - halt for t, on in it.changes(halt) if on == NONE), 99)
    check("box: its key for stop shuts everything at once", quick < 1, (quick, it.changes(halt)))
    at(4, 230)
    key(START)
    soon(run, "its valves", 5, lambda: it.relays() != NONE, 0.2)
    marks["the terminal alone is gone"] = at(4, 240)
    dead = clock()
    vm.sh("systemctl stop aow-link@can0")
    soon(run, "it to be shut", 8, lambda: it.relays() == NONE, 0.2)
    gone = next((t - dead for t, on in it.changes(dead) if on == NONE), 99)
    check("box: without its page the driver could not stop it: it shuts by itself", gone < 4.5, (gone, it.changes(dead)[:4]))
    vm.sh("systemctl start aow-link@can0")
    tractor.reach(starts[-1] + 300, 600)

    # --- the ground
    time.sleep(40)              # it is saved every 30 s
    piece = (-100, 0, 500, 3000)
    ground, valves = painted(vm, "Box", *piece), it.valves(first)
    places = it.powered()["places"]
    names = [*marks, ""]
    ends = [*(marks[n] for n in names[1:-1]), seen.ticks[-1].t]
    truth = sprayed(seen.ticks, valves, places, *piece)
    for name, end in zip(names, ends):
        part = [x for x in seen.ticks if marks[name] <= x.t < end]
        went = sprayed(part, [(0.0, "1" * 6)], places, *piece)
        more = square(inner([g & w & ~s for g, w, s in zip(ground, went, truth)]))
        less = square(inner([s & w & ~g for g, w, s in zip(ground, went, truth)]))
        both = square([s & w for s, w in zip(truth, went)])
        print(f"     {name}: sprayed {both:.0f} m², painted and not sprayed {more:.1f}, sprayed and not painted {less:.1f}", flush=True)
        most = 25 + (square(sprayed(blind, [(0.0, "1" * 6)], places, *piece)) if name == "the cable" else 0)
        check(f"box: {name}: painted is what was sprayed", more + less < most, f"sprayed {both:.0f} m2, painted and not sprayed {more:.1f}, sprayed and not painted {less:.1f}, at most {most:.0f}")
    second = marks["beside worked ground"]
    before = [v for t, v in valves if t < second + 20][-1]
    twice = [before, *(v for t, v in valves if second + 20 <= t < second + 90)]
    check("box: over worked ground its valves stay shut", set(twice) == {"111000"}, twice[:10])
    main = {("1" in on[:6], on[6]) for _, on in it.changes(first)}
    check("box: the main valve is open with any other, and only then", main <= {(True, "1"), (False, "0")}, main)
    check("box: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    ended()
