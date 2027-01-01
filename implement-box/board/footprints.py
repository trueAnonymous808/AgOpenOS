"""The footprints that KiCad does not have, after the drawings of the makers of the parts."""
import os

HEAD = '(footprint "{name}" (version 20240108) (generator "box") (layer "F.Cu")\n  (descr "{text}")\n  (attr {attr})\n' \
       '  (fp_text reference "REF**" (at {tx} {ty}) (layer "F.SilkS") (effects (font (size 0.8 0.8) (thickness 0.12))))\n' \
       '  (fp_text value "{name}" (at {tx} {vy}) (layer "F.Fab") (effects (font (size 0.8 0.8) (thickness 0.12))))\n'


def box(x0, y0, x1, y1, layer, width):
    return f'  (fp_rect (start {x0:.3f} {y0:.3f}) (end {x1:.3f} {y1:.3f}) (stroke (width {width}) (type solid)) (fill none) (layer "{layer}"))\n'


def terminal(poles):
    """KEFA KF2EDGR-5.08: holes of 1.6, 1.3 before the rear, 12.2 deep. The plug comes from above (-y)"""
    name, x0, x1 = f"KF2EDGR-5.08-{poles}P", -2.54, (poles - 1) * 5.08 + 2.54
    out = HEAD.format(name=name, text="Pluggable terminal, 5.08 mm, the plug lies flat", attr="through_hole", tx=(x0 + x1) / 2, ty=2.2, vy=-5)
    out += box(x0, -10.9, x1, 1.3, "F.Fab", 0.1) + box(x0 + 0.1, -10.3, x1 - 0.1, 1.5, "F.SilkS", 0.12) + box(x0, -11.1, x1, 1.55, "F.CrtYd", 0.05)
    for i in range(poles):
        out += f'  (pad "{i + 1}" thru_hole {"rect" if i == 0 else "oval"} (at {i * 5.08:.2f} 0) (size 2.6 2.6) (drill 1.6) (layers "*.Cu" "*.Mask"))\n'
    like = f"PhoenixContact_MSTBA_2,5_{poles}-G-5,08_1x{poles:02d}_P5.08mm_Horizontal"
    out += f'  (model "${{KICAD10_3DMODEL_DIR}}/Connector_Phoenix_MSTB.3dshapes/{like}.step" (offset (xyz {(poles - 1) * 5.08:.2f} 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 180)))\n'
    return name, out + ")\n"


def surge():
    """DO-218AB: the small tongue is the cathode (1), the wide plate below is the anode (2)"""
    name = "DO-218AB"
    out = HEAD.format(name=name, text="SM8S series. The plate is the anode", attr="smd", tx=2, ty=-6.6, vy=0)
    out += box(-5.8, -4.25, 7.75, 4.25, "F.Fab", 0.1) + box(-8.7, -5.6, 8.2, 5.6, "F.CrtYd", 0.05)
    out += '  (fp_line (start -8.7 -2.6) (end -8.7 2.6) (stroke (width 0.25) (type solid)) (layer "F.SilkS"))\n'
    out += '  (pad "1" smd rect (at -6.6 0) (size 3.4 3.6) (layers "F.Cu" "F.Paste" "F.Mask"))\n'
    out += '  (pad "2" smd rect (at 2.7 0) (size 10.3 10.5) (layers "F.Cu" "F.Mask"))\n'
    for x in (-2.4, 0.0, 2.4):  # the paste in windows, so that the part does not swim
        for y in (-2.6, 2.6):
            out += f'  (pad "" smd rect (at {2.7 + x * 1.35:.2f} {y}) (size 2.6 4.2) (layers "F.Paste"))\n'
    out += '  (model "${KIPRJMOD}/box.pretty/DO-218AB.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))\n'
    return name, out + ")\n"


def block(*boxes):
    """A plain picture of a part, of boxes: (x0, y0, z0, x1, y1, z1, red, green, blue) in mm. For the parts that KiCad has no picture of"""
    out = "#VRML V2.0 utf8\n"
    for x0, y0, z0, x1, y1, z1, *colour in boxes:
        middle, size = [(x0 + x1) / 5.08, (y0 + y1) / 5.08, (z0 + z1) / 5.08], [(x1 - x0) / 2.54, (y1 - y0) / 2.54, (z1 - z0) / 2.54]
        out += "Transform { translation %.4f %.4f %.4f children Shape { appearance Appearance { material Material { diffuseColor %g %g %g } } " % (*middle, *colour)
        out += "geometry Box { size %.4f %.4f %.4f } } }\n" % tuple(size)
    return out


BLOCKS = {
    "ESP32-S3-WROOM-1U": block((-9, -9.6, 0, 9, 9.6, 0.8, 0.10, 0.10, 0.11), (-7.6, -8.6, 0.8, 7.9, 6.6, 3.2, 0.72, 0.73, 0.75), (4.6, 7.0, 0.8, 7.2, 9.0, 2.0, 0.85, 0.70, 0.30)),
    "DO-218AB": block((-5.8, -4.25, 0.1, 7.75, 4.25, 4.9, 0.10, 0.10, 0.11), (-8.2, -1.5, 0.0, -5.8, 1.5, 0.9, 0.75, 0.75, 0.77), (7.75, -4.0, 0.0, 8.0, 4.0, 0.9, 0.75, 0.75, 0.77)),
    "TS-1187A": block((-2.55, -2.55, 0, 2.55, 2.55, 1.5, 0.75, 0.75, 0.77), (-1.0, -1.0, 1.5, 1.0, 1.0, 2.2, 0.15, 0.15, 0.16)),
    "PG-TSDSO-14": block((-1.95, -2.45, 0.05, 1.95, 2.45, 1.1, 0.10, 0.10, 0.11)),
    "HY911105AE": block((-3.6, -17.3, 0, 12.5, 4.3, 13.4, 0.75, 0.75, 0.77), (-1.5, -17.4, 2.2, 10.4, -17.2, 10.4, 0.08, 0.08, 0.09), (-2.9, -17.4, 1.2, -0.4, -17.2, 3.0, 0.2, 0.7, 0.3), (9.3, -17.4, 1.2, 11.8, -17.2, 3.0, 0.9, 0.7, 0.1)),
    "TYPE-C-31-M-12": block((-4.47, -3.65, 0, 4.47, 3.7, 3.2, 0.75, 0.75, 0.77)),
}


def write(folder):
    os.makedirs(folder, exist_ok=True)
    for name, text in BLOCKS.items():
        with open(os.path.join(folder, name + ".wrl"), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    for name, text in [terminal(3), terminal(4), terminal(6), terminal(8), surge()]:
        with open(os.path.join(folder, name + ".kicad_mod"), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
