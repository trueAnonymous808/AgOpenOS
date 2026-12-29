"""The scenarios screen and pages of run.py: the implement's own pages on the tablet, as on a terminal of the factory.

The implement is implement.py with pages of its own, on the other end of the cable of the CAN adapter. The terminal is that of the
guidance program, and aow-link@.service brings it the bus. The task controller works on the same card at the same time, and
has a page for a terminal, too. At the end everything once more with a finger on the screen. The scenario pages plays what
real machines of other makers sent to a terminal once.
"""
import base64
import contextlib
import json
import pathlib
import time
import urllib.request

from implement_trial import HERE, Implement, begin, soon, task_controller, watcher

HERE_IT_IS = "127.0.0.1\tISOBUS (can0)"
AUTO, BOOM, OK, BUTTON, RATE = 5001, 5002, 5003, 6001, 9001
PAGES = "https://raw.githubusercontent.com/gunicsba/AgIsoObjectPoolCollection/2b3c54a515de14404c181096e977f9fcd71eec85/pools/"
# Every maker of the collection of whom a machine's first page is among what it sent. (Not vt-cca044d7 of John Deere and vt-2f01519a
# of Sulky: their first page came with a later part, which nobody wrote down.) The last is by far the largest one.
REAL = ("active-research/vt-797f52d6", "open-agriculture/vt-7d9e96b7", "digi-star/vt-035a97bb", "ptx-trimble/vt-2be5f6c0", "kverneland-group/vt-ecd03d36",
        "john-deere/vt-ab54454b", "vaderstad/vt-a4b54f27", "hardi-international/vt-ef97a5b9", "berthoud-agricole/vt-71be8503", "horsch-maschinen/vt-4ad00ad9",
        "ptx-trimble/vt-436ea276")
BLANK = "ptx-trimble/vt-2be5f6c0"         # nothing stands on the first page that it sends: it fills it later


def words(items):
    """Every text of a page."""
    if isinstance(items, dict):
        return ([str(items["s"])] if items.get("t") == "text" and "s" in items else []) + [w for v in items.values() for w in words(v)]
    return [w for v in items for w in words(v)] if isinstance(items, list) else []


class Finger:
    """On the screen of the machine: finds things on the program's page, and touches them."""

    def __init__(self, vm):
        self.vm = vm
        # Only here: the browser with its debugger open, to know where on the page a thing is. The system forbids it.
        vm.sh("mkdir -p /run/chromium.d && cp -a /etc/chromium.d/. /run/chromium.d/ && "
              "echo 'export CHROMIUM_FLAGS=\"$CHROMIUM_FLAGS --remote-debugging-port=9222\"' >/run/chromium.d/trial && mount --bind /run/chromium.d /etc/chromium.d")
        vm.sh("cp -a /etc/chromium/policies /run/ && sed -i '/DeveloperToolsAvailability/d' /run/policies/managed/* && mount --bind /run/policies /etc/chromium/policies")
        Implement(vm, "").put("/run/ask_browser.py", (HERE / "ask_browser.py").read_bytes())

    def ask(self, expression):
        """The value of an expression there; None without a browser or a page, too. What went wrong stays in self.wrong."""
        out = self.vm.out_of(f"python3 /run/ask_browser.py 9222 http://localhost:5174/ {base64.b64encode(expression.encode()).decode()} || true", 40).splitlines() or [""]
        self.wrong = "" if out[-1].startswith("{") else out[-1]
        return None if self.wrong or not out[-1] else json.loads(out[-1])

    def place(self, what, across=0.5, down=0.5):
        """Where an element stands that can be seen, on a screen that is 1280 wide; None: nowhere. what: a selector, or an expression."""
        find = what if what.startswith("[...") else f"document.querySelector({json.dumps(what)})"
        got = self.ask(f"(() => {{ const e = {find}; if (!e || !e.getClientRects().length) return null; const r = e.getBoundingClientRect(); "
                       f"return [r.x + r.width * {across}, r.y + r.height * {down}]; }})()")
        return got and got["value"] and [(got["value"][i] + got["frame"][i]) * 1280 / got["wide"] for i in (0, 1)]

    def value(self, expression):
        return (self.ask(expression) or {}).get("value")

    def touch(self, what, across=0.5, down=0.5):
        at = self.place(what, across, down)
        if at:
            self.vm.touch(*at)
            time.sleep(0.7)
        return at


class Terminal:
    """What the program tells its page of the terminal."""

    def __init__(self, vm, seen):
        self.vm, self.seen = vm, seen

    def __call__(self, kind):
        return self.seen.terminal.get(kind) or {}

    def clock(self):
        return float(self.vm.out_of("python3 -c 'import time; print(time.monotonic())'"))

    def shown(self):
        return words([self("screen").get("items") or []])

    def sets(self):
        return {w["name"]: w for w in self("workingSets").get("list") or []}

    def own(self):
        """The implement's name, when it is the one that is shown."""
        name = self("workingSets").get("active")
        return name if name and int(name, 16) >> 40 & 255 == 132 and self("screen").get("ws") == name else None

    def told(self):
        return json.dumps([self("link"), self("workingSets"), str(self("screen"))[:400]])


def control(run, vm, seen):
    """A page that has the control. It asks for it once: taking it again lets go of every key that is held down."""
    page = run.in_control(vm, watcher(run, seen))
    page.claims = False
    return page


def pages(run, a, out, ports):
    """The scenario pages: every machine sends its pages, and they are shown."""
    check = run.check

    def sent(name):
        for again in range(5):
            try:
                with urllib.request.urlopen(PAGES + name + "/pool.iop", timeout=30) as r:
                    return r.read()
            except OSError as e:
                problem = e
                time.sleep(5 * again)
        raise problem
    real = {name: sent(name) for name in REAL}
    vm, tractor, seen, page = begin(run, a, out, ports, "pages", cards=False)
    page.claims = False
    terminal = Terminal(vm, seen)
    Implement(vm, "").put("/run/implement.py", (HERE / "implement.py").read_bytes())
    soon(run, "the card to be offered", 20, lambda: terminal("link").get("gateways"))
    page.send(f"vt.gateway|{HERE_IT_IS}")
    for number, (name, data) in enumerate(real.items()):
        it = Implement(vm, f"--sections 8 --width 1.5 --screen /run/{number}.iop", f"/run/implement-{number}")
        it.put(f"/run/{number}.iop", data)
        t = terminal.clock()
        it.start()
        soon(run, "its pages", 60 + len(data) // 3000, lambda: it.last("refused") or it.last("on the screen") and terminal.own() and terminal("screen").get("items" if name != BLANK else "kind"))
        ready = terminal.sets().get(terminal.own() or "", {})
        things = len(terminal("screen").get("items") or [])
        check(f"pages: a real machine's are shown: {name} ({len(data)} bytes)", ready.get("state") == "ready" and (things > 0) == (name != BLANK), ([x for x in it.log if x["what"] != "speed"][-6:], terminal.told()))
        print(f"     {name}: {ready.get('objects')} objects, {things} things on the page, {terminal.clock() - t:.0f} s", flush=True)
        it.stop()
        soon(run, "it to be gone", 20, lambda: not terminal.own())
    check("pages: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    check("pages: the program ran all the time", vm.out_of("systemctl show -p NRestarts --value agopenweb") == "0")
    tractor.gone = True
    vm.journal(6000)
    vm.off()


def trial(run, a, out, ports):
    """The scenario screen."""
    check = run.check
    vm, tractor, seen, page = begin(run, a, out, ports, "screen")
    page.claims = False
    terminal = Terminal(vm, seen)
    clock, shown, sets, own, told = terminal.clock, terminal.shown, terminal.sets, terminal.own, terminal.told
    it = Implement(vm, "--sections 8 --width 1.5 --screen own")
    it.put("/run/implement.py", (HERE / "implement.py").read_bytes())

    def in_front(what, since, seconds=60, title="Trial sprayer"):
        soon(run, "its pages", seconds, lambda: it.since(since, "on the screen") and own() and title in shown())
        check(f"screen: {what}", it.since(since, "on the screen") and own() and title in shown(), (it.log[-6:], terminal("workingSets"), terminal("link"), shown()))

    def key(number, kind="s"):
        page.send(f"vt.key|0,{kind},{number},p")
        time.sleep(0.3)
        page.send(f"vt.key|0,{kind},{number},r")

    # --- nothing without the driver
    soon(run, "the card to be offered", 20, lambda: terminal("link").get("gateways"))
    offered = terminal("link").get("gateways") or [{}]
    check("screen: the CAN card is offered", offered[0] == {"name": "ISOBUS (can0)", "address": "127.0.0.1"} and terminal("link")["state"] == "off", terminal("link"))
    listens = [line.split()[3] for line in vm.out_of("ss -Hltn 'sport = :2323' | cat").splitlines()]
    check("screen: nobody outside this machine reaches the bus", listens == ["127.0.0.1:2323"],
          (listens, vm.out_of("systemctl status --no-pager aow-link@can0 | cat")))
    it.start()
    soon(run, "the task controller", 60, lambda: it.last("joined"))
    check("screen: the implement joins the task controller", it.last("joined"), (it.log[-8:], vm.out_of("cat /run/implement.out")))
    time.sleep(4)
    check("screen: without the driver's word there is no terminal on the bus", not it.last("screen", "shows"), it.log[-5:])

    # --- its pages
    t = clock()
    page.send(f"vt.gateway|{HERE_IT_IS}")
    in_front("the implement's pages come after one touch", t)
    first = it.last("on the screen")
    check("screen: they came over the bus", first and not first["kept"], first)
    soon(run, "the task controller's page", 60, lambda: len(sets()) > 1)
    time.sleep(3)
    check("screen: it is in front of the task controller's own page", len(sets()) > 1 and own(), told())
    check("screen: the task controller goes on working", seen.now.sections == 8 and not it.since(t, "lost"), (seen.now, it.log[-5:]))
    check("screen: nothing that it asked for was refused", not [x for x in it.log if x["what"] in ("refused", "no answer")], [x for x in it.log if x["what"] in ("refused", "no answer")])

    # --- its keys
    soon(run, "automatic", 20, lambda: seen.now.automatic and any("Automatic" in w for w in shown()))
    check("screen: it shows that it is in automatic", any("Automatic, boom on" in w for w in shown()), shown())
    t = clock()
    key(AUTO)
    soon(run, "by hand", 15, lambda: not seen.now.automatic and any("By hand" in w for w in shown()))
    keys = [(x["kind"], x["object"], x["code"]) for x in it.since(t, "key") if x["code"] != 2]
    check("screen: a key reaches it, pressed and let go", keys == [("s", AUTO, 1), ("s", AUTO, 0)], keys)
    check("screen: what the key does shows on its page and on the program's button", not seen.now.automatic and any("By hand" in w for w in shown()), (seen.now, shown()))
    it.order("own 11110000")
    soon(run, "four valves", 15, lambda: "4" in shown())
    check("screen: a number on its page follows", "4" in shown(), shown())
    t = clock()
    key(BUTTON, "b")
    soon(run, "the boom", 15, lambda: any("boom off" in w for w in shown()) and "0" in shown())
    check("screen: a button on its page reaches it", [x["code"] for x in it.since(t, "key") if x["kind"] == "b" and x["code"] != 2] == [1, 0] and any("boom off" in w for w in shown()) and "0" in shown(), (it.log[-5:], shown()))
    key(BOOM)
    key(AUTO)

    # --- a number
    t = clock()
    page.send(f"vt.select|0,{RATE}")
    soon(run, "the field", 10, lambda: terminal("edit").get("o") == RATE)
    check("screen: its field opens with what stands in it", terminal("edit").get("o") == RATE and terminal("edit").get("text") == "120.0", terminal("edit"))
    page.send(f"vt.number|0,{RATE},9000")       # more than it takes
    time.sleep(2)
    check("screen: a number that is too large does not reach it", not it.since(t, "number"), it.log[-3:])
    page.send(f"vt.number|0,{RATE},2500")
    soon(run, "the number", 10, lambda: it.since(t, "number") and "250.0" in shown())
    check("screen: a number reaches it and is shown", [x["value"] for x in it.since(t, "number")] == [2500] and "250.0" in shown(), (it.log[-3:], shown()))

    # --- an alarm
    it.order("alarm")
    soon(run, "the alarm", 10, lambda: terminal("screen").get("kind") == "alarm")
    check("screen: its alarm is shown", terminal("screen").get("kind") == "alarm" and "The tank is empty" in shown() and [x["mask"] for x in terminal("alarms").get("list") or []] == [2000],
          (terminal("alarms"), shown()))
    key(OK)
    soon(run, "the page before", 10, lambda: terminal("screen").get("kind") == "data")
    check("screen: its key ends the alarm", terminal("screen").get("kind") == "data" and not terminal("alarms").get("list"), (terminal("alarms"), shown()))

    # --- what goes wrong
    vm.sh("ip link set can1 down")
    soon(run, "it to be gone", 20, lambda: not own())
    check("screen: pulled off, its page does not stay as if it were there", not own(), told())
    t = clock()
    vm.sh("ip link set can1 up")
    in_front("plugged in again its pages are back, before the task controller's", t)
    kept = it.last("on the screen")
    check("screen: they were kept, and need not come over the bus again", kept and kept["kept"], kept)
    check("screen: with the number that was entered", "250.0" in shown(), shown())
    t = clock()
    vm.sh("systemctl kill -s KILL aow-link@can0")
    time.sleep(10)          # it is back before the two miss each other, or they begin anew
    soon(run, "its pages", 30, own)
    t = clock()
    key(BOOM)
    soon(run, "the key", 10, lambda: len(it.since(t, "key")) > 1)
    check("screen: the link to the bus dies: it is back by itself", own() and "Trial sprayer" in shown() and it.since(t, "key"), (told(), vm.out_of("systemctl status --no-pager aow-link@can0 | cat")))
    t = clock()
    vm.sh("d=$(readlink -f /sys/class/net/can0/device); echo 1 >$d/remove; sleep 8; echo 1 >/sys/bus/pci/rescan", 60)
    in_front("the adapter pulled and plugged in again: it is back by itself", t, 90)
    soon(run, "the task controller, too", 60, lambda: it.since(t, "joined"))
    check("screen: and the task controller works again, too", it.since(t, "joined"), it.log[-6:])
    t = clock()
    vm.sh("kill -KILL $(pidof AOG-TaskController)")
    soon(run, "the task controller", 90, lambda: it.since(t, "joined"))
    time.sleep(15)          # its own page is uploaded again
    check("screen: the task controller started again does not push itself in front", it.since(t, "joined") and own() and "Trial sprayer" in shown(), told())
    page.close()
    seen.terminal.clear()
    t = clock()
    vm.sh("systemctl kill -s KILL agopenweb")
    vm.program_up()
    page = control(run, vm, seen)
    in_front("the program started again: it is back without a touch", t, 90)
    it.stop()

    # --- with a finger
    soon(run, "it to be gone", 20, lambda: not own())
    page.send("vt.gateway|")
    soon(run, "it to be off", 10, lambda: terminal("link").get("state") == "off")
    check("screen: it can be switched off", terminal("link").get("state") == "off", terminal("link"))
    it = Implement(vm, "--sections 8 --width 1.5 --screen own", "/run/implement-finger")
    page.close()
    finger = Finger(vm)
    vm.sh("systemctl start aow-kiosk")
    soon(run, "the page", 90, lambda: finger.place("#ln-vt"), 3)
    time.sleep(5)
    check("screen: its button is on the screen", finger.place("#ln-vt"), (finger.value("document.title"), finger.wrong))
    vm.shot("button")
    # Both: the implement's card is one that the program could be connected to, too.
    vm.sh("for c in can0 can1; do d=$(readlink -f /sys/class/net/$c/device); echo 1 >$d/remove; done", 60)
    soon(run, "the button to go", 20, lambda: not finger.place("#ln-vt"))
    check("screen: without a CAN card there is no button", not finger.place("#ln-vt"))
    vm.sh("echo 1 >/sys/bus/pci/rescan", 60)
    soon(run, "the button", 40, lambda: finger.place("#ln-vt"))
    check("screen: with the card it comes back", finger.place("#ln-vt"))
    it.start()
    soon(run, "the task controller", 60, lambda: it.last("joined"))
    t = clock()
    finger.touch("#ln-vt")
    vm.shot("connect")
    finger.touch("[...document.querySelectorAll('.vt-msg .fo-btn')].filter(b => b.getClientRects().length).at(-1)")
    soon(run, "its pages", 60, lambda: it.since(t, "on the screen"))
    time.sleep(8)
    vm.shot("pages")
    check("screen: two touches bring its pages", it.since(t, "on the screen"), it.log[-5:])
    check("screen: nothing lies over them", finger.value("getComputedStyle(document.querySelector('.vt-msg')).display") == "none", finger.value("document.querySelector('.vt-msg').textContent"))
    t = clock()
    finger.touch(".vt-keys canvas")
    soon(run, "the key", 10, lambda: len(it.since(t, "key")) > 1)
    check("screen: a finger on a key reaches it", [(x["object"], x["code"]) for x in it.since(t, "key") if x["code"] != 2] == [(AUTO, 1), (AUTO, 0)], it.log[-4:])
    t = clock()
    finger.touch(".vt-mask", 0.2, 0.445)
    soon(run, "the field", 10, lambda: finger.place(".vt-edit input"))
    vm.shot("number")
    vm.keys("1", "8", "0", "ret")
    soon(run, "the number", 10, lambda: it.since(t, "number"))
    check("screen: a number typed into its field reaches it", [x["value"] for x in it.since(t, "number")] == [1800], (it.log[-4:], finger.value("document.querySelector('.vt-edit').textContent")))
    finger.touch(".vt-x")
    check("screen: its card can be closed", not finger.place(".vt-card"))
    it.order("alarm")
    soon(run, "the alarm", 15, lambda: finger.place(".vt-card"))
    time.sleep(2)
    vm.shot("alarm")
    check("screen: an alarm opens it again by itself", finger.place(".vt-card"))
    t = clock()
    finger.touch(".vt-keys canvas")
    soon(run, "the page before", 10, lambda: it.since(t, "shows"))
    vm.shot("after-the-alarm")
    check("screen: a finger on its key ends the alarm", [x["mask"] for x in it.since(t, "shows")] == [1000], it.log[-4:])
    check("screen: every message of the program could be read", not seen.wrong, seen.wrong[:3])
    it.stop()
    with contextlib.suppress(Exception):
        pathlib.Path(f"{out}/task-controller.log").write_text(task_controller(vm))
    pathlib.Path(f"{out}/implement.log").write_text("\n".join(map(json.dumps, it.log)))
    tractor.gone = True
    vm.journal(6000)
    vm.off()
