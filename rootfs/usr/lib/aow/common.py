"""Paths, settings and small tools shared by the page's service and the root helper."""
import glob
import contextlib
import hashlib
import hmac
import ipaddress
import json
import os
import re

RUN = os.environ.get("AOW_RUN", "/run/aow")
SYSRUN = os.environ.get("AOW_SYSRUN", "/run/aow-system")
DATA = os.environ.get("AOW_DATA", "/data")
SHARE = os.environ.get("AOW_SHARE", "/usr/share/aow")
SETTINGS = f"{DATA}/system/settings.json"
PIN = f"{DATA}/system/pin.json"
LIGHT = f"{RUN}/light.json"
APP_DATA = f"{DATA}/agopenweb/AgOpenWeb"
DOWNLOAD = f"{DATA}/system/download"
SUPPLIES = os.environ.get("AOW_SUPPLIES", "/sys/class/power_supply")

DEFAULTS = {
    "language": "en",
    "timezone": "Etc/UTC",
    "country": "",          # WiFi region, ISO 3166 two letters; empty = the world-wide set
    "brightness": 100,
    "auto": False,          # the screen gets darker by itself when it gets dark: "brightness" by day, "dim" at night
    "dim": 40,
    "volume": 70,
    "rotate": 0,
    "scale": "auto",
    "share": False,         # other devices on WiFi may reach the program and be modules
    "poweroff": 0,          # minutes after the machine's power is gone until it shuts down; 0 = never
    "stick": False,         # copy the fields to a plugged in USB stick by itself
    "look": True,           # look for a new version once a day
    "care": False,          # charge the battery to 80 % only
    "can": "",              # the serial port that is a CAN adapter: its USB socket and what was in it (serial_id)
    "reports": "",          # fault data to the makers (send.py): "yes", "no", or not asked yet; only "yes" sends
    "guide": False,         # the first steps are still to be shown (set by the installer)
}
# The machine's own WiFi, see job_hotspot in helper.py.
HOTSPOT_UUID = "6b8e6a52-7f0a-4b7e-9a55-0a6f3f1c0003"
MOBILE_UUID = "6b8e6a52-7f0a-4b7e-9a55-0a6f3f1c0004"
SCALES = ("auto", "1", "1.25", "1.5", "1.75", "2", "2.5", "3")

# Every privileged job, and whether it may run on the installer stick / on an installed system.
JOBS = {
    "settings": ("live", "disk"),
    "usb-export": ("disk",),
    "usb-import": ("disk",),
    "usb-keep": ("disk",),
    "fields-list": ("disk",),
    "fields-delete": ("disk",),
    "fields-restore": ("disk",),
    "fields-send": ("disk",),
    "fields-receive": ("disk",),
    "clock": ("live", "disk"),
    "cable": ("live", "disk"),
    "pin": ("disk",),
    "hotspot": ("live", "disk"),
    "usb-logs": ("live", "disk"),
    "usb-record": ("disk",),
    "worklog": ("disk",),
    "usb-worklog": ("disk",),
    "worklog-clear": ("disk",),
    "update": ("disk",),
    "rollback": ("disk",),
    "install": ("live",),
    "service-on": ("live", "disk"),
    "service-off": ("live", "disk"),
    "remote-on": ("live", "disk"),
    "remote-off": ("live", "disk"),
}


class BadRequest(Exception):
    """A request that is refused; the text is a key the page translates."""


def is_live():
    return os.path.exists(f"{RUN}/live")


def serial_id(link, name, top="/sys/class/tty"):
    """A serial port by the USB socket it is in, which stays the same while its number does not, and by what is plugged in there."""
    where = os.path.realpath(f"{top}/{name}/device")
    while where != os.path.dirname(where) and not os.path.exists(f"{where}/idVendor"):
        where = os.path.dirname(where)
    number = []
    for k in ("idVendor", "idProduct", "bcdDevice"):
        with contextlib.suppress(OSError), open(f"{where}/{k}") as f:
            number.append(f.read().strip())
    return "+".join(filter(None, (os.path.basename(link), ":".join(number))))


def same_serial(chosen, port):
    """Older versions kept the socket only."""
    return bool(chosen) and chosen in (port, port.partition("+")[0])


def read_json(path, default=None):
    """What was saved. The default when it can not be read, or is of another kind than the default: a damaged
    file must not stop a start."""
    try:
        with open(path, encoding="utf-8") as f:
            value = json.load(f)
    except (OSError, ValueError, RecursionError):
        return default
    return value if default is None or isinstance(value, type(default)) else default


def write_file(path, text, mode=0o644):
    """Replace a file in one step, so a power cut or a full disk leaves the old or the new one, never half."""
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        sync_folder(os.path.dirname(path) or ".")
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def sync_folder(path):
    """The new name is on the disk, too: without this a power cut within some seconds brings the old file back."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_json(path, value, mode=0o644):
    write_file(path, json.dumps(value, indent=1), mode)


def clean_settings(raw, base=None):
    """Settings with every value checked. A bad value keeps the one in base."""
    out = dict(base or DEFAULTS)
    raw = raw if isinstance(raw, dict) else {}

    def take(key, ok):
        if key in raw and ok(raw[key]):
            out[key] = raw[key]

    def whole(low, high):
        return lambda v: type(v) is int and low <= v <= high

    take("language", lambda v: isinstance(v, str) and re.fullmatch(r"[a-z]{2}(-[A-Za-z]{2,4})?", v))
    take("timezone", valid_timezone)
    take("country", lambda v: isinstance(v, str) and re.fullmatch(r"([A-Z]{2})?", v))
    take("brightness", whole(5, 100))
    take("auto", lambda v: type(v) is bool)
    take("dim", whole(5, 100))
    take("volume", whole(0, 100))
    take("rotate", lambda v: type(v) is int and v in (0, 90, 180, 270))
    take("scale", lambda v: v in SCALES)
    take("share", lambda v: type(v) is bool)
    take("poweroff", lambda v: type(v) is int and v in (0, 2, 5, 15, 30))
    take("stick", lambda v: type(v) is bool)
    take("look", lambda v: type(v) is bool)
    take("care", lambda v: type(v) is bool)
    take("can", lambda v: isinstance(v, str) and re.fullmatch(r"[\w.:+-]{0,120}", v))
    take("reports", lambda v: v in ("", "yes", "no"))
    take("guide", lambda v: type(v) is bool)
    return out


def wifi_region(settings):
    """The country for the WiFi: the chosen one, or that of the time zone. Without one the machine only listens on most
    channels and calls on few, so it finds some routers only now and then."""
    if settings["country"]:
        return settings["country"]
    with contextlib.suppress(OSError), open("/usr/share/zoneinfo/zone.tab", encoding="utf-8") as f:
        for row in f:
            code, _, zone = (row.rstrip("\n").split("\t") + ["", ""])[:3]
            if zone == settings["timezone"] and re.fullmatch("[A-Z]{2}", code):
                return code
    return "00"


def load_settings():
    return clean_settings(read_json(SETTINGS))


def level_now(settings):
    """The brightness that belongs to the light around the machine (light.py), in percent."""
    f = read_json(LIGHT, {}).get("f") if settings["auto"] else None
    day, night = settings["brightness"], settings["dim"]
    return day if f is None else round(night + (day - night) * f)


def pin_hash(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 200_000).hex()


def pin_fits(pin):
    kept = read_json(PIN, {})
    return isinstance(pin, str) and len(pin) < 20 and hmac.compare_digest(pin_hash(pin, kept.get("salt", "")), kept.get("hash", ""))


ZONEINFO = "/usr/share/zoneinfo"


def valid_timezone(name):
    return (isinstance(name, str)
            and re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+){1,2}", name) is not None
            and os.path.isfile(f"{ZONEINFO}/{name}"))


def valid_wired(req):
    """Check a wired set-up request; returns (mode, 'addr/prefix', gateway)."""
    mode = req.get("mode")
    if mode == "auto":
        return "auto", None, None
    if mode != "static":
        raise BadRequest("bad-address")
    try:
        iface = ipaddress.IPv4Interface(f"{req.get('address', '')}/{int(req.get('prefix', 24))}")
        net = iface.network
        if not 8 <= net.prefixlen <= 30 or iface.is_loopback or iface.is_multicast \
                or iface.ip in (net.network_address, net.broadcast_address):
            raise ValueError
        gateway = str(req.get("gateway") or "")
        if gateway:
            gw = ipaddress.IPv4Address(gateway)
            if gw not in net or gw == iface.ip:
                raise ValueError
            gateway = str(gw)
    except (ValueError, TypeError):
        raise BadRequest("bad-address") from None
    return "static", str(iface), gateway


def wired_command(mode, addr, gateway):
    """The nmcli command that gives the cable what valid_wired() returned."""
    base = ("nmcli", "connection", "modify", "modules", "ipv4.route-metric", "700")
    if mode == "auto":
        return *base, "ipv4.method", "auto", "ipv4.addresses", "", "ipv4.gateway", "", "ipv4.dns", "", "ipv4.never-default", "no"
    # A gateway makes the cable a second way to the internet; WiFi (metric 600) stays first.
    return (*base, "ipv4.method", "manual", "ipv4.addresses", addr, "ipv4.gateway", gateway, "ipv4.dns", gateway,
            "ipv4.never-default", "no" if gateway else "yes")


def mobile_command(req):
    """The nmcli command for a request of the mobile internet page."""
    apn = req.get("apn") or ""
    if not isinstance(apn, str) or not re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9.-]{0,62})?", apn):
        raise BadRequest("mobile-apn")
    if not isinstance(req.get("on"), bool) or not isinstance(req.get("roaming"), bool):
        raise BadRequest("bad-request")
    return ("nmcli", "connection", "modify", "uuid", MOBILE_UUID, "connection.autoconnect", "yes" if req["on"] else "no",
            "gsm.auto-config", "no" if apn else "yes", "gsm.apn", apn, "gsm.home-only", "no" if req["roaming"] else "yes")


def mobile_card(modem):
    """What the page shows of `mmcli -m any -J`; it writes "--" for what it does not know."""
    g, net = modem["modem"].get("generic", {}), modem["modem"].get("3gpp", {})
    known = lambda v: v if isinstance(v, str) and v != "--" else ""
    lock, state = known(g.get("unlock-required")), known(g.get("state"))
    tries = next((int(m[1]) for r in g.get("unlock-retries") or [] if (m := re.fullmatch(r"sim-pin \((\d+)\)", r))), None)
    if lock == "sim-pin":
        now = "last" if tries is not None and tries < 2 else "pin"
    elif lock not in ("", "none", "sim-pin2", "sim-puk2"):
        now = "puk"
    elif state == "failed":
        now = "no-sim" if known(g.get("state-failed-reason")) == "sim-missing" else "broken"
    else:
        now = "connected" if state == "connected" else "ready" if state in ("registered", "connecting", "disconnecting") else "search"
    signal = known((g.get("signal-quality") or {}).get("value"))
    return {"name": " ".join(filter(None, (known(g.get("manufacturer")), known(g.get("model"))))), "state": now, "tries": tries,
            "operator": known(net.get("operator-name")), "signal": int(signal) if signal.isdigit() else None, "sim": known(g.get("sim"))}


# For lsblk -J. NAME has to be in the list: without it lsblk gives a flat list, no disks with children.
LSBLK = ("lsblk", "-J", "-b", "--tree", "-o",
         "NAME,PATH,TYPE,SIZE,MODEL,SERIAL,TRAN,RM,RO,HOTPLUG,FSTYPE,LABEL,PARTLABEL,PARTUUID,MOUNTPOINTS")


def version_key(text):
    """26.12.22-dev.3 < 26.12.22 < 26.12.23; None for something that is not a version."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)(-.*)?", text or "")
    return m and ([int(n) for n in m.group(1).split(".")], not m.group(2))


def cables(net):
    """The cards a network cable goes into, built in or on USB. WiFi, a CAN adapter and a mobile modem are cards for Linux, too."""
    def said(name, file):
        try:
            with open(f"{net}/{name}/{file}", encoding="ascii", errors="replace") as f:
                return f.read()
        except OSError:
            return ""
    return [n for n in sorted(map(os.path.basename, glob.glob(f"{net}/*"))) if os.path.exists(f"{net}/{n}/device") and not os.path.exists(f"{net}/{n}/wireless")
            and said(n, "type").strip() in ("1", "") and "DEVTYPE=wwan" not in said(n, "uevent")]


SYS_BLOCK = "/sys/class/block"


def built_in(path, blocks=None):
    """Memory soldered into a tablet (eMMC). lsblk calls it "hotplug", like a card one can take out."""
    try:
        with open(f"{blocks or SYS_BLOCK}/{os.path.basename(path)}/device/type", encoding="ascii") as f:
            return f.read().strip() == "MMC"
    except (OSError, ValueError):
        return False


def running_program():
    """The program copy app-select chose: {"version": the release it came with, "program": its own version}."""
    image = read_json(f"{SHARE}/version.json", {})
    return read_json(f"{RUN}/app.json", None) or {k: image.get(k, "") for k in ("version", "program")}


def supplies():
    """The machine's own batteries and power inputs, not those of a mouse: {type, status, online, capacity}."""
    out = []
    for d in sorted(glob.glob(f"{SUPPLIES}/*")):
        one = {}
        for key in ("type", "scope", "status", "online", "capacity"):
            try:
                with open(f"{d}/{key}", encoding="ascii", errors="replace") as f:
                    one[key] = f.read().strip()
            except OSError:
                one[key] = ""
        if one["scope"] != "Device":
            out.append(one)
    return out


def monitor():
    """False when no screen is plugged in or it is switched off: then the page rests, which is no fault."""
    found = glob.glob("/sys/class/drm/card*-*/status")
    return not found or any(open(p, encoding="ascii").read().strip() == "connected" for p in found)


def external_power():
    """(has a battery, is powered from outside)"""
    found = supplies()
    batteries = [s for s in found if s["type"] == "Battery"]
    inputs = [s for s in found if s["type"] != "Battery" and s["online"]]
    # A battery can say "Full" for a while after the plug is out, so the inputs come first.
    on = any(s["online"] != "0" for s in inputs) if inputs \
        else not batteries or any(s["status"] in ("Charging", "Full", "Not charging") for s in batteries)
    return bool(batteries), on


def charge_limits():
    """The batteries that can stop charging before they are full."""
    return [os.path.dirname(p) for p in sorted(glob.glob(f"{SUPPLIES}/*/charge_control_end_threshold"))]


def parent_disk(node, tree):
    """The whole disk that holds node (lsblk -J tree)."""
    def holds(dev):
        return dev["path"] == node or any(holds(c) for c in dev.get("children", []))
    return next((d["path"] for d in tree if holds(d)), None)
