#!/usr/bin/env python3
"""The System page and its API, on this machine only (127.0.0.1:5180), without root.

Who may call it: only the page this machine's own screen shows. Every API request carries the
token made at this start (common.RUN/ui-token), a local Host (DNS rebinding) and no foreign
Origin. The token is in the page's address, which only the kiosk browser is started with.
"""
import contextlib
import errno
import glob
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report
import light
from common import (BadRequest, built_in, cables, DATA, DOWNLOAD, HOTSPOT_UUID, JOBS, LIGHT, PIN, RUN, SHARE, SYSRUN, ZONEINFO, charge_limits, clean_settings,
                    LSBLK, external_power, is_live, load_settings, mobile_card, mobile_command, MOBILE_UUID, parent_disk, pin_fits, read_json, running_program,
                    SUPPLIES, supplies, valid_wired, version_key, wired_command,
                    same_serial, serial_id, write_json)

PORT = int(os.environ.get("AOW_PORT", "5180"))
APP_PORT = 5174
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
ORIGINS = {f"http://{h}" for h in HOSTS}
SCRIPT = "sha256-hLTcm/v2GM8nAOe/la8gZ7y7/N+b/5gLawTLNGd6Gvg="       # the one in index.html itself
NET = "/sys/class/net"
MIN_DISK = 14 * 1000 ** 3
MAX_UPDATE = 3 * 1000 ** 3
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml", ".bin": "application/octet-stream"}
LOGS = {"program": ["-u", "agopenweb"], "screen": ["-u", "aow-kiosk"],
        "system": ["-u", "aow-system", "-u", "aow-boot", "-u", "aow-screen", "-u", "aow-health", "-u", "aow-watch", "-u", "aow-address", "-u", "aow-send", "-u", "aow-buttons", "-u", "aow-do@*"],
        "network": ["-u", "NetworkManager", "-u", "wpa_supplicant"], "kernel": ["-k"]}


def token():
    with open(f"{RUN}/ui-token", encoding="ascii") as f:
        return f.read().strip()


def cmd(*args, timeout=20):
    r = subprocess.run(args, text=True, capture_output=True, timeout=timeout,
                       env={**os.environ, "LC_ALL": "C.UTF-8"})
    if r.returncode:
        raise OSError(r.stderr.strip() or f"{args[0]} failed")
    return r.stdout


# ---------------------------------------------------------------- NetworkManager

def terse(text):
    """Rows of `nmcli -t`: fields split at ':', with '\\:' and '\\\\' inside a field."""
    for line in filter(None, text.splitlines()):       # with two WiFi adapters: an empty line between them
        row, field, it = [], "", iter(line)
        for c in it:
            if c == "\\":
                field += next(it, "")
            elif c == ":":
                row.append(field)
                field = ""
            else:
                field += c
        yield row + [field]


def lent(card):
    """It goes on with the address from last time (address.py). NetworkManager calls that connecting, for as long as the
    router is silent, but it is connected."""
    said = read_json(f"{RUN}/lent-{card}.json", {}).get("address", "")
    if not said:
        return False
    from address import own
    return own(card) == said.partition("/")[0]      # else the card is in another network by now


def devices():
    out = {}
    for dev, kind, state, con in terse(cmd("nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device")):
        if kind in ("wifi", "ethernet"):
            state, _, step = state.partition(" ")
            out[dev] = {"type": kind, "state": "connected" if state == "connecting" and lent(dev) else state, "connection": con,
                        "asks": "IP" in step}       # let in, and now asks for an address
    return out


def address(dev):
    try:
        for row in terse(cmd("nmcli", "-t", "-f", "IP4.ADDRESS", "device", "show", dev)):
            if len(row) > 1 and row[1]:
                return row[1]
    except OSError:
        pass
    return ""


def saved_wifi():
    out = {}
    for name, uuid, kind in terse(cmd("nmcli", "-t", "-f", "NAME,UUID,TYPE", "connection")):
        if kind == "802-11-wireless" and uuid != HOTSPOT_UUID:
            out[name] = uuid
    return out


def wifi_heard(devs, ways):
    """The networks in reach, and whether we are in one and still wait for an address there: then the internet and the
    corrections are out of reach. nmcli marks a network only when all is done: not one whose router gives no address, nor
    one where we go on with the address from last time. ways: gets the address of each card that is in a network."""
    rows = cmd("nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,FREQ,DEVICE", "device", "wifi", "list", "--rescan", "no")
    for use, ssid, signal, security, freq, card in terse(rows):
        dev = devs.get(card, {})
        active = use == "*" or bool(ssid) and dev.get("asks", False) and dev["connection"] == ssid
        if active and card not in ways:
            ways[card] = address(card)
        yield ssid, int(signal or 0), security, freq, active, active and not ways[card]


def wifi_list():
    saved, devs, nets, ways = saved_wifi(), devices(), {}, {}
    for ssid, signal, security, freq, active, waits in wifi_heard(devs, ways):
        if not ssid:
            continue
        net = {"ssid": ssid, "signal": signal, "active": active, "waits": waits,
               "security": "" if security in ("", "--") else security, "saved": ssid in saved,
               "band": "5" if freq.startswith(("5", "6")) else "2.4"}
        old = nets.get(ssid)
        if not old or (net["active"], net["signal"]) > (old["active"], old["signal"]):
            nets[ssid] = net
    cards = {name: d for name, d in devs.items() if d["type"] == "wifi"}
    adapters, joined = len(cards), [name for name, d in cards.items() if d["state"] == "connected" and d["connection"] != "own-wifi"]
    here = (ways.get(joined[0]) or address(joined[0])).partition("/")[0] if joined else ""
    return {"page": f"http://{here}:5174" if here else "", "radio": cmd("nmcli", "radio", "wifi").strip() == "enabled", "adapter": adapters > 0, "adapters": adapters,
            "networks": sorted(nets.values(), key=lambda n: (not n["active"], -n["signal"])),
            "saved": sorted(saved)}


def text(value, low, high):
    if not isinstance(value, str) or not low <= len(value.encode()) <= high or re.search(r"[\x00-\x1f\x7f]", value):
        raise BadRequest("bad-request")
    return value


def wifi_adapter(ssid):
    """With two adapters: one that is free, and of those the one that hears the network best."""
    adapters = {d: v["state"] != "connected" for d, v in devices().items() if v["type"] == "wifi"}
    if not adapters:
        raise BadRequest("wifi-no-adapter")
    heard = dict.fromkeys(adapters, -1)
    for dev, name, signal in terse(cmd("nmcli", "-t", "-f", "DEVICE,SSID,SIGNAL", "device", "wifi", "list", "--rescan", "no")):
        if name == ssid and dev in heard:
            heard[dev] = max(heard[dev], int(signal or 0))
    return max(adapters, key=lambda d: (adapters[d], heard[d]))


def only_wpa3(security):
    return "WPA3" in security and "WPA2" not in security and "WPA1" not in security


def wifi_up(uuid):
    """Join a network we know. A router that has let us in and is slow to give an address is waited for: beginning anew
    would only put us at the end of its queue again."""
    def state():
        for card in (d for d, v in devices().items() if v["type"] == "wifi"):
            row = dict((r[0], r[1]) for r in terse(cmd("nmcli", "-t", "-f", "GENERAL.STATE,GENERAL.CON-UUID", "device", "show", card)) if len(r) > 1)
            if row.get("GENERAL.CON-UUID") == uuid:
                now = int(row["GENERAL.STATE"].split(" ")[0])
                return 100 if 70 <= now < 100 and lent(card) else now
        return 0
    let_in = 70 <= state() < 100
    if not let_in:
        cmd("nmcli", "--wait", "0", "connection", "up", "uuid", uuid)
    begun = time.monotonic()
    while time.monotonic() - begun < (60 if let_in else 30):
        time.sleep(0.5)
        now = state()
        if now == 100:
            return True
        if now == 120 or let_in and now < 70:
            break
        let_in = let_in or now >= 70
    if let_in:
        raise BadRequest("wifi-no-address")
    return False


def wifi_connect(req):
    ssid = text(req.get("ssid"), 1, 32)
    password = req.get("password")
    security = str(req.get("security") or "")
    if "802.1X" in security:
        raise BadRequest("wifi-enterprise")
    saved = saved_wifi()
    if ssid in saved and password is None:
        # As it is, then as plain WPA2 (see below), then as it was.
        for pmf in (None, "1", "0") if "WPA" in security and not only_wpa3(security) else (None,):
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                if pmf:
                    cmd("nmcli", "connection", "modify", "uuid", saved[ssid], "802-11-wireless-security.pmf", pmf)
                if pmf != "0" and wifi_up(saved[ssid]):
                    return {}
        raise BadRequest("wifi-failed")
    if security or password:
        if not isinstance(password, str) or not re.fullmatch(r"[ -~]{8,63}|[0-9A-Fa-f]{64}", password):
            raise BadRequest("wifi-password-length")

    # Over D-Bus, not on a command line, where every user of the system could read the password.
    import dbus
    dev = wifi_adapter(ssid)
    bus = dbus.SystemBus(private=True)
    try:
        nm = "org.freedesktop.NetworkManager"
        root = dbus.Interface(bus.get_object(nm, "/org/freedesktop/NetworkManager"), nm)
        con = {
            "connection": {"id": ssid, "type": "802-11-wireless", "autoconnect": dbus.Boolean(True)},
            "802-11-wireless": {"ssid": dbus.ByteArray(ssid.encode()), "mode": "infrastructure",
                                "hidden": dbus.Boolean(bool(req.get("hidden")))},
            "ipv4": {"method": "auto"}, "ipv6": {"method": "auto"},
        }
        ways = [None]
        if password:
            only3 = only_wpa3(security)
            con["802-11-wireless-security"] = {"key-mgmt": "sae" if only3 else "wpa-psk", "psk": password}
            # Many routers offer WPA2 and WPA3 together, and some of those let nobody in who tries the newer one or
            # asks for protected management frames. Without these it is the plain WPA2 of a phone's hotspot.
            ways += [] if only3 else [1]
        card = root.GetDeviceByIpIface(dev)

        def get(path, kind, name):
            return int(dbus.Interface(bus.get_object(nm, path), "org.freedesktop.DBus.Properties").Get(f"{nm}.{kind}", name))
        for pmf in ways:
            if pmf:
                con["802-11-wireless-security"]["pmf"] = dbus.Int32(pmf)
            asked = dbus.Dictionary({k: dbus.Dictionary(v, signature="sv") for k, v in con.items()}, signature="sa{sv}")
            profile, active = root.AddAndActivateConnection(asked, card, dbus.ObjectPath("/"))
            ok = let_in = False
            begun = time.monotonic()
            while time.monotonic() - begun < (60 if let_in else 30):
                time.sleep(0.5)
                try:
                    state = get(active, "Connection.Active", "State")
                    let_in = let_in or get(card, "Device", "State") == 70       # the password was right, now it waits for an address
                except dbus.DBusException:
                    break
                if state in (2, 4):
                    ok = state == 2
                    break
            if ok:
                break
            dbus.Interface(bus.get_object(nm, profile), f"{nm}.Settings.Connection").Delete()
            if let_in:
                raise BadRequest("wifi-no-address")
        else:
            raise BadRequest("wifi-failed")
    except dbus.DBusException as e:
        print("wifi:", e.get_dbus_name(), file=sys.stderr)
        raise BadRequest("wifi-failed") from None
    finally:
        bus.close()
    if ssid in saved:
        cmd("nmcli", "connection", "delete", "uuid", saved[ssid])
    return {}


def wifi_forget(req):
    uuid = saved_wifi().get(text(req.get("ssid"), 1, 32))
    if uuid:
        cmd("nmcli", "connection", "delete", "uuid", uuid)
    return {}


def wifi_radio(req):
    cmd("nmcli", "radio", "wifi", "on" if req.get("on") is True else "off")
    return {}


def wired_get():
    rows = dict((r[0], r[1]) for r in terse(cmd(
        "nmcli", "-t", "-f", "ipv4.method,ipv4.addresses,ipv4.gateway", "connection", "show", "modules")) if len(r) > 1)
    addr, _, prefix = rows.get("ipv4.addresses", "").partition("/")
    cards = [{"name": d, "state": v["state"], "address": address(d), "internet": v["connection"] == "usb-internet"}
             for d, v in devices().items() if v["type"] == "ethernet"]
    return {"mode": "static" if rows.get("ipv4.method") == "manual" else "auto", "address": addr,
            "prefix": int(prefix or 24), "gateway": rows.get("ipv4.gateway", "").replace("--", ""), "cards": cards}


def wired_set(req):
    LOCK.check()
    cmd(*wired_command(*valid_wired(req)))
    try:
        cmd("nmcli", "--wait", "15", "connection", "up", "modules")
    except (OSError, subprocess.TimeoutExpired):
        pass        # no cable plugged in: the profile is saved and used when there is one
    return wired_get()


def has_modem():
    return bool(glob.glob("/sys/class/usbmisc/cdc-wdm*") or glob.glob("/sys/class/wwan/*"))


def mobile_now():
    """The modem, or None while it is not known yet: it takes some seconds after a start and after the PIN."""
    try:
        return mobile_card(json.loads(cmd("mmcli", "-m", "any", "-J")))
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None


def mobile_get(_=None):
    rows = dict((r[0], r[1]) for r in terse(cmd("nmcli", "-t", "-f", "connection.autoconnect,gsm.apn,gsm.home-only",
                                                "connection", "show", "uuid", MOBILE_UUID)) if len(r) > 1)
    return {"on": rows.get("connection.autoconnect") == "yes", "apn": rows.get("gsm.apn", "").replace("--", ""),
            "roaming": rows.get("gsm.home-only") == "no", "card": mobile_now()}


def mobile_up():
    try:
        cmd("nmcli", "--wait", "45", "connection", "up", "uuid", MOBILE_UUID, timeout=50)
    except (OSError, subprocess.TimeoutExpired):
        raise BadRequest("mobile-failed") from None     # it is saved all the same, and tried again by itself


def mobile_set(req):
    LOCK.check()
    cmd(*mobile_command(req))
    card = mobile_now()
    if not req["on"]:
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            cmd("nmcli", "--wait", "10", "connection", "down", "uuid", MOBILE_UUID)
    elif card and card["state"] in ("connected", "ready", "search"):       # else the page asks for the PIN, or tells
        mobile_up()
    return mobile_get()


def mobile_pin(req):
    """One try, never with the last one, and then the card asks no more: nothing here can use its tries up by itself."""
    LOCK.check()
    pin = req.get("pin")
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{4,8}", pin):
        raise BadRequest("mobile-pin")
    card = mobile_now()
    if not card or card["state"] != "pin":
        raise BadRequest("mobile-last" if card and card["state"] == "last" else "mobile-none")
    try:
        cmd("mmcli", "-i", card["sim"], f"--pin={pin}")
    except (OSError, subprocess.TimeoutExpired):
        raise BadRequest("mobile-pin") from None
    for _ in range(20):
        time.sleep(1)
        card = mobile_now()
        if card and card["state"] not in ("pin", "last"):
            break
    if card and card["sim"]:
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            cmd("mmcli", "-i", card["sim"], f"--pin={pin}", "--disable-pin")
    if mobile_get()["on"]:
        mobile_up()
    return mobile_get()


# ---------------------------------------------------------------- state

class Links:
    """GPS, correction and modules, as the program's page tells them. Only one that worked can be lost,
    and a gap of a few seconds is none. The lines go into the log, where report.py finds them."""
    NAMES = ("gps", "rtk", "ntrip", "steer", "machine", "imu")
    GAP = 5

    def __init__(self):
        self.good, self.gone, self.told = set(), {}, set()
        self.lock = threading.Lock()

    def step(self, now, got=None):
        """got: {name: works}, None when nothing new was told. Returns the lines for the log."""
        out = []
        with self.lock:
            for name in self.NAMES if got is not None else ():
                if got.get(name) is False:
                    if name in self.good:
                        self.good.remove(name)
                        self.gone[name] = now
                    continue
                # Works again, or nobody can say any more: then it counts up to here.
                since = self.gone.pop(name, now)
                if name in self.told:
                    self.told.remove(name)
                    out.append(f"link back: {name} after {now - since:.0f} s")
                (self.good.add if got.get(name) is True else self.good.discard)(name)
            for name, since in self.gone.items():
                if name not in self.told and now - since >= self.GAP:
                    self.told.add(name)
                    out.append(f"link lost: {name}")
        return out

    def log(self, got=None):
        for line in self.step(time.monotonic(), got):
            print(line, file=sys.stderr, flush=True)
        return {}


LINKS = Links()


class Plugs:
    """Whether the network cable lost contact for a moment. The kernel counts it, so nothing is missed."""

    def __init__(self):
        self.seen = {}          # card: (how often its link was lost, since when it is away)

    def step(self, now, cards):
        """cards: {name: (losses, link)}. Returns the lines for the log, once the contact is back."""
        out = []
        for name, (count, link) in cards.items():
            old, since = self.seen.get(name, (count, None))
            since = now if since is None and count != old else since
            if since is not None and link:
                out.append(f"cable lost: {name} for {now - since:.0f} s")
                since = None
            self.seen[name] = count, since
        for name in set(self.seen) - set(cards):
            del self.seen[name]
        return out

    def log(self):
        cards = {}
        for c in cables(NET):
            if (n := read(f"{NET}/{c}/carrier_down_count")).isdigit():
                cards[c] = int(n), read(f"{NET}/{c}/carrier") == "1"
        for line in self.step(time.monotonic(), cards):
            print(line, file=sys.stderr, flush=True)


PLUGS = Plugs()


APP_ID = "/run/systemd/units/invocation:agopenweb.service"


class State(threading.Thread):
    """What the strip shows, gathered in one place so an old Atom isn't kept busy by polling."""

    def __init__(self):
        super().__init__(daemon=True)
        self.value = {"wifi": None, "wired": False, "battery": None, "warn": []}
        self.heat = []

    def run(self):
        n = 0
        while True:
            try:
                self.refresh(n)
                LINKS.log()
                PLUGS.log()
            except Exception as e:      # a tool that fails must not stop the strip for good
                print("state:", e, file=sys.stderr)
            n += 1
            time.sleep(3)

    def refresh(self, n):
        new = dict(self.value)
        new["battery"] = battery()
        if (t := temperature()) is not None:
            self.heat = (self.heat + [t])[-10:]
        new["warn"] = warnings(self.heat, storage()[0], new["battery"])
        for name in set(new["warn"]) - set(self.value["warn"]):
            print(f"warning: {name}", file=sys.stderr, flush=True)
        if n % 3 == 0:
            devs = devices()
            new["wired"] = any(d["type"] == "ethernet" and d["state"] == "connected" for d in devs.values())
            new["wifi"] = None
            if any(d["type"] == "wifi" and (d["asks"] or d["state"] == "connected") for d in devs.values()):
                ours = [(not waits, signal, ssid) for ssid, signal, _, _, active, waits in wifi_heard(devs, {}) if active]
                if ours:
                    there, signal, ssid = max(ours)
                    new["wifi"] = {"ssid": ssid, "signal": signal, "waits": not there}
        self.value = new


def app_id():
    """Another one at every start of the program. systemd keeps it as a link, so asking costs nothing."""
    try:
        return os.readlink(APP_ID)
    except OSError:
        return ""


def app_age():
    """For how many seconds this start of the program has been there: systemd makes the link anew just before it."""
    try:
        return round(time.time() - os.lstat(APP_ID).st_mtime, 2)
    except OSError:
        return 0


def app_answers():
    try:
        with socket.create_connection(("127.0.0.1", APP_PORT), timeout=1):
            return True
    except OSError:
        return False


def battery():
    for s in supplies():
        if s["type"] == "Battery" and s["capacity"].isdigit():
            # Some say "Unknown" while they are full and plugged in.
            return {"percent": int(s["capacity"]), "charging": s["status"] in ("Charging", "Full", "Not charging")
                    or s["status"] != "Discharging" and external_power()[1]}
    return None


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def temperature():
    """Of the processor, in whole degrees; None when the machine does not tell."""
    for d in sorted(glob.glob("/sys/class/hwmon/*")):
        if read(f"{d}/name") in ("coretemp", "k10temp", "zenpower") and (t := read(f"{d}/temp1_input")).lstrip("-").isdigit():
            return int(t) // 1000
    for d in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
        if read(f"{d}/type") in ("x86_pkg_temp", "acpitz") and (t := read(f"{d}/temp")).lstrip("-").isdigit():
            return int(t) // 1000
    return None


def storage():
    """(free, all) bytes for fields and settings"""
    s = os.statvfs(DOWNLOAD)
    return s.f_bavail * s.f_frsize, s.f_blocks * s.f_frsize


def warnings(heat, free, power):
    """What the person should know now. heat: the last temperatures; a short peak is normal."""
    out = []
    if len(heat) >= 10 and min(heat) >= 95:
        out.append("hot")
    if free < 500_000_000:
        out.append("full")
    if power and power["percent"] <= 15 and not power["charging"]:
        out.append("battery")
    return out


def machine(_):
    cpu = re.search(r"model name\s*: (.*)", read("/proc/cpuinfo"))
    memory = re.search(r"MemTotal:\s*(\d+)", read("/proc/meminfo"))
    names = [read(f"/sys/class/dmi/id/{k}") for k in ("sys_vendor", "product_name")]
    free, size = storage()
    return {"model": " ".join(n for n in names if n and "filled" not in n.lower()), "cpu": cpu.group(1).strip() if cpu else "",
            "memory": int(memory.group(1)) * 1024 if memory else 0, "free": free, "size": size, "temperature": temperature(),
            "uptime": int(float((read("/proc/uptime") or "0").split()[0]))}


def internet(_):
    """Connected to a WiFi is not yet connected to the internet. Asked is where the updates come from."""
    try:
        with socket.create_connection(("github.com", 443), timeout=5):
            return {"ok": True}
    except OSError:
        return {"ok": False}


def stay_on(_):
    """The person wants to go on without the machine's power: until it is back, no shutting down by itself."""
    with open(f"{SYSRUN}/stay-on", "w"):
        pass
    return {}


def rest(req):
    """The page tells every 10 s that nobody needs the screen now; buttons.py makes it darker."""
    if req.get("on") is True:
        with open(f"{SYSRUN}/rest", "w"):
            pass
    else:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(f"{SYSRUN}/rest")
    return {}


def cable_stop(_):
    with open(f"{SYSRUN}/cable-stop", "w"):
        pass
    return {}


def mark(_):
    """Something was wrong just now. The line in the log is what whoever looks for the fault starts from."""
    print("marked by the driver", file=sys.stderr, flush=True)
    return {}


def local_name():
    """agopenos.local, or agopenos-2.local when there is another one on this network. Empty when nobody would answer."""
    try:
        said = cmd("busctl", "--system", "--auto-start=no", "--timeout=2", "call", "org.freedesktop.Avahi", "/",
                   "org.freedesktop.Avahi.Server", "GetHostNameFqdn")
    except (OSError, subprocess.SubprocessError):       # not running: nobody may come in over WiFi
        return ""
    m = re.fullmatch(r's "([a-z0-9.-]+)"\s*', said)
    return f"http://{m[1]}:5174" if m else ""


def phone(_):
    """How a phone gets to the guidance page."""
    w = wifi_list()
    return {"page": w["page"], "ssid": next((n["ssid"] for n in w["networks"] if n["active"]), ""), "name": local_name()}


def health_of(d):
    """What a battery tells of itself: {left of what it held when new, watts it gives now, hours at that}"""
    def value(name):
        t = read(f"{d}/{name}").lstrip("-")
        return int(t) if t.isdigit() else 0
    volt = value("voltage_now") / 1e6
    # Some count in watt-hours, some in ampere-hours.
    full, new = [(value(f"energy_{k}") or value(f"charge_{k}")) for k in ("full", "full_design")]
    watts = (value("power_now") / 1e6 or value("current_now") / 1e6 * volt) if read(f"{d}/status") == "Discharging" else 0
    left = value("energy_now") / 1e6 or value("charge_now") / 1e6 * volt
    return {"health": min(100, round(full * 100 / new)) if full and new else None, "watts": round(watts, 1) or None,
            "hours": round(left / watts, 1) if watts >= 1 and left else None}


def can_ports():
    """The serial ports that may be a CAN adapter; those that surely are one have a card already."""
    chosen, ports = load_settings()["can"], []
    for p in sorted(glob.glob("/dev/serial/by-path/*")):
        name = os.path.basename(os.path.realpath(p))
        if name not in [x["name"] for x in ports] and not (os.path.exists(p) and os.stat(p).st_gid == 0):
            port = serial_id(p, name)
            ports.append({"id": port, "name": name, "on": same_serial(chosen, port)})
    return ports


def can_silent():
    """Whether what is to be sent on a CAN card stays in its queue: without another device on the bus nothing ever leaves it."""
    try:
        return any(q.get("qlen", 0) > 5 for q in json.loads(cmd("tc", "-s", "-j", "qdisc", "show", timeout=5) or "[]") if q.get("dev", "").startswith("can"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def usb_devices(top="/sys/bus/usb/devices"):
    """What is plugged in, without the hubs. With its number: that tells what is in an adapter whose name says nothing."""
    found = []
    for d in sorted(glob.glob(f"{top}/*-*")):
        if ":" not in os.path.basename(d) and read(f"{d}/bDeviceClass") != "09":
            name = " ".join(filter(None, (read(f"{d}/manufacturer"), read(f"{d}/product"))))
            number = f"{read(f'{d}/idVendor')}:{read(f'{d}/idProduct')}"
            found.append(f"{name} ({number})" if name else number)
    return found


def machine_test(_):
    """What this machine has, for the page where everything on it can be tried."""
    cells = [d for d in sorted(glob.glob(f"{SUPPLIES}/*")) if read(f"{d}/type") == "Battery" and read(f"{d}/scope") != "Device"]
    kinds = [d["type"] for d in devices().values()]
    can = [f"{os.path.basename(p)} ({read(p + '/operstate')})" for p in sorted(glob.glob("/sys/class/net/can*"))]
    return {"wifi": kinds.count("wifi"), "wired": kinds.count("ethernet"), "usb": usb_devices(), "can": can, "canSilent": bool(can) and can_silent(), "canPorts": can_ports(), "light": light.lux(),
            "serial": [os.path.basename(p) for p in sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))],
            "battery": health_of(cells[0]) if cells else None, "care": bool(charge_limits())}


def receive_stop(_):
    """The person closed the box with the code: the helper that waits for the other machine looks for this."""
    with open(f"{SYSRUN}/receive-stop", "w"):
        pass
    return {}


STATE = State()


def data_failed():
    """No data partition at the start, or the kernel lets nobody write to it any more since a disk error."""
    try:
        return os.path.exists(f"{RUN}/data-failed") or bool(os.statvfs(DOWNLOAD).f_flag & os.ST_RDONLY)
    except FileNotFoundError:
        return False
    except OSError:
        return True


def fell_back():
    """The version that did not start, so that the one before it runs again: of the program, or of the whole system. What
    happened just now goes before what was told long ago."""
    both = [f for f in (read_json(f"{RUN}/app.json", {}).get("fell"), read_json(f"{RUN}/fell.json", None)) if f]
    return next((f for f in both if f.get("fresh")), both[0] if both else None)


def api_state(_):
    with open(f"{SYSRUN}/page-alive", "w"):
        pass
    # The id first: a start in between is then seen as a new one at the next look, and the page loads the program again.
    return {**STATE.value, "appId": app_id(), "appAge": app_age(), "app": app_answers(), "live": is_live(), "dataFailed": data_failed(),
            "settings": load_settings(), "version": {**read_json(f"{SHARE}/version.json", {}), "program": running_program()["program"]},
            "ask": os.path.exists(ASK), "modem": has_modem(), "backlight": bool(glob.glob("/sys/class/backlight/*")), "light": read_json(LIGHT, {}).get("f"),
            "care": bool(charge_limits()), "pin": os.path.exists(PIN),
            "service": os.path.exists(f"{RUN}/service"), "remote": read_json(f"{RUN}/remote.json"),
            "power": read_json(f"{RUN}/power.json"), "newer": DL.newer, "better": SPEECH.better(), "fell": fell_back(), "stick": {"busy": STICK.busy, **STICK.last},
            "reports": bool(read_json(f"{SHARE}/reports.json", {}).get("address")), "sent": read_json(f"{DATA}/system/sent.json", {}).get("sent"),
            "clockSet": os.path.exists("/run/systemd/timesync/synchronized"), "time": int(time.time())}


def level(q):
    """Waits until one of the machine's buttons changed volume or brightness (buttons.py), or for a while.
    seen: what the page got the last time; empty: the first time, nothing is waited for."""
    end = time.monotonic() + 25
    while True:
        try:
            mark = str(os.stat(f"{RUN}/level.json").st_mtime_ns)
        except OSError:
            mark = "none"
        if mark != q.get("seen", [""])[0] or time.monotonic() > end:
            return {"seen": mark, **read_json(f"{RUN}/level.json", {})}
        time.sleep(0.1)


# ---------------------------------------------------------------- jobs

class Lock:
    """The PIN of whoever owns the machine. Asked for once, then again after five minutes without a change."""
    OPEN, TRIES, WAIT = 300, 5, 60
    FREE = {"brightness", "dim", "auto", "volume", "language", "guide"}
    JOBS = {"update", "rollback", "service-on", "remote-on", "fields-delete", "worklog-clear", "pin"}

    def __init__(self):
        self.until = self.later = float("-inf")
        self.wrong = 0
        self.busy = threading.Lock()

    def check(self):
        if not os.path.exists(PIN):
            return
        if time.monotonic() > self.until:
            raise BadRequest("locked")
        self.until = time.monotonic() + self.OPEN

    def job(self, name, args):
        """Refuses a job that changes what is locked."""
        now = load_settings()
        if name in self.JOBS or name == "usb-import" and args.get("what") == "full" or \
                name == "settings" and any(args[k] != now[k] for k in args if k in now and k not in self.FREE):
            self.check()

    def open(self, req):
        with self.busy:
            if time.monotonic() < self.later:
                raise BadRequest("pin-wait")
            if not pin_fits(req.get("pin")):
                self.wrong += 1
                if self.wrong >= self.TRIES:
                    self.wrong, self.later = 0, time.monotonic() + self.WAIT
                raise BadRequest("pin-wrong")
            self.wrong, self.until = 0, time.monotonic() + self.OPEN
        return {}


LOCK = Lock()
JOB_LOCK = threading.Lock()
JOB_IDS = {}


def start_job(name, args):
    """Hand one job to the root helper, and never two at a time."""
    if name not in JOBS or ("live" if is_live() else "disk") not in JOBS[name]:
        raise BadRequest("bad-request")
    LOCK.job(name, args)
    with JOB_LOCK:
        if "activating" in cmd("systemctl", "show", "-P", "ActiveState", *(f"aow-do@{other}.service" for other in JOBS)).split():
            raise BadRequest("busy")
        job_id = secrets.token_hex(8)
        os.makedirs(f"{SYSRUN}/req", mode=0o700, exist_ok=True)
        if name == "fields-receive" and os.path.exists(f"{SYSRUN}/receive-stop"):
            os.unlink(f"{SYSRUN}/receive-stop")         # meant for an earlier one
        if name == "cable" and os.path.exists(f"{SYSRUN}/cable-stop"):
            os.unlink(f"{SYSRUN}/cable-stop")
        write_json(f"{SYSRUN}/req/{name}.json", {"id": job_id, "args": args}, 0o600)
        JOB_IDS[name] = job_id
        cmd("systemctl", "start", "--no-block", f"aow-do@{name}.service")
    return {"id": job_id}


def job_state(name):
    if name not in JOBS:
        raise BadRequest("bad-request")
    # After a new start of this service the request still tells which one was asked for last.
    job_id = JOB_IDS.get(name) or read_json(f"{SYSRUN}/req/{name}.json", {}).get("id")
    if not job_id:
        return {"state": "failed", "error": "internal"}
    res = read_json(f"{RUN}/result/{name}.json", {})
    if res.get("id") != job_id:
        res = {"state": "running", "step": "prepare", "progress": 0}
    if res["state"] == "running":
        # The unit died without a last word (killed, out of memory).
        active = cmd("systemctl", "show", "-P", "ActiveState", f"aow-do@{name}.service").strip()
        if active in ("failed", "inactive"):
            again = read_json(f"{RUN}/result/{name}.json", {})
            res = again if again.get("id") == job_id and again.get("state") != "running" \
                else {"state": "failed", "error": "internal"}
    return res


class Stick:
    """Copies the fields by itself: a while after a stick is plugged in, then every hour."""
    EVERY = 3600

    def __init__(self):
        self.seen, self.next, self.busy = [], 0, False
        self.last = {}          # {"time"} or {"error"} of the last copy to the stick that is in now

    def step(self, now, there, on):
        if there != self.seen:
            self.seen, self.next, self.last = there, now + 8, {}
        if self.busy:
            s = job_state("usb-keep")
            if s["state"] == "running":
                return
            self.busy = False
            self.last = {"time": s["result"]["time"]} if s["state"] == "done" else {"error": s.get("error", "internal")}
        if on and there and now >= self.next:
            try:
                start_job("usb-keep", {})
                self.busy, self.next = True, now + self.EVERY
            except BadRequest:
                pass            # another job is at work: at the next look

    def run(self):
        while True:
            time.sleep(3)
            try:
                self.step(time.monotonic(), sorted(glob.glob("/dev/disk/by-id/usb-*")), load_settings()["stick"])
            except Exception as e:
                print("stick:", e, file=sys.stderr)


STICK = Stick()


# ---------------------------------------------------------------- disks, logs, updates

def disks(_):
    if not is_live():
        raise BadRequest("bad-request")
    tree = json.loads(cmd(*LSBLK))["blockdevices"]
    try:
        stick = parent_disk(open(f"{RUN}/medium-device").read().strip(), tree)
    except OSError:
        stick = None
    out = []
    for d in tree:
        if d["type"] != "disk" or d["path"] == stick or d["ro"] or re.match(r"/dev/(zram|mmcblk\d+(boot|rpmb))", d["path"]):
            continue
        parts = d.get("children", [])
        labels = {p.get("partlabel") for p in parts}
        out.append({"disk": d["path"], "size": d["size"], "serial": d["serial"] or "",
                    "model": (d["model"] or "").strip(), "usb": d["tran"] == "usb" or bool(d["hotplug"]) and not built_in(d["path"]),
                    "small": d["size"] < MIN_DISK, "parts": len(parts),
                    "windows": any(p.get("fstype") in ("ntfs", "BitLocker") for p in parts),
                    "agopenos": {"AOW-ESP", "AOW-A", "AOW-B", "AOW-DATA"} <= labels})
    return {"disks": sorted(out, key=lambda d: (d["small"], d["usb"], -d["size"]))}


def logs(query):
    unit = LOGS.get(query.get("unit", ["program"])[0])
    if not unit:
        raise BadRequest("bad-request")
    return {"text": cmd("journalctl", "--no-pager", "-b", "-n", "300", "-o", "short", *unit)}


def timezones(_):
    out = []
    with open(f"{ZONEINFO}/tzdata.zi" if not os.path.exists(f"{ZONEINFO}/zone1970.tab")
              else f"{ZONEINFO}/zone1970.tab", encoding="utf-8") as f:
        for line in f:
            if not line.startswith("#") and line.count("\t") >= 2:
                out.append(line.split("\t")[2].strip())
    # zone1970 merges countries whose clocks agree since 1970; people look for their own capital.
    with open(f"{ZONEINFO}/zone.tab", encoding="utf-8") as f:
        out += [ln.split("\t")[2].strip() for ln in f if not ln.startswith("#")]
    return {"zones": sorted(set(out)) + ["Etc/UTC"]}


class Halted(Exception):
    """The driver does not want it any more."""


class Fetching:
    """Brings files from the internet beside everything else, one job at a time; state tells the page how far it is."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"state": "idle"}

    @staticmethod
    def open(url, timeout=30, part=None):
        """part: "from-to" in bytes, or "from-" for the rest."""
        headers = {"User-Agent": "AgOpenOS-updater", **({"Range": f"bytes={part}"} if part else {})}
        return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)

    def begin(self, item, **more):
        with self.lock:
            if self.state["state"] == "running":
                raise BadRequest("busy")
            self.state = {"state": "running", "progress": 0, **more}
        threading.Thread(target=self.fetch, args=(item,), daemon=True).start()

    def fetch(self, item):
        about = {k: v for k, v in self.state.items() if k == "what"}
        try:
            self.bring(item)
            self.state = {"state": "done", **about}
        except Halted:
            self.state = {"state": "idle"}
        except Exception as e:      # whatever it is: "running" for ever would take the button away
            print(f"download: {type(e).__name__}: {e}", file=sys.stderr)
            self.state = {"state": "failed", **about, "error": "internal" if not isinstance(e, OSError)
                          else "disk-full" if e.errno == errno.ENOSPC else "no-internet"}

    def whole(self, item, part, note, tell):
        """Mobile internet breaks off: go on where it stopped, now or at the next try. What was put together
        wrongly is found afterwards, by the one who called. tell(bytes, waiting)."""
        want, size = {"url": item["url"], "size": item["size"]}, item["size"]
        if read_json(note) != want or (os.path.exists(part) and os.path.getsize(part) > size):
            for old in (part, note):
                if os.path.exists(old):
                    os.unlink(old)
            write_json(note, want)
        done = os.path.getsize(part) if os.path.exists(part) else 0
        if storage()[0] < size - done + 200_000_000:
            raise OSError(errno.ENOSPC, "not enough room")
        idle = 0            # tries in a row that brought nothing
        while done < size:
            tell(done, idle > 0)
            before = done
            try:
                done = self.fetch_rest(item["url"], part, done, size, tell)
            except (OSError, http.client.HTTPException) as e:
                print(f"download, {done} of {size}: {type(e).__name__}: {e}", file=sys.stderr)
                done = os.path.getsize(part) if os.path.exists(part) else 0
            idle = 0 if done > before else idle + 1
            if idle > 6:
                raise OSError("no more data")
            for _ in range(2 * min(2 ** idle, 20) if done < size else 0):
                time.sleep(0.5)
                tell(done, idle > 0)        # who stops it is not kept waiting
        with open(part, "rb+") as f:
            os.fsync(f.fileno())

    def fetch_rest(self, url, part, done, size, tell):
        with self.open(url, 30, part=f"{done}-" if done else None) as r:
            goes_on = r.status == 206 and (r.headers.get("Content-Range") or "").startswith(f"bytes {done}-")
            if not goes_on:
                done = 0
            with open(part, "ab" if goes_on else "wb") as f:
                while chunk := r.read(1 << 18):
                    done += len(chunk)
                    if done > size:
                        f.truncate(0)
                        raise OSError("longer than announced")
                    f.write(chunk)
                    tell(done, False)
        return done


class Download(Fetching):
    """Look for, and fetch, a newer version. The root helper checks the signature later."""

    def __init__(self):
        super().__init__()
        self.found = {}
        self.newer = ""         # a newer version, for the sign on the strip

    def look(self):
        """Once a day, by itself. Only looks: nothing is fetched or installed without the person."""
        while True:
            time.sleep(180)
            last = read_json(f"{DOWNLOAD}/looked.json", {})
            if not load_settings()["look"]:
                self.newer = ""
                continue
            # After an update the old answer counts no more.
            same = last.get("version") == read_json(f"{SHARE}/version.json", {}).get("version") \
                and last.get("program") == running_program()["version"]
            self.newer = last.get("newer", "") if same else ""
            # A clock that was wrong must not stop the looking for years.
            if same and 0 <= time.time() - last.get("time", 0) < 20 * 3600:
                continue
            try:
                self.check(None)
            except BadRequest:
                pass            # no internet now: again in a few minutes
            except Exception as e:
                print("look for updates:", e, file=sys.stderr)

    def check(self, _):
        version = read_json(f"{SHARE}/version.json", {})
        repo = version.get("repo")
        if not repo:
            raise BadRequest("no-update-source")
        # Not over api.github.com: that answers 60 questions an hour per address, and on mobile
        # internet many people share one.
        site = f"https://github.com/{repo}/releases"
        try:
            with self.open(f"{site}/latest") as r:
                tag = r.geturl().rpartition("/tag/")[2] if "/tag/" in r.geturl() else ""
            newest = version_key(tag)
            if not newest:
                raise BadRequest("no-update")
            # The system and the program are updated apart, so each is compared by itself.
            have = {"system": version.get("version", ""), "app": running_program()["version"]}
            found = {}
            for kind, name in (("system", "agopenos-{}.aowup"), ("app", "agopenos-program-{}.aowapp")):
                old = version_key(have[kind])
                if old and newest <= old:
                    continue
                name = name.format(tag.removeprefix("v"))
                url = f"{site}/download/{tag}/{name}"
                try:
                    with self.open(url, part="0-0") as r:       # one byte: the answer tells the size
                        found[kind] = {"url": url, "size": int(r.headers["Content-Range"].rpartition("/")[2]), "name": name}
                except urllib.error.HTTPError as e:
                    if e.code != 404:
                        raise
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print("update check:", e, file=sys.stderr)
            raise BadRequest("no-update" if getattr(e, "code", 0) == 404 else "no-internet") from None
        self.found = found
        self.newer = tag if found else ""
        try:
            write_json(f"{DOWNLOAD}/looked.json", {"time": int(time.time()), "newer": self.newer, "version": version.get("version"),
                                                   "program": running_program()["version"]})
        except OSError as e:
            print("looked.json:", e, file=sys.stderr)
        return {"release": tag, "current": version.get("version", ""), "newer": bool(found),
                "found": {k: {"size": v["size"], "name": v["name"]} for k, v in found.items()}}

    def start(self, req):
        item = self.found.get(req.get("kind"))
        if not item or item["size"] > MAX_UPDATE:
            raise BadRequest("no-update")
        self.begin(item)
        return {}

    def bring(self, item):
        part, note, ready = f"{DOWNLOAD}/update.part", f"{DOWNLOAD}/part.json", f"{DOWNLOAD}/update.bin"
        if os.path.exists(ready):       # the power went while it was being installed
            if os.path.getsize(ready) == item["size"]:
                write_json(note, {"url": item["url"], "size": item["size"]})
                os.replace(ready, part)
            else:
                os.unlink(ready)

        def tell(done, waiting):
            self.state = {"state": "running", "progress": done / item["size"], "waiting": waiting}
        self.whole(item, part, note, tell)
        os.replace(part, ready)
        os.unlink(note)


class Speech(Fetching):
    """What the helper (AgOpenAI) needs to speak and to hear without internet: a voice for the language of the machine, and what
    turns speech into text. Files to be read only, each with its checksum in the image. The driver fetches them once, or never."""
    ABOUT, FOLDER = f"{SHARE}/speech.json", f"{DATA}/speech"
    halt = False

    def wanted(self, what):
        """{"files": [(where it goes, about it)], "credit": ..., "licence": ...}; None when there is none for this machine's language."""
        about, lang = read_json(self.ABOUT, {}), load_settings()["language"]
        if is_live():           # there it would lie in the memory
            return None
        if what == "hear":
            here = read_json(f"{SHARE}/aoa/speech.json", {}).get("here", [])
            return {**about["hear"], "files": [(about["model"], about["hear"])]} if "hear" in about and lang in here else None
        voices = read_json(f"{SHARE}/aoa/voices.json", {})
        name = voices.get("languages", {}).get(lang, {}).get("voice")
        voice = voices.get("voices", {}).get(name)
        return {**voice, "files": [(f"{about['voices']}/{name}/{f['name']}", f) for f in voice["files"]]} if voice and "voices" in about else None

    @staticmethod
    def there(files):
        """As the helper itself looks (aloud.py): all of them, with their size. Their content was checked before they got their name."""
        try:
            return all(os.path.getsize(path) == f["size"] for path, f in files)
        except OSError:
            return False

    def heard_with(self):
        """Every file that turns speech into text, also those of other versions. A new one has a new name: the size may be the same."""
        return glob.glob(f"{self.FOLDER}/*.bin")

    def better(self):
        """The driver asked by voice before, and this version wants a better file for it: until that is fetched nothing is heard."""
        return bool(self.heard_with() and (w := self.wanted("hear")) and not self.there(w["files"]))

    def look(self, _):
        out = {"state": self.state, "strong": bool(re.search(r"^flags\b.*\bavx2\b", read("/proc/cpuinfo") or "", re.M))}
        for what in ("voice", "hear"):
            w = self.wanted(what)
            out[what] = w and {"size": sum(f["size"] for _, f in w["files"]), "there": self.there(w["files"]), "credit": w["credit"], "licence": w["licence"]}
        if out["hear"]:
            out["hear"]["better"] = self.better()
        return out

    def do(self, req):
        """What came so far is kept when it is stopped: the next try goes on from there."""
        if req.get("do") == "stop":
            self.halt = True
            return {}
        w = self.wanted(req.get("what")) if req.get("what") in ("voice", "hear") else None
        if not w or req.get("do") not in ("fetch", "remove"):
            raise BadRequest("bad-request")
        if req["do"] == "fetch":
            self.begin(w["files"], what=req["what"])
            return {}
        if self.state["state"] == "running":
            raise BadRequest("busy")
        # Every voice, also one of a language that was used before; and the same for hearing.
        for path in self.heard_with() if req["what"] == "hear" else [read_json(self.ABOUT)["voices"]]:
            shutil.rmtree(path) if os.path.isdir(path) else os.path.exists(path) and os.unlink(path)
        return {}

    def bring(self, files):
        what, size, before, self.halt = self.state.get("what"), sum(f["size"] for _, f in files), 0, False
        part, note = f"{self.FOLDER}/part", f"{self.FOLDER}/part.json"

        def tell(done, waiting):
            if self.halt:
                raise Halted
            self.state = {"state": "running", "what": what, "progress": (before + done) / size, "waiting": waiting}
        for path, f in files:
            if not self.there([(path, f)]):
                self.whole(f, part, note, tell)
                with open(part, "rb") as new:
                    good = hmac.compare_digest(hashlib.file_digest(new, "sha256").hexdigest(), f["sha256"])
                if not good:
                    os.unlink(part)
                    raise ValueError("not what it should be")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                os.replace(part, path)
                os.unlink(note)
            before += f["size"]
        # What an older version used, and nothing knows any more. Only now: until here it may have been the way back.
        about, known = read_json(self.ABOUT), read_json(f"{SHARE}/aoa/voices.json", {}).get("voices", {})
        # A voice does not replace what it hears with: as long as that lies there the driver is told of the better one.
        hearing = {about["model"]} if what == "hear" else self.heard_with()
        for top, keep in ((self.FOLDER, {os.path.basename(p) for p in (*hearing, about["voices"])}), (about["voices"], known)):
            for name in set(os.listdir(top) if os.path.isdir(top) else ()) - set(keep):
                old = f"{top}/{name}"
                shutil.rmtree(old) if os.path.isdir(old) else os.unlink(old)


SPEECH = Speech()
DL = Download()


def power(req):
    what = {"off": "poweroff", "restart": "reboot"}.get(req.get("what"))
    if not what:
        raise BadRequest("bad-request")
    cmd("systemctl", "--no-block", what)
    return {}


def restart_app(_):
    cmd("systemctl", "restart", "--no-block", "agopenweb.service")
    return {}


def settings_set(req):
    # Checked here for an early answer; the helper checks it again.
    good = clean_settings(req, load_settings())
    return start_job("settings", {k: good[k] for k in req if k in good})


def scan(_):
    try:
        cmd("nmcli", "device", "wifi", "rescan")
        time.sleep(4)
    except OSError:
        pass        # "scanning not allowed immediately following previous scan"
    return wifi_list()


TOGETHER = "/run/agopenweb/together.sock"
ASK = "/run/aow-ask/ask.sock"


def passed_on(path, req, most, wait=8):
    """One line of JSON there, one line back."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(wait)
        s.connect(path)
        s.sendall(json.dumps(req).encode() + b"\n")
        with s.makefile("rb") as f:
            return json.loads(f.readline(most))


def ask(req):
    """The "?" (AgOpenAI): it answers from ready texts. The first question starts it. Hearing and speaking take their time: it
    gives up after 25 s by itself."""
    if req.get("do") not in ("open", "find", "answer", "hear", "say", "tape"):
        raise BadRequest("bad-request")
    try:
        answer = passed_on(ASK, req, 1024 * 1024, 30 if req["do"] in ("hear", "say") else 8)
    except (OSError, ValueError):
        raise BadRequest("ask-off") from None
    if "error" in answer:
        raise BadRequest("ask-" + str(answer["error"]))
    return answer


def together(req):
    """Machines that work together (docs/TOGETHER.md): the program itself answers."""
    if req.get("do") not in ("status", "set", "pair-show", "pair-enter", "pair-end", "forget", "join", "leave", "field", "field-seen"):
        raise BadRequest("bad-request")
    try:
        answer = passed_on(TOGETHER, req, 16 * 1024 * 1024)
    except (OSError, ValueError):
        raise BadRequest("together-off") from None      # it starts, or is a version without this
    if "error" in answer:
        raise BadRequest("together-" + str(answer["error"]))
    return answer


GET = {"/api/state": api_state, "/api/machine": machine, "/api/internet": internet, "/api/wifi": lambda q: wifi_list(), "/api/wired": lambda q: wired_get(), "/api/mobile": mobile_get,
       "/api/disks": disks, "/api/logs": logs, "/api/report": lambda q: (lambda found: {"rows": report.summary(found), "contact": report.contact(found)})(report.gather()), "/api/test": machine_test, "/api/timezones": timezones,
       "/api/update": lambda q: DL.state, "/api/level": level, "/api/phone": phone, "/api/speech": SPEECH.look}
POST = {"/api/wifi/scan": scan, "/api/wifi/connect": wifi_connect, "/api/wifi/forget": wifi_forget,
        "/api/wifi/radio": wifi_radio, "/api/wired": wired_set, "/api/mobile": mobile_set, "/api/mobile/pin": mobile_pin, "/api/settings": settings_set,
        "/api/power": power, "/api/links": LINKS.log, "/api/together": together, "/api/ask": ask, "/api/stay-on": stay_on, "/api/rest": rest, "/api/receive-stop": receive_stop, "/api/cable-stop": cable_stop, "/api/mark": mark, "/api/unlock": LOCK.open, "/api/restart-app": restart_app, "/api/update/check": DL.check,
        "/api/update/download": DL.start, "/api/speech": SPEECH.do}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "aow", ""
    timeout = 60

    def log_message(self, fmt, *args):
        pass        # the page's address holds the token: never into the journal

    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.head(status, kind, len(data))
        self.wfile.write(data)

    def head(self, status, kind, size):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", f"default-src 'self'; script-src 'self' '{SCRIPT}'; frame-src http://localhost:5174 https://docs.agopenweb.org; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()

    def allowed(self, given):
        return (self.headers.get("Host") in HOSTS
                and self.headers.get("Origin", f"http://{self.headers.get('Host')}") in ORIGINS
                and hmac.compare_digest((given or "").encode(), token().encode()))

    def answer(self, call):
        try:
            self.reply(200, call())
        except BadRequest as e:
            self.reply(400, {"error": str(e)})
        except ConnectionError:         # the page was loaded again and does not wait any more
            self.close_connection = True
        except Exception as e:
            print(f"{self.path.split('?')[0]}: {type(e).__name__}: {e}", file=sys.stderr)
            self.reply(500, {"error": "internal"})

    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path == "/health":
            return self.reply(200, {})
        if url.path == "/":
            if not self.allowed(query.get("k", [""])[0]):
                return self.reply(403, {"error": "forbidden"})
            return self.file("index.html")
        if m := re.fullmatch(r"/ui/([a-z0-9-]+\.(?:js|css|json|svg|bin))", url.path):
            return self.file(m.group(1))
        if not self.allowed(self.headers.get("X-AOW-Token")):
            return self.reply(403, {"error": "forbidden"})
        if url.path in GET:
            return self.answer(lambda: GET[url.path](query))
        if m := re.fullmatch(r"/api/job/([a-z-]+)", url.path):
            return self.answer(lambda: job_state(m.group(1)))
        self.reply(404, {"error": "bad-request"})

    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        # A question that was spoken: 16 seconds of sound (aoa/serve.py).
        if not self.allowed(self.headers.get("X-AOW-Token")) or not 0 <= length <= (700 * 1024 if path == "/api/ask" else 65536):
            self.close_connection = True
            return self.reply(403, {"error": "forbidden"})
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(req, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "bad-request"})
        if path in POST:
            return self.answer(lambda: POST[path](req))
        if m := re.fullmatch(r"/api/job/([a-z-]+)", path):
            return self.answer(lambda: start_job(m.group(1), req))
        self.reply(404, {"error": "bad-request"})

    def file(self, name):
        try:
            f = open(f"{SHARE}/ui/{name}", "rb")
        except OSError:
            return self.reply(404, {"error": "bad-request"})
        with f:         # piece by piece: what the helper has learnt (mind.bin) is 44 MB
            self.head(200, TYPES[os.path.splitext(name)[1]], os.fstat(f.fileno()).st_size)
            shutil.copyfileobj(f, self.wfile)


class Server(ThreadingHTTPServer):
    daemon_threads = True


def main():
    STATE.start()
    if not is_live():
        threading.Thread(target=DL.look, daemon=True).start()
        threading.Thread(target=STICK.run, daemon=True).start()
    Server(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
