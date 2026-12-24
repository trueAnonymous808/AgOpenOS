#!/usr/bin/env python3
"""Looks after the machine while it works. Runs as root (aow-watch.service).

  The screen:  a page that froze or crashed is started again; the browser itself does not do that.
  The power:   when the machine's power is gone for some minutes, it shuts down properly (a setting).
"""
import glob
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import RUN, SYSRUN, external_power, load_settings, write_json

EVERY = 5
SILENT = 30         # seconds without a sign of life from a page that was alive
NEVER = 120         # seconds for a new screen to come alive at all
HUNG = f"{RUN}/kiosk-hung"
POWER = f"{RUN}/power.json"
STAY = f"{SYSRUN}/stay-on"
CPUS = os.environ.get("AOW_CPUS", "/sys/devices/system/cpu")


class Screen:
    """The page touches a file every few seconds. Only that it changes counts, not the time in it:
    the clock can jump when it is set from the internet."""

    def __init__(self):
        self.start = self.mark = None
        self.since = 0
        self.alive = False

    def step(self, now, start, mark, reachable):
        """True: start the screen again. start: which start of the screen this is, empty when it is down."""
        if start != self.start or not start or not reachable:
            # A new screen gets its time; without the page's service the page can not give a sign.
            self.alive = self.alive and start == self.start
            self.start, self.mark, self.since = start, mark, now
            return False
        if mark != self.mark:
            self.mark, self.since, self.alive = mark, now, True
            return False
        return now - self.since >= (SILENT if self.alive else NEVER)


class Power:
    """Counts down after the power went. A machine that was started on its battery is left alone."""

    def __init__(self):
        self.had = False
        self.lost = None

    def step(self, now, on, minutes, stay):
        """Seconds left, or None when nothing is to happen."""
        if on:
            self.had, self.lost = True, None
        elif self.had and self.lost is None:
            self.lost = now
        if self.lost is None or not minutes or stay:
            return None
        return max(0, int(self.lost + minutes * 60 - now))


def out(*cmd):
    return subprocess.run(cmd, text=True, capture_output=True, timeout=20).stdout


def remove(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def reachable():
    try:
        with urllib.request.urlopen("http://127.0.0.1:5180/health", timeout=3):
            return True
    except OSError:
        return False


def monitor():
    """False when no screen is plugged in or it is switched off: then the page rests, which is no fault."""
    found = glob.glob("/sys/class/drm/card*-*/status")
    return not found or any(open(p, encoding="ascii").read().strip() == "connected" for p in found)


def look_after_screen(screen, state):
    unit = dict(ln.partition("=")[::2] for ln in out("systemctl", "show", "-p", "ActiveState,InvocationID", "aow-kiosk.service").splitlines())
    try:
        mark = os.stat(f"{SYSRUN}/page-alive").st_mtime_ns
    except OSError:
        mark = 0
    now = time.monotonic()
    if screen.step(now, unit.get("InvocationID", "") if unit.get("ActiveState") == "active" and monitor() else "", mark, reachable()):
        state["hung"] += 1
        state["last"] = now
        print(f"the page is silent for {now - screen.since:.0f} s: starting the screen again ({state['hung']})", flush=True)
        # The screen's script draws in software after three of them: slower, but there is a picture.
        with open(HUNG, "w", encoding="ascii") as f:
            f.write(str(state["hung"]))
        screen.start = None
        out("systemctl", "restart", "--no-block", "aow-kiosk.service")
    elif state["hung"] and now - state["last"] > 900:
        state["hung"] = 0
        remove(HUNG)


def look_after_power(power, state):
    battery, on = external_power()
    look_after_thrift(on, state)
    if on:
        remove(STAY)
    left = power.step(time.monotonic(), on, load_settings()["poweroff"] if battery else 0, os.path.exists(STAY))
    if left is None:
        if state["shown"]:
            remove(POWER)
        state["shown"] = False
        return
    write_json(POWER, {"left": left})
    state["shown"] = True
    if left == 0:
        if out("systemctl", "list-units", "--no-legend", "--state=activating", "aow-do@*").strip():
            return          # an update or a copy is being written: that comes first
        print("the power is gone: shutting down", flush=True)
        out("systemctl", "poweroff", "--no-block")


def look_after_thrift(on, state):
    """On its battery the processor weighs saving more than speed; with power from outside as it came."""
    if on == state.get("thrift_on"):
        return
    state["thrift_on"] = on
    for path in glob.glob(f"{CPUS}/cpu[0-9]*/cpufreq/energy_performance_preference"):
        try:
            with open(path, encoding="ascii") as f:
                now = f.read().strip()
            want = "balance_performance" if on else "balance_power"
            if {now, want} == {"balance_performance", "balance_power"}:     # anything else was set on purpose
                with open(path, "w", encoding="ascii") as f:
                    f.write(want)
        except OSError:
            pass        # not every processor can


def main():
    for path in (POWER, HUNG):
        remove(path)
    screen, power, state = Screen(), Power(), {"hung": 0, "last": 0, "shown": False}
    while True:
        time.sleep(EVERY)
        for task, thing in ((look_after_screen, screen), (look_after_power, power)):
            try:
                task(thing, state)
            except Exception as e:      # one failed look must not end the watch
                print(f"{task.__name__}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
