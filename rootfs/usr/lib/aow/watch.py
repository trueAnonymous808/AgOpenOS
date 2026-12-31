#!/usr/bin/env python3
"""Looks after the machine while it works. Runs as root (aow-watch.service).

  The screen:  a page that froze or crashed is started again; the browser itself does not do that.
  The power:   when the machine's power is gone for some minutes, it shuts down properly (a setting).
  The WiFi:    a network we know is joined again, also when NetworkManager has given up on it.
  The address: a router that gives none is not waited for (address.py).
  The cable:   a phone or LTE stick that was slow is not taken for the modules' cable for ever.
  The trace:   how the machine itself is, every 10 s, to find a fault later (records.py saves it).
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from address import Address, Ears, own
from common import DATA, RUN, SYSRUN, external_power, load_settings, wifi_region, write_json

EVERY = 5
LATER = 14          # seconds after the watch began: until then the machine belongs to the map, and only the WiFi is looked after
HURRY = 60          # so long the address is looked after each second: a router that is slow to give one is felt most at the start
SILENT = 30         # seconds without a sign of life from a page that was alive
NEVER = 120         # seconds for a new screen to come alive at all
HUNG = f"{RUN}/kiosk-hung"
POWER = f"{RUN}/power.json"
STAY = f"{SYSRUN}/stay-on"
NET = "/sys/class/net"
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

    def __init__(self, had=False):
        self.had = had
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


class Wifi:
    """At the edge of a WiFi the greeting with the password fails, and NetworkManager takes the password for wrong:
    without a person to ask it never tries again. Here a network that is there and is known is tried again and again.
    And a router that lets us in but never gives an address is left when another network we know is here: NetworkManager
    itself would begin the same one anew for ever."""
    FIRST, EVERY, SILENT, BREAK = 10, 45, 60, 15        # seconds: a new card has to join by itself; to the next try; without an address; that do not count

    def __init__(self):
        self.down = {}      # card: since when it is without a network, or was tried
        self.new = set()    # the cards that had no network yet since they are here
        self.silent = {}    # card: since when it is in a network without having an address
        self.asked = {}     # card: how often it was found without one
        self.tried = {}     # card: {whether it was by our order: {network: how often it was tried since the card had one}}
        self.cards = set()
        self.joining = {}   # what was being joined at the last look
        self.tell = {}      # card: when the country has to be told again; 0 once it was

    def new_card(self):
        now = {os.path.basename(os.path.dirname(p)) for p in glob.glob(f"{NET}/*/wireless")}
        came, self.cards = now - self.cards, now
        self.new = (self.new | came) & now
        return bool(came)

    def step(self, now):
        """The cards that are without a network, or without an address, for so long that something has to be done: [(card, whether
        it is in a network)]. Reads two files, no more."""
        due = []
        for card in (os.path.basename(os.path.dirname(p)) for p in glob.glob(f"{NET}/*/wireless")):
            if first(f"{NET}/{card}/operstate") == "up":
                self.down.pop(card, None)
                self.asked.pop(card, None)
                self.new.discard(card)
                if own(card):
                    self.silent.pop(card, None)
                    self.tried.pop(card, None)
                elif now - self.silent.setdefault(card, now) >= self.SILENT:
                    self.silent[card] = now
                    due.append((card, True))
                continue
            since = self.down.setdefault(card, now)
            if now - since >= self.BREAK:
                self.silent.pop(card, None)
            if now - since >= (self.FIRST if card in self.new else self.EVERY):
                self.down[card] = now
                self.asked[card] = self.asked.get(card, 0) + (card not in self.new)
                self.new.discard(card)
                due.append((card, False))
        return due


def without_wpa3(tries):
    """Many routers offer WPA2 and WPA3 together, and some of those refuse everybody who tries WPA3. NetworkManager always
    offers both, tries the same again and again, and waits longer each time. So WPA3 is taken out where the joining is done:
    at once for a network with "pmf=1" (server.py, wifi_connect), else when it is not in by the next look. While it is still
    searching (5 s and more on a card with many channels) or asking, it was not refused: that may take two looks more. But a
    router that said no is known at once: its answer stays until the next one. It can also be the answer of another router,
    asked before, so after it was believed once the next network has its looks again. This is for the one try only; the next
    one begins with WPA3 again. Gives what is being tried now, for the next look."""
    wpa = "fi.w1.wpa_supplicant1"

    def get(path, kind, name):
        try:
            return json.loads(out("busctl", "--json=short", "get-property", wpa, path, wpa + kind, name))["data"]
        except (ValueError, KeyError):      # gone meanwhile
            return []
    seen, believed = {}, tries.get("said no")
    for card in get("/fi/w1/wpa_supplicant1", "", "Interfaces"):
        for net in get(card, ".Interface", "Networks"):
            now = {k: v["data"] for k, v in dict(get(net, ".Network", "Properties")).items() if k in ("key_mgmt", "ieee80211w", "mode")}
            offers = now.get("key_mgmt", "").split()
            if "SAE" not in offers or "WPA-PSK" not in offers or now.get("mode", "0") != "0":
                continue
            state = get(card, ".Interface", "State")
            if state in ("associated", "4way_handshake", "group_handshake", "completed"):
                continue
            plain, looks, asking = now.get("ieee80211w") == "0", tries.get(net, 0), state in ("authenticating", "associating")
            no = not plain and not asking and not believed and any(get(card, ".Interface", k) for k in ("AuthStatusCode", "AssocStatusCode"))
            if not plain and not no and looks < (3 if asking or state == "scanning" else 1):
                seen[net] = looks + 1
                continue
            believed = no or plain and believed
            print("this WiFi is joined as plain WPA2" if plain else "this WiFi does not let us in: trying it without WPA3", flush=True)
            out("busctl", "set-property", wpa, net, wpa + ".Network", "Properties", "a{sv}", "1", "key_mgmt", "s",
                "WPA-PSK" if plain else " ".join(o for o in offers if "SAE" not in o))
            out("busctl", "call", wpa, card, wpa + ".Interface", "SelectNetwork", "o", net)     # now, not after the wait for a refused one
    return seen | ({"said no": True} if believed else {})


def card_states():
    return dict(ln.split(":", 1) for ln in out("nmcli", "-t", "-f", "DEVICE,STATE", "device").splitlines() if ":" in ln)


def look_after_wifi(wifi, _):
    now = time.monotonic()
    told = wifi.new_card()      # the country can be told only when a driver is there, and that can be long after the start
    for card in wifi.cards:
        # A router can name a country Linux has no rules for ("EU"). The kernel then waits 3 s for an answer nobody gives
        # and forgets ours as well: from then on it finds other routers only now and then.
        if first(f"{NET}/{card}/operstate") != "up":
            wifi.tell.pop(card, None)
        elif 0 < wifi.tell.setdefault(card, now + 5) <= now:
            wifi.tell[card], told = 0, True
    if told:
        out("iw", "reg", "set", wifi_region(load_settings()))
    if any(first(f"{NET}/{card}/operstate") != "up" for card in wifi.cards):
        wifi.joining = without_wpa3(wifi.joining)
    else:
        wifi.joining = {}
    for card, silent in wifi.step(now):
        state = card_states().get(card, "")
        busy = state.startswith("connecting")
        if state != "disconnected" and not busy:        # switched off
            continue
        if busy and not silent and not wifi.asked[card]:        # the first look after the start: it is just at it
            continue
        known, here = {}, set()     # here: what NetworkManager is trying on this card. What is on another card is left to that one.
        for ln in out("nmcli", "-t", "-f", "UUID,TYPE,AUTOCONNECT,ACTIVE,DEVICE", "connection", "show").splitlines():
            uuid, kind, auto, active, on = (ln.split(":") + [""] * 5)[:5]
            if kind == "802-11-wireless" and auto == "yes" and (active == "no" or busy and not silent and on == card):
                ssid, mode = (out("nmcli", "-e", "no", "-g", f"802-11-wireless.{k}", "connection", "show", uuid).rstrip("\n") for k in ("ssid", "mode"))
                if mode != "ap":
                    known[ssid] = uuid
                    here |= {uuid} if active == "yes" else set()
        if not known:
            continue
        heard = [known[ssid] for ssid in out("nmcli", "-e", "no", "-g", "SSID", "device", "wifi", "list", "ifname", card,
                                             "--rescan", "no" if busy and not silent else "yes").splitlines() if ssid in known]
        if not heard:
            continue
        # The search takes up to 20 s, and makes NetworkManager begin by itself. What came of that meanwhile is not broken off.
        if silent and own(card) or not busy and card_states().get(card) != "disconnected":
            continue
        # NetworkManager is trying one by itself, again and again: its next try is with this. It is left alone, but not for ever, and
        # not for long when we know another one that is here, too.
        others = [u for u in heard if u not in here]
        order = silent or not busy or wifi.asked[card] % (2 if here and others else 4) == 0
        heard = others if order and others else [u for u in heard if u in here] or heard
        turns = wifi.tried.setdefault(card, {})
        tried = turns.setdefault(order, {})
        uuid = min(heard, key=lambda u: tried.get(u, -1))       # each has its turn, and of two the stronger one goes first
        times = tried[uuid] = tried.get(uuid, -1 if order else 0) + 1
        # Every other time as plain WPA2: server.py, wifi_connect. At once where NetworkManager keeps trying it as it is.
        if (times or False in turns) and out("nmcli", "-g", "802-11-wireless-security.key-mgmt", "connection", "show", uuid).strip() == "wpa-psk":
            out("nmcli", "connection", "modify", "uuid", uuid, "802-11-wireless-security.pmf", str(times % 2))
        if order:
            print("this WiFi gives no address, and another one we know is here: joining that one" if silent
                  else "a WiFi we know is here, but was not joined: trying it again", flush=True)
            out("nmcli", "--wait", "0", "connection", "up", "uuid", uuid, "ifname", card)


MODULES, INTERNET = "6b8e6a52-7f0a-4b7e-9a55-0a6f3f1c0001", "6b8e6a52-7f0a-4b7e-9a55-0a6f3f1c0002"      # helper.py: WIRED, USBNET
LIKE_A_PHONE = ("rndis_host", "cdc_ether", "cdc_ncm", "cdc_eem", "cdc_subset", "ipheth")


class Usb:
    """A phone, an LTE stick and some adapters for a cable look the same on USB. What gives no address within 15 s is taken for
    such an adapter and serves the modules (helper.py, USBNET). An LTE stick that starts together with the machine can need
    longer. So where nobody speaks, the internet is tried again after a while; modules say something at least once a second."""
    WAITS, SPEAKS = (30, 60, 120, 300), 0.3         # seconds; packets in a second

    def __init__(self):
        self.at = {}        # ((card, its number), a card for a cable that waits for the modules' address): (since when, packets by then, tries)

    def step(self, now, card, free, packets):
        """True: there are no modules on this card."""
        since, before, tries = self.at.setdefault((card, free), (now, packets, 0))
        if now - since < (10 if free else self.WAITS[min(tries, len(self.WAITS) - 1)]):
            return False
        silent = packets - before < (now - since) * self.SPEAKS
        self.at[card, free] = now, packets, tries + silent
        return silent


def driver(card):
    return os.path.basename(os.path.realpath(f"{NET}/{card}/device/driver"))


def look_after_usb(usb, _):
    cards = {c: driver(c) in LIKE_A_PHONE for c in os.listdir(NET) if os.path.exists(f"{NET}/{c}/device") and not os.path.exists(f"{NET}/{c}/wireless")}
    # Pulled and plugged in again it has the same name, a new number, and counts its packets from the beginning.
    alike = [(c, first(f"{NET}/{c}/ifindex")) for c in cards if cards[c]]
    usb.at = {k: v for k, v in usb.at.items() if k[0] in alike}
    if not alike:
        return
    with open(f"{DATA}/nm/modules.nmconnection", encoding="utf-8") as f:
        modules = [ln.partition("=")[2].partition("/")[0] for ln in f if ln.startswith("address1=")]
    for one in alike:
        card, has = one[0], own(one[0])
        if has not in modules:
            if has:             # it is internet
                usb.at = {k: v for k, v in usb.at.items() if k[0] != one}
            continue
        free = next((c for c in sorted(cards) if not cards[c] and first(f"{NET}/{c}/carrier") == "1" and not own(c)), None)
        if usb.step(time.monotonic(), one, free, int(first(f"{NET}/{card}/statistics/rx_packets") or 0)):
            print(f"nobody speaks on {card}: " + (f"the modules' address goes to {free}" if free else "asking for internet there again"), flush=True)
            for uuid, to in ((MODULES, free), (INTERNET, card)):
                if to:
                    out("nmcli", "--wait", "0", "connection", "up", "uuid", uuid, "ifname", to)


def look_after_address(address, _):
    address.step(time.monotonic())


class Trace:
    """One file a day, the oldest go. Read from /proc and /sys only: it costs next to nothing."""
    HEADER = "time;uptime;load;memoryFreeMB;storageFreeMB;temperature;battery;powered;wifi;wifiSignal;cable;cableLosses;pageSilent"
    EVERY, WRITE, DAYS = 10, 60, 60

    def __init__(self, top=f"{DATA}/system/trace"):
        self.top, self.lines, self.at, self.written = top, [], float("-inf"), 0

    def step(self, now, look):
        if now - self.at < self.EVERY:
            return
        self.at = now
        self.lines.append((time.strftime("%Y-%m-%d"), time.strftime("%H:%M:%S;") + ";".join("" if v is None else str(v) for v in look())))
        if now - self.written >= self.WRITE:
            self.written = now
            self.write()

    def write(self):
        lines, self.lines = self.lines, []
        os.makedirs(self.top, exist_ok=True)
        for day in sorted({d for d, _ in lines}):
            path = f"{self.top}/{day}.csv"
            new = not os.path.exists(path)
            if new:
                for old in sorted(n for n in os.listdir(self.top) if n.endswith(".csv"))[:-self.DAYS]:
                    os.unlink(f"{self.top}/{old}")
            with open(path, "a", encoding="utf-8") as f:
                f.write((self.HEADER + "\n" if new else "") + "".join(ln + "\n" for d, ln in lines if d == day))


def first(pattern, wanted=None):
    """What the first file like this says, or None."""
    for path in sorted(glob.glob(pattern)):
        try:
            with open(path, encoding="ascii", errors="replace") as f:
                text = f.read().strip()
        except OSError:
            continue
        if wanted is None or text in wanted:
            return text if wanted is None else path
    return None


def machine_now():
    memory = dict(ln.split(":", 1) for ln in (first("/proc/meminfo") or "").splitlines() if ":" in ln)
    chip = first("/sys/class/hwmon/*/name", ("coretemp", "k10temp", "zenpower"))
    heat = first(f"{os.path.dirname(chip)}/temp1_input") if chip else None
    wifi = [ln.split() for ln in (first("/proc/net/wireless") or "").splitlines()[2:]]
    cables = [d for d in sorted(glob.glob("/sys/class/net/*")) if os.path.exists(f"{d}/device") and not os.path.exists(f"{d}/wireless")]
    try:
        silent = round(time.time() - os.stat(f"{SYSRUN}/page-alive").st_mtime)
    except OSError:
        silent = None
    return [round(time.monotonic()), (first("/proc/loadavg") or "").split(" ")[0], int(memory.get("MemAvailable", "0 kB").split()[0]) // 1024,
            shutil.disk_usage(DATA).free >> 20, heat and int(heat) // 1000, first("/sys/class/power_supply/BAT*/capacity"), int(external_power()[1]),
            len(wifi), wifi[0][3].rstrip(".") if wifi and len(wifi[0]) > 3 else None,
            ",".join(first(f"{d}/carrier") or "0" for d in cables), ",".join(first(f"{d}/carrier_down_count") or "" for d in cables), silent]


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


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


def look_after_own_wifi(waits, _):
    if os.path.exists(waits):
        subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "start.py"), "helper", "own-wifi"], timeout=40)


def look_after_log(written, _):
    """Once: a loss of power soon after the start (the engine is cranked) is not to be forgotten."""
    if not written:
        written.append(True)
        out("journalctl", "--sync")


class Turn:
    """One of the things that are looked after, and when it is its turn. Ages are in seconds since the watch began."""

    def __init__(self, task, thing, after=LATER, hurry=False):
        self.task, self.thing, self.after, self.hurry, self.last = task, thing, after, hurry, None

    def due(self, age):
        if age < self.after or self.last is not None and age - self.last < (1 if self.hurry and age < HURRY else EVERY):
            return False
        self.last = age
        return True


def in_no_hurry(yes):
    """Only what the map leaves of the processor; also for the programs that are started from here."""
    try:
        os.sched_setscheduler(0, os.SCHED_IDLE if yes else os.SCHED_OTHER, os.sched_param(0))
    except OSError as e:
        print(f"the processor: {e}", file=sys.stderr, flush=True)


def main():
    for path in (POWER, HUNG):
        remove(path)
    address, state = Address(notes=False), {"hung": 0, "last": 0, "shown": False}
    power = Power(external_power() == (True, True))     # as it is now: the plug can be out by the first look
    turns = [Turn(look_after_wifi, Wifi(), 0), Turn(look_after_address, Ears(), 0, True), Turn(look_after_address, address, 0, True),
             Turn(look_after_log, [], 4), Turn(look_after_usb, Usb()), Turn(look_after_screen, Screen()), Turn(look_after_power, power),
             Turn(look_after_own_wifi, f"{RUN}/own-wifi-waits"), Turn(lambda t, _: t.step(time.monotonic(), machine_now), Trace())]
    begun = time.monotonic()
    in_no_hurry(True)
    while True:
        age = time.monotonic() - begun
        if age >= LATER and not address.notes:
            address.notes = True
            in_no_hurry(False)
        for turn in turns:
            if turn.due(age):
                try:
                    turn.task(turn.thing, state)
                except Exception as e:      # one failed look must not end the watch
                    print(f"{turn.task.__name__}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        time.sleep(1 if age < HURRY else EVERY)


if __name__ == "__main__":
    main()
