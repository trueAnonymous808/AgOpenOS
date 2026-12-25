"""What the machine has written down: the work log as a table, and everything that helps to find a fault as one file."""
import contextlib
import json
import os
import re
import stat
import time
import zipfile
from xml.sax.saxutils import escape

from common import APP_DATA, read_json

WORK = f"{APP_DATA}/WorkLog"
TRACE = f"{os.path.dirname(APP_DATA)}/trace"
DAY = re.compile(r"([0-9]{4}-[0-9]{2})-[0-9]{2}\.(?:json|csv)")
SECRET = re.compile(r"password|apikey|token|secret|username", re.I)
TEXTS = (".txt", ".json", ".geojson", ".csv", ".kml")
BIG = 4 << 20
NUMBERS = ("moving", "working", "metres", "area")
ABOUT = """This file was saved on the machine by its driver, to find a fault. Nothing was sent anywhere.

It holds places: where the machine drove, and the fields. It holds no passwords.

version.json      what is installed
machine.txt       the hardware
faults.txt        what went wrong, as the system saw it; moments the driver marked are in it
journal.txt       the log of all parts
system/*.csv      every 10 s: processor, memory, temperature, power, WiFi, network cable
program/*.csv     every second while moving: position, GPS, steering, modules, sections
drive/*.csv       every GPS fix while moving, in AgOpenGPS's own columns (AgOpenGPS can play it back)
worklog/*.json    what was worked on
settings/         the program's settings, vehicles and tools
fields/           boundaries and lines of the fields used in this time, without their worked area
"""


def metric():
    return (read_json(f"{APP_DATA}/appsettings.json") or {}).get("isMetric") is not False


def work_days(most=1000):
    """[{"day", "rows"}], newest first. Rows of the simulator are marked."""
    out = []
    names = os.listdir(WORK) if os.path.isdir(WORK) else []
    for name in sorted((n for n in names if DAY.fullmatch(n) and n.endswith(".json")), reverse=True)[:most]:
        try:
            with open(f"{WORK}/{name}", encoding="utf-8") as f:
                rows = [{**{k: str(r.get(k) or "")[:200] for k in ("field", "job", "kind", "vehicle", "tool", "from", "to")},
                         **{k: max(0, float(r.get(k) or 0)) for k in NUMBERS}, "sim": r.get("sim") is True} for r in json.load(f)]
        except (OSError, ValueError, TypeError, AttributeError, RecursionError):
            continue        # damaged: the other days are still good
        if rows:
            out.append({"day": name[:10], "rows": rows})
    return out


def table(days, titles, name, metric_units=True):
    """The rows of an Excel sheet: numbers stay numbers, whatever the language of the program that opens it."""
    ha, km = (1e4, 1e3) if metric_units else (4046.8564224, 1609.344)
    rows = [titles]
    for d in sorted(days, key=lambda d: d["day"]):
        for r in d["rows"]:
            rows.append([d["day"], r["field"], r["kind"] or r["job"], r["vehicle"], r["tool"], r["from"], r["to"],
                         round(r["moving"] / 3600, 2), round(r["working"] / 3600, 2), round(r["area"] / ha, 2), round(r["metres"] / km, 1)])

    def cell(v, style):
        if isinstance(v, (int, float)):
            return f'<c s="{style}"><v>{v}</v></c>'
        clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", v)
        return f'<c t="inlineStr" s="{style}"><is><t xml:space="preserve">{escape(clean)}</t></is></c>'
    body = "".join("<row>" + "".join(cell(v, int(not i)) for v in row) + "</row>" for i, row in enumerate(rows))
    widths = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate((12, 26, 20, 22, 22, 9, 9, 14, 14, 11, 11), 1))
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel, kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships", "application/vnd.openxmlformats-officedocument.spreadsheetml."
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    return {
        "[Content_Types].xml": f'{head}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{kind}sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{kind}styles+xml"/>'
        f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{kind}worksheet+xml"/></Types>',
        "_rels/.rels": f'{head}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/_rels/workbook.xml.rels": f'{head}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{rel}/styles" Target="styles.xml"/></Relationships>',
        "xl/workbook.xml": f'{head}<workbook xmlns="{main}" xmlns:r="{rel}"><sheets><sheet name="{escape(name)}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/styles.xml": f'{head}<styleSheet xmlns="{main}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="2"><xf fontId="0" xfId="0"/><xf fontId="1" xfId="0" applyFont="1"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": f'{head}<worksheet xmlns="{main}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews>'
        f'<cols>{widths}</cols><sheetData>{body}</sheetData></worksheet>'}


def write_table(f, parts):
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name, text)


def hide(value):
    """Settings without what is secret in them. An empty one stays empty: that it was not set can be the fault."""
    if isinstance(value, dict):
        return {k: "(hidden)" if SECRET.search(k) and isinstance(v, (str, int)) and type(v) is not bool and v else hide(v) for k, v in value.items()}
    return [hide(v) for v in value] if isinstance(value, list) else value


@contextlib.contextmanager
def plain(path):
    """An ordinary file, or None."""
    f = None
    try:
        f = os.fdopen(os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)), "rb")
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            f.close()
            f = None
    except OSError:
        pass
    try:
        yield f
    finally:
        if f:
            f.close()


def put(z, name, path):
    with plain(path) as f:
        if f is None:
            return
        info = zipfile.ZipInfo(name, time.localtime(max(os.fstat(f.fileno()).st_mtime, 315619200))[:6])
        info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
        with z.open(info, "w", force_zip64=True) as to:
            while piece := f.read(1 << 20):
                to.write(piece)


def files(top):
    try:
        with os.scandir(top) as found:
            return sorted((e for e in found if e.is_file(follow_symlinks=False)), key=lambda e: e.name)
    except OSError:
        return []


def add_program(z, since):
    """The program's part. Runs as the program's own user."""
    for folder, top in (("program", TRACE), ("drive", f"{APP_DATA}/Recordings"), ("worklog", WORK)):
        for e in files(top):
            if e.name.endswith((".csv", ".json")) and e.stat().st_mtime >= since:
                put(z, f"{folder}/{e.name}", e.path)
    for folder in ("", "Vehicles", "Tools"):
        for e in files(f"{APP_DATA}/{folder}"):
            if e.stat().st_size > BIG or not (e.name == "appsettings.json" if not folder else e.name.endswith((".json", ".csv"))):
                continue
            to = f"settings/{folder + '/' if folder else ''}{e.name}"
            if e.name.endswith(".csv"):
                put(z, to, e.path)
                continue
            with plain(e.path) as f, contextlib.suppress(ValueError, RecursionError):
                if f:
                    z.writestr(to, json.dumps(hide(json.loads(f.read().decode("utf-8-sig"))), indent=1, ensure_ascii=False))
    try:
        fields = sorted(e.name for e in os.scandir(f"{APP_DATA}/Fields") if e.is_dir(follow_symlinks=False) and not e.name.startswith("."))
    except OSError:
        fields = []
    for field in fields:
        top = f"{APP_DATA}/Fields/{field}"
        jobs = [f"jobs/{e.name}" for e in os.scandir(f"{top}/jobs") if e.is_dir(follow_symlinks=False)] if os.path.isdir(f"{top}/jobs") else []
        found = [(n, e) for n in ("", *jobs) for e in files(f"{top}/{n}")]
        if not any(e.stat().st_mtime >= since for _, e in found):
            continue
        for n, e in found:
            if e.stat().st_size <= BIG and (e.name == "job.json" if n else e.name.endswith(TEXTS)):
                put(z, f"fields/{field}/{n + '/' if n else ''}{e.name}", e.path)
