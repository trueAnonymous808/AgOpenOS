"""The machine's own buttons for volume and brightness, and a darker screen while it rests (aow-buttons.service).

Nothing else here listens to them: cage has no such keys, and Chromium leaves them alone. The step goes to
the sound or the backlight at once, to the page through level.json, and to the settings once it is quiet.
"""
import glob
import os
import select
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helper
from common import LIGHT, RUN, SYSRUN, level_now, load_settings, read_json, write_json
from light import Light, lux

KEYS = {113: ("mute", 0), 114: ("volume", -1), 115: ("volume", 1), 224: ("brightness", -1), 225: ("brightness", 1)}
EVENT = struct.Struct("llHHi")      # struct input_event
LEVEL, REST = f"{RUN}/level.json", f"{SYSRUN}/rest"
STEP, LOWEST = 5, {"volume": 0, "brightness": 5, "dim": 5}
HELD = 0.12         # seconds between two steps of a button that is held
TWICE = 0.05        # some machines tell one press through two devices
QUIET = 1.0         # seconds without a press until the setting is written
DARK = 15           # percent of brightness while the machine rests on its battery


def reports(bits):
    """Whether a device has one of the keys. bits: its capabilities/key, words of the kernel's long, highest first."""
    value = 0
    for word in bits.split():
        value = value << struct.calcsize("l") * 8 | int(word, 16)
    return any(value >> code & 1 for code in KEYS)


class Buttons:
    """What a press does. Only the kernel's own repeats count while one is held: a device that is pulled
    out, or never tells that a button was let go, can not run on by itself."""

    def __init__(self):
        self.last = {}          # key: (time of its last step, device)
        self.now = {}           # what is not written yet
        self.night = False      # the brightness buttons set the one for the night

    def event(self, now, device, code, value, saved):
        """The new (what, level) after this event, ("mute", None), or None when it changes nothing."""
        if code not in KEYS or value not in (1, 2):
            return None
        when, who = self.last.get(code, (float("-inf"), device))
        since = now - when if now >= when else float("inf")     # the clock may be set back meanwhile
        if value == 1 and who != device and since < TWICE or value == 2 and (who != device or since < HELD):
            return None
        self.last[code] = (now, device)
        what, way = KEYS[code]
        if what == "mute":
            return None if value == 2 else ("mute", None)
        what = "dim" if what == "brightness" and self.night else what
        level = self.now.get(what, saved()[what] if what not in self.now else 0) + way * STEP
        self.now[what] = min(100, max(LOWEST[what], level))
        return what, self.now[what]


def devices(open_now):
    """Open what has such keys and is new; what is gone is closed where it is read."""
    for path in glob.glob("/sys/class/input/event*"):
        name = os.path.basename(path)
        if name in open_now.values():
            continue
        try:
            with open(f"{path}/device/capabilities/key", encoding="ascii") as f:
                if reports(f.read()):
                    open_now[os.open(f"/dev/input/{name}", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)] = name
        except OSError:
            pass        # pulled out meanwhile


def apply(what, level):
    if what == "mute":
        sink = "@DEFAULT_AUDIO_SINK@"
        if not helper.in_session("wpctl", "set-mute", sink, "toggle"):
            return              # no sound here
        what, level = "volume", 0 if "MUTED" in helper.volume_now() else load_settings()["volume"]
    elif what == "volume":
        helper.set_volume(level)
    write_json(LEVEL, {"what": what, "level": level})


def resting():
    """The page says so again and again: when it stops, for whatever reason, the screen is bright again."""
    try:
        return abs(time.time() - os.stat(REST).st_mtime) < 25
    except OSError:
        return False


class Screen:
    """Brings the brightness to what belongs to the settings and the light. What a person changed shows at
    once; what the light changed comes slowly, a third of the way each time."""

    def __init__(self):
        self.light, self.f, self.shown, self.asked = Light(), None, None, None

    def look(self, settings):
        """How light it is. The page and the root helper read it too."""
        f = self.light.step(time.time(), settings["timezone"], lux()) if settings["auto"] else None
        if f != self.f or (read_json(LIGHT) or {}).get("f") != f:
            write_json(LIGHT, {"f": f})
        self.f = f

    def step(self, settings, dark):
        """The new brightness, None when it is right."""
        want = level_now(settings)
        want = min(DARK, want) if dark else want
        asked = (dark, *(settings[k] for k in ("auto", "brightness", "dim")))
        way = want - self.shown if self.shown is not None else 0
        if asked != self.asked or abs(way) < 3:
            new = want
        else:
            new = self.shown + round(way / 3)
        same, self.shown, self.asked = new == self.shown and asked == self.asked, new, asked
        return None if same else new


def main():
    buttons, open_now, looked, pressed, dark, screen = Buttons(), {}, float("-inf"), 0, None, Screen()
    while True:
        due = time.monotonic() - looked > 2.5
        if (now := resting()) != dark or due or buttons.now:
            dark, settings = now, {**load_settings(), **buttons.now}
            if due:
                devices(open_now)
                screen.look(settings)
                buttons.night = screen.f is not None and screen.f < 0.5
                looked = time.monotonic()
            if (level := screen.step(settings, dark)) is not None:
                helper.set_brightness(level)
        todo = {}
        for fd in select.select(list(open_now), [], [], 0.25 if dark else 0.5 if buttons.now else 3)[0]:
            try:
                data = os.read(fd, EVENT.size * 64)
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if not data:
                os.close(fd)
                del open_now[fd]
                continue
            for sec, usec, kind, code, value in EVENT.iter_unpack(data):
                # The event's own time: what piled up while a step was applied counts as it was pressed.
                if kind == 1 and (new := buttons.event(sec + usec / 1e6, open_now[fd], code, value, load_settings)):
                    todo[new[0]] = new[1]
                    pressed = time.monotonic()
        for what, level in todo.items():
            apply(what, level)
        if buttons.now and time.monotonic() - pressed > QUIET:
            level = buttons.now.get("volume")
            if level is not None and (said := helper.volume_now()) and "MUTED" not in said and f"{level / 100:.2f}" not in said:
                helper.set_volume(level)        # the sound service went back to the old one
            try:
                helper.save_settings(buttons.now)
                buttons.now = {}
            except OSError as e:        # the storage is full: the level holds, and is written later
                print("settings:", e, file=sys.stderr, flush=True)
                pressed = time.monotonic() + 30


if __name__ == "__main__":
    main()
