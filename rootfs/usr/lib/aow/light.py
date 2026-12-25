"""How light it is around the machine, for the brightness that sets itself (buttons.py).

By the light sensor when there is one that works, otherwise by the height of the sun in the time zone's city.
Nothing leaves the machine for that, and no position is needed.
"""
import glob
import math
import os
import re

IIO = os.environ.get("AOW_IIO", "/sys/bus/iio/devices")
ZONES = os.environ.get("AOW_ZONES", "/usr/share/zoneinfo")
SMALL = 0.08        # a change below this is not worth a change of the screen


def number(path, default=None):
    try:
        with open(path, encoding="ascii") as f:
            return float(f.read())
    except (OSError, ValueError):
        return default


def lux():
    """What the sensor says, None without one."""
    for d in sorted(glob.glob(f"{IIO}/iio:device*")):
        if (v := number(f"{d}/in_illuminance_input")) is not None:
            return v
        if (v := number(f"{d}/in_illuminance_raw")) is not None:
            return max(0.0, (v + number(f"{d}/in_illuminance_offset", 0)) * number(f"{d}/in_illuminance_scale", 1))
    return None


def place(timezone):
    """(latitude, longitude) of the time zone's city, None for a zone without one."""
    def degrees(text, whole):
        sign, digits = -1 if text[0] == "-" else 1, text[1:]
        return sign * (int(digits[:whole]) + int(digits[whole:whole + 2]) / 60 + int(digits[whole + 2:] or 0) / 3600)
    for name in ("zone1970.tab", "zone.tab"):
        try:
            with open(f"{ZONES}/{name}", encoding="utf-8") as f:
                for row in (line.rstrip("\n").split("\t") for line in f if not line.startswith("#")):
                    if len(row) > 2 and row[2] == timezone and (m := re.fullmatch(r"([+-]\d+)([+-]\d+)", row[1])):
                        return degrees(m[1], 2), degrees(m[2], 3)
        except OSError:
            pass
    return None


def sun(when, lat, lon):
    """Height of the sun in degrees, good to a fraction of one. when: seconds since 1970."""
    d = when / 86400 - 10957.5
    g, q = math.radians(357.529 + 0.98560028 * d), 280.459 + 0.98564736 * d
    way = math.radians(q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    tilt = math.radians(23.439)
    rise = math.atan2(math.cos(tilt) * math.sin(way), math.cos(way))
    decl = math.asin(math.sin(tilt) * math.sin(way))
    hour = math.radians((18.697374558 + 24.06570982441908 * d) * 15 + lon) - rise
    lat = math.radians(lat)
    return math.degrees(math.asin(math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(hour)))


def part(low, high, value):
    return min(1.0, max(0.0, (value - low) / (high - low)))


class Light:
    """step() gives 0 for night to 1 for day, None when nobody can say."""

    def __init__(self):
        self.works = False          # the sensor has told something other than 0
        self.zone = self.at = None
        self.f = None

    def step(self, now, timezone, seen):
        self.works = self.works or bool(seen)
        if timezone != self.zone:
            self.zone, self.at = timezone, place(timezone)
        if self.works and seen is not None:
            new = part(0.6, 2.5, math.log10(seen + 1))      # 3 lux and 300 lux
        elif self.at:
            new = part(-6, 3, sun(now, *self.at))
        else:
            new = None
        # Both ends are always reached: otherwise the last bit of the way would be missing.
        if new is None or self.f is None or abs(new - self.f) > SMALL or new in (0, 1):
            self.f = new
        return self.f
