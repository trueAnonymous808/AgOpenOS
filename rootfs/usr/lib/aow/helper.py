#!/usr/bin/env python3
"""The part of AgOpenOS that runs as root.

  helper.py boot         early at start: directories, network profiles, settings
  helper.py app-select   before the program starts: which copy of it
  helper.py health       after start: confirm the start was good
  helper.py job <name>   one job for the System page; the request is in /run/aow-system/req

A job trusts nothing in its request: whoever can write it is not root.
"""
import contextlib
import grp
import hashlib
import json
import os
import pwd
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (APP_DATA, BadRequest, DATA, DOWNLOAD, JOBS, RUN, SETTINGS, SHARE, SYSRUN,
                    LSBLK, ZONEINFO, clean_settings, is_live, load_settings, parent_disk, read_json,
                    write_json)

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


def lsblk():
    return json.loads(run(*LSBLK))["blockdevices"]


def walk(devs):
    for d in devs:
        yield d
        yield from walk(d.get("children", []))


# ---------------------------------------------------------------- boot

def boot():
    os.makedirs(RUN, exist_ok=True)
    kiosk, sysu, app = (pwd.getpwnam(n) for n in ("kiosk", "aowsys", "agopenweb"))
    # chown only the directory itself: contents already belong to their service.
    for path, user, mode in (("agopenweb", app, 0o755), ("agopenweb/AgOpenWeb", app, 0o755),
                             ("kiosk", kiosk, 0o700), ("system", None, 0o755),
                             ("system/download", sysu, 0o755), ("nm", None, 0o700),
                             ("ssh", None, 0o700), ("apps", None, 0o755)):
        os.makedirs(f"{DATA}/{path}", exist_ok=True)
        os.chmod(f"{DATA}/{path}", mode)
        os.chown(f"{DATA}/{path}", user.pw_uid if user else 0, user.pw_gid if user else 0)

    # A new secret for the page at every start.
    fd = os.open(f"{RUN}/ui-token", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    os.write(fd, secrets.token_urlsafe(32).encode())
    os.fchown(fd, 0, grp.getgrnam("aowui").gr_gid)
    os.close(fd)

    settings = load_settings()
    seed_program(settings["language"], app)
    seed_network()
    apply_settings(settings, early=True)
    seed_clock()


def seed_program(language, user):
    """First start: the program's own touch keyboard on (there is no other), and the language."""
    path = f"{APP_DATA}/appsettings.json"
    if not os.path.exists(path):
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
# A phone or an LTE stick on USB shows up as a network card too: that one is internet.
USBNET = """[connection]
id=usb-internet
uuid=6b8e6a52-7f0a-4b7e-9a55-0a6f3f1c0002
type=ethernet
autoconnect-priority=10

[match]
driver=rndis_host;cdc_ether;cdc_ncm;ipheth;

[ipv4]
method=auto
route-metric=650

[ipv6]
method=auto
route-metric=650
"""


def seed_network():
    for name, text in (("modules", WIRED), ("usb-internet", USBNET)):
        path = f"{DATA}/nm/{name}.nmconnection"
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(text)


def seed_clock():
    """Many cheap tablets lose the time. Never start before the last known time."""
    with contextlib.suppress(OSError):
        last = max(os.path.getmtime(p) for p in
                   (f"{DATA}/state/timesync/clock", f"{SHARE}/version.json") if os.path.exists(p))
        if time.time() < last:
            time.clock_settime(time.CLOCK_REALTIME, last)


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
        extra += '    iifname "wl*" udp dport { 2211, 2222, 9999 } accept\n'
        extra += '    iifname "wl*" tcp dport 5174 accept\n'
    if os.path.exists(f"{RUN}/service"):
        extra += "    tcp dport 22 accept\n"
    subprocess.run(["nft", "-f", "-"], input=FIREWALL.format(extra=extra), text=True, check=True)


def set_brightness(percent):
    base = "/sys/class/backlight"
    for name in os.listdir(base) if os.path.isdir(base) else []:
        with contextlib.suppress(OSError, ValueError):
            top = int(open(f"{base}/{name}/max_brightness").read())
            with open(f"{base}/{name}/brightness", "w") as f:
                f.write(str(max(1, top * percent // 100)))


def in_session(*cmd):
    """Run a tool in the screen's session (sound and display live there)."""
    uid = pwd.getpwnam("kiosk").pw_uid
    env = {"XDG_RUNTIME_DIR": f"/run/user/{uid}", "PATH": "/usr/bin:/bin", "HOME": "/data/kiosk",
           "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus"}
    return quiet("setpriv", "--reuid=kiosk", "--regid=kiosk", "--init-groups", *cmd, env=env)


def set_volume(percent):
    return (in_session("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{percent}%")
            and in_session("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"))


def apply_settings(settings, early=False, before=None):
    before = before or {}
    changed = {k for k in settings if early or settings[k] != before.get(k)}
    if "timezone" in changed:
        with contextlib.suppress(FileNotFoundError):
            os.unlink("/etc/localtime")
        os.symlink(f"{ZONEINFO}/{settings['timezone']}", "/etc/localtime")
        with open("/etc/timezone", "w") as f:
            f.write(settings["timezone"] + "\n")
    if "country" in changed:
        quiet("iw", "reg", "set", settings["country"] or "00")
    if "share" in changed:
        firewall(settings)
    if "brightness" in changed:
        set_brightness(settings["brightness"])
    if "volume" in changed and not early:
        set_volume(settings["volume"])
    if changed & {"rotate", "scale"}:
        with open(f"{RUN}/display.env", "w") as f:
            f.write(f"ROTATE={settings['rotate']}\nSCALE={settings['scale']}\n")
        # wlroots turns touch points with the picture only for a touch screen tied to an output.
        os.makedirs("/run/udev/rules.d", exist_ok=True)
        outputs = [d.split("-", 1)[1] for d in sorted(os.listdir("/sys/class/drm"))
                   if re.fullmatch(r"card\d+-(eDP|DSI|LVDS).*", d)] if os.path.isdir("/sys/class/drm") else []
        with open("/run/udev/rules.d/90-aow-touch.rules", "w") as f:
            if outputs:
                f.write('SUBSYSTEM=="input", ENV{ID_INPUT_TOUCHSCREEN}=="1", '
                        f'ENV{{WL_OUTPUT}}="{outputs[0]}"\n')
        quiet("udevadm", "control", "--reload")
        quiet("udevadm", "trigger", "--subsystem-match=input")
        if not early:
            # The page has to reach its last answer before the screen starts again.
            subprocess.Popen(["systemd-run", "--on-active=2", "systemctl", "restart", "aow-kiosk"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def job_settings(req, report):
    old = load_settings()
    new = clean_settings(req, old)
    write_json(SETTINGS, new)
    apply_settings(new, before=old)
    return new


# ---------------------------------------------------------------- which program copy

def app_select():
    """Use the program update on /data, unless it already failed three starts in a row."""
    chosen, state = "/opt/agopenweb", read_json(f"{APPS}/state.json", {})
    name = state.get("current", "")
    if re.fullmatch(r"[A-Za-z0-9._+-]{1,60}", name) and os.access(f"{APPS}/{name}/AgOpenWeb.Desktop", os.X_OK):
        if state.get("trial"):
            state["tries"] = state.get("tries", 0) + 1
            if state["tries"] > 3:
                state = {"failed": name}
            write_json(f"{APPS}/state.json", state)
        if state.get("current"):
            chosen = f"{APPS}/{name}"
    with open(f"{RUN}/app-dir", "w") as f:
        f.write(chosen)
    # What the page shows and compares with the newest release.
    image = read_json(f"{SHARE}/version.json", {})
    write_json(f"{RUN}/app.json", read_json(f"{chosen}/aow-version.json", None)
               or {"version": image.get("version", ""), "program": image.get("program", "")})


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


def health():
    """Good = the program answers and the page is alive for a while. Then the start is confirmed."""
    good = 0
    for _ in range(100):
        time.sleep(3)
        ok = True
        try:
            urllib.request.urlopen("http://127.0.0.1:5174/", timeout=2).read(64)
            ok = time.time() - os.path.getmtime(f"{SYSRUN}/page-alive") < 30
        except OSError:
            ok = False
        good = good + 1 if ok else 0
        if good >= 6:
            break
    else:
        sys.exit("no good start within five minutes: not confirmed")
    set_volume(load_settings()["volume"])
    if is_live():
        return
    state = read_json(f"{APPS}/state.json", {})
    if state.get("trial"):
        old = state.get("previous")
        write_json(f"{APPS}/state.json", {"current": state["current"], "previous": old})
        for name in os.listdir(APPS):
            if name not in (state["current"], old, "state.json"):
                shutil.rmtree(f"{APPS}/{name}", ignore_errors=True)
    with mounted(own_disk()[1]["AOW-ESP"], ESP):
        env = grubenv_read(f"{ESP}/agopenos/grubenv")
        slot = cmdline("aow.slot")
        want = {k: v for k, v in env.items() if k not in ("aow_trial", "aow_tried", "aow_starts")}
        want["aow_slot"] = slot
        if want != env:
            grubenv_write(f"{ESP}/agopenos/grubenv", want)
    print("start confirmed, slot", slot)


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
    while chunk := src.read(4 * MIB):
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

    dev = {n: p["path"] for n, p in parts.items()}
    if mode == "install":
        run("mkfs.ext4", "-q", "-F", "-m", "1", "-L", "AOW-DATA", dev["AOW-DATA"])
    else:
        quiet("e2fsck", "-fy", dev["AOW-DATA"])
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
            write_json("/run/aow/newdata/system/settings.json", load_settings())
    # Without this entry the firmware still finds EFI/BOOT/BOOTX64.EFI.
    if os.path.isdir("/sys/firmware/efi/efivars"):
        quiet("mount", "-t", "efivarfs", "efivarfs", "/sys/firmware/efi/efivars")
        for line in (subprocess.run(["efibootmgr"], capture_output=True, text=True).stdout or "").splitlines():
            if m := re.match(r"Boot([0-9A-Fa-f]{4})\*? AgOpenOS\b", line):
                quiet("efibootmgr", "-q", "-b", m.group(1), "-B")
        quiet("efibootmgr", "-q", "-c", "-d", path, "-p", "1", "-L", "AgOpenOS",
              "-l", "\\EFI\\agopenos\\shimx64.efi")
    run("sync")
    return {}


# ---------------------------------------------------------------- USB stick

def usb_partitions():
    """Mountable partitions on removable drives, never the system's own disk."""
    tree, out = lsblk(), []
    busy = set()
    for d in walk(tree):
        if any(m for m in d["mountpoints"] or [] if m) or d.get("partuuid") == (cmdline("aow.root") or "-"):
            busy.add(parent_disk(d["path"], tree))
    for disk in tree:
        if disk["path"] in busy or not (disk["tran"] == "usb" or disk["rm"] or disk["hotplug"]):
            continue
        out += [p for p in walk([disk]) if p["fstype"] in ("vfat", "exfat", "ntfs", "ext4")]
    return out


@contextlib.contextmanager
def usb_mounted(write):
    parts = usb_partitions()
    if not parts:
        raise BadRequest("no-usb")
    # Rather a data stick than the small start partition of an installer.
    part = max(parts, key=lambda p: (p["label"] != STICK_LABEL, p["size"]))
    opts = "nosuid,nodev,noexec," + ("rw" if write else "ro")
    fs = {"ntfs": "ntfs3"}.get(part["fstype"], part["fstype"])
    if fs in ("vfat", "exfat"):
        opts += ",iocharset=utf8"
    try:
        with mounted(part["path"], USB, "-t", fs, "-o", opts):
            yield USB
    except subprocess.CalledProcessError as e:
        print(e.stderr, file=sys.stderr)
        raise BadRequest("usb-error") from None


def plain_files(top):
    """Relative paths of regular files under top; links and devices are left out."""
    for root, dirs, names in os.walk(top, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
        for n in sorted(names):
            p = os.path.join(root, n)
            if stat.S_ISREG(os.lstat(p).st_mode):
                yield os.path.relpath(p, top)


def copy_tree(src, dst, report=None):
    names = list(plain_files(src))
    for i, rel in enumerate(names):
        to = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        shutil.copyfile(os.path.join(src, rel), to, follow_symlinks=False)
        if report and i % 20 == 0:
            report("copy", i / len(names))
    return len(names)


def job_usb_export(req, report):
    full = req.get("what") == "full"
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    with usb_mounted(True) as usb:
        dst = f"{usb}/AgOpenOS/{'backup' if full else 'fields'}_{stamp}"
        src = APP_DATA if full else f"{APP_DATA}/Fields"
        os.makedirs(f"{dst}/Fields", exist_ok=True)
        try:
            count = copy_tree(src, dst if full else f"{dst}/Fields", report)
        except OSError as e:
            print(e, file=sys.stderr)
            raise BadRequest("usb-full" if e.errno == 28 else "usb-error") from None
        write_json(f"{dst}/export.json", {"type": "backup" if full else "fields", "files": count})
        run("sync", "-f", usb)
    return {"files": count, "folder": os.path.basename(dst)}


def find_exports(usb):
    """Newest first: our own exports, then a plain Fields folder (also AgOpenGPS's own)."""
    out = []
    base = f"{usb}/AgOpenOS"
    if os.path.isdir(base):
        for n in sorted(os.listdir(base), key=lambda s: s.split("_", 1)[-1], reverse=True):
            if re.fullmatch(r"(backup|fields)_[0-9_-]+", n) and os.path.isfile(f"{base}/{n}/export.json"):
                out.append(f"{base}/{n}")
    return out + [f"{usb}/{n}" for n in ("", "AgOpenGPS", "AgOpenWeb") if os.path.isdir(f"{usb}/{n}/Fields")]


def import_as_program(src, full):
    """Runs as the program's own user, so nothing outside its data can be written."""
    added, kept = 0, 0
    fields = f"{APP_DATA}/Fields"
    os.makedirs(fields, exist_ok=True)
    for name in sorted(os.listdir(f"{src}/Fields")):
        one = f"{src}/Fields/{name}"
        if os.path.islink(one) or not os.path.isdir(one):
            continue
        if os.path.exists(f"{fields}/{name}"):
            kept += 1       # a field that is already here is never overwritten
            continue
        part = f"{fields}/.import-{os.getpid()}"
        shutil.rmtree(part, ignore_errors=True)
        copy_tree(one, part)
        os.makedirs(part, exist_ok=True)
        os.rename(part, f"{fields}/{name}")
        added += 1
    if full:
        for rel in plain_files(src):
            if rel.split(os.sep)[0] != "Fields" and rel != "export.json":
                os.makedirs(os.path.dirname(f"{APP_DATA}/{rel}") or APP_DATA, exist_ok=True)
                shutil.copyfile(f"{src}/{rel}", f"{APP_DATA}/{rel}", follow_symlinks=False)
    print(json.dumps({"added": added, "kept": kept}))


def job_usb_import(req, report):
    full = req.get("what") == "full"
    with usb_mounted(False) as usb:
        found = [e for e in find_exports(usb) if not full or os.path.basename(e).startswith("backup_")]
        if not found:
            raise BadRequest("nothing-to-import")
        report("copy", 0)
        if full:
            run("systemctl", "stop", "agopenweb.service")
        try:
            r = subprocess.run([sys.executable, os.path.abspath(__file__), "import-as-program", found[0],
                                "full" if full else "fields"], user="agopenweb", group="agopenweb",
                               extra_groups=[], capture_output=True, text=True, umask=0o022)
        finally:
            if full:
                run("systemctl", "start", "--no-block", "agopenweb.service")
        if r.returncode:
            print(r.stderr, file=sys.stderr)
            raise BadRequest("usb-error")
        return json.loads(r.stdout)


def job_usb_logs(req, report):
    with usb_mounted(True) as usb:
        os.makedirs(f"{usb}/AgOpenOS", exist_ok=True)
        name = f"AgOpenOS/logs_{time.strftime('%Y-%m-%d_%H-%M-%S')}.txt"
        with open(f"{usb}/{name}", "w", encoding="utf-8") as f:
            f.write(json.dumps(read_json(f"{SHARE}/version.json"), indent=1) + "\n\n")
            f.flush()
            for cmd in (["lspci", "-nnk"], ["lsusb"], ["lsblk", "-o", "NAME,SIZE,MODEL,PARTLABEL,FSTYPE"],
                        ["nmcli", "device"], ["cat", f"{RUN}/fsck.log"],
                        ["journalctl", "--no-pager", "-o", "short-iso", "-n", "20000"]):
                f.write(f"\n===== {' '.join(cmd)}\n")
                f.flush()
                subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)
    return {"folder": name}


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
        names = [n for n in os.listdir(usb) if n.endswith((".aowup", ".aowapp")) and os.path.isfile(f"{usb}/{n}")]
        if not names:
            raise BadRequest("no-update")
        return apply_update(f"{usb}/{max(names, key=lambda n: os.path.getmtime(f'{usb}/{n}'))}", report)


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
    slot = "B" if cmdline("aow.slot") == "A" else "A"
    _, dev = own_disk()
    with mounted(dev["AOW-ESP"], ESP):
        env_path = f"{ESP}/agopenos/grubenv"
        env = grubenv_read(env_path)
        # A half written slot must never be started, also not by hand as "previous version".
        with contextlib.suppress(FileNotFoundError):
            os.unlink(f"{ESP}/agopenos/{slot}/version.json")
        for name, size, sha, src in payload.files():
            if name == "rootfs.squashfs" and size <= SLOT_MIB * MIB:
                copy_checked(src, size, sha, [dev[f"AOW-{slot}"]], lambda f: report("copy", f))
            elif name in ("vmlinuz", "initrd.img"):
                copy_checked(src, size, sha, [f"{ESP}/agopenos/{slot}/{name}"])
            else:
                raise BadRequest("bad-update")
        write_json(f"{ESP}/agopenos/{slot}/version.json", payload.manifest)
        run("sync")
        env.update(aow_slot=slot, aow_trial="1")
        env.pop("aow_tried", None)
        env.pop("aow_failed", None)
        grubenv_write(env_path, env)
    # The new system brings its own program; an older program update must not cover it.
    write_json(f"{APPS}/state.json", {})
    return {"restart": True, "version": payload.manifest["version"]}


def update_app(payload, report):
    version = payload.manifest["version"]
    if not re.fullmatch(r"[A-Za-z0-9._+-]{1,60}", version) or version in ("state.json", "new"):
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
    state = read_json(f"{APPS}/state.json", {})
    if state.get("current") != version:
        shutil.rmtree(f"{APPS}/{version}", ignore_errors=True)
        os.rename(f"{new}/app", f"{APPS}/{version}")
    shutil.rmtree(new, ignore_errors=True)
    write_json(f"{APPS}/state.json",
               {"current": version, "previous": state.get("current"), "trial": True, "tries": 0})
    run("systemctl", "restart", "--no-block", "agopenweb.service")
    run("systemctl", "restart", "--no-block", "aow-health.service")
    return {"restart": False, "version": version}


def job_rollback(req, report):
    """Back to the program before the last update, or to the other system slot."""
    if req.get("what") == "app":
        state = read_json(f"{APPS}/state.json", {})
        if not state.get("current"):
            raise BadRequest("no-previous")
        back = state.get("previous")
        write_json(f"{APPS}/state.json", {"current": back} if back else {})
        run("systemctl", "restart", "--no-block", "agopenweb.service")
        return {"restart": False}
    slot = "B" if cmdline("aow.slot") == "A" else "A"
    with mounted(own_disk()[1]["AOW-ESP"], ESP):
        if not os.path.isfile(f"{ESP}/agopenos/{slot}/version.json"):
            raise BadRequest("no-previous")
        env = grubenv_read(f"{ESP}/agopenos/grubenv")
        env.update(aow_slot=slot, aow_trial="1")
        env.pop("aow_tried", None)
        grubenv_write(f"{ESP}/agopenos/grubenv", env)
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
            req = json.loads(f.read(16384))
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
        put({"id": req_id, "state": "failed", "error": "internal"})
        raise


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "boot":
        boot()
    elif what == "app-select":
        app_select()
    elif what == "health":
        health()
    elif what == "job" and len(sys.argv) == 3:
        job(sys.argv[2])
    elif what == "import-as-program" and len(sys.argv) == 4:
        import_as_program(sys.argv[2], sys.argv[3] == "full")
    else:
        sys.exit(__doc__)
