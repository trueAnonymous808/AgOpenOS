"""What went wrong in the last days, read from the system's log: for the Service page and the saved logs.

An event is {"time", "what", "name", "seconds"}. what: cut, program, screen, part, memory, disk, power,
hot, full, mark (by the driver), lost (a link that worked before, for so many seconds) or cable (the
network cable, likewise).
"""
import json
import re
import subprocess
import time

from common import JOBS

DAYS = 14
OFF = 1800          # a link away for longer than this was switched off, which is no fault
SHORT = 300         # a bad contact comes back sooner than a tractor that was switched off
# Ids of systemd's own messages (systemd-analyze log-messages would show their texts).
FAILED = "d9b373ed55a64feb8242e02dbe79a49c"
STOPPING = "de5b426a63be47a7b6ac3eaac82e2f6f"
SHUTDOWN = "98268866d1d54a499c4e98921d93bc40"
OWN = ("aow-watch.service", "aow-system.service", *(f"aow-do@{job}.service" for job in JOBS))
KINDS = {"agopenweb.service": "program", "aow-kiosk.service": "screen"}
KERNEL = (("memory", re.compile(r"Out of memory: Killed process")),
          ("disk", re.compile(r"I/O error, dev (?!sr|loop|fd)|EXT4-fs error|SQUASHFS error")))
TEXTS = {
    "cut": "the machine went off or froze without being shut down",
    "program": "the guidance program stopped and was started again",
    "screen": "the screen stood still or stopped and was started again",
    "part": "a part of the system broke off",
    "memory": "the memory ran out",
    "disk": "the storage has errors",
    "power": "the power was gone, the machine shut itself down",
    "hot": "the machine was very hot",
    "full": "the storage was nearly full",
    "lost": "no signal",
    "cable": "the network cable lost contact",
    "mark": "MARKED BY THE DRIVER: here something was wrong",
}


def events(entries, boots, now):
    """entries: what journalctl -o json gives, oldest first. boots: what --list-boots gives."""
    out, clean, stopping, lost = [], set(), {}, {}

    def add(when, what, name="", seconds=None):
        out.append({"time": int(when), "what": what, "name": name, "seconds": seconds})
        return out[-1]

    for e in entries:
        boot, text = e.get("_BOOT_ID"), e.get("MESSAGE")
        when, unit = int(e["__REALTIME_TIMESTAMP"]) / 1e6, e.get("UNIT", "")
        text = text if isinstance(text, str) else ""        # a list of numbers when it is no plain text
        own = e.get("_SYSTEMD_UNIT", "")
        if e.get("_TRANSPORT") == "kernel":
            for what, pattern in KERNEL:
                if pattern.search(text):
                    add(when, what)
        elif e.get("MESSAGE_ID") == SHUTDOWN:
            clean.add(boot)
        elif e.get("MESSAGE_ID") == STOPPING:
            stopping[boot, unit] = when
            if unit == "aow-watch.service":
                clean.add(boot)     # nothing but the end of the system stops it
        elif e.get("MESSAGE_ID") == FAILED:
            # Stopped on purpose is no fault, whatever it says at its end. A job tells itself, below.
            asked = when - stopping.get((boot, unit), float("-inf")) < 120
            if boot not in clean and not asked and not (unit.startswith("aow-do@") and e.get("UNIT_RESULT") == "exit-code"):
                what = KINDS.get(unit, "part")
                add(when, what, unit.removesuffix(".service") if what == "part" else "")
        elif own == "aow-watch.service" and text.startswith("the page is silent"):
            add(when, "screen")
        elif own == "aow-watch.service" and text.startswith("the power is gone"):
            add(when, "power")
        elif own.startswith("aow-do@") and text.startswith("job broke off"):
            add(when, "part", own.removesuffix(".service"))
        elif own == "aow-system.service":
            if text == "marked by the driver":
                add(when, "mark")
            elif m := re.fullmatch(r"warning: (hot|full)", text):
                add(when, m[1])
            elif m := re.fullmatch(r"link lost: (\w+)", text):
                if (boot, m[1]) in lost:        # the page's service was started anew: nobody saw it come back
                    out.remove(lost[boot, m[1]])
                lost[boot, m[1]] = add(when - 5, "lost", m[1])
            elif (m := re.fullmatch(r"link back: (\w+) after (\d+) s", text)) and (boot, m[1]) in lost:
                lost.pop((boot, m[1]))["seconds"] = int(m[2])
            elif (m := re.fullmatch(r"cable lost: (\S+) for (\d+) s", text)) and int(m[2]) < SHORT:
                add(when - int(m[2]), "cable", "", int(m[2]))

    running = boots[-1]["boot_id"] if boots else None
    for (boot, _), event in lost.items():
        if boot == running:
            event["seconds"] = max(0, int(now - event["time"]))
        else:
            out.remove(event)       # never came back: the tractor was switched off
    for b in boots[:-1]:
        if b["boot_id"] not in clean and b["last_entry"] / 1e6 > now - DAYS * 86400:
            add(b["last_entry"] / 1e6, "cut")
    return sorted(out, key=lambda e: e["time"], reverse=True)


def summary(found):
    """One row for each kind of fault: when it was the last time, how often, and the longest loss."""
    rows = {}
    for e in found:
        if e["what"] == "lost" and e["seconds"] > OFF:
            continue
        row = rows.setdefault((e["what"], e["name"]), {**e, "count": 0})
        row["count"] += 1
        if e["seconds"] is not None:
            row["seconds"] = max(row["seconds"], e["seconds"])
    return list(rows.values())


def contact(found):
    """Where a loose contact is likely: "cable" (this machine's network cable), "all" (what several modules
    share) or one module. Seen from what was lost together."""
    out, cables = {}, [e for e in found if e["what"] == "cable"]
    lost = [e for e in found if e["what"] == "lost" and e["name"] in ("steer", "machine", "imu", "gps") and e["seconds"] < SHORT]

    def add(where, e):
        row = out.setdefault(where, {"where": where, "count": 0, "time": 0})
        row["count"], row["time"] = row["count"] + 1, max(row["time"], e["time"])

    for e in cables:
        add("cable", e)
    last = None
    for e in sorted(lost, key=lambda e: e["time"]):
        if any(c["time"] - 10 <= e["time"] <= c["time"] + c["seconds"] + 10 for c in cables):
            continue        # it went with the cable
        together = any(o["name"] != e["name"] and abs(o["time"] - e["time"]) <= 6 for o in lost)
        if together and last is not None and e["time"] - last <= 6:
            continue        # counted with the one before
        last = e["time"] if together else last
        add("all" if together else e["name"], e)
    return sorted(out.values(), key=lambda r: -r["count"])


def as_text(found):
    """For the file on the stick, in English for whoever helps."""
    lines = [f"What went wrong in the last {DAYS} days, newest first:"]
    for e in found:
        lines.append(time.strftime("%Y-%m-%d %H:%M:%S  ", time.localtime(e["time"])) + TEXTS[e["what"]]
                     + (f": {e['name']}" if e["name"] else "") + (f", {e['seconds']} s" if e["seconds"] is not None else ""))
    return "\n".join(lines if found else [*lines, "nothing"]) + "\n"


def journal(*args):
    r = subprocess.run(("journalctl", "--no-pager", "-q", "-o", "json", *args), capture_output=True, timeout=60)
    return r.stdout.decode("utf-8", "replace")


# What the log is asked for, each by itself: a loss of power can damage a file of it, and journalctl leaves the whole file out as soon as one of
# the things that it is asked for leads to the damaged place. Asked for all at once, the proper shutdown before that was gone, too, and so was every fault.
ASKED = ((f"MESSAGE_ID={SHUTDOWN}",), (f"MESSAGE_ID={STOPPING}", "UNIT=aow-watch.service"), (f"MESSAGE_ID={STOPPING}", *(f"UNIT={u}" for u in KINDS)),
         (f"MESSAGE_ID={FAILED}",), ("_TRANSPORT=kernel", *(f"PRIORITY={n}" for n in range(4))), tuple(f"_SYSTEMD_UNIT={u}" for u in OWN))


def gather():
    boots = json.loads(journal("--list-boots") or "[]")
    place, entries = {b["boot_id"]: n for n, b in enumerate(boots)}, []
    for match in ASKED:
        for line in journal(f"--since=-{DAYS}d", "--output-fields=MESSAGE,MESSAGE_ID,UNIT,UNIT_RESULT,_SYSTEMD_UNIT,_TRANSPORT,_BOOT_ID", *match).splitlines():
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue        # a line cut off by a power loss
    entries.sort(key=lambda e: (place.get(e.get("_BOOT_ID"), -1), int(e.get("__MONOTONIC_TIMESTAMP", 0))))     # as they came: the clock may have been set in between
    return events(entries, boots, time.time())
