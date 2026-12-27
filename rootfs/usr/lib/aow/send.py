"""Fault data for the makers of this system, only when the driver has agreed (docs/REPORTS.md). Runs as root (aow-send.timer).

At most once a day, and only when something went wrong: what the machine wrote down around those moments. No places, no
names of fields, networks or people, no passwords: tidy() takes them out. The letter is sealed for whoever has the key in
report.crt; the letter box it goes to can not read it.
"""
import csv
import datetime
import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import records
import report
from common import APP_DATA, DATA, SHARE, load_settings, read_json, write_json

STATE = f"{DATA}/system/sent.json"
BEFORE, AFTER, TOGETHER = 600, 180, 7200        # seconds around a fault, and of all of them
MOST, LINES, SPEED = 2_500_000, 60_000, 100_000
A_DAY = 20 * 3600
UNITS = ("agopenweb", "aow-kiosk", "aow-system", "aow-watch", "aow-address", "aow-boot", "aow-screen", "aow-health", "aow-buttons",
         "NetworkManager", "wpa_supplicant")
WIFI = ("the router gives no address", "a WiFi we know is here, but was not joined")
PLACE = re.compile(r"latitude|longitude|easting|northing|origin|(?:^|_)(?:lat|lon)|(?:Lat|Lon)(?![a-z])", re.I)
DATE = re.compile(r"[\d_ .:-]*")


def out(*cmd):
    return subprocess.run(cmd, capture_output=True, timeout=120).stdout.decode("utf-8", "replace")


def texts(value, key=""):
    """Every text in settings, with the name it has there."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from texts(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from texts(v, key)
    elif isinstance(value, str) and value:
        yield key, value


def names():
    """What the driver has given a name on this machine."""
    found = set()

    def folder(path, cut=False):
        try:
            for e in os.scandir(path):
                found.add(e.name.split(".")[0] if cut else e.name)
        except OSError:
            pass
    folder(f"{APP_DATA}/Fields")
    for field in list(found):
        folder(f"{APP_DATA}/Fields/{field}/jobs")
    folder(f"{APP_DATA}/Vehicles", True)
    folder(f"{APP_DATA}/Tools", True)
    for key, text in texts(read_json(f"{APP_DATA}/appsettings.json", {})):
        if re.search(r"caster|mount|user|password|key$|token|secret|profile|name$", key, re.I):
            found.add(text)
    for key, text in texts([read_json(p.path, None) for p in records.files(f"{APP_DATA}/together")]):
        if re.search(r"name|field|code|key", key, re.I):
            found.add(text)
    for line in out("nmcli", "-t", "-e", "no", "-f", "TYPE,NAME", "connection").splitlines():
        kind, _, name = line.partition(":")
        if kind == "802-11-wireless":
            found.add(name)
    return found - {"Default", ""}


def tidy(known, salt):
    """A function that takes out of a text what tells who and where."""
    known = {n.strip() for n in known if len(n.strip()) and not DATE.fullmatch(n)}
    long = sorted((re.escape(n) for n in known if len(n) > 2), key=len, reverse=True)
    short = [re.escape(n) for n in known if len(n) <= 2]
    rules = []
    if long:
        rules.append((re.compile(r"(?<!\w)(?:" + "|".join(long) + r")(?!\w)", re.I), "(name)"))
    if short:       # "A" everywhere would leave nothing to read
        rules.append((re.compile(r"(['\"])(?:" + "|".join(short) + r")\1"), "'(name)'"))

    def mac(m):
        return m[0][:8] + "-" + hashlib.sha256((salt + m[0].lower()).encode()).hexdigest()[:4]

    def ip(m):
        a = [int(n) for n in m[0].split(".")]
        near = a[0] in (0, 10, 127, 255) or a[:2] in ([192, 168], [169, 254]) or a[0] == 172 and 16 <= a[1] < 32 or a[0] >= 224
        return m[0] if near or max(a) > 255 else "(ip)"
    rules += [
        (re.compile(r"\$G\w{4},[^\r\n]*"), "(nmea)"),
        (re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s'\"<>]+", re.I), "(url)"),
        (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "(mail)"),
        (re.compile(r"(/(?:Fields|jobs|Vehicles|Tools)/)[^/\r\n'\"]+"), r"\1(name)"),
        # NetworkManager and wpa_supplicant write the names of networks in quotes, some with quotes in them.
        (re.compile(r"((?:SSID|ssid'? value|connection|access point|network|set|name|id_str)[=: ]*)(['\"])(?!wlan|wlp|eth|en|lo\2).*?\2(?=$|[\s,.)\]])"), r"\1'(name)'"),
        (re.compile(r"((?:track|line|profile|field|saving|job|vehicle|tool)\w*:? )'[^'\r\n]*'", re.I), r"\1'(name)'"),
        (re.compile(r"\b[0-9a-f]{2}(?::[0-9a-f]{2}){5}\b", re.I), mac),
        (re.compile(r"(?<![\w:])(?=[0-9a-f:]*(?:::|(?::[0-9a-f]{1,4}){5}))[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}(?![\w:])", re.I), "(ip6)"),
        (re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])"), ip),
        (re.compile(r"(serial ?(?:number|no\.?)?\s*[:=]\s*)\S+", re.I), r"\1(hidden)"),
        (re.compile(r"((?:latitude|longitude|\blat|\blon)\w*\W{1,4})-?\d+[.,]\d+", re.I), r"\1(place)"),
        # Metres from the corner of the field: the way that was driven.
        (re.compile(r"[(\[]\s*-?\d+(?:[.,]\d+)?\s*[,;]\s*-?\d+(?:[.,]\d+)?\s*[)\]]"), "(xy)"),
        (re.compile(r"(?<![\d.])-?\d{1,3}[.,]\d{4,}(?![\d.])"), "(n)"),       # degrees with ten metres in them
    ]

    def clean(text):
        for rule, to in rules:
            text = rule.sub(to, text)
        return text
    return clean


def bare(value, key=""):
    """Settings as they help: switches and numbers. Of a text only that there is one."""
    if isinstance(value, dict):
        return {k: bare(v, k) for k, v in value.items() if re.fullmatch(r"[A-Za-z_][\w.-]*", k) and not PLACE.search(k)}
    if isinstance(value, list):
        return [bare(v, key) for v in value]
    return ("(text)" if value else "") if isinstance(value, str) else value


def windows(moments, now):
    """[from, to] around each moment, those that touch as one, the newest first, two hours in all."""
    joined = []
    for a, b in sorted((t - BEFORE, min(t + AFTER, now)) for t in moments):
        if joined and a <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    kept, left = [], TOGETHER
    for a, b in reversed(joined):
        if left <= 0:
            break
        kept.append([max(a, b - left), b])
        left -= b - kept[-1][0]
    return kept


def rows(path, day, spans, clean):
    """The rows of a day's table that lie in the spans, without the columns that name something."""
    with records.plain(path) as f:
        if f is None:
            return ""
        table = csv.reader(io.TextIOWrapper(f, encoding="utf-8", errors="replace"), delimiter=";")
        head = next(table, [])
        keep = [i for i, n in enumerate(head) if n not in ("field", "job", "east", "north") and not PLACE.search(n)]
        lines = [";".join(head[i] for i in keep)]
        for row in table:
            try:
                at = datetime.datetime.fromisoformat(f"{day}T{row[0].split('.')[0]}").timestamp()
            except (ValueError, IndexError):
                continue
            if any(a <= at <= b for a, b in spans):
                lines.append(clean(";".join(row[i] for i in keep if i < len(row))))
    return "\n".join(lines) + "\n" if len(lines) > 1 else ""


def journal(a, b):
    units = [m for u in UNITS for m in ("+", f"_SYSTEMD_UNIT={u}.service", "+", f"UNIT={u}.service")]
    return out("journalctl", "--no-pager", "-q", "-o", "short-iso", "-n", str(LINES), f"--since=@{int(a)}", f"--until=@{int(b)}", "_TRANSPORT=kernel", *units)


def pack(found, spans, clean):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("version.json", json.dumps(read_json(f"{SHARE}/version.json", {}), indent=1))
        z.writestr("faults.txt", clean(report.as_text(found)))
        z.writestr("machine.txt", clean("".join(f"\n===== {' '.join(c)}\n{out(*c)}" for c in (
            ["uname", "-r"], ["lspci", "-nnk"], ["lsusb"], ["lsblk", "-o", "NAME,SIZE,MODEL,FSTYPE"], ["df", "-h", DATA], ["free", "-m"], ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"]))))
        z.writestr("settings/system.json", json.dumps({k: v for k, v in load_settings().items() if k != "timezone"}, indent=1))
        for name, path in [("appsettings", f"{APP_DATA}/appsettings.json"), *((f"{kind.lower()}-{n}", e.path) for kind in ("Vehicles", "Tools")
                           for n, e in enumerate(e for e in records.files(f"{APP_DATA}/{kind}") if e.name.endswith(".json")))]:
            z.writestr(f"settings/{name}.json", json.dumps(bare(read_json(path, {})), indent=1))
        for n, (a, b) in enumerate(spans):
            z.writestr(f"journal/{n}.txt", clean(journal(a, b)))
        days = sorted({time.strftime("%Y-%m-%d", time.localtime(t)) for span in spans for t in span})
        for folder, top in (("system", f"{DATA}/system/trace"), ("program", records.TRACE)):
            for day in days:
                if text := rows(f"{top}/{day}.csv", day, spans, clean):
                    z.writestr(f"{folder}/{day}.csv", text)
    return f.getvalue()


def seal(data):
    r = subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes-256-gcm", "-outform", "DER", "-recip", f"{SHARE}/report.crt",
                        "-keyopt", "rsa_padding_mode:oaep"], input=data, capture_output=True, check=True)
    return r.stdout


class Slow(io.BytesIO):
    """The correction signal goes over the same line."""
    def read(self, n=-1):
        piece = super().read(n if n and n > 0 else 8192)
        time.sleep(len(piece) / SPEED)
        return piece


def post(address, machine, letter):
    request = urllib.request.Request(f"{address}/v1/reports", data=Slow(letter), method="POST", headers={
        "Content-Length": str(len(letter)), "Content-Type": "application/octet-stream", "X-Machine": machine, "User-Agent": "AgOpenOS"})
    with urllib.request.urlopen(request, timeout=30):
        pass


def moments(since, now):
    """What went wrong since the last letter: the faults that the Service page lists, and a WiFi that gave trouble."""
    found = [e for e in report.gather() if int(since) <= e["time"] <= now]        # those are whole seconds
    at = [e["time"] for e in found]
    for line in out("journalctl", "--no-pager", "-q", "-o", "short-unix", f"--since=@{int(since)}", "-u", "aow-watch", "-u", "aow-address").splitlines():
        if any(w in line for w in WIFI):
            when = float(line.split(" ", 1)[0])
            if when > since:
                at.append(when)
    return found, at


def main():
    address = read_json(f"{SHARE}/reports.json", {}).get("address")
    now, state = time.time(), read_json(STATE, {})
    if not address or load_settings()["reports"] != "yes":
        if state.pop("until", None):
            write_json(STATE, state)
        return
    if not re.fullmatch(r"[0-9a-f]{16}", str(state.get("machine"))):
        state = {"machine": secrets.token_hex(8)}       # made up here: says nothing about the machine
    if not 0 <= now - state.get("until", 0) < 14 * 86400:       # just agreed (or the clock was wrong): what was before is not sent
        return write_json(STATE, {**state, "until": now})
    if 0 <= now - state.get("at", 0) < A_DAY:
        return
    since = state["until"]
    found, at = moments(since, now)
    if not at:
        return
    clean, spans = tidy(names(), state["machine"]), windows(at, now)
    while len(letter := seal(pack(found, spans, clean))) > MOST and len(spans) > 1:
        spans = spans[:len(spans) // 2]
    try:
        if len(letter) > MOST:
            raise ValueError("too long")
        post(address, state["machine"], letter)
        print(f"fault data sent: {len(letter) // 1024} KB", flush=True)
        state["sent"] = int(now)
    except (urllib.error.HTTPError, ValueError) as e:       # refused: not tried again before tomorrow
        print(f"fault data not taken: {getattr(e, 'code', e)}", flush=True)
        if getattr(e, "code", 0) >= 500:
            return
    except OSError as e:        # no internet now; the next hour, perhaps
        print(f"fault data not sent: {type(e).__name__}", flush=True)
        return
    write_json(STATE, {**state, "until": now, "at": now})


if __name__ == "__main__":
    main()
