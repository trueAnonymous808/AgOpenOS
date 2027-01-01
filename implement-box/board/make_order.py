"""Makes what a maker of boards needs. Needs the Python that comes with KiCad 10, and kicad-cli beside it.
  python make_order.py <folder>     from <folder>/implement-box.kicad_pcb: <folder>/order/ with

gerbers.zip                         the board itself, the same for both sizes
parts-16.csv, places-16.csv         what goes onto it, and where, as JLCPCB wants to have it (BOM and CPL)
parts-8.csv,  places-8.csv          the same for the board with 8 outputs
by-hand.csv                         what has pins that go through the board: they can be soldered at home, and that is cheaper"""
import csv
import os
import re
import shutil
import subprocess
import sys
import zipfile

import pcbnew

import design

THROUGH = ("fuse", "dip", "out", "power", "isobus", "inputs", "rj45")
PLUGS = {"out": ("KF2EDGK-5.08-8P", "C440886"), "inputs": ("KF2EDGK-5.08-6P", "C440884"), "power": ("KF2EDGK-5.08-4P", "C440882"), "isobus": ("KF2EDGK-5.08-3P", "C440881")}  # for the wires
# JLCPCB's pictures of some parts lie turned against KiCad's. These turns are from https://github.com/matthewlai/JLCKicadTools (cpl_rotations_db.csv);
# they show every part on the board before one pays, and there each of these has to be looked at: the dot at pin 1. Two such lists do not agree
# about SOT-23 (180 there and in https://github.com/bennymeg/Fabrication-Toolkit, -90 in the first one since 2024) and the processor (270 or none)
TURNS = [(r"^SOT-223", 180), (r"^SOT-23-6", 180), (r"^SOT-23", 180), (r"^SOT-363", 180), (r"^SOIC-", 270), (r"^LQFP-", 270), (r"^CP_Elec_6.3x7.7", 180), (r"^Infineon_PG-TSDSO", 270),
         (r"^R_Array_Convex_", 90), (r"^TYPE-C-31-M-12", 180)]


def write(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\r\n").writerows(rows)


def listed(parts):
    kinds = {}
    for p in parts:
        kinds.setdefault(p.kind, []).append(p.ref)
    return [(design.KINDS[k][0], ",".join(refs), design.KINDS[k][1].split(":")[1], design.KINDS[k][2], len(refs)) for k, refs in kinds.items()]


def main(folder):
    order = os.path.join(folder, "order")
    shutil.rmtree(order, ignore_errors=True)
    os.makedirs(os.path.join(order, "gerbers"))
    path = os.path.join(folder, "implement-box.kicad_pcb")
    cli = os.path.join(os.path.dirname(sys.executable), "kicad-cli")
    layers = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"
    for what in (["gerbers", "--layers", layers, "--subtract-soldermask", "--no-x2"], ["drill", "--excellon-separate-th", "--format", "excellon"]):
        subprocess.run([cli, "pcb", "export", *what, "-o", os.path.join(order, "gerbers") + os.sep, path], check=True, stdout=subprocess.DEVNULL)
    with zipfile.ZipFile(os.path.join(order, "gerbers.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(os.path.join(order, "gerbers"))):
            z.write(os.path.join(order, "gerbers", name), name)
    print("gerbers.zip:", *sorted(os.listdir(os.path.join(order, "gerbers"))))
    shutil.rmtree(os.path.join(order, "gerbers"))

    places = {fp.GetReference(): fp for fp in pcbnew.LoadBoard(path).GetFootprints()}
    for outputs in (8, 16):
        parts = [p for p in design.fitted(outputs) if p.kind not in THROUGH]
        write(os.path.join(order, f"parts-{outputs}.csv"), [("Comment", "Designator", "Footprint", "JLCPCB Part #", "Quantity"), *listed(parts)])
        rows = [("Designator", "Mid X", "Mid Y", "Layer", "Rotation")]
        for p in parts:
            fp = places[p.ref]
            turn = next((t for pattern, t in TURNS if re.search(pattern, design.KINDS[p.kind][1].split(":")[1])), 0)
            at = fp.GetPosition()
            rows.append((p.ref, f"{pcbnew.ToMM(at.x):.3f}mm", f"{-pcbnew.ToMM(at.y):.3f}mm", "Top", f"{(fp.GetOrientationDegrees() + turn) % 360:g}"))
        write(os.path.join(order, f"places-{outputs}.csv"), rows)
        print(outputs, "outputs:", len(parts), "parts by machine, of", len({p.kind for p in parts}), "kinds,", sum(len(p.nets) for p in parts), "wires at them")
    rows = [("Part", "Where", "Footprint", "LCSC", "Quantity, 8 outputs", "Quantity, 16 outputs")]
    for k in THROUGH:
        (value, refs, foot, code, n), = listed([p for p in design.fitted(16) if p.kind == k])
        rows.append((value, refs, foot, code, sum(p.kind == k for p in design.fitted(8)), n))
        if k in PLUGS:
            rows.append((PLUGS[k][0], "the plug that goes into " + refs, "", PLUGS[k][1], rows[-1][4], n))
    write(os.path.join(order, "by-hand.csv"), rows)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))
