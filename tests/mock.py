"""The real page and server with made-up hardware, to look at the screens on any computer.

  python tests/mock.py [live]     then open the address it prints
"""
import os
import pathlib
import shutil
import sys
import tempfile
import time

TOP = pathlib.Path(__file__).resolve().parent.parent
TMP = tempfile.mkdtemp(prefix="aow-mock-")
for k, d in {"AOW_RUN": "run", "AOW_SYSRUN": "sysrun", "AOW_DATA": "data", "AOW_SHARE": "share"}.items():
    os.environ[k] = f"{TMP}/{d}"
    os.makedirs(f"{TMP}/{d}")
os.makedirs(f"{TMP}/data/system")
shutil.copytree(TOP / "rootfs/usr/share/aow/ui", f"{TMP}/share/ui")
# Never the program that may be running on this computer: the page would take its controls. MOCK_PROGRAM: what stands in its place.
page = pathlib.Path(f"{TMP}/share/ui/app.js")
page.write_text(page.read_text(encoding="utf-8").replace("'http://localhost:5174/'", repr(os.environ.get("MOCK_PROGRAM") or f"http://localhost:{os.environ.get('AOW_PORT', 5180)}/health")), encoding="utf-8")
assert "localhost:5174/'" not in page.read_text(encoding="utf-8")
sys.path.insert(0, str(TOP / "rootfs/usr/lib/aow"))
import common  # noqa: E402
import server  # noqa: E402

pathlib.Path(f"{TMP}/run/ui-token").write_text("mock")
common.write_json(f"{TMP}/share/reports.json", {"address": "https://box.example"})
common.write_json(f"{TMP}/share/version.json", {"version": "26.12.22", "program": "26.8.1+1693f8f5", "repo": "x/y"})
common.write_json(common.SETTINGS, {"language": os.environ.get("MOCK_LANG", "en"), "volume": 70, "guide": "guide" in sys.argv})
LIVE = "live" in sys.argv
if LIVE:
    pathlib.Path(f"{TMP}/run/live").touch()
NETS = [["Tanya", 82, "WPA2", "5180 MHz", True], ["Telefon", 55, "WPA2 WPA3", "2437 MHz", False],
        ["Szomszed", 31, "WPA2", "2412 MHz", False], ["Kavezo", 20, "", "2462 MHz", False]]
USED = {"ssid": "Tanya", "at": 0}
SLOW = float(os.environ.get("MOCK_SLOW", 0))       # a router that takes so many seconds to give an address


def devices():
    return {"wlan0": {"type": "wifi", "state": "connected" if USED["ssid"] else "disconnected", "connection": USED["ssid"], "asks": False},
            "enp1s0": {"type": "ethernet", "state": "connected", "connection": "modules", "asks": False}}


def connect(req):
    time.sleep(1.5)
    if req.get("password") == "wrongwrong":
        raise common.BadRequest("wifi-failed")
    USED.update(ssid=req["ssid"], at=time.time())
    for n in NETS:
        n[4] = n[4] or n[0] == req["ssid"]
    return {}


def wifi():
    waits = time.time() - USED["at"] < SLOW
    return {"page": "http://192.168.1.50:5174" if USED["ssid"] and not waits else "", "radio": True, "adapter": True, "adapters": 1, "saved": [n[0] for n in NETS if n[4]] + ["Muhely"], "networks": [
        {"ssid": s, "signal": g, "security": sec, "band": "5" if f[0] == "5" else "2.4", "saved": sv,
         "active": s == USED["ssid"], "waits": s == USED["ssid"] and waits} for s, g, sec, f, sv in NETS]}


def disk(path, size, model, **kw):
    return {"disk": path, "size": size, "model": model, "serial": "S1", "usb": False, "small": False, "parts": 0,
            "windows": False, "agopenos": False, **kw}


JOBS = {}
REMOTE = {"id": "1234567890", "password": "k3fw-9ahm-2xpt", "online": False}


def start_job(name, args):
    server.LOCK.job(name, args)
    JOBS[name] = (time.time(), args)
    if name == "pin":
        if args.get("pin"):
            common.write_json(common.PIN, {"salt": "00", "hash": common.pin_hash(args["pin"], "00")})
        else:
            os.unlink(common.PIN)
    if name == "remote-on":
        common.write_json(f"{TMP}/run/remote.json", REMOTE)
    if name == "remote-off":
        os.unlink(f"{TMP}/run/remote.json")
    if name == "settings":
        common.write_json(common.SETTINGS, common.clean_settings(args, common.load_settings()))
    return {"id": "1"}


def job_state(name):
    begun, args = JOBS[name]
    if name == "fields-list" and args.get("backups"):
        return {"state": "done", "result": {"backups": [{"from": "AgOpenOS/backup_2026-12-28_19-00-00", "of": ""}, {"from": "AgOpenOS/backup_2026-12-22_07-30-00", "of": "Fendt 724"}]}}
    if name == "cable" and args.get("watch"):
        past, stop = time.time() - begun, f"{TMP}/sysrun/cable-stop"
        now = {"cable": [int(past > 9), not 9 < past < 11], "modules": [["imu", 0, True], ["machine", int(past > 4), not 4 < past < 7], ["steer", 0, True]]}
        if past < 30 and not os.path.exists(stop):
            return {"state": "running", "step": now, "progress": past / 30}
        if os.path.exists(stop):
            os.unlink(stop)
        return {"state": "done", "result": now}
    part = (time.time() - begun) / (0.1 if name in ("settings", "pin", "fields-list", "hotspot", "cable", "worklog") else 5)
    if part < 1:
        return {"state": "running", "step": "copy", "progress": part}
    day = 1766000000
    names = ["Nagy tábla", "Kút mellett", "Dűlő 12", "Öreg szőlő alatti hosszú nevű tábla a patak mellett", "North 40"]
    fields = [{"name": n, "size": 41000 * (i * 90 + 1), "time": day + i * 400000} for i, n in enumerate(names)]
    machines = [{"name": n, "size": 5200, "time": day, "same": False} for n in ("Fendt 724", "New Holland T7.270 AutoCommand", "Permetező 24 m", "Vetőgép 3 m")]
    return {"state": "done", "result": {
        "fields-list": {"here": fields[:3] + fields[4:], "vehicles": machines[:1], "tools": machines[2:], "stick": [{"from": "AgOpenOS/fields_2026-12-22_19-00-00", "fields": fields[2:], "vehicles": [{**machines[0], "same": True}, machines[1]], "tools": machines[2:3]},
                                                                   {"from": ".", "fields": fields[:1], "vehicles": [], "tools": []}],
                        "kept": [{"from": "deleted_2026-12-23_08-15-00", "fields": fields[3:4]}, {"from": "auto_2026-12-22_06-31-10", "fields": fields[:3]}],
                        "files": [{"name": "hatarok.kml", "size": 8000, "time": day}, {"name": "TASKDATA", "size": 91000, "time": day}]},
        "hotspot": {"on": args.get("on", True), "ssid": "AgOpenOS-4711", "password": "k3fw9ahm2x", "address": "http://10.42.0.1:5174"},
        "cable": {"state": "range", "use": "192.168.1.10", "heard": [{"ip": "192.168.1.123", "kinds": ["machine"], "same": False},
                  {"ip": "192.168.1.126", "kinds": ["gps", "imu", "steer"], "same": False}, {"ip": "192.168.5.1", "kinds": [], "same": True}]},
        "fields-delete": {"deleted": 1}, "fields-send": {"added": 2, "kept": 1}, "fields-receive": {"added": 2, "kept": 1},
        "usb-export": {"files": 214, "folder": "fields_2026-12-22_19-00-00"}, "usb-import": {"added": 3, "kept": 2},
        "usb-logs": {"folder": "AgOpenOS/logs.txt"}, "usb-record": {"folder": "AgOpenOS/record_2026-12-25_10-00-00.zip"}, "usb-worklog": {"folder": "AgOpenOS/worklog_2026-12.xlsx"},
        "worklog": {"metric": True, "days": [{"day": d, "rows": [
            {"field": n, "job": f"{d}_work", "kind": k, "sim": False, "vehicle": "Fendt 724", "tool": tool, "from": "07:12", "to": "18:40", "moving": 25310.0, "working": 19422.0, "metres": 61200.0, "area": a}
            for n, k, tool, a in rows]} for d, rows in (("2026-12-24", [(names[0], "Vetés", "Vetőgép 3 m", 182400.0), (names[3], "Permetezés", "Permetező 24 m", 43100.0)]),
                                                        ("2026-12-23", [(names[1], "Vetés", "Vetőgép 3 m", 95000.0)]), ("2026-11-30", [(names[4], "Tárcsázás", "Tárcsa 6 m", 301000.0)]))]}, "update": {"restart": True, "version": "27.1.5"},
        "remote-on": REMOTE, "service-on": {"user": "service", "password": "k3fw-9ahm-2xpt"}}.get(name, {})}


common.valid_timezone.__globals__["ZONEINFO"] = TMP
ZONES = ["Africa/Abidjan", "Africa/Cairo", "America/Chicago", "Etc/UTC", "Europe/Berlin", "Europe/Budapest"]
for zone in ZONES:
    os.makedirs(os.path.dirname(f"{TMP}/{zone}"), exist_ok=True)
    open(f"{TMP}/{zone}", "w").close()
server.timezones = None
server.GET.update({
    "/api/wifi": lambda q: wifi(), "/api/timezones": lambda q: {"zones": ZONES},
    "/api/wired": lambda q: {"mode": "static", "address": "192.168.5.10", "prefix": 24, "gateway": "", "cards": [
        {"name": "enp1s0", "state": "connected", "address": "192.168.5.10/24", "internet": False}]},
    "/api/logs": lambda q: {"text": "\n".join(f"Dec 22 19:0{i % 10}:00 agopen agopenweb[812]: line {i}" for i in range(80))},
    "/api/disks": lambda q: {"disks": [disk("/dev/nvme0n1", 256060514304, "Samsung MZVLB256", parts=4, windows=True),
                                       disk("/dev/sda", 128035676160, "KINGSTON SA400", parts=4, agopenos=True),
                                       disk("/dev/mmcblk1", 7948206080, "SD card", small=True, usb=True)]}})
server.POST.update({"/api/wifi/scan": lambda q: (time.sleep(1), wifi())[1], "/api/wifi/connect": connect,
                    "/api/wired": lambda q: server.GET["/api/wired"](q), "/api/power": lambda q: {},
                    "/api/restart-app": lambda q: {}, "/api/receive-stop": lambda q: {}, "/api/wifi/forget": lambda q: {}, "/api/wifi/radio": lambda q: {}})
SIM = {"on": False, "apn": "", "roaming": False, "card": {"name": "Dell DW5811e", "state": "pin", "tries": 3, "operator": "", "signal": None, "sim": "x"}}


def sim(req):
    time.sleep(1)
    if "pin" in req:
        if req["pin"] != "1234":
            raise common.BadRequest("mobile-pin")
        SIM["card"].update(state="ready", operator="Telekom HU", signal=61)
    else:
        SIM.update(req)
        SIM["card"].update(state="connected" if req["on"] else "ready") if SIM["card"]["operator"] else None
    return SIM


server.has_modem = lambda: True
server.GET["/api/mobile"] = lambda q: SIM
server.POST.update({"/api/mobile": sim, "/api/mobile/pin": sim})
server.GET["/api/phone"] = lambda q: {"page": wifi()["page"], "ssid": USED["ssid"], "name": "http://agopenos.local:5174"}
server.start_job, server.job_state = start_job, job_state


TEAM = {"on": True, "name": "Piros John Deere", "switch_off": True, "relay": "", "has_relay": True, "linked": True, "news": None,
        "place": {"field": "Nagy tábla", "work": "2026-12-24 vetés"}, "pair": None, "friends": [
            {"id": str(i), "name": n, "online": f != 0, "joined": i == 0, "asking": a, "progress": 40, "here": None, "near": i != 2,
             **({"field": f, "work": "2026-12-24 vetés"} if f else {})}
            for i, (n, f, a) in enumerate([("Kék New Holland", "Nagy tábla", None), ("Öreg szomszéd nagyon hosszú nevű traktora 8R", "Dűlő 12", None),
                                           ("Zöld Fendt", "Öreg szőlő alatti hosszú nevű tábla", None), ("Kombájn", None, None), ("MTZ", 0, None)])]}


def together(req):
    what, f = req.get("do"), next((f for f in TEAM["friends"] if f["id"] == req.get("id")), None)
    if what == "set":
        TEAM.update({k: v for k, v in req.items() if k != "do"})
    if what in ("pair-show", "pair-enter"):
        if what == "pair-enter" and len(req["code"]) < 12:
            raise common.BadRequest("together-code")
        TEAM["pair"] = {"state": "wait", "code": "K7QMX2TPB9WR", "left": 590, "with": None, "begun": time.time()}
    if TEAM["pair"] and time.time() - TEAM["pair"]["begun"] > 8:
        TEAM["pair"].update(state="done", **{"with": "Kék New Holland"})
    if what == "pair-end":
        TEAM["pair"] = None
    if what in ("join", "leave"):
        f["joined"] = what == "join"
    if what == "forget":
        TEAM["friends"].remove(f)
    return TEAM


if "alone" in sys.argv:
    TEAM.update(on=False, friends=[], place=None, has_relay=False, linked=False)
server.POST["/api/together"] = together
server.battery = lambda: {"percent": 76, "charging": True}
server.storage = lambda: (21_400_000_000, 52_000_000_000)
server.GET["/api/machine"] = lambda q: {"model": "Dell Inc. Latitude 7220 Rugged Extreme Tablet", "cpu": "Intel(R) Core(TM) i5-8365U CPU @ 1.60GHz",
                                        "memory": 8_200_000_000, "free": 21_400_000_000, "size": 52_000_000_000, "temperature": 61, "uptime": 8000}
server.GET["/api/report"] = lambda q: {"rows": [] if "live" in sys.argv else [
    {"time": 1798033800 - i * 9000, "what": w, "name": n, "seconds": s, "count": i * 7 + 1} for i, (w, n, s) in enumerate(
        [("lost", k, 754) for k in server.Links.NAMES] + [("part", "aow-do@fields-restore", None)]
        + [(w, "", None) for w in ("cut", "program", "screen", "memory", "disk", "power", "hot", "full")])]}
REPORT = server.GET["/api/report"]
server.GET["/api/report"] = lambda q: {**REPORT(q), "contact": [{"where": w, "count": n, "time": 1798033800} for w, n in (("machine", 14), ("all", 3), ("cable", 1))]}
server.GET["/api/test"] = lambda q: {"wifi": 1, "wired": 1, "usb": ["SanDisk Cruzer Blade (0781:5567)", "u-blox GNSS receiver (1546:01a9)", "1a86:7523"], "serial": ["ttyACM0"], "can": ["can0 (up)"], "canSilent": True, "canPorts": [{"id": "pci-0000:00:14.0-usb-0:2:1.0-port0", "name": "ttyUSB0", "on": False}], "light": 212.4,
                                     "battery": {"health": 81, "watts": 9.4, "hours": 3.6}, "care": True}
server.charge_limits = lambda: ["BAT0"]
common.write_json(common.LIGHT, {"f": 0.2})
server.GET["/api/internet"] = lambda q: {"ok": time.time() - USED["at"] >= SLOW}
server.DL.newer = "v27.1.5"
server.STICK.last = {"time": 1798033800}
if os.environ.get("MOCK_ASK"):  # AgOpenAI's checkout; MOCK_NAMES: the i18n folder of AgOpenWeb's page
    ai = pathlib.Path(os.environ["MOCK_ASK"])
    sys.path.insert(0, str(ai / "service"))
    from aoa.helper import Helper, Refused  # noqa: E402
    HELPER = Helper(str(ai / "knowledge"), f"{TMP}/share/ui", os.environ["MOCK_NAMES"])
    for f in ("ask.js", "ask.css", "drive.js", "mind.js", "mind.bin", "listen.js", "agronika.json"):
        shutil.copy(ai / "ui" / f, f"{TMP}/share/ui/{f}")
    # Fetching what it speaks and hears with takes ten seconds here, and nothing is fetched. MOCK_WEAK: a processor that is too old.
    SPEECH = {"there": set(), "at": 0, "what": None}
    VOICES = common.read_json(str(ai / "knowledge/voices.json"))
    HERE = common.read_json(str(ai / "knowledge/speech.json"))["here"]

    def speech(_):
        part = (time.time() - SPEECH["at"]) / 10
        if SPEECH["what"] and part >= 1:
            SPEECH["there"].add(SPEECH["what"])
            SPEECH["what"] = None
        lang = common.load_settings()["language"]
        v = VOICES["voices"][VOICES["languages"][lang]["voice"]]
        return {"strong": "MOCK_WEAK" not in os.environ, "state": {"state": "running", "what": SPEECH["what"], "progress": part, "waiting": 0.4 < part < 0.6} if SPEECH["what"] else {"state": "idle"},
                "voice": {"size": sum(f["size"] for f in v["files"]), "there": "voice" in SPEECH["there"], "credit": v["credit"], "licence": v["licence"]},
                "hear": {"size": 355615679, "there": "hear" in SPEECH["there"], "credit": "NVIDIA Parakeet TDT 0.6B v3, changed; whisper.cpp", "licence": "CC-BY 4.0, https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3"} if lang in HERE else None}

    def speech_do(req):
        if req["do"] == "remove":
            SPEECH["there"].discard(req["what"])
        else:
            SPEECH.update(at=time.time(), what=req["what"] if req["do"] == "fetch" else None)
        return {}
    server.GET["/api/speech"], server.POST["/api/speech"] = speech, speech_do

    def passed_on(path, req, most, wait=8):
        if path != server.ASK:
            raise OSError
        try:
            return HELPER.ask(req)
        except Refused as e:
            return {"error": str(e)}
    server.passed_on = passed_on
    seen_state = server.GET["/api/state"]
    server.GET["/api/state"] = lambda q: {**seen_state(q), "ask": True, "app": True}
if "warn" in sys.argv:          # everything that can be wrong at once
    server.warnings = lambda *a: ["hot", "full", "battery"]
    END = time.time() + 75
    old_state = server.GET["/api/state"]
    server.GET["/api/state"] = lambda q: {**old_state(q), "power": {"left": max(0, int(END - time.time()))}}
server.cmd = lambda *a, **k: "id1"
server.devices = devices
server.terse = lambda text: [["*", USED["ssid"], "82", "WPA2", "5200 MHz", "wlan0"]]
server.STATE.start()
print(f"http://localhost:{server.PORT}/?k=mock", flush=True)
server.Server(("127.0.0.1", server.PORT), server.Handler).serve_forever()
