#!/usr/bin/env python3
"""The part of AgOpenOS that runs as root.

  helper.py boot         early at start: directories, network profiles, settings
  helper.py app-select   before the program starts: which copy of it
  helper.py own-wifi     after start: a WiFi we know, or our own
  helper.py health       after start: confirm the start was good
  helper.py job <name>   one job for the System page; the request is in /run/aow-system/req

A job trusts nothing in its request: whoever can write it is not root.
"""
import contextlib
import fcntl
import glob
import grp
import hashlib
import importlib
import ipaddress
import json
import os
import pwd
import re
import secrets
import select
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (APP_DATA, BadRequest, built_in, cables, DATA, DOWNLOAD, HOTSPOT_UUID, JOBS, PIN, RUN, SETTINGS, SHARE, SYSRUN,
                    LSBLK, ZONEINFO, charge_limits, clean_settings, is_live, level_now, load_settings, monitor, parent_disk, pin_hash, read_json,
                    running_program, SYS_BLOCK, valid_wired, version_key, wifi_region, wired_command, write_file, write_json)

ESP = "/run/aow/esp"
USB = "/run/aow/usb"
APPS = f"{DATA}/apps"
MIB = 1024 * 1024
SLOT_MIB = 3072
ESP_MIB = 512
MIN_DISK = 14 * 1000 ** 3       # a "16 GB" tablet has a little less
STICK_LABEL = "AGOPENOS"


def run(*cmd, check=True, **kw):
    return subprocess.run(cmd, check=check, text=True, capture_output=True, **kw).stdout


class Later:
    """A library that is loaded when it is first used: the start of the machine has no use for these."""
    def __init__(self, name):
        self.library = name

    def __getattr__(self, key):
        return getattr(importlib.import_module(self.library), key)


bios, records, faults, share, tarfile, urlrequest, zipfile = map(Later, ("bios", "records", "report", "share", "tarfile", "urllib.request", "zipfile"))


def quiet(*cmd, **kw):
    """Run something the terminal can do without; log it when it fails."""
    try:
        r = subprocess.run(cmd, text=True, capture_output=True, timeout=20, **kw)
        if r.returncode:
            print(f"{cmd[0]}: {r.stderr.strip()}", file=sys.stderr)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"{cmd[0]}: {e}", file=sys.stderr)
        return False


def data_checked(dev):
    """Checks and mends the file system of the data. It has the time it takes, up to the 45 minutes of a job (aow-do@.service):
    broken off in the middle it would do harm."""
    r = subprocess.run(["e2fsck", "-fy", dev], capture_output=True, text=True)
    print(f"e2fsck: {r.returncode}\n{r.stdout.strip()[-2000:]}\n{r.stderr.strip()[-500:]}", file=sys.stderr)
    return r.returncode < 4


def lsblk():
    return json.loads(run(*LSBLK))["blockdevices"]


def walk(devs):
    for d in devs:
        yield d
        yield from walk(d.get("children", []))


# ---------------------------------------------------------------- boot

def boot():
    """The screen starts meanwhile and waits for "boot-done" (kiosk), whether all went well or not."""
    os.makedirs(RUN, exist_ok=True)
    try:
        prepare()
    finally:
        with open(f"{RUN}/boot-done", "w"):
            pass


def prepare():
    """Each part for itself: storage that is full or lets nobody write must not cost the cable, the firewall
    or the page."""
    settings, bad = load_settings(), []
    for part, *args in ((new_token,), (data_folders,), (finish_restore,), (seed_program, settings["language"]), (seed_network,),
                        (own_wifi_at_start,), (apply_settings, settings, True), (seed_clock,)):
        try:
            part(*args)
        except Exception:       # noqa: BLE001
            traceback.print_exc()
            bad.append(getattr(part, "__name__", "?"))
    if bad:
        sys.exit("did not work: " + ", ".join(bad))


def new_token():
    """A new secret for the page at every start."""
    fd = os.open(f"{RUN}/ui-token", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    os.write(fd, secrets.token_urlsafe(32).encode())
    os.fchown(fd, 0, grp.getgrnam("aowui").gr_gid)
    os.close(fd)


def data_folders():
    kiosk, sysu, app = (pwd.getpwnam(n) for n in ("kiosk", "aowsys", "agopenweb"))
    # chown only the directory itself: contents already belong to their service.
    for path, user, mode in (("agopenweb", app, 0o755), ("agopenweb/AgOpenWeb", app, 0o755),
                             ("kiosk", kiosk, 0o700), ("system", None, 0o755),
                             ("system/download", sysu, 0o755), ("speech", sysu, 0o755), ("nm", None, 0o700),
                             ("ssh", None, 0o700), ("rustdesk", None, 0o700), ("apps", None, 0o755)):
        os.makedirs(f"{DATA}/{path}", exist_ok=True)
        os.chmod(f"{DATA}/{path}", mode)
        os.chown(f"{DATA}/{path}", user.pw_uid if user else 0, user.pw_gid if user else 0)


def seed_program(language):
    """First start: the program's own touch keyboard on (there is no other), and the language."""
    path = f"{APP_DATA}/appsettings.json"
    if not os.path.exists(path):
        user = pwd.getpwnam("agopenweb")
        write_json(path, {"keyboardEnabled": True, "language": language})
        os.chown(path, user.pw_uid, user.pw_gid)


# The cable to the modules. never-default: the internet stays on WiFi while both are up.
WIRED = """[connection]
id=modules
uuid=6b8e6a52-7f0a-4b7e-9a55-0a6f3f1c0001
type=ethernet
autoconnect-priority=0

[ipv4]
method=manual
address1=192.168.5.10/24
never-default=true
may-fail=true

[ipv6]
method=link-local
"""
# A phone or an LTE stick on USB shows up as a network card too: that one is internet. Some adapters for a cable look the
# same. A phone answers within a second or two, and modules never give an address: then WIRED has its turn.
USBNET = """[connection]
id=usb-internet
uuid=6b8e6a52-7f0a-4b7e-9a55-0a6f3f1c0002
type=ethernet
autoconnect-priority=10
autoconnect-retries=1

[match]
driver=rndis_host;cdc_ether;cdc_ncm;cdc_eem;cdc_subset;ipheth;

[ipv4]
method=auto
dhcp-timeout=15
route-metric=650

[ipv6]
method=auto
route-metric=650
"""
# The SIM card in the machine. Off until it is switched on (server.py): it may cost money. WiFi (metric 600) goes first.
MOBILE = """[connection]
id=mobile
uuid=6b8e6a52-7f0a-4b7e-9a55-0a6f3f1c0004
type=gsm
autoconnect=false
autoconnect-retries=0

[gsm]
auto-config=true
home-only=true

[ipv4]
method=auto
route-metric=750

[ipv6]
method=auto
route-metric=750
"""


def seed_network():
    for name, text in (("modules", WIRED), ("usb-internet", USBNET), ("mobile", MOBILE)):
        path, copy = f"{DATA}/nm/{name}.nmconnection", f"{DATA}/state/{name}.nmconnection"
        now, kept = sound_profile(path), sound_profile(copy)
        old = name == "usb-internet" and "\nautoconnect-retries=" not in (now or kept or text)       # as it was until 26.12.29
        if now is None or old:         # the first start, or damaged: without it the modules would be out of reach
            now = text if old else kept or text
            write_file(path, now, 0o600)
        if now != kept:         # the address may be one that was typed in, so it is kept twice
            with contextlib.suppress(OSError):      # full: the profile itself is there
                write_file(copy, now, 0o600)


def sound_profile(path):
    """The text of a network profile, None when it is not there or is none."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, ValueError):
        return None
    return text if "\0" not in text and all(re.search(p, text, re.M) for p in (r"^\[connection\]$", r"^uuid=\S", r"^type=\S", r"^\[ipv4\]$")) else None


def seed_clock():
    """Many cheap tablets lose the time. Never start before the last known time."""
    with contextlib.suppress(OSError):
        last = max(os.path.getmtime(p) for p in
                   (f"{DATA}/state/timesync/clock", f"{SHARE}/version.json") if os.path.exists(p))
        if time.time() < last:
            time.clock_settime(time.CLOCK_REALTIME, last)


def job_clock(req, report):
    """By hand, for a machine that never sees the internet: "2026-12-24 07:30" in its own time zone."""
    import datetime         # here: the start has no use for them
    import zoneinfo
    try:
        there = datetime.datetime.strptime(str(req.get("time")), "%Y-%m-%d %H:%M")
        new = there.replace(tzinfo=zoneinfo.ZoneInfo(load_settings()["timezone"])).timestamp()
    except (ValueError, KeyError, OSError):
        raise BadRequest("bad-request") from None
    if not 2026 <= there.year < 2070:
        raise BadRequest("bad-request")
    time.clock_settime(time.CLOCK_REALTIME, new)
    # Into the machine's own clock too, and for one that loses it: the last known time.
    try:
        with open("/dev/rtc0", "rb") as rtc:
            u = time.gmtime(new)
            fcntl.ioctl(rtc, 0x4024700a, struct.pack("9i", u.tm_sec, u.tm_min, u.tm_hour, u.tm_mday, u.tm_mon - 1, u.tm_year - 1900, 0, 0, 0))
    except OSError as e:
        print("rtc:", e, file=sys.stderr)
    with contextlib.suppress(OSError):
        os.utime(f"{DATA}/state/timesync/clock", (new, new))
    return {}


# ---------------------------------------------------------------- who is on the cable

# "Who is there?", as AgIO asks it: a module answers to all, also from another address range.
SCAN = bytes([0x80, 0x81, 0x7F, 202, 3, 202, 202, 5, 0x47])
MODULES = {126: "steer", 123: "machine", 121: "imu", 120: "gps", 124: "gps"}
NET = "/sys/class/net"
USB_INTERNET = ("rndis_host", "cdc_ether", "cdc_ncm", "ipheth")


def module_kind(data):
    """What a packet to the program tells of its sender, "" when it is no module's."""
    if data[:2] == b"\x80\x81" and len(data) >= 6:
        # An all-in-one board signs the answer to SCAN with the last part of its address.
        return MODULES.get(data[2]) or MODULES.get(data[3]) or ("steer" if data[3] == 203 else "")
    return "gps" if re.match(rb"\$(PANDA|PAOGI|KSXT|G[A-Z][A-Z]{3}),", data) else ""


def sender(packet):
    """(address, kind) of an IPv4 packet; None when it has no sender."""
    if len(packet) < 20 or packet[0] >> 4 != 4:
        return None
    ip, head = str(ipaddress.IPv4Address(packet[12:16])), (packet[0] & 15) * 4
    if ip == "0.0.0.0":
        return None
    udp = packet[head:] if packet[9] == 17 else b""
    return ip, module_kind(udp[8:]) if len(udp) > 8 else ""


def cable_report(cards, heard):
    """heard: {address: kinds}, from other machines only. Says what is wrong and which address would do."""
    own = [ipaddress.IPv4Interface(a) for c in cards for a in c["addresses"]]
    rows = [{"ip": ip, "kinds": sorted(kinds), "same": any(ipaddress.IPv4Address(ip) in a.network for a in own)}
            for ip, kinds in heard.items()]
    rows.sort(key=lambda r: (not r["kinds"], ipaddress.IPv4Address(r["ip"])))
    modules, use = [r for r in rows if r["kinds"]], ""
    if not cards:
        state = "no-card"
    elif not any(c["link"] for c in cards):
        state = "no-cable"
    elif any(str(a.ip) in heard for a in own):
        state = "twice"
    elif not modules:
        state = "silent"
    elif all(r["same"] for r in modules):
        state = "ok"
    else:
        state = "range"
    if state in ("range", "twice"):
        there = {ipaddress.IPv4Network(r["ip"] + "/24", strict=False) for r in modules} or \
            {ipaddress.IPv4Network(f"{own[0].ip}/24", strict=False)}
        if len(there) == 1:         # modules in two ranges: only a person can put that right
            net = there.pop()
            use = next(str(net[n]) for n in range(10, 100) if str(net[n]) not in heard)
    return {"state": state, "heard": rows[:20], "use": use}


def carrier(name):
    try:
        with open(f"{NET}/{name}/carrier") as f:
            return f.read().strip() == "1"
    except OSError:             # switched off
        return False


def cable_cards():
    """The cards modules can be on. One that looks like a phone is one when it has the address meant for the modules."""
    cards, modules = [], re.findall(r"^address1=([\d./]+)", sound_profile(f"{DATA}/nm/modules.nmconnection") or WIRED, re.M)
    for name in cables(NET):
        info = json.loads(run("ip", "-j", "-4", "addr", "show", "dev", name) or "[]")
        addresses = [f"{a['local']}/{a['prefixlen']}" for i in info for a in i.get("addr_info", []) if "local" in a]
        if os.path.basename(os.path.realpath(f"{NET}/{name}/device/driver")) in USB_INTERNET and not set(addresses) & set(modules):
            continue
        cards.append({"name": name, "link": carrier(name), "addresses": addresses})
    return cards


def ask_modules(card):
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:    # no address yet
        u.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        u.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, card.encode())
        u.sendto(SCAN, ("255.255.255.255", 8888))


class Contact:
    """Who falls silent while somebody moves the cables. A module answers once a second."""
    SILENT = 2.5

    def __init__(self):
        self.last, self.lost, self.cable, self.link = {}, {}, 0, True

    def heard(self, now, kind):
        self.lost.setdefault(kind, 0)
        self.last[kind] = now

    def step(self, now, link):
        if self.link and not link:
            self.cable += 1
        self.link = link
        for kind, when in self.last.items():
            # While the cable itself is off, and just after, no module can be blamed.
            if not link:
                self.last[kind] = when and now + 2
            elif when is not None and now - when > self.SILENT:
                self.lost[kind] += 1
                self.last[kind] = None      # counted once, until it is heard again
        return {"cable": [self.cable, link], "modules": [[k, n, self.last[k] is not None] for k, n in sorted(self.lost.items())]}


def watch_contact(report, seconds=120):
    """For the page's "loose contact": tells all the time what is lost, until the page or the time ends it."""
    import select
    cards = [c for c in cable_cards() if c["link"]]
    if not cards:
        raise BadRequest("no-cable")
    contact, socks, stop, asked = Contact(), {}, f"{SYSRUN}/cable-stop", 0
    now = {}
    try:
        for c in cards:
            s = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(0x0800))
            socks[s] = c["name"]
            s.bind((c["name"], 0x0800))
        begun = time.monotonic()
        while (past := time.monotonic() - begun) < seconds and not os.path.exists(stop):
            if past >= asked:
                asked += 1
                for name in socks.values():
                    ask_modules(name)
            for s in select.select(list(socks), [], [], 0.1)[0]:
                try:
                    packet, where = s.recvfrom(2048)
                except OSError:         # the card went down with its cable
                    time.sleep(0.05)
                    continue
                if where[2] != socket.PACKET_OUTGOING and (got := sender(packet)) and got[1]:
                    contact.heard(time.monotonic(), got[1])
            now = contact.step(time.monotonic(), all(carrier(name) for name in socks.values()))
            report(now, past / seconds)
    finally:
        for s in socks:
            s.close()
    return now


def job_cable(req, report):
    """Listens on the cable for some seconds. It sees everyone there, whatever address they have."""
    import select
    if req.get("watch"):
        return watch_contact(report)
    cards, heard = cable_cards(), {}
    socks = {}
    try:
        for c in cards:
            if not c["link"]:
                continue
            s = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(0x0800))
            socks[s] = c
            s.bind((c["name"], 0x0800))
        begun = time.monotonic()
        asked = 0
        while socks and (past := time.monotonic() - begun) < 5:
            if past >= asked * 1.5:
                asked += 1
                for c in socks.values():
                    ask_modules(c["name"])
                report("listen", past / 5)
            for s in select.select(list(socks), [], [], 0.2)[0]:
                packet, where = s.recvfrom(2048)
                if where[2] == socket.PACKET_OUTGOING or not (got := sender(packet)) or len(heard) > 250 and got[0] not in heard:
                    continue
                kinds = heard.setdefault(got[0], set())
                if got[1]:
                    kinds.add(got[1])
    finally:
        for s in socks:
            s.close()
    return cable_report(cards, heard)


# ---------------------------------------------------------------- the machine's own WiFi

HOTSPOT = f"{DATA}/state/hotspot.json"      # root only: it has the password
OWN_WAITS = f"{RUN}/own-wifi-waits"         # at the start, while a WiFi we know may still be found; watch.py looks after it
KNOWN_FIRST = 20                            # seconds a WiFi card has for that
HOTSPOT_PROFILE = """[connection]
id=own-wifi
uuid={uuid}
type=wifi
interface-name={card}
autoconnect={auto}
autoconnect-priority=100

[wifi]
mode=ap
ssid={ssid}
band=bg

[wifi-security]
key-mgmt=wpa-psk
proto=rsn
pairwise=ccmp
group=ccmp
psk={password}

[ipv4]
method=shared
address1=10.42.0.1/24

[ipv6]
method=disabled
"""


def hotspot_card():
    """An adapter that can be an access point; with two, one that is not in use."""
    able = []
    for row in run("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device").splitlines():
        dev, kind, state = (row.split(":") + ["", ""])[:3]
        if kind == "wifi" and "yes" in run("nmcli", "-g", "WIFI-PROPERTIES.AP", "device", "show", dev):
            able.append((state.startswith("connected"), dev))
    if not able:
        raise BadRequest("hotspot-none")
    return min(able)[1]


def own_network():
    """What is saved of our own WiFi; nothing when it is damaged."""
    own = read_json(HOTSPOT, {})
    whole = all(isinstance(own.get(k), str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", own[k]) for k in ("ssid", "password", "card"))
    return own if whole else {}


def write_own_profile(own, auto):
    path, text = f"{DATA}/nm/own-wifi.nmconnection", HOTSPOT_PROFILE.format(uuid=HOTSPOT_UUID, auto="true" if auto else "false", **own)
    with contextlib.suppress(OSError, ValueError), open(path, encoding="utf-8") as f:
        if f.read() == text:
            return
    write_file(path, text, 0o600)       # on the disk before anything says that it is on


def own_wifi_at_start():
    """Left on, our own WiFi would take the only card at every start, and the machine never joined the WiFi at
    home again. So it stands back when there are networks we know, until own_wifi() has seen that none is here."""
    own = own_network()
    if not own.get("on"):
        return
    known = False
    for name in os.listdir(f"{DATA}/nm"):
        if name != "own-wifi.nmconnection":
            with contextlib.suppress(OSError), open(f"{DATA}/nm/{name}", encoding="utf-8", errors="replace") as f:
                known = known or re.search(r"^type=(wifi|802-11-wireless)$", f.read(), re.M) is not None
    try:
        write_own_profile(own, not known)
    except OSError as e:
        print(f"own wifi: stays as it was: {e}", file=sys.stderr)
    if known:
        with open(OWN_WAITS, "w") as f:
            f.write("")


def own_wifi():
    """Asked every few seconds while it stands back (watch.py)."""
    own = own_network()
    if not own.get("on"):
        return os.unlink(OWN_WAITS)
    states = {r[0]: r[1] for r in (line.split(":") for line in run("nmcli", "-t", "-f", "DEVICE,STATE", "device").splitlines()) if len(r) > 1}
    state = states.get(own["card"])
    if not state or state in ("unavailable", "unmanaged"):      # not there yet
        return
    if state.startswith("connected"):
        print("a WiFi we know is here: our own is switched off")
        return job_hotspot({"on": False}, None)
    with open(OWN_WAITS, "r+") as f:
        since = f.read()
        if not since:
            f.write(str(time.monotonic()))
    if not since or time.monotonic() - float(since) < KNOWN_FIRST or state.startswith("connecting"):
        return
    print("no WiFi we know is here: our own starts")
    os.unlink(OWN_WAITS)
    firewall(load_settings())
    quiet("nmcli", "connection", "modify", "uuid", HOTSPOT_UUID, "connection.autoconnect", "yes")
    quiet("nmcli", "--wait", "10", "connection", "up", "uuid", HOTSPOT_UUID)


def job_hotspot(req, report):
    """{"on": true/false} switches it, {} only tells. Name and password stay the same, so a phone finds it again."""
    own = own_network()
    want = req.get("on")
    if want is not None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(OWN_WAITS)
    if want is True:
        if not own.get("password"):
            letters = "abcdefghjkmnpqrstuvwxyz23456789"
            own = {"ssid": "AgOpenOS-" + "".join(secrets.choice("0123456789") for _ in range(4)),
                   "password": "".join(secrets.choice(letters) for _ in range(10))}
        quiet("nmcli", "radio", "wifi", "on")
        own["card"] = hotspot_card()
        write_own_profile(own, True)
        quiet("nmcli", "connection", "reload")
        own["on"] = True
        write_json(HOTSPOT, own, 0o600)
        firewall(load_settings())           # before the first phone asks for an address
        try:
            run("nmcli", "--wait", "40", "connection", "up", "uuid", HOTSPOT_UUID, timeout=60)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
            print("hotspot:", getattr(e, "stderr", "") or e, file=sys.stderr)
            job_hotspot({"on": False}, report)
            raise BadRequest("hotspot-failed") from None
    elif want is False and own:
        own["on"] = False
        write_json(HOTSPOT, own, 0o600)
        quiet("nmcli", "connection", "delete", "uuid", HOTSPOT_UUID)
        firewall(load_settings())
    return {"on": bool(own.get("on")) and not os.path.exists(OWN_WAITS), "ssid": own.get("ssid", ""), "password": own.get("password", ""),
            "address": "http://10.42.0.1:5174"}


# ---------------------------------------------------------------- settings

FIREWALL = """table inet aow
delete table inet aow
table inet aow {{
  chain input {{
    type filter hook input priority 0; policy drop;
    iif lo accept
    ct state established,related accept
    ct state invalid drop
    meta l4proto {{ icmp, ipv6-icmp }} accept
    udp sport 67 udp dport 68 accept
    # The cable is the machine's own network: modules, and a second screen.
    iifname {{ "e*" }} udp dport 1024-65535 accept
    iifname {{ "e*" }} tcp dport 5174 accept
{extra}  }}
}}
"""


def firewall(settings):
    extra = ""
    if settings["share"]:
        extra += '    iifname "wl*" udp dport { 2211, 2222, 5353, 9999 } accept\n'
        extra += '    iifname "wl*" tcp dport 5174 accept\n'
    own = own_network()
    ours = own.get("on") and not os.path.exists(OWN_WAITS)
    if ours:
        extra += f'    iifname "{own["card"]}" udp dport {{ 53, 67, 2211, 2222, 5353, 9999 }} accept\n'
        extra += f'    iifname "{own["card"]}" tcp dport {{ 53, 5174 }} accept\n'
    if os.path.exists(f"{RUN}/service"):
        extra += '    iifname != "ww*" tcp dport 22 accept\n'
    if os.path.exists(f"{RUN}/receiving"):
        extra += f"    tcp dport {share.PORT} accept\n"
    if settings["share"] or ours:
        quiet("systemctl", "start", "--no-block", "avahi-daemon.service")       # http://agopenos.local
    elif os.path.exists("/run/avahi-daemon/pid"):
        quiet("systemctl", "stop", "--no-block", "avahi-daemon.socket", "avahi-daemon.service")
    subprocess.run(["nft", "-f", "-"], input=FIREWALL.format(extra=extra), text=True, check=True)


def set_charge(on):
    """Stop charging at 80 %, or as it was before. True when every battery took it."""
    note, before = f"{DATA}/system/charge.json", read_json(f"{DATA}/system/charge.json", {})
    keys, good = ("charge_control_end_threshold", "charge_control_start_threshold", "charge_types"), []

    def get(path):
        with contextlib.suppress(OSError), open(path, encoding="ascii") as f:
            return f.read().strip()
        return ""

    def put(path, value):
        with contextlib.suppress(OSError):
            if value and os.path.exists(path):
                with open(path, "w", encoding="ascii") as f:
                    f.write(value)

    for d in charge_limits():
        name, now = os.path.basename(d), {k: get(f"{d}/{k}") for k in keys}
        if m := re.search(r"\[(.+?)\]", now["charge_types"]):          # Dell: "Fast [Standard] Adaptive Custom"
            now["charge_types"] = m[1]
        if on and name not in before:
            write_json(note, before := {**before, name: now})
        want = {"charge_control_end_threshold": "80", "charge_control_start_threshold": "75", "charge_types": "Custom"} if on \
            else before.get(name, {"charge_control_end_threshold": "100", "charge_control_start_threshold": "0"})
        # The end twice: some machines keep a distance to the old start.
        for k in (keys[0], keys[1], keys[0], keys[2]):
            put(f"{d}/{k}", want.get(k, ""))
        kind = get(f"{d}/{keys[2]}")
        good.append(not on or get(f"{d}/{keys[0]}") == "80" and ("Custom" not in kind or "[Custom]" in kind))
    if not on:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(note)
    return bool(good) and all(good)


def set_brightness(percent):
    base = "/sys/class/backlight"
    for name in os.listdir(base) if os.path.isdir(base) else []:
        with contextlib.suppress(OSError, ValueError):
            top = int(open(f"{base}/{name}/max_brightness").read())
            with open(f"{base}/{name}/brightness", "w") as f:
                f.write(str(max(1, top * percent // 100)))


def session(*cmd):
    """(command, environment) of a tool in the screen's session: sound and display live there."""
    uid = pwd.getpwnam("kiosk").pw_uid
    env = {"XDG_RUNTIME_DIR": f"/run/user/{uid}", "PATH": "/usr/bin:/bin", "HOME": "/data/kiosk",
           "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus"}
    return ("setpriv", "--reuid=kiosk", "--regid=kiosk", "--init-groups", *cmd), env


def in_session(*cmd):
    cmd, env = session(*cmd)
    return quiet(*cmd, env=env)


def set_volume(percent):
    """Now and then the sound service takes a level and stays at the old one. The same level again does not
    help then, another one does: so it is asked, and sent there by way of the next level."""
    sink = "@DEFAULT_AUDIO_SINK@"
    for n in range(5):
        way = [percent] if n == 0 else [percent + (1 if percent < 100 else -1), percent]
        if not (in_session("wpctl", "set-mute", sink, "0") and all(in_session("wpctl", "set-volume", sink, f"{p}%") for p in way)):
            return False
        if f"{percent / 100:.2f}" in volume_now():
            return True
        time.sleep(0.15)
    print(f"the volume does not go to {percent}:", volume_now().strip(), file=sys.stderr, flush=True)
    return False


def set_mute(on):
    """Read back like the level: now and then the sound service takes this, too, and does nothing."""
    for n in range(5):
        for value in ([on] if n == 0 else [not on, on]):
            if not in_session("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", str(int(value))):
                return False
        if ("MUTED" in volume_now()) == on:
            return True
        time.sleep(0.15)
    return False


def volume_now():
    cmd, env = session("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
    try:
        return subprocess.run(cmd, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def apply_settings(settings, early=False, before=None):
    before = before or {}
    changed = {k for k in settings if early or settings[k] != before.get(k)}
    if "timezone" in changed:
        with contextlib.suppress(FileNotFoundError):
            os.unlink("/etc/localtime")
        os.symlink(f"{ZONEINFO}/{settings['timezone']}", "/etc/localtime")
        with open("/etc/timezone", "w") as f:
            f.write(settings["timezone"] + "\n")
    if changed & {"country", "timezone"}:
        quiet("iw", "reg", "set", wifi_region(settings))      # a card that comes later: watch.py
    if "share" in changed:
        firewall(settings)
    if changed & {"brightness", "dim", "auto"}:
        set_brightness(level_now(settings))
    if "care" in changed and not early:
        set_charge(settings["care"])
    if "can" in changed and not early:
        quiet("systemctl", "stop", "aow-canserial@*.service")
        for p in glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"):     # each looks whether it is meant
            quiet("systemctl", "--no-block", "start", f"aow-canserial@{os.path.basename(p)}.service")
    if "volume" in changed and not early:
        set_volume(settings["volume"])
    if changed & {"rotate", "scale"}:
        with open(f"{RUN}/display.env", "w") as f:
            f.write(f"ROTATE={settings['rotate']}\nSCALE={settings['scale']}\n")
        if not early:
            # The page has to reach its last answer before the screen starts again.
            subprocess.Popen(["systemd-run", "--on-active=2", "systemctl", "restart", "aow-kiosk"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def save_settings(change):
    """Write what changed; the page's jobs and the machine's buttons both do. Returns the old and the new ones."""
    with open(f"{RUN}/settings.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = load_settings()
        new = clean_settings(change, old)
        write_json(SETTINGS, new)
    return old, new


def job_settings(req, report):
    if req.get("care") is True and not set_charge(True):
        set_charge(False)
        raise BadRequest("care")
    old, new = save_settings(req)
    apply_settings(new, before=old)
    return new


def job_pin(req, report):
    """A new PIN, or none any more. server.py has asked for the old one."""
    os.unlink(f"{SYSRUN}/req/pin.json")         # it has the PIN in it
    pin = req.get("pin")
    if not pin:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(PIN)
    elif isinstance(pin, str) and re.fullmatch(r"[0-9]{4,8}", pin):
        salt = secrets.token_hex(16)
        write_json(PIN, {"salt": salt, "hash": pin_hash(pin, salt)}, 0o640)
        os.chown(PIN, 0, grp.getgrnam("aowsys").gr_gid)     # few enough numbers to try them all: nobody else reads it
    else:
        raise BadRequest("bad-request")
    return {}


# ---------------------------------------------------------------- which program copy

# A folder below APPS: never one that leads out of it.
APP_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,59}")


def app_state():
    """Which program copies are in use. While a new system is tried they belong to the one before it: that brings
    its own program, and when it does not start, the way back leads to what ran before."""
    kinds = {"trial": bool, "tries": int}
    state = {k: v for k, v in read_json(f"{APPS}/state.json", {}).items() if type(v) is kinds.get(k, str)}
    return {} if state.get("slot") and state["slot"] != cmdline("aow.slot") else state


def keep_app_state(state):
    try:
        write_json(f"{APPS}/state.json", state)
        return True
    except OSError as e:
        print(f"which program is in use could not be saved: {e}", file=sys.stderr)
        return False


@contextlib.contextmanager
def locked(name):
    with open(f"{RUN}/{name}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def app_select():
    """Use the program update on /data. One that failed three starts in a row gives way to the one before it."""
    fell = {}
    with locked("apps"):
        chosen = select_app(fell)
    with open(f"{RUN}/app-dir", "w") as f:
        f.write(chosen)
    # What the page shows and compares with the newest release.
    image = read_json(f"{SHARE}/version.json", {})
    write_json(f"{RUN}/app.json", {**(read_json(f"{chosen}/aow-version.json", None)
                                      or {"version": image.get("version", ""), "program": image.get("program", "")}), **fell})


def select_app(fell):
    """fell: for the page, which one did not start, and whether that was just now."""
    chosen, state = "/opt/agopenweb", app_state()
    fresh = state.get("trial") and state.get("tries", 0) >= 3
    if fresh:
        state = {"failed": state.get("current"), **{k: v for k, v in (("current", state.get("previous")), ("slot", state.get("slot"))) if v}}
        keep_app_state(state)
    elif state.get("trial") and not keep_app_state({**state, "tries": state.get("tries", 0) + 1}):
        state = {"current": state.get("previous", "")}      # its starts can not be counted: it could fail for ever
    if state.get("failed"):
        fell["fell"] = {"version": state["failed"], "fresh": bool(fresh), "of": "app"}
    name = state.get("current", "")
    if APP_NAME.fullmatch(name) and os.access(f"{APPS}/{name}/AgOpenWeb.Desktop", os.X_OK):
        chosen = f"{APPS}/{name}"
    return chosen


# ---------------------------------------------------------------- start slots

def cmdline(key):
    m = re.search(rf"(?:^|\s){re.escape(key)}=(\S+)", open("/proc/cmdline").read())
    return m.group(1) if m else None


def own_disk():
    """(disk, {partition label: device}) of the running, installed system."""
    tree = lsblk()
    root = next((d for d in walk(tree) if d.get("partuuid") == cmdline("aow.root")), None)
    if not root:
        raise BadRequest("no-system-disk")
    disk = next(d for d in tree if d["path"] == parent_disk(root["path"], tree))
    return disk["path"], {c.get("partlabel"): c["path"] for c in disk.get("children", [])}


@contextlib.contextmanager
def mounted(dev, where, *opts):
    os.makedirs(where, exist_ok=True)
    run("mount", *opts, dev, where)
    try:
        yield where
    finally:
        quiet("sync", "-f", where)
        # Lazily when something still holds it, so the real error is the one that is reported.
        if not quiet("umount", where):
            quiet("umount", "-l", where)


def grubenv_read(path):
    try:
        lines = open(path, encoding="ascii", errors="replace").read().splitlines()[1:]
    except OSError:
        return {}
    return dict(ln.split("=", 1) for ln in lines if "=" in ln and not ln.startswith("#"))


def grubenv_write(path, env):
    """GRUB's own format: exactly 1024 bytes. In place, so GRUB's block list stays valid."""
    body = "# GRUB Environment Block\n" + "".join(f"{k}={v}\n" for k, v in env.items() if v != "")
    if len(body) > 1024:
        raise ValueError("grubenv too long")
    data = body.ljust(1024, "#").encode("ascii")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o644)
    os.write(fd, data)
    os.fsync(fd)
    os.close(fd)


@contextlib.contextmanager
def next_start():
    """What GRUB will start, for one at a time: the check of this start may run while an update ends."""
    with locked("next-start"):
        yield f"{RUN}/next-start"       # there when an update or the way back has already chosen another slot


def try_slot(slot, env):
    """Start this slot next, on trial. Until then this start says no more about which one it is."""
    with contextlib.suppress(OSError):          # when it fails again, that is news again
        os.unlink(f"{DATA}/system/fell.json")
    with next_start() as chosen:
        open(chosen, "w").close()
        grubenv_write(f"{ESP}/agopenos/grubenv", {**{k: v for k, v in env.items() if k not in ("aow_tried", "aow_again", "aow_starts", "aow_failed")}, "aow_slot": slot, "aow_trial": "1"})


def once_more(seen):
    """The map is there (seen), or the program answers and there is no monitor to show it. Switched off before its start is
    confirmed a new version would pass for one that does not start, and GRUB would go back at the next one: so it has one more
    try once its map was seen, but only one. One that is not new has all of its tries again."""
    with mounted(own_disk()[1]["AOW-ESP"], ESP), next_start() as chosen:
        env = grubenv_read(f"{ESP}/agopenos/grubenv")
        if seen and env.get("aow_trial") == env.get("aow_tried") == "1" and "aow_again" not in env and env.get("aow_slot", "A") == cmdline("aow.slot") \
                and not os.path.exists(chosen):
            grubenv_write(f"{ESP}/agopenos/grubenv", {**{k: v for k, v in env.items() if k != "aow_tried"}, "aow_again": "1"})
            print("the new version shows its map: it has one more try, should it be switched off now", flush=True)
        elif env.get("aow_starts") == "3" and env.get("aow_trial") != "1" and env.get("aow_slot", "A") == cmdline("aow.slot") and not os.path.exists(chosen):
            grubenv_write(f"{ESP}/agopenos/grubenv", {**env, "aow_starts": "1"})


def proven():
    """Before an update: it takes the place of the other system, or of the program there. While the running one is on trial,
    or was only chosen by hand for once, that other one is what a restart leads back to, and perhaps the only good one."""
    with mounted(own_disk()[1]["AOW-ESP"], ESP):
        for _ in range(60):     # a good start is confirmed within a minute
            env = grubenv_read(f"{ESP}/agopenos/grubenv")
            if os.path.exists(f"{RUN}/good-start") or env.get("aow_slot", "A") == cmdline("aow.slot") and env.get("aow_trial") != "1":       # GRUB leaves a 0
                return
            time.sleep(1)
    raise BadRequest("not-proven")


def health():
    """Good = the program answers and the page is alive for a while. Then the start is confirmed."""
    good, shown = 0, is_live()
    kept = shown
    for _ in range(100):
        time.sleep(3)
        ok = answers = False
        try:
            urlrequest.urlopen("http://127.0.0.1:5174/", timeout=2).read(64)
            answers = True
            ok = time.time() - os.path.getmtime(f"{SYSRUN}/page-alive") < 30
        except OSError:
            pass
        good = good + 1 if ok else 0
        if good and not shown or answers and not kept and not monitor():
            try:
                once_more(bool(good))
                shown, kept = bool(good), True
            except Exception as e:      # again at the next look; and the start can be confirmed all the same
                print(f"one more try: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        if good >= 6:
            break
    else:
        sys.exit("no good start within five minutes: not confirmed")
    settings = load_settings()
    set_volume(settings["volume"])
    if is_live():
        return
    if settings["care"]:
        with contextlib.suppress(OSError):
            set_charge(True)        # some machines forget it when their battery was empty
    # First the start, then the programs: with the power gone between them, the system of before still has its own.
    slot = cmdline("aow.slot")
    with mounted(own_disk()[1]["AOW-ESP"], ESP), next_start() as chosen:
        env = grubenv_read(f"{ESP}/agopenos/grubenv")
        want = {k: v for k, v in env.items() if k not in ("aow_trial", "aow_tried", "aow_again", "aow_starts")}
        if env.get("aow_slot", "A") != slot:        # chosen by hand out of the menu: it does start
            want.pop("aow_failed", None)
            if env.get("aow_starts") == "1":        # but that comes at the third start only: GRUB could not read the kernel of the other one
                want["aow_failed"] = "1"
        want["aow_slot"] = slot
        if want.get("aow_failed"):
            tell_fallen(slot)
        if want != env and not os.path.exists(chosen):
            grubenv_write(f"{ESP}/agopenos/grubenv", want)
    with locked("apps"):        # an update may be about to put its program there
        settle_apps()
    open(f"{RUN}/good-start", "w").close()
    print("start confirmed, slot", slot)


def tell_fallen(slot):
    """GRUB went back to this slot. For the page: which version did not start; by itself it says so only once."""
    version = str(read_json(f"{ESP}/agopenos/{'B' if slot == 'A' else 'A'}/version.json", {}).get("version") or "?")
    told = f"{DATA}/system/fell.json"
    write_json(f"{RUN}/fell.json", {"version": version, "fresh": read_json(told, None) != version, "of": "system"})
    with contextlib.suppress(OSError):
        write_json(told, version)


def settle_apps():
    """The start was good: the programs of the system before and those that are not used any more go."""
    state = app_state()
    if not state and read_json(f"{APPS}/state.json", {}):      # the new system is good: its own program from now on
        keep_app_state({})
    with open(f"{RUN}/app-dir", encoding="utf-8") as f:
        running = f.read()
    if state.get("trial") and running == f"{APPS}/{state.get('current')}":
        state = {k: state[k] for k in ("current", "previous", "slot") if state.get(k)}
        keep_app_state(state)
    # Copies that are not used any more. "new" belongs to an update that may be running.
    for name in os.listdir(APPS) if os.path.isdir(APPS) else ():
        if name not in (state.get("current"), state.get("previous"), "state.json", "new"):
            shutil.rmtree(f"{APPS}/{name}", ignore_errors=True)


# ---------------------------------------------------------------- signed payloads

class Payload:
    """A signed set of files: the installer stick's directory, or an update tar read in order."""

    def __init__(self, path):
        self.tar = None
        if os.path.isdir(path):
            self.dir = path
            raw, sig = (self._small(open(f"{path}/{n}", "rb")) for n in ("manifest.json", "manifest.sig"))
        else:
            self.tar = tarfile.open(path, "r|")
            try:
                raw, sig = self._next("manifest.json"), self._next("manifest.sig")
            except BaseException:
                self.close()
                raise
        try:
            self._verify(raw, sig)
            self.manifest = json.loads(raw)
        except BaseException:
            self.close()
            raise

    def close(self):
        """An open file would keep the stick from being unmounted."""
        if self.tar:
            self.tar.close()

    @staticmethod
    def _small(f):
        with f:
            data = f.read(65537)
        if len(data) > 65536:
            raise BadRequest("bad-update")
        return data

    def _next(self, name):
        member = self.tar.next()
        if member is None or member.name != name or not member.isreg():
            raise BadRequest("bad-update")
        return self._small(self.tar.extractfile(member))

    @staticmethod
    def _verify(raw, sig):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in (("m", raw), ("s", sig)):
                with open(f"{tmp}/{name}", "wb") as f:
                    f.write(data)
            r = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", f"{SHARE}/update.pub",
                                "-rawin", "-in", f"{tmp}/m", "-sigfile", f"{tmp}/s"], capture_output=True)
        if r.returncode:
            raise BadRequest("bad-signature")

    def files(self):
        """(name, size, sha256, stream) in the order of the manifest."""
        for item in self.manifest["files"]:
            if self.tar:
                member = self.tar.next()
                if member is None or member.name != item["name"] or not member.isreg():
                    raise BadRequest("bad-update")
                src = self.tar.extractfile(member)
            else:
                src = open(f"{self.dir}/{item['name']}", "rb")
            with src:
                yield item["name"], item["size"], item["sha256"], src


def copy_checked(src, size, sha, targets, progress=None):
    """Write src to every target, then read each back: what is on the disk is what was signed."""
    outs = [open(t, "r+b" if stat.S_ISBLK(os.stat(t).st_mode) else "wb") if os.path.exists(t)
            else open(t, "wb") for t in targets]
    digest, done = hashlib.sha256(), 0
    while True:
        try:
            chunk = src.read(4 * MIB)
        except OSError as e:
            print(e, file=sys.stderr)
            raise BadRequest("usb-error") from None     # it is the stick that can not be read, not our disk
        if not chunk:
            break
        digest.update(chunk)
        done += len(chunk)
        if done > size:
            break
        for o in outs:
            o.write(chunk)
        if progress:
            progress(0.7 * done / size)
    for o in outs:
        o.flush()
        os.fsync(o.fileno())
        # Out of the page cache, so the check below reads the disk itself.
        os.posix_fadvise(o.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        o.close()
    if done != size or digest.hexdigest() != sha:
        raise BadRequest("bad-update")
    for i, t in enumerate(targets):
        digest, left = hashlib.sha256(), size
        with open(t, "rb") as f:
            while left and (chunk := f.read(min(left, 4 * MIB))):
                digest.update(chunk)
                left -= len(chunk)
                if progress:
                    progress(0.7 + 0.3 * (i + 1 - left / size) / len(targets))
        if left or digest.hexdigest() != sha:
            raise BadRequest("write-error")


# ---------------------------------------------------------------- install and repair

def esp_files(esp, uuids):
    """Boot loader, both under its own name and as the fallback every firmware looks for."""
    src = f"{SHARE}/efi"
    for d in ("EFI/BOOT", "EFI/agopenos", "EFI/debian", "agopenos/A", "agopenos/B"):
        os.makedirs(f"{esp}/{d}", exist_ok=True)
    for name, dests in {
        "shimx64.efi": ("EFI/BOOT/BOOTX64.EFI", "EFI/agopenos/shimx64.efi"),
        "grubx64.efi": ("EFI/BOOT/grubx64.efi", "EFI/agopenos/grubx64.efi"),
        "mmx64.efi": ("EFI/BOOT/mmx64.efi", "EFI/agopenos/mmx64.efi"),
        "bootia32.efi": ("EFI/BOOT/BOOTIA32.EFI",),
    }.items():
        for d in dests:
            shutil.copyfile(f"{src}/{name}", f"{esp}/{d}")
    cfg = open(f"{SHARE}/grub-disk.cfg", encoding="utf-8").read()
    for key, value in uuids.items():
        cfg = cfg.replace(f"@{key}@", value)
    with open(f"{esp}/EFI/debian/grub.cfg", "w", encoding="utf-8") as f:
        f.write(cfg)


def job_install(req, report):
    mode, path = req.get("mode"), req.get("disk")
    if mode not in ("install", "repair"):
        raise BadRequest("bad-request")
    tree = lsblk()
    disk = next((d for d in tree if d["path"] == path and d["type"] == "disk"), None)
    if not disk or disk["ro"]:
        raise BadRequest("disk-gone")
    # What the person confirmed on the screen must still be what is at this name.
    if disk["size"] != req.get("size") or (disk["serial"] or "") != (req.get("serial") or ""):
        raise BadRequest("disk-gone")
    medium = open(f"{RUN}/medium-device").read().strip()
    stick = next((d for d in tree if d["path"] == parent_disk(medium, tree)), None)
    # Not knowing which disk is the stick is as good a reason to stop as knowing it is this one.
    if not stick or stick["type"] != "disk" or stick["path"] == path:
        raise BadRequest("disk-is-stick")
    if any(m for d in walk([disk]) for m in d["mountpoints"] or [] if m):
        raise BadRequest("disk-in-use")
    if disk["size"] < MIN_DISK:
        raise BadRequest("disk-small")

    report("prepare", 0)
    payload = Payload(f"{RUN}/medium/agopenos")
    if payload.manifest["type"] != "system":
        raise BadRequest("bad-update")

    if mode == "install":
        run("wipefs", "-a", path)
        table = "\n".join([
            "label: gpt",
            f"size={ESP_MIB}MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name=AOW-ESP",
            f"size={SLOT_MIB}MiB, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=AOW-A",
            f"size={SLOT_MIB}MiB, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=AOW-B",
            "type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=AOW-DATA", ""])
        run("sfdisk", "--wipe", "always", "--wipe-partitions", "always", path, input=table)
        quiet("udevadm", "settle", "--timeout=15")
        time.sleep(1)

    parts = {}
    for _ in range(20):
        disk = next((d for d in lsblk() if d["path"] == path), {})
        parts = {c.get("partlabel"): c for c in disk.get("children", [])}
        if all((parts.get(n) or {}).get("partuuid") for n in ("AOW-ESP", "AOW-A", "AOW-B", "AOW-DATA")):
            break
        time.sleep(0.5)
    else:
        print(f"partitions on {path}: {sorted(map(str, parts))}", file=sys.stderr)
        raise BadRequest("not-agopenos" if mode == "repair" else "write-error")

    dev, good = {n: p["path"] for n, p in parts.items()}, True
    if mode == "install":
        run("mkfs.ext4", "-q", "-F", "-m", "1", "-L", "AOW-DATA", dev["AOW-DATA"])
    else:
        good = data_checked(dev["AOW-DATA"])
    run("mkfs.vfat", "-F", "32", "-n", "AOW-ESP", dev["AOW-ESP"])

    with mounted(dev["AOW-ESP"], ESP):
        esp_files(ESP, {n: p["partuuid"] for n, p in
                        (("A", parts["AOW-A"]), ("B", parts["AOW-B"]), ("DATA", parts["AOW-DATA"]))})
        for name, size, sha, src in payload.files():
            if name == "rootfs.squashfs":
                if size > SLOT_MIB * MIB:
                    raise BadRequest("bad-update")
                # Both slots: there is a second copy to go back to from the first day.
                copy_checked(src, size, sha, [dev["AOW-A"], dev["AOW-B"]],
                             lambda f: report("copy", f))
            elif name in ("vmlinuz", "initrd.img"):
                copy_checked(src, size, sha, [f"{ESP}/agopenos/{s}/{name}" for s in "AB"])
        for s in "AB":
            write_json(f"{ESP}/agopenos/{s}/version.json", payload.manifest)
        grubenv_write(f"{ESP}/agopenos/grubenv", {"aow_slot": "A"})
    report("finish", 1)
    if mode == "install":
        with mounted(dev["AOW-DATA"], "/run/aow/newdata"):
            os.makedirs("/run/aow/newdata/system", exist_ok=True)
            write_json("/run/aow/newdata/system/settings.json", {**load_settings(), "guide": True})
    else:
        # The stick's system brings its own program: an older program update must not cover it.
        try:
            with mounted(dev["AOW-DATA"], "/run/aow/newdata"):
                for name in ("system/pin.json", "apps/state.json"):         # the way out for a forgotten PIN, too
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(f"/run/aow/newdata/{name}")
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"the data: {e}", file=sys.stderr)
            good = False
    # Without this entry the firmware still finds EFI/BOOT/BOOTX64.EFI.
    if os.path.isdir("/sys/firmware/efi/efivars"):
        quiet("mount", "-t", "efivarfs", "efivarfs", "/sys/firmware/efi/efivars")
        for line in (subprocess.run(["efibootmgr"], capture_output=True, text=True).stdout or "").splitlines():
            if m := re.match(r"Boot([0-9A-Fa-f]{4})\*? AgOpenOS\b", line):
                quiet("efibootmgr", "-q", "-b", m.group(1), "-B")
        quiet("efibootmgr", "-q", "-c", "-d", path, "-p", "1", "-L", "AgOpenOS",
              "-l", loader())
    run("sync")
    # Last: when the disk is closed after writing, the system reads its table again, and for a moment no partition is there.
    try:
        bios.write(path, f"{SHARE}/efi/bios-boot.img", f"{SHARE}/efi/bios-core.img")
    except (OSError, ValueError) as e:
        print(f"starts with UEFI only: {e}", file=sys.stderr)
        if not os.path.isdir("/sys/firmware/efi"):
            raise BadRequest("write-error") from None       # this machine could not start it
    quiet("udevadm", "settle", "--timeout=15")
    return {"data": good}


FIRMWARE = "/sys/firmware/efi"


def loader():
    """What the firmware starts. That of old Atom tablets takes programs of 32 bits only, whatever the processor is."""
    try:
        with open(f"{FIRMWARE}/fw_platform_size", encoding="ascii") as f:
            small = f.read().strip() == "32"
    except OSError:
        small = False
    return "\\EFI\\BOOT\\BOOTIA32.EFI" if small else "\\EFI\\agopenos\\shimx64.efi"


# ---------------------------------------------------------------- USB stick

def usb_partitions():
    """Mountable partitions on removable drives, never the system's own disk."""
    tree, out = lsblk(), []
    busy = set()
    for d in walk(tree):
        if any(m for m in d["mountpoints"] or [] if m) or d.get("partuuid") == (cmdline("aow.root") or "-"):
            busy.add(parent_disk(d["path"], tree))
    for disk in tree:
        if disk["path"] in busy or not (disk["tran"] == "usb" or disk["rm"] or disk["hotplug"]) or built_in(disk["path"], SYS_BLOCK):
            continue
        out += [{**p, "disk": disk["path"], "usb": disk["tran"] == "usb"} for p in walk([disk]) if p["fstype"] in ("vfat", "exfat", "ntfs", "ext4")]
    return out


def the_stick():
    """The partition that is meant by "the stick". With two of them nobody can tell, and a copy would go home on the other one."""
    parts = usb_partitions()
    if not parts:
        raise BadRequest("no-usb")
    # Rather a data stick than the small start partition of an installer, and a stick than a card that is always in.
    parts = [p for p in parts if p["label"] != STICK_LABEL] or parts
    parts = [p for p in parts if p.get("usb")] or parts
    if len({p.get("disk") for p in parts}) > 1:
        raise BadRequest("two-sticks")
    return max(parts, key=lambda p: p["size"])


@contextlib.contextmanager
def usb_mounted(write):
    part = the_stick()
    opts = "nosuid,nodev,noexec," + ("rw" if write else "ro")
    fs = {"ntfs": "ntfs3"}.get(part["fstype"], part["fstype"])
    if fs in ("vfat", "exfat"):
        opts += ",iocharset=utf8"
    def pulled():
        return not os.path.exists(part["path"])
    try:
        with mounted(part["path"], USB, "-t", fs, "-o", opts):
            yield USB
            if write and pulled():      # the kernel took the data, the stick may not have
                raise BadRequest("usb-error")
    except Exception as e:
        if not (pulled() or isinstance(e, subprocess.CalledProcessError)):
            raise
        print(getattr(e, "stderr", None) or repr(e), file=sys.stderr)
        raise BadRequest("usb-error") from None


def fail(error):
    raise error


def plain_files(top, moving=False):
    """Relative paths of regular files under top; links and devices are left out. moving: the program may be
    writing there, and it writes beside a file and renames, so what is gone meanwhile is no error. Anywhere
    else it is: half a field must not pass for a whole one."""
    for root, dirs, names in os.walk(top, followlinks=False, onerror=None if moving else fail):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
        for n in sorted(names):
            p = os.path.join(root, n)
            regular = False
            with still_there(p, moving):
                regular = stat.S_ISREG(os.lstat(p).st_mode)
            if regular:
                yield os.path.relpath(p, top)


@contextlib.contextmanager
def still_there(path, moving=True):
    """Leaves out what is done with a file that is gone meanwhile. That the other side is gone stays an error."""
    try:
        yield
    except FileNotFoundError:
        if not moving or os.path.lexists(path):
            raise


def copy_tree(src, dst, report=None, moving=False):
    names, count = list(plain_files(src, moving)), 0
    for i, rel in enumerate(names):
        to = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        with still_there(os.path.join(src, rel), moving):
            shutil.copyfile(os.path.join(src, rel), to, follow_symlinks=False)
            count += 1
        if report and i % 20 == 0:
            report("copy", i / len(names))
    return count


def field_names(top, wanted=None):
    """The fields in top/Fields. With wanted: only those of its names that are really there."""
    try:
        there = [n for n in sorted(os.listdir(f"{top}/Fields"), key=str.lower) if not n.startswith(".")
                 and not os.path.islink(f"{top}/Fields/{n}") and os.path.isdir(f"{top}/Fields/{n}")]
    except OSError:
        return []
    return there if wanted is None else [n for n in there if n in set(map(str, wanted))]


# Vehicles and tools of the program: one is <name>.json with the files that go with it (AgOpenWeb's
# VehicleProfileService and ProfileNames; its StickTransfer reads and writes the same shape on a stick).
PROFILES = {"vehicles": ("Vehicles", (".json", ".AutoSteer.json", ".RtkBridge.csv", ".Forward.csv")), "tools": ("Tools", (".json",))}
PROFILE_MAX = 8 << 20
NO_NAME = re.compile(r'[/\\:*?"<>|\x00-\x1f\x7f]|^[\s.]|[\s.]$|\.AutoSteer$|^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$', re.I)


def profile_bytes(path):
    """The file when it is one of ours: small enough, no link, and settings inside. Otherwise None."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return None
            data = f.read(PROFILE_MAX + 1)
        return data if len(data) <= PROFILE_MAX and isinstance(json.loads(data.decode("utf-8-sig")), dict) else None
    except (OSError, ValueError, RecursionError):
        return None


def profile_names(top, kind, wanted=None):
    """The vehicles or tools in top. With wanted: only those of its names that are really there."""
    folder = f"{top}/{PROFILES[kind][0]}"
    try:
        there = [n[:-5] for n in sorted(os.listdir(folder), key=str.lower) if n.lower().endswith(".json")]
    except OSError:
        return []
    return [n for n in there if len(n) <= 64 and not NO_NAME.search(n) and (wanted is None or n in set(map(str, wanted)))
            and profile_bytes(f"{folder}/{n}.json") is not None]


def profile_files(top, kind, name):
    """(ending, path) of each file of one vehicle or tool, its own .json last."""
    folder, endings = PROFILES[kind]
    paths = [(e, f"{top}/{folder}/{name}{e}") for e in reversed(endings)]
    return [(e, p) for e, p in paths if os.path.isfile(p) and not os.path.islink(p) and os.path.getsize(p) <= PROFILE_MAX]


def describe_profiles(top, kind):
    """For the page; same: a vehicle or tool with this name and these settings is here already."""
    out = []
    for n in profile_names(top, kind):
        files = [os.lstat(p) for _, p in profile_files(top, kind, n)]
        out.append({"name": n, "size": sum(s.st_size for s in files), "time": int(files[-1].st_mtime),
                    "same": top != APP_DATA and profile_place(top, kind, n) is None})
    return out


def profile_place(top, kind, name):
    """The name it gets here: its own, or "name (2)" beside another one. None when the same is here already."""
    # The steering tuned on the other tractor counts too; what was learnt (.csv) changes with every drive.
    folder, data = f"{APP_DATA}/{PROFILES[kind][0]}", {e: profile_bytes(p) for e, p in profile_files(top, kind, name) if e.endswith(".json")}
    try:
        here = {n.lower(): n for n in os.listdir(folder)}
    except OSError:
        return name
    for i in range(1, 1000):
        tail = f" ({i})" if i > 1 else ""
        full = name[:64 - len(tail)].rstrip(" .") + tail if tail else name
        old = here.get(f"{full}.json".lower())
        if old is None:
            return full
        if all(profile_bytes(f"{folder}/{old[:-5]}{e}") == d for e, d in data.items()):
            return None
    return None


def bring_in_profile(top, kind, name):
    """One vehicle or tool, whole or not at all: without its own .json, what goes with it is nothing the program shows."""
    to = profile_place(top, kind, name)
    if to is None:
        return False
    folder, endings = PROFILES[kind]
    os.makedirs(f"{APP_DATA}/{folder}", exist_ok=True)
    # Left by a deleted one of this name. The program reads a .bak when the file itself is missing: that
    # would be another tractor's steering.
    for e in (*endings[1:], *(f"{e}.bak" for e in endings)):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(f"{APP_DATA}/{folder}/{to}{e}")
    return all([bring_in(p, f"{APP_DATA}/{folder}/{to}{e}") for e, p in profile_files(top, kind, name)])


def describe(path, name):
    """Size and age of one file or directory for the page."""
    files = []
    for f in plain_files(path, True) if os.path.isdir(path) else [""]:
        with still_there(one := f"{path}/{f}" if f else path):
            files.append(os.lstat(one))
    return {"name": name, "size": sum(s.st_size for s in files), "time": int(max((s.st_mtime for s in files), default=0))}


def map_files(usb):
    """What the program can make a field of: KML files, and directories with an ISO-XML TASKDATA.XML."""
    out = []
    for top in [usb] + [f"{usb}/{n}" for n in sorted(os.listdir(usb)) if not n.startswith((".", "$"))]:
        if os.path.islink(top) or not os.path.isdir(top) or top == f"{usb}/AgOpenOS":
            continue
        with contextlib.suppress(OSError):
            names = sorted(os.listdir(top))
            if top != usb and any(n.lower() == "taskdata.xml" for n in names):
                out.append(top)
                continue
            out += [f"{top}/{n}" for n in names if n.lower().endswith((".kml", ".kmz")) and not n.startswith(".")
                    and not os.path.islink(f"{top}/{n}") and os.path.isfile(f"{top}/{n}")]
    return [os.path.relpath(p, usb) for p in out[:300]]


def job_fields_list(req, report):
    if req.get("backups"):      # only what a full backup can be brought back from
        with usb_mounted(False) as usb:
            return {"backups": [{"from": os.path.relpath(e, usb).replace(os.sep, "/"), "of": whose(e)} for e in find_exports(usb)
                                if os.path.basename(e).startswith("backup_")]}
    out = {"here": [describe(f"{APP_DATA}/Fields/{n}", n) for n in field_names(APP_DATA)],
           **{k: describe_profiles(APP_DATA, k) for k in PROFILES}}
    if req.get("kept"):
        out["kept"] = [{"from": n, "fields": [describe(f"{KEPT}/{n}/Fields/{f}", f) for f in field_names(f"{KEPT}/{n}")]}
                       for n in kept_copies()]
    if req.get("usb"):
        with usb_mounted(False) as usb:
            out["stick"] = [{"from": os.path.relpath(e, usb), "of": whose(e), "fields": [describe(f"{e}/Fields/{n}", n) for n in field_names(e)],
                             **{k: describe_profiles(e, k) for k in PROFILES}}
                            for e in find_exports(usb)]
            out["files"] = [describe(f"{usb}/{f}", f) for f in map_files(usb)]
    return out


def as_program(what, spec):
    """Runs a part of this file as the program's own user, so nothing outside its data can be changed."""
    r = subprocess.run([sys.executable, os.path.abspath(__file__), what, "-"], input=json.dumps(spec),
                       user="agopenweb", group="agopenweb", extra_groups=[], capture_output=True, text=True, umask=0o022)
    if r.returncode:
        print(r.stderr, file=sys.stderr)
        raise BadRequest("disk-full" if "Errno 28" in r.stderr else "usb-error" if what.startswith("import") else "internal")
    return json.loads(r.stdout)


# Fields that can be brought back: deleted_<time>/Fields/<name> and auto_<time>/Fields/<name>.
KEPT = f"{os.path.dirname(APP_DATA)}/kept"
KEEP = {"deleted": 20, "auto": 5}
ROOM = 1_500_000_000        # the copies must never be what fills the storage
FULL = 500_000_000          # as in server.py: from here on the page says that the storage is nearly full. Till then a deleted field can be brought back


def kept_copies():
    """Newest first. A clock that ran ahead for a while has left dates that are still to come: those are older than today's."""
    now = time.strftime("%Y-%m-%d_%H-%M-%S")
    names = os.listdir(KEPT) if os.path.isdir(KEPT) else []
    return sorted((n for n in names if re.fullmatch(r"(deleted|auto)_[0-9]{4}(-[0-9]{2}){2}_[0-9]{2}(-[0-9]{2}){2}", n)
                   and not os.path.islink(f"{KEPT}/{n}")), key=lambda n: ((at := n.split("_", 1)[1]) <= now, at), reverse=True)


@contextlib.contextmanager
def kept_locked():
    os.makedirs(KEPT, exist_ok=True)
    fd = os.open(KEPT, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def new_kept(kind):
    while True:
        path = f"{KEPT}/{kind}_{time.strftime('%Y-%m-%d_%H-%M-%S')}"
        if not os.path.lexists(path):
            return path
        time.sleep(0.2)


def prune_kept():
    """By number, not by age: the clock of a cheap tablet can be wrong."""
    for n in os.listdir(KEPT):
        if n.startswith("."):
            shutil.rmtree(f"{KEPT}/{n}", ignore_errors=True)      # left over from a power cut
    for kind, most in KEEP.items():
        for n in [n for n in kept_copies() if n.startswith(kind)][most:]:
            shutil.rmtree(f"{KEPT}/{n}", ignore_errors=True)
    for n in reversed(kept_copies()):
        if shutil.disk_usage(KEPT).free < (ROOM if n.startswith("auto") else FULL):
            shutil.rmtree(f"{KEPT}/{n}", ignore_errors=True)


def delete_as_program(names):
    names = field_names(APP_DATA, names)
    if names:
        with kept_locked():
            to = new_kept("deleted")
            os.makedirs(f"{to}/Fields")
            for name in names:
                os.rename(f"{APP_DATA}/Fields/{name}", f"{to}/Fields/{name}")
            prune_kept()
    print(json.dumps({"deleted": len(names)}))


def keep_as_program():
    """A copy of all fields when something has changed, at most one a day. What is the same as in the last
    copy is linked to it and takes no room. The program never writes into the copies."""
    prune_kept()
    last = next((n for n in kept_copies() if n.startswith("auto")), "")
    if last.startswith(time.strftime("auto_%Y-%m-%d")) or not field_names(APP_DATA):
        return
    here = {}
    for f in [f"{n}/{f}" for n in field_names(APP_DATA) for f in plain_files(f"{APP_DATA}/Fields/{n}", True)]:
        with still_there(f"{APP_DATA}/Fields/{f}"):
            here[f] = os.lstat(f"{APP_DATA}/Fields/{f}")
    old = {f: os.lstat(f"{KEPT}/{last}/Fields/{f}") for f in plain_files(f"{KEPT}/{last}/Fields")} if last else {}
    same = {f for f, s in here.items() if f in old and (s.st_size, s.st_mtime_ns) == (old[f].st_size, old[f].st_mtime_ns)}
    if len(same) == len(here) == len(old):
        return
    if shutil.disk_usage(KEPT).free - sum(s.st_size for f, s in here.items() if f not in same) < ROOM:
        print("no room for a copy of the fields")
        return
    part = f"{KEPT}/.part"
    for f in here:
        to = f"{part}/Fields/{f}"
        os.makedirs(os.path.dirname(to), exist_ok=True)
        if f in same:
            os.link(f"{KEPT}/{last}/Fields/{f}", to)
        else:
            with still_there(f"{APP_DATA}/Fields/{f}"):
                shutil.copy2(f"{APP_DATA}/Fields/{f}", to, follow_symlinks=False)
    os.sync()
    os.rename(part, new_kept("auto"))
    prune_kept()
    print(f"a copy of the fields: {len(here)} files, {len(here) - len(same)} new")


def job_fields_delete(req, report):
    return as_program("delete-as-program", {"names": req.get("names") or []})


def job_fields_restore(req, report):
    there = kept_copies()
    parts = [{"src": f"{KEPT}/{p['from']}", "names": p.get("names") or []} for p in req.get("parts") or [] if p.get("from") in there]
    if not parts:
        raise BadRequest("bad-request")
    return as_program("import-as-program", {"parts": parts})


def in_steps(what, spec, report, stop=None):
    """As as_program(), for work that takes long: it tells how far it is, one JSON line at a time."""
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), what, "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         user="agopenweb", group="agopenweb", extra_groups=[], umask=0o022)
    try:
        p.stdin.write(json.dumps(spec).encode())
        p.stdin.close()
        buf, last = b"", {}
        while True:
            if stop and os.path.exists(stop):
                raise BadRequest("stopped")
            if not select.select([p.stdout], [], [], 0.5)[0]:
                continue
            got = os.read(p.stdout.fileno(), 65536)
            if not got:
                break
            *lines, buf = (buf + got).split(b"\n")
            for line in lines:
                last = json.loads(line)
                if "step" in last:
                    report(last["step"], last["part"])
        if p.wait() or "step" in last or not last:
            raise RuntimeError(f"{what} ended with {p.returncode}")
        if "error" in last:
            raise BadRequest(last["error"])
        return last
    finally:
        p.terminate()       # it tidies up after itself
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def tell(line):
    print(json.dumps(line), flush=True)


def told_steps():
    last = [0]

    def report(step, part):
        if time.monotonic() - last[0] > 0.3:
            last[0] = time.monotonic()
            tell({"step": step, "part": part})
    return report


def valid_code(req):
    code = str(req.get("code", ""))
    if not re.fullmatch(r"[0-9]{8}", code):
        raise BadRequest("share-none")
    return code


def job_fields_send(req, report):
    names = field_names(APP_DATA, req.get("names") or [])
    if not names:
        raise BadRequest("bad-request")
    here = [a["local"] for card in json.loads(run("ip", "-j", "-4", "addr", "show", "up", "scope", "global")) for a in card["addr_info"]]
    if not here:
        raise BadRequest("share-none")
    return in_steps("send-as-program", {"code": valid_code(req), "names": names, "here": here}, report)


def send_as_program(spec):
    files = [(f"{n}/{f}", f"{APP_DATA}/Fields/{n}/{f}") for n in field_names(APP_DATA, spec["names"]) for f in plain_files(f"{APP_DATA}/Fields/{n}", True)]
    try:
        tell(share.send(spec["code"], share.around(spec["here"]), files, told_steps()))
    except share.ShareError as e:
        print(f"{e}: {e.__cause__!r}", file=sys.stderr)
        tell({"error": str(e)})


def job_fields_receive(req, report):
    """Listens until the fields are here, the time is over or the page's service puts a stop file."""
    stop = f"{SYSRUN}/receive-stop"
    code = valid_code(req)
    open(f"{RUN}/receiving", "w").close()       # whatever else writes the firewall meanwhile keeps the door open
    try:
        firewall(load_settings())
        return in_steps("receive-as-program", {"code": code}, report, stop)
    finally:
        os.unlink(f"{RUN}/receiving")
        firewall(load_settings())


def receive_as_program(spec):
    """What comes is put aside first and becomes a field only when all of it is here."""
    aside = f"{os.path.dirname(APP_DATA)}/incoming"
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))       # called off: what is below as "finally" still runs
    shutil.rmtree(aside, ignore_errors=True)
    try:
        os.makedirs(aside)
        room = (shutil.disk_usage(aside).free - ROOM) // 2      # it is there twice for a moment
        with socket.create_server(("", share.PORT)) as listener:
            tls = share.receive(spec["code"], aside, room, listener, told_steps())
        try:
            added, kept = import_as_program(aside, False)
        except OSError as e:
            share.finish(tls, {"error": "disk-full" if e.errno == 28 else "internal"})
            raise share.ShareError("disk-full" if e.errno == 28 else "internal") from e
        os.sync()
        share.finish(tls, {"added": added, "kept": kept})
        tell({"added": added, "kept": kept})
    except share.ShareError as e:
        print(f"{e}: {e.__cause__!r}", file=sys.stderr)
        tell({"error": str(e)})
    finally:
        shutil.rmtree(aside, ignore_errors=True)


# What a full backup takes along of the system itself. Not what belongs to this very screen, nothing that
# opens the machine to others, and no WiFi passwords: a stick gets lost.
CARRIED = ("language", "timezone", "country", "volume", "poweroff", "stick", "look")


def machine_id():
    try:
        with open("/etc/machine-id", encoding="ascii") as f:
            return re.sub("[^0-9a-f]", "", f.read())
    except (OSError, ValueError):
        return ""


def own_name():
    """What this machine is called on a stick: the name it was given for working together, else what its maker calls it."""
    with contextlib.suppress(AttributeError):
        if name := str(read_json(f"{os.path.dirname(APP_DATA)}/together/machines.json", {}).get("name") or ""):
            return name
    names = []
    for key in ("sys_vendor", "product_name"):
        with contextlib.suppress(OSError), open(f"/sys/class/dmi/id/{key}", encoding="utf-8", errors="replace") as f:
            names.append(f.read().strip())
    return " ".join(n for n in names if n and "filled" not in n.lower())[:60]


def signature():
    return {"machine": machine_id()[:8], "name": own_name()}


def whose(folder):
    """The name of the machine that made an export, or nothing: this one, or it does not say."""
    made = read_json(f"{folder}/export.json", {})
    if not isinstance(made, dict) or not made.get("machine") or made["machine"] == machine_id()[:8]:
        return ""
    return str(made.get("name") or made["machine"])[:60]


def own_auto():
    """The folder of the copies this machine makes by itself: each its own, or two tractors would mix their fields on one stick."""
    return f"auto_{machine_id()[:8]}".rstrip("_")


def carried_out():
    rows = run("nmcli", "-g", "ipv4.method,ipv4.addresses,ipv4.gateway", "connection", "show", "modules", check=False).splitlines()
    method, address, gateway = (rows + ["", "", ""])[:3]
    addr, _, prefix = address.partition("/")
    settings = load_settings()
    return {"settings": {k: settings[k] for k in CARRIED},
            "wired": {"mode": "static", "address": addr, "prefix": prefix, "gateway": gateway} if method == "manual" else {"mode": "auto"}}


def carried_in(backup, report):
    """From a stick, so nothing in it is trusted: each value is checked as if it came from the page."""
    try:
        fd = os.open(f"{backup}/export.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            found = json.loads(f.read(65536))["system"]
        settings, wired = found["settings"], found["wired"]
        job_settings({k: settings[k] for k in CARRIED if k in settings}, report)
        way = valid_wired(wired)
        if wired != carried_out()["wired"]:
            quiet(*wired_command(*way))
            quiet("nmcli", "--wait", "15", "connection", "up", "modules")      # fails without a cable: used when there is one
    except (OSError, ValueError, KeyError, TypeError, AttributeError, BadRequest) as e:
        print(f"no system settings in this backup: {type(e).__name__} {e}", file=sys.stderr)       # one of an older version


def job_usb_export(req, report):
    full = req.get("what") == "full"
    # All fields; all vehicles and tools; or the chosen ones of each.
    chosen, machines = any(req.get(k) is not None for k in ("names", *PROFILES)), req.get("what") == "machines"
    names = None if full or not chosen and not machines else field_names(APP_DATA, req.get("names") or [])
    profiles = [] if full else [(k, n) for k in PROFILES for n in profile_names(APP_DATA, k, None if machines else req.get(k) or [])]
    if names == [] and not profiles:
        raise BadRequest("bad-request")
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    with usb_mounted(True) as usb:
        dst = f"{usb}/AgOpenOS/{'backup' if full else 'fields'}_{stamp}"
        src = APP_DATA if full else f"{APP_DATA}/Fields"
        os.makedirs(f"{dst}/Fields", exist_ok=True)
        try:
            if names is None:
                count = copy_tree(src, dst if full else f"{dst}/Fields", report, moving=True)
            else:
                count = 0
                for i, n in enumerate(names):
                    report("copy", i / len(names))
                    count += copy_tree(f"{src}/{n}", f"{dst}/Fields/{n}", moving=True)
            for kind, n in profiles:
                folder = f"{dst}/{PROFILES[kind][0]}"
                os.makedirs(folder, exist_ok=True)
                for e, p in profile_files(APP_DATA, kind, n):
                    shutil.copyfile(p, f"{folder}/{n}{e}", follow_symlinks=False)
                    count += 1
            run("sync", "-f", usb)      # export.json says that the copy is whole, so it comes last
            write_json(f"{dst}/export.json", {"type": "backup" if full else "fields", "files": count, **signature(),
                                                 **({"system": carried_out()} if full else {})})
        except OSError as e:
            print(e, file=sys.stderr)
            shutil.rmtree(dst, ignore_errors=True)      # half a copy only takes the room
            raise BadRequest("usb-full" if e.errno == 28 else "usb-error") from None
        run("sync", "-f", usb)
    return {"files": count, "folder": os.path.basename(dst)}


def refresh_file(one, to):
    a = os.lstat(one)
    with contextlib.suppress(FileNotFoundError):
        b = os.lstat(to)
        if stat.S_ISREG(b.st_mode) and a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) <= 2:     # FAT counts in 2 s
            return False
    part = f"{os.path.dirname(to)}/.aow-part"
    shutil.copyfile(one, part, follow_symlinks=False)
    os.utime(part, (a.st_mtime, a.st_mtime))
    os.replace(part, to)
    return True


def refresh_copy(src, dst, report=None):
    """Copies what is new or changed, each file whole or not at all. What was deleted here stays there."""
    names, new = list(plain_files(src, True)), 0
    for i, rel in enumerate(names):
        os.makedirs(os.path.dirname(f"{dst}/{rel}"), exist_ok=True)
        done = False
        with still_there(f"{src}/{rel}"):
            done = refresh_file(f"{src}/{rel}", f"{dst}/{rel}")
        new += done
        if done and report:
            report("copy", i / len(names))
    return new


def all_here(export):
    """Whether each file of an export is here, too. By the names of fields and vehicles alone another machine's steering would be left
    beside our vehicle of the same name."""
    return all(rel == "export.json" or os.path.isfile(f"{APP_DATA}/{rel}") for rel in plain_files(export))


def job_usb_keep(req, report):
    """The page's service asks for it when a stick is plugged in, and then every hour."""
    if all(p["label"] == STICK_LABEL for p in usb_partitions()):
        raise BadRequest("no-usb")      # the installer stick is not for this
    with usb_mounted(True) as usb:
        dst, before = f"{usb}/AgOpenOS/{own_auto()}", f"{usb}/AgOpenOS/auto"
        try:
            # One folder for all machines, until 26.12.29. With something in it that is not here it can be another one's: it stays.
            if os.path.isdir(before) and not os.path.lexists(dst) and all_here(before):
                os.rename(before, dst)
            os.makedirs(f"{dst}/Fields", exist_ok=True)
            new = sum(refresh_copy(f"{APP_DATA}/Fields/{n}", f"{dst}/Fields/{n}", report) for n in field_names(APP_DATA))
            for kind, (folder, _) in PROFILES.items():
                for n in profile_names(APP_DATA, kind):
                    os.makedirs(f"{dst}/{folder}", exist_ok=True)
                    new += sum(refresh_file(p, f"{dst}/{folder}/{n}{e}") for e, p in profile_files(APP_DATA, kind, n))
            write_json(f"{dst}/export.json", {"type": "fields", **signature()})
        except OSError as e:
            print(e, file=sys.stderr)
            raise BadRequest("usb-full" if e.errno == 28 else "usb-error") from None
        run("sync", "-f", usb)
    return {"files": new, "time": int(time.time())}


def find_exports(usb):
    """Newest first: our own exports and those of AgOpenWeb on another system, then a plain folder of
    fields, vehicles or tools (also AgOpenGPS's own fields)."""
    out = []
    base = f"{usb}/AgOpenOS"
    if os.path.isdir(base):
        def stamp(n):
            return time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(os.path.getmtime(f"{base}/{n}/export.json"))) \
                if n.startswith("auto") else n.split("_", 1)[1]
        ours = [n for n in os.listdir(base) if re.fullmatch(r"(backup|fields)_[0-9_-]+|auto(_[0-9a-f]{8})?", n)
                and os.path.isfile(f"{base}/{n}/export.json")]
        out = [(stamp(n), f"{base}/{n}") for n in ours]
    if os.path.isdir(f"{usb}/AgOpenWeb"):
        out += [(n[7:], f"{usb}/AgOpenWeb/{n}") for n in os.listdir(f"{usb}/AgOpenWeb") if re.fullmatch(r"export_[0-9_-]+", n)
                and os.path.isdir(f"{usb}/AgOpenWeb/{n}")]
    return [e for _, e in sorted(out, reverse=True)] + [f"{usb}/{n}" for n in ("", "AgOpenGPS", "AgOpenWeb") if os.path.isdir(f"{usb}/{n}/Fields")
                                                       or any(profile_names(f"{usb}/{n}", k) for k in PROFILES)]


def bring_in(one, to):
    """Copies one directory or file to a place where nothing is yet: whole, or not at all."""
    if os.path.lexists(to):
        return False        # what is already here is never overwritten
    os.makedirs(os.path.dirname(to), exist_ok=True)
    part = f"{os.path.dirname(to)}/.import-{os.getpid()}"
    shutil.rmtree(part, ignore_errors=True)
    try:
        if os.path.isdir(one):
            copy_tree(one, part)
            os.makedirs(part, exist_ok=True)
        else:
            shutil.copyfile(one, part, follow_symlinks=False)
        run("sync", "-f", part)     # a power cut after the rename would leave a field with empty files
        os.rename(part, to)
    except (OSError, subprocess.CalledProcessError):
        shutil.rmtree(part, ignore_errors=True)
        with contextlib.suppress(OSError):
            os.unlink(part)
        raise
    return True


def restoring():
    """Where the settings of a full backup wait until all of them are here. Beside the program's data: no copy takes it along."""
    return f"{os.path.dirname(APP_DATA)}/restore"


def settings_in():
    """Puts the settings of a full backup in place of those that are here. Once begun it is done to the end, if need be at the next
    start: a vehicle of one machine with the steering of another would drive wrong."""
    aside = restoring()
    # Of a vehicle that is brought back nothing of ours may stay: not its steering, nor a .bak, which the program reads when the file
    # itself is missing. After that its own .json goes first: while that one is still here, nothing of the vehicle was brought yet.
    for kind, (folder, endings) in PROFILES.items():
        for n in profile_names(aside, kind):
            for e in (*endings[1:], *(f"{e}.bak" for e in endings)):
                if not os.path.lexists(f"{aside}/{folder}/{n}{e}"):
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(f"{APP_DATA}/{folder}/{n}{e}")
            os.makedirs(f"{APP_DATA}/{folder}", exist_ok=True)
            os.replace(f"{aside}/{folder}/{n}.json", f"{APP_DATA}/{folder}/{n}.json")
    for rel in list(plain_files(aside)):
        os.makedirs(os.path.dirname(f"{APP_DATA}/{rel}"), exist_ok=True)
        os.replace(f"{aside}/{rel}", f"{APP_DATA}/{rel}")
    os.sync()
    shutil.rmtree(aside)


def finish_restore():
    """At the start, before the program: the power went while settings were being brought back."""
    if os.path.isdir(restoring()):
        as_program("settings-as-program", {})
    shutil.rmtree(f"{restoring()}.part", ignore_errors=True)        # not all of them were here yet


def import_as_program(src, full, names=None):
    """Runs as the program's own user. Returns how many fields are new and how many were already here."""
    os.makedirs(f"{APP_DATA}/Fields", exist_ok=True)
    aside, settings = f"{restoring()}.part", 0
    if full:
        shutil.rmtree(aside, ignore_errors=True)
        if os.path.isdir(restoring()):      # an earlier one was broken off half way: this one can be, too, before it changes anything
            settings_in()
    try:
        # The settings replace what is here. So first all of them are read: a stick can fail half way.
        for rel in plain_files(src) if full else ():
            if rel.split(os.sep)[0] != "Fields" and rel != "export.json":
                os.makedirs(os.path.dirname(f"{aside}/{rel}"), exist_ok=True)
                shutil.copyfile(f"{src}/{rel}", f"{aside}/{rel}", follow_symlinks=False)
                settings += 1
        done = [bring_in(f"{src}/Fields/{n}", f"{APP_DATA}/Fields/{n}") for n in field_names(src, names)]
        if settings:
            for rel in list(plain_files(aside)):        # a full storage has to show before anything is changed
                os.makedirs(os.path.dirname(f"{APP_DATA}/{rel}"), exist_ok=True)
            os.sync()
            os.rename(aside, restoring())
            settings_in()
    finally:
        shutil.rmtree(aside, ignore_errors=True)
    return done.count(True), done.count(False)


def import_all_as_program(spec):
    done = [import_as_program(p["src"], p.get("full"), p.get("names")) for p in spec["parts"]]
    for p in spec["parts"]:
        new = [bring_in_profile(p["src"], k, n) for k in PROFILES if p.get(k) for n in profile_names(p["src"], k, None if p[k] is True else p[k])]
        done.append((new.count(True), new.count(False)))
    files = [bring_in(f, f"{APP_DATA}/Import/{os.path.basename(f)}") for f in spec.get("files", [])]
    os.sync()       # before anybody is told that it is here
    print(json.dumps({"added": sum(d[0] for d in done) + files.count(True), "kept": sum(d[1] for d in done) + files.count(False)}))


def newest(found):
    """What is meant when nothing was chosen: the newest export. Is that a copy some machine made by itself, then those of all
    the other machines; a field that is here already stays as it is. What this machine copied by itself comes last: it does
    so a few seconds after the stick was plugged in, and nobody wants that back. Only beside the one folder for all machines of
    before 26.12.29 it counts, too: that one can have been its own."""
    def auto(e):
        return os.path.basename(e).startswith("auto")
    others = [e for e in found if os.path.basename(e) != own_auto()]
    if not others:
        return found[:1]
    if not auto(others[0]):
        return others[:1]
    return [e for e in found if auto(e)] if any(os.path.basename(e) == "auto" for e in others) else [e for e in others if auto(e)]


def job_usb_import(req, report):
    full = req.get("what") == "full"
    with usb_mounted(False) as usb:
        found = [e for e in find_exports(usb) if not full or os.path.basename(e).startswith("backup_")]
        if full and req.get("from") is not None:
            found = [e for e in found if os.path.relpath(e, usb).replace(os.sep, "/") == req["from"]]
        if req.get("what") == "machines":       # the newest that holds some: the very newest can be one of fields alone, and the other way round
            spec = {"parts": [{"src": e, "names": [], **dict.fromkeys(PROFILES, True)} for e in newest([e for e in found if any(profile_names(e, k) for k in PROFILES)])]}
        else:
            spec = {"parts": [{"src": e, "full": full} for e in (found[:1] if full else newest([e for e in found if field_names(e)]))]}
        if req.get("what") == "chosen":
            # Only names that are really on the stick count: a request can not point anywhere else.
            chosen = {str(p.get("from")): {k: p.get(k) or [] for k in ("names", *PROFILES)} for p in req.get("parts") or []}
            offered = {os.path.relpath(e, usb): e for e in found}
            spec = {"parts": [{"src": offered[k], **n} for k, n in chosen.items() if k in offered],
                    "files": [f"{usb}/{f}" for f in map_files(usb) if f in (req.get("files") or [])]}
        if not spec["parts"] and not spec.get("files"):
            raise BadRequest("nothing-to-import")
        report("copy", 0)
        if full:
            run("systemctl", "stop", "agopenweb.service")
        try:
            done = as_program("import-as-program", spec)
            if full:
                carried_in(found[0], report)
            return done
        finally:
            if full:
                run("systemctl", "start", "--no-block", "agopenweb.service")


def job_usb_logs(req, report):
    try:
        return save_logs()
    except OSError as e:
        print(e, file=sys.stderr)
        raise BadRequest("usb-full" if e.errno == 28 else "usb-error") from None


# How long this machine took to start, and with what.
START_TIMES = (["systemd-analyze", "time"], ["systemd-analyze", "--no-pager", "blame"],
               ["systemd-analyze", "--no-pager", "critical-chain", "aow-kiosk.service", "agopenweb.service"])


def save_logs():
    with usb_mounted(True) as usb:
        os.makedirs(f"{usb}/AgOpenOS", exist_ok=True)
        name = f"AgOpenOS/logs_{time.strftime('%Y-%m-%d_%H-%M-%S')}.txt"
        with open(f"{usb}/{name}", "w", encoding="utf-8") as f:
            f.write(json.dumps(read_json(f"{SHARE}/version.json"), indent=1) + "\n\n")
            try:
                f.write(faults.as_text(faults.gather()))
            except Exception as e:      # the log itself matters more than its summary
                f.write(f"no summary: {type(e).__name__}: {e}\n")
            f.flush()
            for cmd in (["lspci", "-nnk"], ["lsusb"], ["lsblk", "-o", "NAME,SIZE,MODEL,PARTLABEL,FSTYPE"],
                        ["nmcli", "device"], ["cat", "/proc/bus/input/devices"], ["cat", f"{RUN}/fsck.log"], *START_TIMES,
                        ["journalctl", "--no-pager", "-o", "short-iso", "-n", "20000"]):
                f.write(f"\n===== {' '.join(cmd)}\n")
                f.flush()
                subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)
    return {"folder": name}


def usb_file(name, write):
    """A new file in AgOpenOS on the stick. write(file) fills it; half a one does not stay."""
    with usb_mounted(True) as usb:
        path = f"{usb}/AgOpenOS/{name}"
        try:
            os.makedirs(f"{usb}/AgOpenOS", exist_ok=True)
            try:
                with open(path, "w+b") as f:
                    write(f)
                    f.flush()
                    os.fsync(f.fileno())
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(path)
                raise
        except OSError as e:
            print(e, file=sys.stderr)
            raise BadRequest("usb-full" if e.errno == 28 else "usb-error") from None
    return {"folder": f"AgOpenOS/{name}"}


def job_usb_record(req, report):
    """Everything that helps to find a fault, of the last days, as one file."""
    days = req.get("days")
    if days not in (1, 3, 30):
        raise BadRequest("bad-request")
    since = time.time() - days * 86400

    def output(z, name, *cmds):
        with z.open(name, "w", force_zip64=True) as to:
            for cmd in cmds:
                if len(cmds) > 1:
                    to.write(f"\n===== {' '.join(cmd)}\n".encode())
                with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as p:
                    shutil.copyfileobj(p.stdout, to)

    def write(f):
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("README.txt", records.ABOUT)
            z.writestr("version.json", json.dumps(read_json(f"{SHARE}/version.json"), indent=1))
            z.writestr("settings/system.json", json.dumps(load_settings(), indent=1))
            try:
                z.writestr("faults.txt", faults.as_text(faults.gather()))
            except Exception as e:      # the rest matters more than its summary
                z.writestr("faults.txt", f"no summary: {type(e).__name__}: {e}\n")
            output(z, "machine.txt", ["uname", "-a"], ["lspci", "-nnk"], ["lsusb"], ["lsblk", "-o", "NAME,SIZE,MODEL,PARTLABEL,FSTYPE"], ["df", "-h"],
                   ["ip", "addr"], ["nmcli", "device"], ["cat", "/proc/bus/input/devices"], ["cat", f"{RUN}/fsck.log"], *START_TIMES)
            report("copy", 0.1)
            output(z, "journal.txt", ["journalctl", "--no-pager", "-o", "short-iso", "-n", "300000", f"--since=@{int(since)}"])
            report("copy", 0.4)
            for e in records.files(watch_trace()):
                if e.stat().st_mtime >= since:
                    records.put(z, f"system/{e.name}", e.path)
        report("copy", 0.5)
        # The program's own files are read as its user. The open file goes along: only root can write on the stick.
        f.flush()
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "record-as-program", str(f.fileno()), str(since)], pass_fds=[f.fileno()],
                           user="agopenweb", group="agopenweb", extra_groups=[], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr, file=sys.stderr)
            raise BadRequest("usb-full" if "Errno 28" in r.stderr else "internal")
    return usb_file(f"record_{time.strftime('%Y-%m-%d_%H-%M-%S')}.zip", write)


def watch_trace():
    return f"{DATA}/system/trace"


def record_as_program(fd, since):
    with os.fdopen(int(fd), "r+b") as f, zipfile.ZipFile(f, "a", zipfile.ZIP_DEFLATED) as z:
        records.add_program(z, float(since))


def job_worklog(req, report):
    return as_program("worklog-as-program", {})


def job_worklog_clear(req, report):
    return as_program("worklog-as-program", {"clear": True})


def worklog_as_program(spec):
    if spec.get("clear"):
        for e in records.files(records.WORK):
            os.unlink(e.path)
    print(json.dumps({"metric": records.metric(), "days": records.work_days()}))


def job_usb_worklog(req, report):
    """month: 2026-12, or empty for all. titles: the heads of the columns, in the language of the page."""
    month, titles, name = req.get("month") or "", req.get("titles"), req.get("name")
    if not re.fullmatch(r"([0-9]{4}-[0-9]{2})?", str(month)) or not isinstance(titles, list) or len(titles) != 11 \
            or not all(isinstance(s, str) and 0 < len(s) <= 80 for s in (*titles, name)):
        raise BadRequest("bad-request")
    known = as_program("worklog-as-program", {})
    days = [{**d, "rows": rows} for d in known["days"] if d["day"].startswith(month) and (rows := [r for r in d["rows"] if not r["sim"]])]
    if not days:
        raise BadRequest("worklog-empty")
    parts = records.table(days, titles, re.sub(r"[\[\]:*?/\\']", " ", name)[:31], known["metric"])
    return usb_file(f"worklog_{month + '_' if month else ''}{time.strftime('%Y-%m-%d_%H-%M-%S')}.xlsx", lambda f: records.write_table(f, parts))


# ---------------------------------------------------------------- updates

def job_update(req, report):
    report("prepare", 0)
    if req.get("source") == "download":
        try:
            return apply_update(f"{DOWNLOAD}/update.bin", report)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(f"{DOWNLOAD}/update.bin")
    with usb_mounted(False) as usb:
        if os.path.isfile(f"{usb}/agopenos/manifest.json"):
            return apply_update(f"{usb}/agopenos", report)
        names = [n for n in os.listdir(usb) if n.endswith((".aowup", ".aowapp")) and not n.startswith(".") and os.path.isfile(f"{usb}/{n}")]
        if not names:
            raise BadRequest("no-update")
        return apply_update(f"{usb}/{which_update(names, lambda n: os.path.getmtime(f'{usb}/{n}'))}", report)


def which_update(names, copied):
    """Of several the newest system, if it is newer than this one: it brings its program along. Then the newest program, if that is
    newer. Else the one that was copied last: somebody wants to go back, or the name says nothing."""
    for ending, here in ((".aowup", read_json(f"{SHARE}/version.json", {}).get("version")), (".aowapp", running_program().get("version"))):
        newer = {n: v for n in names if n.endswith(ending) and (v := version_key(re.sub(r"^agopenos-(program-)?", "", n.removesuffix(ending))))}
        best = max(newer, key=newer.get, default=None)
        if best and newer[best] > (version_key(here) or ([0], False)):
            return best
    return max(names, key=copied)


def apply_update(path, report):
    if not os.path.isdir(path) and (os.path.islink(path) or not os.path.isfile(path)):
        raise BadRequest("no-update")
    payload = None
    try:
        payload = Payload(path)
        kind = payload.manifest["type"]
        if kind == "system":
            return update_system(payload, report)
        if kind == "app":
            return update_app(payload, report)
    except tarfile.TarError:
        pass
    finally:
        if payload:
            payload.close()
    raise BadRequest("bad-update")


def update_system(payload, report):
    proven()
    mine = cmdline("aow.slot")
    slot = "B" if mine == "A" else "A"
    _, dev = own_disk()
    with mounted(dev["AOW-ESP"], ESP):
        # A half written slot must never be started. Not by itself: an update before this one can have chosen it, or the
        # running system is still on trial and would give way to it. And not by hand, as "previous version": it gets its
        # kernel last.
        with next_start() as chosen:
            grubenv_write(f"{ESP}/agopenos/grubenv", {"aow_slot": mine})
            with contextlib.suppress(FileNotFoundError):
                os.unlink(chosen)
        kernel = ("initrd.img", "vmlinuz")
        for name in ("version.json", *kernel, *(f"{n}.new" for n in kernel)):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(f"{ESP}/agopenos/{slot}/{name}")
        run("sync")
        for name, size, sha, src in payload.files():
            if name == "rootfs.squashfs" and size <= SLOT_MIB * MIB:
                copy_checked(src, size, sha, [dev[f"AOW-{slot}"]], lambda f: report("copy", f))
            elif name in ("vmlinuz", "initrd.img"):
                copy_checked(src, size, sha, [f"{ESP}/agopenos/{slot}/{name}.new"])
            else:
                raise BadRequest("bad-update")
        # The new system brings its own program; an older program update must not cover it (app_state). Before anything is
        # switched over: with a full storage it stays as it was.
        with locked("apps"):
            state = app_state()
            write_json(f"{APPS}/state.json", {**state, "slot": mine} if state else {})
        for name in kernel:
            os.rename(f"{ESP}/agopenos/{slot}/{name}.new", f"{ESP}/agopenos/{slot}/{name}")
        write_json(f"{ESP}/agopenos/{slot}/version.json", payload.manifest)
        run("sync")
        try_slot(slot, {})
    return {"restart": True, "version": payload.manifest["version"]}


def update_app(payload, report):
    proven()
    try:
        return put_app(payload, report)
    except BaseException:
        shutil.rmtree(f"{APPS}/new", ignore_errors=True)        # what is half there would only fill the storage
        raise


def of_slot():
    """A program that is chosen now belongs to the system that runs. The other one brings its own: whoever goes back to it
    wants what ran well there."""
    slot = cmdline("aow.slot")
    return {"slot": slot} if slot else {}


def put_app(payload, report):
    version = payload.manifest["version"]
    if not APP_NAME.fullmatch(version) or version in ("state.json", "new"):
        raise BadRequest("bad-update")
    new = f"{APPS}/new"
    shutil.rmtree(new, ignore_errors=True)
    os.makedirs(new)
    for name, size, sha, src in payload.files():
        if name != "app.tar.gz":
            raise BadRequest("bad-update")
        copy_checked(src, size, sha, [f"{new}/app.tar.gz"], lambda f: report("copy", f))
    with tarfile.open(f"{new}/app.tar.gz") as t:
        t.extractall(f"{new}/app", filter="data")
    if not os.path.isfile(f"{new}/app/AgOpenWeb.Desktop"):
        raise BadRequest("bad-update")
    os.chmod(f"{new}/app/AgOpenWeb.Desktop", 0o755)
    write_json(f"{new}/app/aow-version.json",
               {"version": version, "program": str(payload.manifest.get("program") or version)})
    run("sync", "-f", new)
    with locked("apps"):
        state = app_state()
        if state.get("current") != version:
            shutil.rmtree(f"{APPS}/{version}", ignore_errors=True)
            os.rename(f"{new}/app", f"{APPS}/{version}")
        # The way back leads to the last one that was good: one that is still on trial has not shown yet that it is.
        back = state.get("previous" if state.get("trial") or state.get("current") == version else "current")
        write_json(f"{APPS}/state.json", {"current": version, "previous": back, "trial": True, "tries": 0, **of_slot()})
    shutil.rmtree(new, ignore_errors=True)
    run("systemctl", "restart", "--no-block", "agopenweb.service")
    run("systemctl", "restart", "--no-block", "aow-health.service")
    return {"restart": False, "version": version}


def job_rollback(req, report):
    """Back to the program before the last update, or to the other system slot."""
    if req.get("what") == "app":
        with locked("apps"):
            state = app_state()
            if not state.get("current"):
                raise BadRequest("no-previous")
            back = state.get("previous")
            write_json(f"{APPS}/state.json", {"current": back, **of_slot()} if back else {})
        run("systemctl", "restart", "--no-block", "agopenweb.service")
        return {"restart": False}
    slot = "B" if cmdline("aow.slot") == "A" else "A"
    with mounted(own_disk()[1]["AOW-ESP"], ESP):
        if not os.path.isfile(f"{ESP}/agopenos/{slot}/version.json"):
            raise BadRequest("no-previous")
        with locked("apps"):
            if (state := app_state()) and {**state, **of_slot()} != state:
                keep_app_state({**state, **of_slot()})          # a storage nobody can write to must not be in the way of the way back
        try_slot(slot, grubenv_read(f"{ESP}/agopenos/grubenv"))
    return {"restart": True}


# ---------------------------------------------------------------- service access

def job_service_on(req, report):
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    password = "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))
    subprocess.run(["chpasswd"], input=f"service:{password}\n", text=True, check=True)
    os.makedirs(f"{DATA}/ssh", mode=0o700, exist_ok=True)
    if not os.path.exists(f"{DATA}/ssh/ssh_host_ed25519_key"):
        run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", f"{DATA}/ssh/ssh_host_ed25519_key")
    open(f"{RUN}/service", "w").close()
    firewall(load_settings())
    run("systemctl", "start", "ssh.service")
    return {"user": "service", "password": password}


def job_service_off(req, report):
    with contextlib.suppress(FileNotFoundError):
        os.unlink(f"{RUN}/service")
    quiet("systemctl", "stop", "ssh.service", "ssh.socket")
    quiet("usermod", "-p", "!", "service")
    quiet("pkill", "-KILL", "-u", "service")
    firewall(load_settings())
    return {}


# ---------------------------------------------------------------- remote help (RustDesk)

# The picture is read from the graphics card, so nobody has to allow it on the screen. The person at the
# machine decides by switching it on; the helper can not lock them out, darken the screen or open tunnels.
REMOTE = {
    "allow-drm-capture": "Y", "approve-mode": "password", "verification-method": "use-permanent-password",
    "allow-hide-cm": "Y", "enable-check-update": "N", "allow-auto-update": "N", "enable-lan-discovery": "N",
    "enable-tunnel": "N", "enable-terminal": "N", "enable-block-input": "N", "enable-privacy-mode": "N",
    "enable-file-transfer": "N", "enable-camera": "N", "enable-audio": "N", "enable-clipboard": "N",
    "enable-remote-restart": "N",
}
REMOTE_MUST = ("allow-drm-capture", "verification-method", "approve-mode", "enable-tunnel", "enable-terminal",
               "enable-block-input", "enable-privacy-mode", "enable-file-transfer")
RENDEZVOUS = ("rs-ny.rustdesk.com", 21116)


def rustdesk(*args):
    """Ask the running RustDesk. Outside this job: its sockets are in the real /tmp, a job has its own."""
    try:
        r = subprocess.run(["systemd-run", "--quiet", "--pipe", "--wait", "--collect",
                            "--description=RustDesk set-up", "--setenv=HOME=/root",       # not the password in the log
                            "rustdesk", *args], text=True, capture_output=True, timeout=20)
        return (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return ""


def job_remote_on(req, report):
    job_remote_off(req, report)
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    password = "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))
    # /root/.config/rustdesk leads here: the number of this machine stays the same.
    options = "[options]\n" + "".join(f"{k} = '{v}'\n" for k, v in REMOTE.items())
    with open(f"{DATA}/rustdesk/RustDesk2.toml", "w") as f:
        f.write(options)
    # Its part in the screen's session has its own copy, and that one wins at the first start.
    # Written as that user: root does not follow what a user may have put there.
    run("setpriv", "--reuid=kiosk", "--regid=kiosk", "--init-groups", "sh", "-c",
        "umask 077; mkdir -p /data/kiosk/.config/rustdesk && cat >/data/kiosk/.config/rustdesk/RustDesk2.toml", input=options)
    run("systemctl", "start", "aow-remote.service")
    try:
        # It answers once its part in the screen's session has started.
        end = time.time() + 60
        while "Done!" not in (said := rustdesk("--password", password)):
            if time.time() > end:
                print("rustdesk:", said.replace(password, "..."), file=sys.stderr)
                raise BadRequest("remote-failed")
            time.sleep(1)
        # What the helper must not be able to do counts only when RustDesk itself says so.
        for key in REMOTE_MUST:
            if rustdesk("--option", key) != REMOTE[key]:
                print(f"rustdesk: {key} is not set", file=sys.stderr)
                raise BadRequest("remote-failed")
        online = False
        with contextlib.suppress(OSError):
            socket.create_connection(RENDEZVOUS, timeout=5).close()
            online = True
        # The first time, the server may give this machine another number than the one it chose.
        end = time.time() + 15
        while online and time.time() < end:
            with contextlib.suppress(OSError):
                if "key_confirmed = true" in open(f"{DATA}/rustdesk/RustDesk.toml").read():
                    break
            time.sleep(1)
        number = re.search(r"\d{6,}", rustdesk("--get-id"))
        if not number:
            raise BadRequest("remote-failed")
    except BaseException:
        job_remote_off(req, report)
        raise
    found = {"id": number.group(), "password": password, "online": online}
    write_json(f"{RUN}/remote.json", found, 0o640)
    os.chown(f"{RUN}/remote.json", 0, grp.getgrnam("aowui").gr_gid)
    return found


def job_remote_off(req, report):
    with contextlib.suppress(FileNotFoundError):
        os.unlink(f"{RUN}/remote.json")
    run("systemctl", "stop", "aow-remote.service")
    # RustDesk starts its part in the screen's session through sudo, which can take it out of the service's
    # reach. Off means that nothing of it runs any more, and is only said when that is so.
    end = time.time() + 10
    while subprocess.run(["pidof", "rustdesk"], capture_output=True).returncode == 0:
        if time.time() > end:
            raise BadRequest("remote-failed")
        subprocess.run(["killall", "-q", "-KILL", "rustdesk"] if shutil.which("killall") else ["pkill", "-KILL", "-x", "rustdesk"], capture_output=True)
        time.sleep(0.2)
    return {}


# ---------------------------------------------------------------- job runner

def job(name):
    here = "live" if is_live() else "disk"
    if here not in JOBS.get(name, ()):
        sys.exit(f"job {name!r} is not allowed here")
    sysu = pwd.getpwnam("aowsys")
    result = f"{RUN}/result"
    os.makedirs(result, mode=0o750, exist_ok=True)
    os.chown(result, 0, sysu.pw_gid)
    last = [0.0]

    def put(value):
        write_json(f"{result}/{name}.json", value, 0o640)
        os.chown(f"{result}/{name}.json", 0, sysu.pw_gid)

    def report(step, fraction):
        if time.monotonic() - last[0] > 0.3 or fraction in (0, 1):
            last[0] = time.monotonic()
            put({"id": req_id, "state": "running", "step": step, "progress": round(fraction, 3)})

    req_id = None
    try:
        fd = os.open(f"{SYSRUN}/req/{name}.json", os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, encoding="utf-8") as f:
            req = json.loads(f.read(1 << 20))
        req_id = str(req.get("id"))[:40]
        put({"id": req_id, "state": "running", "step": "prepare", "progress": 0})
        put({"id": req_id, "state": "done",
             "result": globals()["job_" + name.replace("-", "_")](req.get("args") or {}, report)})
    except BadRequest as e:
        put({"id": req_id, "state": "failed", "error": str(e)})
        sys.exit(f"{name}: {e}")
    except Exception as e:
        if isinstance(e, subprocess.CalledProcessError):
            print(e.stderr, file=sys.stderr)
        print(f"job broke off: {type(e).__name__}", file=sys.stderr, flush=True)     # report.py looks for this
        put({"id": req_id, "state": "failed", "error": "disk-full" if getattr(e, "errno", None) == 28 else "internal"})
        raise


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "boot":
        boot()
    elif what == "app-select":
        app_select()
    elif what == "own-wifi":
        own_wifi()
    elif what == "health":
        health()
    elif what == "job" and len(sys.argv) == 3:
        job(sys.argv[2])
    elif what == "import-as-program":
        import_all_as_program(json.load(sys.stdin))
    elif what == "settings-as-program":
        settings_in()
        print("{}")
    elif what == "send-as-program":
        send_as_program(json.load(sys.stdin))
    elif what == "receive-as-program":
        receive_as_program(json.load(sys.stdin))
    elif what == "delete-as-program":
        delete_as_program(json.load(sys.stdin)["names"])
    elif what == "worklog-as-program":
        worklog_as_program(json.load(sys.stdin))
    elif what == "record-as-program":
        record_as_program(*sys.argv[2:4])
    elif what == "keep-as-program":
        with kept_locked():
            keep_as_program()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
