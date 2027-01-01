"""The scenarios box and boxfield of run.py: a plain implement with the box of implement-box/ on it, new and set up, and at work.

boxes and boxesfield: a box of several boards, for more sections than one has relays for.

The box is its real program, on the other end of the cable of the CAN adapter; its relays and its switch stand in files. All that
a driver sets, he sets on the terminal of the guidance program. What the valves would have sprayed is worked out from the relays.

large: the same with boards of 16 outputs, our own ones.

boxdose: it holds the litres for a hectare. boxkilos: the kilograms, of seed with a metering shaft and of fertiliser with a gate.

chip, chipfield, chips and largechips: with the firmware for the board, in an imitation of its processor on this side of the cable.

network, networkfield, chipnetwork and chipnetworkfield: the tablet has no CAN adapter, only a network cable to the box. In
networkfield there are three boards, and only the first one has that cable.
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
import socket
import subprocess
import threading
import time

from implement_trial import HERE, Implement, begin, inner, painted, soon, sprayed, square, task_controller
from screen_trial import HERE_IT_IS, Finger, Terminal

START, STOP, SETUP, NEXT, SAVE, BACK = range(5001, 5007)
SECTION_BUTTON, TEST_BUTTON, WEIGH_BUTTON = 6500, 6600, 6620
FIELDS = {name: (7000 + i, int(least)) for i, (name, least) in enumerate(
    re.findall(r"^FIELD\((\w+), (-?\d+)", (HERE.parents[1] / "implement-box/src/settings.def").read_text("utf-8"), re.M))}
TEXTS = json.loads((HERE.parents[1] / "implement-box/pages/texts.json").read_text("utf-8"))
EN = TEXTS["en"]
WRONG = {key: "! " + EN[key] for key in ("no_current", "short", "stays_on")}      # so that it is seen on a terminal without colours, too
OPENS, SHUTS = 0.5, 0.4         # seconds from a relay to the ground
# How many sections, and what a board begins with and how many outputs it has
SIZES = {"boxes": (15, {1: 8, 2: 8, 3: 8, 4: 8}), "boxesfield": (16, {1: 8, 2: 8, 3: 8}), "chips": (7, {1: 8, 2: 8}),
         "large": (15, {1: 16, 3: 16}), "largechips": (15, {1: 16, 3: 16}), "networkfield": (16, {1: 8, 2: 8, 3: 8})}


def settled(changes, within=0.1):
    """Several boards do not switch in the same moment: what stood for longer than that."""
    out = []
    for (t, on), (after, _) in zip(changes, [*changes[1:], (math.inf, "")]):
        if after - t > within and (not out or out[-1][1] != on):
            out.append((t, on))
    return out


class Box(Implement):
    """The first board, and those after it. Their relays stand in one row, from the first one on."""

    HERE, ROOM = "192.168.5.140", "ip netns exec box "

    def __init__(self, vm, number=1, outputs=8, others=(), wired=False):
        """wired: there is a network cable to the box, and no other way to the tablet. This one has the address of the box then, in a
        room of its own in the kernel of the guest."""
        self.number, self.outputs, self.others, self.wired = number, outputs, list(others), wired
        self.adapter, self.screen = f"{self.HERE}:30000", f"{self.HERE}:2323"
        super().__init__(vm, "", "/run/box" + (str(number) if number > 1 else ""))
        self.none = "0" * sum(it.outputs for it in (self, *self.others))

    def join(self):
        """Lays the network cable."""
        self.vm.sh("modprobe veth && ip netns add box && ip link add box0 type veth peer name eth0 netns box && ip link set box0 up && "
                   f"ip route add {self.HERE} dev box0 && ip -n box addr add {self.HERE}/24 dev eth0 && ip -n box link set lo up && ip -n box link set eth0 up && "
                   "ip link set can1 netns box && ip -n box link set can1 up")

    def cable(self, way):
        """The one between the box and the tablet: "down", it is pulled, or "up"."""
        self.vm.sh(f"ip -n box link set eth0 {way}" if self.wired else f"ip link set can1 {way}")

    def page(self, comes):
        """Whether its page gets through to the tablet."""
        if not self.wired:
            self.vm.sh(f"systemctl {'start' if comes else 'stop'} aow-link@can0")
        elif comes:
            self.vm.sh("nft delete table inet box")
        else:
            port = self.screen.split(":")[1]
            self.vm.sh("nft add table inet box && nft 'add chain inet box out { type filter hook output priority 0; }' && "
                       f"nft add rule inet box out tcp dport {port} drop")

    def start(self):
        room, network = (self.ROOM, " --network 30000,2323" if self.number == 1 else "") if self.wired else ("", "")
        self.vm.sh(f"mkdir -p {self.place}; (setsid {room}/run/box/implement-box can1 --dir {self.place} --serial {4710 + self.number} --board {self.number} --outputs {self.outputs}{network} >>{self.place}/out 2>&1 &)")

    def stop(self, how="TERM"):
        self.vm.sh(f"pkill -{how} -f '^/run/box/implement-box can1 --dir {self.place} ' || true")

    def powered(self):
        return self.last("power on")

    def relays(self):
        return "".join((it.last("relays", "power on") or {}).get("on", "0" * it.outputs) for it in (self, *self.others))

    def changes(self, since):
        events = sorted(((x["t"], i, x.get("on", "0" * it.outputs)) for i, it in enumerate((self, *self.others)) for x in it.read() if x["what"] in ("relays", "power on")), key=lambda e: e[:2])  # what a board wrote in one moment stays in its order
        state, out = ["0" * it.outputs for it in (self, *self.others)], []
        for t, i, on in events:
            state[i] = on
            out.append((t, "".join(state)))
        return [x for x in out if x[0] >= since]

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

    def __init__(self, vm, image, out, port, number=1, outputs=8, others=(), wired=False):
        super().__init__(vm, number, outputs, others, wired)
        self.adapter, self.screen, self.monitor = f"192.168.5.2:{port + 10}", f"192.168.5.2:{port + 11}", port + 12
        self.flash, self.port, self.said, self.it = pathlib.Path(out) / f"flash{number}.bin", port + number - 1, pathlib.Path(out) / f"chip{number}.log", None
        data = (image.parent / "whole.bin").read_bytes()
        self.flash.write_bytes(data.ljust(16 << 20, b"\xff"))
        self.put("/run/box_link.py", (HERE / "box_link.py").read_bytes())

    def join(self):
        self.vm.sh("ip link set can1 down")         # nothing hangs on its ISOBUS cable

    def cable(self, way):
        if not self.wired:
            return super().cable(way)
        with socket.create_connection(("127.0.0.1", self.monitor), 10) as s:
            s.sendall(f"set_link net0 {'on' if way == 'up' else 'off'}\n".encode())
            time.sleep(0.5)
            s.recv(65536)

    def network(self):
        if not self.wired or self.number > 1:
            return ["-monitor", "none"]
        doors = "".join(f",hostfwd=tcp:127.0.0.1:{here.split(':')[1]}-{self.HERE}:{there}" for here, there in ((self.adapter, 30000), (self.screen, 2323)))
        return ["-monitor", f"tcp:127.0.0.1:{self.monitor},server=on,wait=off", "-nic", f"user,id=net0,model=open_eth,net=192.168.5.0/24{doors}"]

    def start(self):
        self.stop()
        with self.said.with_suffix(".qemu.log").open("ab") as said:
            self.it = subprocess.Popen(
                [shutil.which("qemu-system-xtensa"), "-machine", "esp32s3", "-display", "none", *self.network(),
                 "-drive", f"file={self.flash},if=mtd,format=raw", "-chardev", f"file,id=said,path={self.said},append=on", "-serial", "chardev:said", "-serial", f"tcp:127.0.0.1:{self.port},server=on,wait=on"],
                stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT)
        time.sleep(1)               # it listens, and begins when the cable is there
        self.vm.sh(f"mkdir -p {self.place}; (setsid python3 /run/box_link.py 192.168.5.2 {self.port} can1 {self.place} {self.number} {self.outputs} >>{self.place}/out 2>&1 &)")

    def stop(self, how="KILL"):
        if self.it:
            self.it.kill()
            self.it.wait()
            self.it = None

    def fared(self, check):
        """What it said of itself, and how near it came to its limits."""
        said = self.said.read_text("utf-8", "replace")
        wrong = re.findall(r"^.*(?:Guru Meditation|abort\(\)|assert failed|stack overflow|Task watchdog|Failed to create|bad_alloc).*$", said, re.M)
        which = "chip" if self.number == 1 else f"chip {self.number}"
        check(f"{which}: it never fell over", not wrong, wrong[:3])
        left = [int(n) for n in re.findall(r"Memory never used: (\d+)", said)]
        stacks = {}
        for name, n in re.findall(r"Stack never used: (\S+) (\d+)", said):
            stacks[name] = min(int(n), stacks.get(name, 1 << 20))
        print("     memory never used:", min(left, default=None), "stacks never used:", stacks, flush=True)
        check(f"{which}: its memory is enough, with a third to spare", min(left, default=0) > 100_000, left[-3:])
        check(f"{which}: so is every stack of its threads", stacks and min(stacks.values()) > 400, stacks)


def begun(run, a, out, ports, name):
    wired, chip = "network" in name, "chip" in name
    there = [f"192.168.5.2:{ports[0] + 40}", f"192.168.5.2:{ports[0] + 41}"] if chip else [f"{Box.HERE}:30000", f"{Box.HERE}:2323"]
    vm, tractor, seen, page = begin(run, a, out, ports, name, cards=False, settings={"isobusAdapter": "Proemion", "isobusAddress": there[0]} if wired else None)
    page.claims = False
    terminal = Terminal(vm, seen)
    shown, own = terminal.shown, terminal.own
    where = pathlib.Path(a.image).resolve().parent
    n, boards = SIZES.get(name, (6, {1: 8}))
    board = functools.partial(Chip, vm, pathlib.Path(a.image).resolve(), out, ports[0] + 30, wired=wired) if chip else functools.partial(Box, vm, wired=wired)
    it = board(outputs=boards[1], others=[board(number=i, outputs=many) for i, many in boards.items() if i > 1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(where)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    vm.sh("mkdir -p /run/box && mount -t tmpfs tmpfs /run/box")
    assert [it.adapter, it.screen] == there or not wired
    if wired:
        it.join()
    if not isinstance(it, Chip):
        vm.sh(f"curl -sf -o /run/box/implement-box http://192.168.5.2:{server.server_port}/implement-box && chmod +x /run/box/implement-box", 60)

    def key(number, kind="s", held=0.3):
        page.send(f"vt.key|0,{kind},{number},p")
        time.sleep(held)
        page.send(f"vt.key|0,{kind},{number},r")

    def reads(text, seconds=8):
        """Whether the driver reads this on the page."""
        return bool(soon(run, text, seconds, lambda: own() and text in shown(), 0.3))

    def lines(number):
        """Whether the page for the widths has that many lines. They come one after the other, and all within 2 s."""
        soon(run, "all lines", 2, lambda: shown().count("cm") == number, 0.1)
        return shown().count("cm") == number

    def answers(number, text):
        """How many seconds after a finger on a key the driver reads what it shall bring."""
        t = time.monotonic()
        key(number, held=0.1)
        return round(time.monotonic() - t, 2) if soon(run, text, 8, lambda: own() and text in shown(), 0.05) else 99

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

    page.send(f"config.set|tool.numSections:{n}", *(f"config.set|tool.sectionWidth:{i},{1200 // n}" for i in range(n)),
              "config.set|tool.lookAheadOn:0.5", "config.set|tool.lookAheadOff:0.4", "profile.save")
    if wired:
        page.send(f"vt.gateway|{it.screen}\tImplement box")
    else:
        soon(run, "the card to be offered", 20, lambda: terminal("link").get("gateways"))
        page.send(f"vt.gateway|{HERE_IT_IS}")
    time.sleep(2)

    def ended():
        for x in (it, *it.others):
            x.stop()
            if isinstance(x, Chip):
                x.fared(run.check)
        server.shutdown()
        with contextlib.suppress(Exception):
            pathlib.Path(f"{out}/task-controller.log").write_text(task_controller(vm))
        pathlib.Path(f"{out}/ticks.log").write_text("\n".join(map(str, seen.ticks)))
        for x in (it, *it.others):
            pathlib.Path(f"{out}/box{x.number}.log").write_text("\n".join(map(json.dumps, x.log)))
        tractor.gone = True
        vm.journal(6000)
        vm.off()
    return vm, tractor, seen, page, terminal, it, key, reads, lines, answers, put, saved, ended


def trial(run, a, out, ports, name="box"):
    vm, tractor, seen, page, terminal, it, key, reads, lines, answers, put, saved, ended = begun(run, a, out, ports, name)
    check, clock, shown, own, NONE = run.check, terminal.clock, terminal.shown, terminal.own, it.none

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
    check("box: the page for the widths has a line for each section", reads(EN["page_widths"]) and lines(6), shown())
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

    # --- its wires, on a board that notices what is wrong with them
    if soon(run, "the map to have it", 20, lambda: seen.now.automatic == 1):
        page.send("isobus.sectionControl")
    reads(EN["by_hand"], 20)
    key(START)
    soon(run, "all to be open", 5, lambda: it.relays() == "11111110", 0.1)
    check("box: started by hand, all its valves are open", it.relays() == "11111110", (it.relays(), shown()))

    def after(order, relays, text):
        it.order(order)
        return bool(soon(run, order, 5, lambda: it.relays() == relays, 0.1)) and reads(text), (it.relays(), shown())
    check("box: a wire is pulled out: it says so, and that section is off", *after("loose 3", "11011110", WRONG["no_current"]))
    it.order("fine 3")
    time.sleep(1)
    check("box: the wire is in again: it stays off, and why can still be read", it.relays() == "11011110" and WRONG["no_current"] in shown(), (it.relays(), shown()))
    key(SECTION_BUTTON + 2, "b")
    soon(run, "all to be open", 5, lambda: it.relays() == "11111110", 0.1)
    time.sleep(1)
    check("box: the driver tries it again, and it works", it.relays() == "11111110" and WRONG["no_current"] not in shown(), (it.relays(), shown()))
    check("box: a short circuit", *after("short 5", "11110110", WRONG["short"]))
    t = clock()
    key(SECTION_BUTTON + 4, "b")
    time.sleep(1)
    check("box: tried again while the wire is as it was, it goes off again", it.relays() == "11110110" and WRONG["short"] in shown(), (it.changes(t), shown()))
    it.order("fine 5")
    key(SECTION_BUTTON + 4, "b")
    soon(run, "all to be open", 5, lambda: it.relays() == "11111110", 0.1)
    key(STOP)
    check("box: stopped", reads(EN["off"]) and it.relays() == NONE, (it.relays(), shown()))
    check("box: a valve that has 12 V though it is off", *after("stuck 1", NONE, WRONG["stays_on"]))
    it.order("fine 1")
    check("box: and no more", soon(run, "that to be over", 5, lambda: WRONG["stays_on"] not in shown(), 0.2), shown())

    # --- its power is cut
    it.stop("KILL")
    soon(run, "it to be gone", 20, lambda: not own())
    t = clock()
    it.start()
    check("box: without power for a while, it has kept what was set", reads(EN["off"], 60) and it.powered()["t"] > t and it.powered()["ready"] and it.powered()["places"] == now["places"], (it.log[-3:], shown()))
    quick = answers(SETUP, EN["page_machine"])
    check("box: a key is answered at once, also when its page has only just come", quick < 1, quick)
    key(BACK)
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
    finger = pictures(run, vm, page)
    check("box: with a finger, too", finger.place(".vt-card"), finger.wrong)
    check("box: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    ended()


def dose(run, a, out, ports, name="boxdose"):
    """The box holds the litres for a hectare: four sections, a main valve and the motor of a regulating valve, on a made-up sprayer."""
    vm, tractor, seen, page, terminal, it, key, reads, lines, answers, put, saved, ended = begun(run, a, out, ports, name)
    check, clock, shown, own, NONE = run.check, terminal.clock, terminal.shown, terminal.own, it.none
    regulator = slice(6, 8)     # the outputs for its motor: after five valves the next pair

    def bar(seconds=2):
        """What the sprayer had for pressure, on average, in the seconds that come now."""
        since = clock()
        time.sleep(seconds)
        got = [x["bar"] for x in it.read() if x["what"] == "pressure" and x["t"] >= since]
        return round(sum(got) / max(len(got), 1), 2)

    def wanted(litres, kmh):        # nozzles half a metre apart, that give 1.18 l/min at 3 bar
        return 3 * (litres * kmh * 0.5 / 600 / 1.18) ** 2

    def close(now, right):
        return abs(now - right) < 0.09 * right      # 4.5 % of the dose

    def turned(since):
        return [on[regulator] for _, on in it.changes(since) if on[regulator] != "00"]

    it.start()
    reads(EN["set_up"], 60)
    t = clock()
    key(SETUP)
    reads(EN["page_machine"])
    put(Sections=6)
    for _ in range(2):
        key(NEXT)
    reads(EN["page_valves"])
    put(MainValve=1)
    key(NEXT)
    check("dose: its page", reads(EN["page_dose"]), shown())
    put(Regulator=1)
    check("dose: with six sections and a main valve there are too few relays for it", reads(EN["relays"]), shown())
    for _ in range(2):          # past the last page to the first: the terminal takes a number only for what it shows
        key(NEXT)
    reads(EN["page_machine"])
    put(Sections=4)
    saved(t)
    check("dose: without a sensor it says so", reads(EN["no_sensor"], 30), shown())
    it.order("regulator 7")
    check("dose: with one it does not", soon(run, "that to be over", 5, lambda: EN["no_sensor"] not in shown(), 0.2) and it.powered()["ready"], shown())

    # --- standing, a finger turns the valve
    for _ in range(5):
        key(SETUP if _ == 0 else NEXT)
    check("dose: the page for trying it has the numbers of its outputs", reads(EN["outputs"]) and {"7", "8"} <= set(shown()), shown())
    before, t = bar(1), clock()
    key(TEST_BUTTON + 17, "b", 1.5)
    time.sleep(1)
    more = bar(1)
    check("dose: a finger on + brings more pressure, and opens nothing", more > before + 0.5 and set(on for _, on in it.changes(t)) == {"00000010", NONE}, (before, more, it.changes(t)))
    t = clock()
    key(TEST_BUTTON + 16, "b", 1.5)
    time.sleep(1)
    check("dose: and on - less", bar(1) < more - 0.5 and set(on for _, on in it.changes(t)) == {"00000001", NONE}, it.changes(t))
    key(BACK)

    # --- it works, with the sections by hand
    t = clock()
    tractor.top = 8 / 3.6
    tractor.line(5000)
    time.sleep(5)
    check("dose: while nothing is open it turns nothing", reads(EN["off"]) and not turned(t), it.changes(t))
    if soon(run, "the map to have it", 20, lambda: seen.now.automatic == 1):
        page.send("isobus.sectionControl")
    reads(EN["by_hand"], 20)
    key(START)
    soon(run, "all to be open", 5, lambda: it.relays().startswith("11111"), 0.1)
    time.sleep(15)
    now = bar()
    check("dose: 200 l/ha at 8 km/h", close(now, wanted(200, 8)), (now, wanted(200, 8), shown()))
    speeds = [f"{math.sqrt(p / 3) * 1.18 * 600 / (200 * 0.5):.1f}" for p in (1.5, 5)]
    check("dose: it says between which speeds the nozzles can give that", set(speeds) <= set(shown()), (speeds, shown()))
    t = clock()
    put(Dose=170)
    time.sleep(10)
    now = bar()
    check("dose: the driver wants 170, and it works on with that", close(now, wanted(170, 8)) and not it.since(t, "power on") and it.relays().startswith("11111"), (now, wanted(170, 8), it.log[-3:]))
    tractor.top = 9 / 3.6
    time.sleep(10)
    now = bar()
    check("dose: faster, and more pressure", close(now, wanted(170, 9)), (now, wanted(170, 9)))
    key(SECTION_BUTTON + 3, "b")
    time.sleep(5)
    now = bar()
    check("dose: one section less changes nothing for the others", close(now, wanted(170, 9)) and it.relays().startswith("11101"), (now, it.relays()))
    key(SECTION_BUTTON + 3, "b")
    tractor.top = 14 / 3.6
    check("dose: too fast for the nozzles: it says so", reads("! " + EN["slower"], 15), shown())
    time.sleep(8)
    now = bar()
    check("dose: and gives no more than they bear", close(now, 5), now)
    tractor.top = 9 / 3.6
    check("dose: slower again, and all is well", soon(run, "that to be over", 15, lambda: "! " + EN["slower"] not in shown(), 0.3), shown())
    it.order("sensor 0")
    check("dose: the wire of the sensor is torn", reads(EN["no_sensor"]), shown())
    t = clock()
    time.sleep(6)
    check("dose: it turns nothing then, and the sections go on", not turned(t) and it.relays() == "11111000", (it.changes(t), it.relays()))
    it.order("regulator 7")
    time.sleep(12)
    t = clock()
    key(STOP)
    check("dose: stopped, everything is off", soon(run, "it to be shut", 3, lambda: it.relays() == NONE, 0.1) and reads(EN["off"]), it.relays())
    time.sleep(5)
    check("dose: and nothing turns", not turned(t + 1), it.changes(t))

    # --- the litres are kept
    it.stop("KILL")
    soon(run, "it to be gone", 20, lambda: not own())
    it.start()
    check("dose: without power for a while, it has kept the litres", reads(EN["off"], 60) and bool(soon(run, "170", 8, lambda: "170" in shown(), 0.3)), shown())

    # --- what the driver sees while it works
    it.order("regulator 7")
    finger = on_screen(run, vm, page)
    soft(finger, 0)
    check("dose: started with a finger on the screen", soon(run, "all to be open", 10, lambda: it.relays().startswith("11111"), 0.2), (finger.wrong, it.relays()))
    time.sleep(12)
    vm.shot("work")
    check("dose: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    ended()


def kilos(run, a, out, ports, name="boxkilos"):
    """The box holds the kilograms for a hectare: four sections of a made-up seeder, whose metering shaft it turns, and then those of a
    made-up spreader, whose gate it sets."""
    vm, tractor, seen, page, terminal, it, key, reads, lines, answers, put, saved, ended = begun(run, a, out, ports, name)
    check, clock, shown, own, NONE = run.check, terminal.clock, terminal.shown, terminal.own, it.none

    def grains():
        return it.last("grains") or {}

    def mean(what, seconds=3):
        since = clock()
        time.sleep(seconds)
        got = [x[what] for x in it.read() if x["what"] == "grains" and x["t"] >= since]
        return round(sum(got) / max(len(got), 1), 2)

    def turns(kg, kmh, turn_kg=0.3):        # four sections, 12 m together
        return kg * 12 * kmh / 600 / turn_kg

    def close(now, right, part=0.04):
        return abs(now - right) < part * right

    def to(title, seconds=8):
        """To one of the pages for setting it up, from wherever it is."""
        for _ in range(8):
            if EN[title] in shown():
                return True
            key(NEXT)
            time.sleep(0.5)
        return reads(EN[title], seconds)

    def weigh(seconds):
        """The arrow, until it has stopped by itself. @returns what fell into the bucket, and which valves were open"""
        t, before = clock(), grains().get("kg", 0)
        key(WEIGH_BUTTON, "b")
        soon(run, "it to give", 10, lambda: it.relays().startswith("1111"), 0.1)
        soon(run, "it to have stopped", seconds, lambda: it.relays() == NONE, 0.2)
        time.sleep(2)
        return grains().get("kg", 0) - before, {on for _, on in it.changes(t)}

    def first(text):
        """The number before a word, as it stands on the page."""
        return [float(x) for x in shown() if re.fullmatch(r"\d+\.\d", x)] if text in shown() else []

    # --- a seeder
    it.start()
    reads(EN["set_up"], 60)
    t = clock()
    key(SETUP)
    reads(EN["page_machine"])
    put(Kind=2, Sections=4)
    to("page_dose")
    put(Regulator=2)
    check("kilos: for a shaft there is something else to set than for a liquid", reads(EN["impulses"]) and EN["nozzle"] not in shown(), shown())
    saved(t)
    key(SETUP)
    to("page_dose")
    check("kilos: on a board without a connection for a shaft it says so", reads(EN["no_shaft"], 30), shown())
    key(BACK)
    it.order("seeder 300")
    check("kilos: before it was weighed it does not know what it gives, and says so", reads("! " + EN["not_weighed"], 10), shown())
    key(START)
    time.sleep(2)
    check("kilos: it does not begin like that", EN["off"] in shown() and it.relays() == NONE and grains().get("rpm") == 0, (shown(), grains()))
    key(SETUP)
    check("kilos: its page for weighing", to("page_weigh"), shown())
    fell, valves = weigh(60)
    check("kilos: it turns twenty times, with all sections open, and stops by itself", 20 * 0.3 <= fell < 22 * 0.3 and valves == {"11110000", NONE}, (fell, valves))
    put(Caught=fell * 100)
    time.sleep(1)
    gives = first("g")
    check("kilos: with the weight it knows what one turn gives", any(abs(x - 300) < 6 for x in gives), (gives, fell, shown()))
    before = grains()["turned"]
    key(WEIGH_BUTTON, "b")
    time.sleep(3)
    key(WEIGH_BUTTON, "b")
    time.sleep(2)
    turned = grains()["turned"] - before
    check("kilos: a second touch stops it", 0.5 < turned < 12 and grains()["rpm"] < 1 and it.relays() == NONE, (turned, grains()))
    key(BACK)
    check("kilos: now nothing is missing", reads(EN["off"]) and "! " + EN["not_weighed"] not in shown(), shown())

    tractor.top = 8 / 3.6
    tractor.line(5000)
    if soon(run, "the map to have it", 20, lambda: seen.now.automatic == 1):
        page.send("isobus.sectionControl")
    reads(EN["by_hand"], 20)
    time.sleep(3)
    check("kilos: switched off it stands still", grains()["rpm"] < 1, grains())
    key(START)
    soon(run, "all to be open", 5, lambda: it.relays().startswith("1111"), 0.1)
    time.sleep(10)
    now = mean("rpm")
    check("kilos: 150 kg/ha at 8 km/h", close(now, turns(150, 8)), (now, turns(150, 8), shown()))
    check("kilos: and the driver reads it", any(abs(x - 150) < 7 for x in first("kg/ha") if x != 150) or first("kg/ha").count(150.0) > 1, shown())
    t = clock()
    put(Amount=1200)
    time.sleep(6)
    now = mean("rpm")
    check("kilos: the driver wants 120, and it works on with that", close(now, turns(120, 8)) and not it.since(t, "power on"), (now, turns(120, 8)))
    tractor.top = 11 / 3.6
    time.sleep(10)
    now = mean("rpm")
    check("kilos: faster, and the shaft with it", close(now, turns(120, 11)), (now, turns(120, 11)))
    tractor.top = 18 / 3.6
    check("kilos: too fast for the shaft: it says so", reads("! " + EN["slower"], 15), shown())
    now = mean("rpm")
    check("kilos: and it turns no faster than it may", now < 103, now)
    tractor.top = 8 / 3.6
    time.sleep(8)
    t = clock()
    it.order("stuck_shaft 1")
    check("kilos: the shaft is stuck: it says so", reads("! " + EN["shaft_stands"], 10), shown())
    check("kilos: and it stops, so that the map shows what was not sown", soon(run, "it to be shut", 3, lambda: it.relays() == NONE, 0.1) and reads(EN["off"]), (it.relays(), it.changes(t)))
    it.order("stuck_shaft 0")
    time.sleep(2)
    check("kilos: it does not begin again by itself", it.relays() == NONE and grains()["rpm"] < 1, grains())
    key(START)
    time.sleep(10)
    now = mean("rpm")
    check("kilos: started again it works on", close(now, turns(120, 8)) and it.relays().startswith("1111"), (now, it.relays()))
    key(STOP)
    check("kilos: its key for stop stops the shaft, too", bool(soon(run, "it to stand", 3, lambda: grains()["rpm"] < 2, 0.2)) and it.relays() == NONE, grains())
    it.stop("KILL")
    soon(run, "it to be gone", 20, lambda: not own())
    it.start()
    check("kilos: without power for a while, it has kept the amount", reads(EN["off"], 60) and bool(soon(run, "120", 8, lambda: "120.0" in shown(), 0.3)), shown())
    it.order("seeder 300")
    time.sleep(1)
    key(START)
    soon(run, "all to be open", 5, lambda: it.relays().startswith("1111"), 0.1)
    time.sleep(8)
    now = mean("rpm")
    check("kilos: and what it weighed", close(now, turns(120, 8)), (now, turns(120, 8)))
    key(STOP)
    tractor.top = 0
    time.sleep(6)

    # --- a spreader: its gate gives, and shuts it
    it.stop("KILL")
    soon(run, "it to be gone", 20, lambda: not own())
    it.start()
    reads(EN["off"], 60)
    t = clock()
    key(SETUP)
    reads(EN["page_machine"])
    put(Kind=1)
    to("page_dose")
    put(Regulator=3)
    reads(EN["gate_shut"])
    put(RegulatorTravel=80, GateShuts=1)
    saved(t)
    it.order("gate 5")
    time.sleep(3)
    check("kilos: a gate that shuts it goes shut by itself", bool(soon(run, "it to be shut", 15, lambda: grains().get("open", 1) < 0.015, 0.3)), grains())
    key(SETUP)
    to("page_test")
    check("kilos: the page for trying it has the numbers of its outputs", reads(EN["gate_outputs"]) and {"5", "6"} <= set(shown()), shown())
    t, before = clock(), grains()["open"]
    key(TEST_BUTTON + 17, "b", 1.5)
    time.sleep(0.5)
    check("kilos: a finger on + opens it", grains()["open"] > before + 0.1 and {on for _, on in it.changes(t)} >= {"00001000"}, (before, grains(), it.changes(t)))
    to("page_weigh")
    put(TryLong=15, TryGate=35)
    fell, valves = weigh(60)
    check("kilos: it gives for fifteen seconds and shuts", 15 < fell < 40 and grains()["open"] < 0.015, (fell, grains()))
    put(Caught=fell * 100)
    time.sleep(1)
    right, gives = 400 * 0.35 ** 1.4, first("kg/min")
    check("kilos: with the weight it knows what the gate gives", any(close(x, right, 0.06) for x in gives), (gives, right, shown()))
    key(BACK)
    put(Amount=3000)
    tractor.top = 8 / 3.6
    time.sleep(6)
    if EN["by_hand"] not in shown() and soon(run, "the map to have it", 20, lambda: seen.now.automatic == 1):
        page.send("isobus.sectionControl")
        reads(EN["by_hand"], 20)
    finger = on_screen(run, vm, page)
    soft(finger, 0)
    check("kilos: started with a finger on the screen", soon(run, "all to be open", 10, lambda: it.relays().startswith("1111"), 0.2), (finger.wrong, it.relays()))
    time.sleep(10)
    now = mean("kg_min")
    check("kilos: 300 kg/ha at 8 km/h", close(now, 300 * 12 * 8 / 600, 0.07), (now, grains()))
    vm.shot("work")
    soft(finger, 1)
    check("kilos: stopped, the gate shuts", bool(soon(run, "it to be shut", 12, lambda: grains()["open"] < 0.015, 0.3)) and it.relays() == NONE, (grains(), it.relays()))
    for name, pages in (("dose", (2, 0, 0, 0)), ("weigh", (0, 0))):
        for n in pages:
            soft(finger, n)
        vm.shot(name)
    check("kilos: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    ended()


def on_screen(run, vm, page):
    """The page of the box on the screen of the machine, and a finger for it."""
    page.close()
    finger = Finger(vm)
    vm.sh("systemctl restart aow-kiosk", 60)         # it runs already, but without the way in for the finger
    soon(run, "the page", 90, lambda: finger.place("#ln-vt"), 3)
    time.sleep(5)
    if not finger.place(".vt-card"):
        finger.touch("#ln-vt")
        time.sleep(3)
    return finger


def soft(finger, n):
    finger.touch(f"[...document.querySelectorAll('.vt-keys canvas')][{n}]")
    time.sleep(1.5)


def pictures(run, vm, page):
    finger = on_screen(run, vm, page)
    vm.shot("main")
    soft(finger, 2)
    for name in ("machine", "widths", "valves", "dose", "test"):
        vm.shot(name)
        soft(finger, 0)
    soft(finger, 2)
    return finger


def several(run, a, out, ports, name):
    """More sections than one board has relays for: a motor for each, and a main valve."""
    vm, tractor, seen, page, terminal, it, key, reads, lines, answers, put, saved, ended = begun(run, a, out, ports, name)
    check, clock, shown, own = run.check, terminal.clock, terminal.shown, terminal.own
    n, many = SIZES[name][0], len(it.none)
    last = it.others[-1]

    def on(*relays):
        return "".join("01"[i in relays] for i in range(many))
    main, all_open, all_shut = on(2 * n), on(2 * n, *range(0, 2 * n, 2)), on(*range(1, 2 * n, 2))

    def went(since, part=slice(None)):
        return [x for _, x in settled([(t, x[part]) for t, x in it.changes(since)])]

    def opened(since):
        """Whatever opened a valve, on any board and if only for a moment."""
        return [(t, x) for t, x in it.changes(since) if any(a == b == "1" for a, b in zip(x, all_open))]

    def shuts_all(since):
        """All motors ran their whole way to shut, and stopped."""
        return bool(soon(run, "all to be shut", 20, lambda: went(since)[-2:] == [all_shut, it.none], 0.5))

    # --- one board alone, and then the others
    it.start()
    check("box: a new one shows its page", reads(EN["set_up"], 60), (terminal.told(), shown(), vm.out_of("cat /run/box/out"), it.log[-3:]))
    key(SETUP)
    reads(EN["page_machine"])
    put(Sections=n)
    key(NEXT)
    check(f"box: the page for the widths has a line for each of {n} sections", reads(EN["page_widths"]) and lines(n), shown())
    put(**{f"Width{i + 1}": 1200 // n for i in range(n)})
    key(NEXT)
    reads(EN["page_valves"])
    put(MainValve=1, Motor=1, Travel=10)
    check("box: one board alone has too few relays for them: it says so", reads(EN["relays"]), shown())
    t = clock()
    key(SAVE)
    time.sleep(2)
    check("box: and does not save that", not it.since(t, "power on") and reads(EN["relays"]), it.log[-3:])
    for x in it.others:
        x.start()
    check(f"box: with {1 + len(it.others)} boards there are enough: it finds them by itself", reads(EN["unsaved"], 40), (shown(), [vm.out_of(f"cat {x.place}/out") for x in it.others]))
    t = clock()
    saved(t)
    now, w = it.powered(), 1200 // n * 10
    check(f"box: saved, it is an implement of {n} sections", now["t"] > t and now["ready"] and now["places"] == [[(2 * i + 1 - n) * w // 2, w] for i in range(n)], now)
    check("box: motors: where they stood nobody knows, so all shut once, on every board", shuts_all(t), went(t))
    check("box: it is switched off then", reads(EN["off"], 30), shown())
    soon(run, "its sections", 40, lambda: seen.now.sections == n)
    check(f"box: the program knows its {n} sections", seen.now.sections == n, (seen.now, task_controller(vm)))

    # --- the last valve is on the last board
    for _ in range(5):
        key(SETUP if _ == 0 else NEXT)
    check("box: the page for trying the valves", reads(EN["page_test"]), shown())
    t = clock()
    key(TEST_BUTTON + n - 1, "b", 2)
    time.sleep(2)
    way = [main, on(2 * n, 2 * n - 2), main, it.none, on(2 * n - 1), it.none]
    check("box: the last valve opens while its number is held, and shuts again", went(t) == way, went(t))
    key(BACK)

    # --- all together, by hand
    def by_hand():
        if soon(run, "the map to have it", 20, lambda: seen.now.automatic == 1):
            page.send("isobus.sectionControl")
        return reads(EN["by_hand"], 20) and soon(run, "the map to have let go", 5, lambda: seen.now.automatic == 0), (shown(), seen.now)
    check("box: by hand", *by_hand())

    def opens():
        t = clock()
        key(START)
        return bool(soon(run, "all to be open", 10, lambda: went(t) == [main, all_open, main], 0.5)), went(t)
    check("box: started, all its valves open, on every board", *opens())
    check("box: it says that it works", reads(EN["working"]), shown())

    # --- the cable is out for a while, with all open. What the boards told each other until then waits in their queues
    vm.sh("ip link set can1 down")
    time.sleep(5)
    check("box: pulled off the bus, all its boards shut", it.relays() == it.none, it.relays())
    t = clock()
    vm.sh("ip link set can1 up")
    check("box: plugged in again it is off", reads(EN["off"], 60), (shown(), terminal.told()))
    check("box: and all shut once more, after the cable", shuts_all(t), went(t))
    check("box: no board opened anything, not for a moment", not opened(t), opened(t))
    check("box: by hand again", *by_hand())
    check("box: it opens again when it is started", *opens())

    # --- a board loses its power, and gets it back
    t = clock()
    last.stop("KILL")
    check("box: a board without power: it says so", reads(EN["no_relays"], 5), shown())
    time.sleep(2)
    rest = slice(0, many - last.outputs)
    check("box: and what is left shuts its valves", went(t, rest)[-2:] == [all_shut[rest], it.none[rest]], it.changes(t))
    t = clock()
    last.start()
    check("box: with power again it is off", reads(EN["off"], 40), (shown(), vm.out_of(f"cat {last.place}/out")))
    check("box: and all shut once more: how the valves of that board stood nobody knew", shuts_all(t), went(t))

    # --- the first one loses its power while all is open: the others are alone
    check("box: it starts again", *opens())
    t = clock()
    it.stop("KILL")
    gone = clock()
    time.sleep(4)
    others = slice(it.outputs, None)
    left = settled([(when, x[others]) for when, x in it.changes(t)])
    check("box: without the first board the others shut their valves by themselves", [x for _, x in left] == [it.none[others], all_shut[others], it.none[others]], left)
    check("box: less than a second later, and the motors stop, too", len(left) == 3 and left[0][0] - gone < 0.8 and abs(left[2][0] - left[1][0] - 1) < 0.2, (t, gone, left))
    t = clock()
    it.start()
    check("box: with power again it is off, and has kept what was set", reads(EN["off"], 60) and it.powered()["t"] > t and it.powered()["places"] == now["places"], (it.log[-3:], shown()))
    quick = answers(SETUP, EN["page_machine"])
    check("box: a key is answered at once, also when its page has only just come", quick < 1, quick)
    key(BACK)
    check("box: and all shut once more", shuts_all(t), went(t))

    # --- relays of another board that do not answer
    last.order("broken 1")
    check("box: relays of another board that do not answer: it says so", reads(EN["no_relays"]), shown())
    t = clock()
    key(START)
    time.sleep(1)
    last.order("broken 0")
    check("box: and does not start: they answer again, and it is off", reads(EN["off"]) and not opened(t), (shown(), opened(t)))

    # --- the wire of the main valve, which hangs on that board: nothing gets through any more
    check("box: by hand once more", *by_hand())
    check("box: and all open", *opens())
    t, its = clock(), 2 * n - (many - last.outputs) + 1
    last.order(f"short {its}")
    check("box: a short circuit at the main valve on another board: it says so", reads(WRONG["short"]), (shown(), last.log[-3:]))
    check("box: and all its valves shut", shuts_all(t), went(t))
    last.order(f"fine {its}")
    key(STOP)
    check("box: stopped: only then its other pages open", reads(EN["off"]), shown())

    finger = pictures(run, vm, page)
    check("box: with a finger, too", finger.place(".vt-card"), finger.wrong)
    check("box: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    ended()


def field(run, a, out, ports, name="boxfield"):
    vm, tractor, seen, page, terminal, it, key, reads, lines, answers, put, saved, ended = begun(run, a, out, ports, name)
    check, clock, shown, own = run.check, terminal.clock, terminal.shown, terminal.own
    n = SIZES.get(name, (6,))[0]
    wide = 12 / n
    all_open = ("1" * (n + 1)).ljust(len(it.none), "0")          # and the main valve
    one_less = ("1" * (n - 1) + "01").ljust(len(it.none), "0")
    NONE = it.none

    # --- set up as in trial()
    for x in (*it.others, it):
        x.start()
    check("box: a new one shows its page", reads(EN["set_up"], 60), (terminal.told(), shown(), vm.out_of("cat /run/box/out"), it.log[-3:]))
    t = clock()
    key(SETUP)
    reads(EN["page_machine"])
    put(Sections=n)
    key(NEXT)
    reads(EN["page_widths"])
    lines(n)        # into a line that is not there yet nobody can type, and the first number would be lost
    put(**{f"Width{i + 1}": 1200 // n for i in range(n)})
    check("box: the widths stand on its page as they were typed in", soon(run, "the widths", 5, lambda: shown().count(str(1200 // n)) == n, 0.2), shown())
    key(NEXT)
    reads(EN["page_valves"])
    put(MainValve=1, OpensAfter=5, ShutsAfter=4, WorkSwitch=1)
    if it.others:
        reads(EN["unsaved"], 40)
    saved(t)
    it.order("contact 1")
    check("box: it is set up, and switched off", reads(EN["off"], 30) and it.powered()["ready"], (shown(), it.log[-3:]))
    soon(run, "its sections", 40, lambda: seen.now.sections == n)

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
    it.cable("down")
    at(3, 215)
    gone = next((t - cut for t, on in it.changes(cut) if on == NONE), 99)
    check("box: pulled off the bus it shuts by itself", gone < 4 and it.relays() == NONE, (gone, it.changes(cut)[:4]))
    soon(run, "the driver to be told", 15, lambda: any("lost" in x for x in seen.since(pulled)))
    lost = next((t for t, x in seen.told if t >= pulled and "lost" in x), math.inf)
    # 6 s after its last word, says ISO 11783-10. Until then the program can not know that it is shut.
    check("box: and the driver is told, 6 s after its last word", lost - cut < 7, (lost - cut, seen.since(pulled)))
    blind = [x for x in seen.ticks if cut + gone + SHUTS <= x.t < lost]
    back = clock()
    it.cable("up")
    marks["shut until it is started"] = at(4, 0)
    check("box: plugged in again it is there, and switched off", reads(EN["off"], 30), (shown(), terminal.told()))
    at(4, 90)
    check("box: it opens nothing by itself", not it.changes(back) and seen.now.sections == n, (it.changes(back), seen.now))
    marks["started again"] = at(4, 100)
    again = clock()
    key(START)
    soon(run, "its valves", 10, lambda: it.relays() == all_open, 0.2)
    check("box: the driver starts it: it works on by the map", it.relays() == all_open, (it.relays(), shown(), seen.now))
    at(4, 150)
    touched = clock()
    key(SECTION_BUTTON + n - 1, "b")
    soon(run, "one valve less", 5, lambda: it.relays() == one_less, 0.2)
    check("box: a section is switched off by hand", it.relays() == one_less, it.changes(touched))
    key(SECTION_BUTTON + n - 1, "b")
    soon(run, "all valves", 5, lambda: it.relays() == all_open, 0.2)
    check("box: and on again", it.relays() == all_open, it.changes(touched))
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
    it.page(False)
    soon(run, "it to be shut", 8, lambda: it.relays() == NONE, 0.2)
    gone = next((t - dead for t, on in it.changes(dead) if on == NONE), 99)
    check("box: without its page the driver could not stop it: it shuts by itself", gone < 4.5, (gone, it.changes(dead)[:4]))
    it.page(True)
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
        went = sprayed(part, [(0.0, "1" * n)], places, *piece)
        more = square(inner([g & w & ~s for g, w, s in zip(ground, went, truth)]))
        less = square(inner([s & w & ~g for g, w, s in zip(ground, went, truth)]))
        both = square([s & w for s, w in zip(truth, went)])
        print(f"     {name}: sprayed {both:.0f} m², painted and not sprayed {more:.1f}, sprayed and not painted {less:.1f}", flush=True)
        most = 25 + (square(sprayed(blind, [(0.0, "1" * n)], places, *piece)) if name == "the cable" else 0)
        check(f"box: {name}: painted is what was sprayed", more + less < most, f"sprayed {both:.0f} m2, painted and not sprayed {more:.1f}, sprayed and not painted {less:.1f}, at most {most:.0f}")
    second = marks["beside worked ground"]
    before = [v for t, v in valves if t < second + 20][-1]
    twice = [before, *(v for t, v in valves if second + 20 <= t < second + 90)]
    if n == 6:
        check("box: over worked ground its valves stay shut", set(twice) == {"111000"}, twice[:10])
    else:       # one of so many narrow ones is half over it
        k = int(apart[0] / wide)
        check("box: over worked ground its valves stay shut", {(v[:k], v[k + 1:]) for v in twice} == {("1" * k, "0" * (n - k - 1))}, twice[:10])
    switched = it.changes(first)
    main = {("1" in on[:n], on[n]) for _, on in (settled(switched) if it.others else switched)}
    check("box: the main valve is open with any other, and only then", main <= {(True, "1"), (False, "0")}, main)
    check("box: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    ended()
