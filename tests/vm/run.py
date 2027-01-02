#!/usr/bin/env python3
"""Boots the built stick in QEMU, installs it to an empty virtual disk and tries the result.

  tests/vm/run.py --scenario main|update|repair|remote|together|start --image out/agopenos-V.img.gz --key keys/update.key --out DIR

The image is the one that ships. Only its kernel command line gets a shell on the serial port
(systemd.debug_shell), through which the checks look inside. Needs qemu-system-x86, ovmf, mtools,
openssl. Everything happens on files in --out; no real disk is touched.
"""
import argparse
import base64
import collections
import contextlib
import difflib
import gzip
import hashlib
import itertools
import json
import math
import os
import pathlib
import random
import re
import shutil
import socket
import statistics
import struct
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "rootfs/usr/lib/aow"))
import share  # noqa: E402

TOP = pathlib.Path(__file__).resolve().parents[2]
BOX = 27100         # the letter box for fault data in the scenario faults
RESULTS = []
BAD = (0xd9, 0x48, 0x3b)     # --bad in style.css


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), str(detail)[:300]))
    print(f"[{'ok' if ok else 'FAIL'}] {name} {detail if not ok else ''}", flush=True)
    return ok


def wait(what, seconds, fn, every=2.0):
    end = time.time() + seconds
    while time.time() < end:
        with contextlib.suppress(OSError, RuntimeError, ValueError, KeyError):
            if value := fn():
                return value
        time.sleep(every)
    raise TimeoutError(what)


def near(w, h, pixel, colour, left, top):
    """How many points right of left and below top have nearly this colour. Whole rows at once: point by
    point it takes most of a minute on a busy computer."""
    tables = [bytes(abs(v - c) < 14 for v in range(256)) for c in colour]
    n = 0
    for y in range(top, h):
        row = pixel(left, y, w - left)
        both = [int.from_bytes(row[i::3].translate(t)) for i, t in enumerate(tables)]
        n += (both[0] & both[1] & both[2]).bit_count()
    return n


class VM:
    last = None

    def __init__(self, out, name, disk, ports, stick=None, secure=False, memory=3072, screen=(1280, 800), slow="", module=None, bios=False, pull=False, asleep=None, travels=False, can=False, units=None):
        self.screen = screen
        self.out, self.name, self.ports = out, name, ports
        self.serial_path, self.qmp_path = f"{out}/{name}.ser", f"{out}/{name}.qmp"
        code = "/usr/share/OVMF/OVMF_CODE_4M.ms.fd" if secure else "/usr/share/OVMF/OVMF_CODE_4M.fd"
        vars_ = f"{out}/vars.fd"
        if not os.path.exists(vars_):
            shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.ms.fd" if secure else "/usr/share/OVMF/OVMF_VARS_4M.fd", vars_)
        accel = ["-enable-kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-cpu", "max"]
        web, udp, ctl, ssh, desk = ports
        args = ["qemu-system-x86_64", "-name", name, "-machine", "q35,smm=on" if secure else "q35", *accel,
                "-smp", "2", "-m", str(memory), "-display", "none", "-no-user-config",
                "-global", "driver=cfi.pflash01,property=secure,value=" + ("on" if secure else "off"),
                "-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={code}",
                "-drive", f"if=pflash,format=raw,unit=1,file={vars_}",
                "-device", f"virtio-vga,xres={screen[0]},yres={screen[1]}", "-device", "virtio-multitouch-pci", "-device", "qemu-xhci,id=xhci",
                "-device", "usb-tablet,bus=xhci.0", "-device", "ich9-intel-hda", "-device", "hda-duplex,audiodev=a",
                "-audiodev", "none,id=a", "-device", "virtio-rng-pci",
                "-drive", f"if=none,id=disk,format=raw,file={disk},cache=writeback,discard=unmap{slow}",
                "-device", "nvme,drive=disk,serial=AOWTEST,bootindex=2",
                "-netdev", f"user,id=n,net=192.168.5.0/24,host=192.168.5.2,dhcpstart=192.168.5.10,"
                           f"hostfwd=tcp:127.0.0.1:{web}-192.168.5.10:5174,hostfwd=tcp:127.0.0.1:{ctl}-192.168.5.10:5180,"
                           f"hostfwd=tcp:127.0.0.1:{ssh}-192.168.5.10:22,hostfwd=tcp:127.0.0.1:{desk}-192.168.5.10:21118,hostfwd=udp:127.0.0.1:{udp}-192.168.5.10:9999,hostfwd=tcp:127.0.0.1:{web + 12}-192.168.5.10:{share.PORT}",
                "-device", "e1000e,netdev=n,id=net0", "-object", f"filter-dump,id=d,netdev=n,file={out}/{name}.pcap",
                "-chardev", f"socket,id=s,path={self.serial_path},server=on,wait=off,logfile={out}/{name}.serial.log",
                "-serial", "chardev:s", "-qmp", f"unix:{self.qmp_path},server=on,wait=off"]
        if module:      # one more plug on the same switch, its frames go to and from a Module here
            i = args.index("e1000e,netdev=n,id=net0")
            args[i] = "e1000e,netdev=h0,id=net0"
            for h, other in (("h0", ""), ("h1", ",netdev=n"), ("h2", ",netdev=m")):
                args[i - 1:i - 1] = ["-netdev", f"hubport,id={h},hubid=0{other}"]
            args[i - 1:i - 1] = ["-netdev", "dgram,id=m,local.type=inet,local.host=127.0.0.1,"
                                 f"local.port={module[0]},remote.type=inet,remote.host=127.0.0.1,remote.port={module[1]}"]
        if can:         # an adapter with two channels, on a bus of its own each; wired together inside
            args += ["-object", "can-bus,id=bus0", "-device", "kvaser_pci,canbus=bus0", "-device", "kvaser_pci,canbus=bus0",
                     "-chardev", f"socket,id=adapter,path={out}/adapter.sock,server=on,wait=off", "-device", "usb-serial,bus=xhci.0,chardev=adapter"]
        if pull:        # the network card sits where it can be taken out while the machine runs
            i = next(i for i, a in enumerate(args) if a.startswith("e1000e,"))
            args[i] += ",bus=port1"
            args[i - 1:i - 1] = ["-device", "pcie-root-port,id=port1,chassis=1"]
        for name_, text in (units or {}).items():       # parts of systemd that are there from the first moment, without a change to the image
            args += ["-smbios", f"type=11,value=io.systemd.credential.binary:{name_}={base64.b64encode(text.encode()).decode()}"]
        if travels:     # it goes on on another computer: a processor both have, as old as in the cheapest tablets, and a disk that can move
            args[args.index("-cpu") + 1] = "Westmere,vendor=GenuineIntel"
            i = next(i for i, a in enumerate(args) if a.startswith("filter-dump"))
            del args[i - 1:i + 1]       # hours of packets are too many
        if travels or bios:     # as in an old machine: its BIOS knows no NVMe
            args[args.index("nvme,drive=disk,serial=AOWTEST,bootindex=2")] = "ide-hd,bus=ide.0,drive=disk,serial=AOWTEST,bootindex=2"
        if asleep:
            args += ["-incoming", f"exec:zstd -dc {asleep}"]
        if stick:
            args += ["-drive", f"if=none,id=stick,format=raw,file={stick},snapshot=on",
                     "-device", "usb-storage,bus=xhci.0,drive=stick,removable=on,bootindex=1"]
        if bios:        # QEMU's own SeaBIOS: without the two flash chips and what belongs to them
            args = [a for i, a in enumerate(args) if not any("pflash" in x for x in (a, *args[i + 1:i + 2]))]
        for p in (self.serial_path, self.qmp_path):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(p)
        self.started = time.time()
        VM.last = self
        self.proc = subprocess.Popen(args, stdout=open(f"{out}/{name}.qemu.log", "w"), stderr=subprocess.STDOUT)
        self.qmp_sock = self._connect(self.qmp_path)
        self.qmp_file = self.qmp_sock.makefile("rw")
        self.qmp_file.readline()
        self.qmp("qmp_capabilities")
        self.ser = self._connect(self.serial_path)
        self.n = 0

    def _connect(self, path):
        for _ in range(100):
            if self.proc.poll() is not None:
                raise RuntimeError("qemu ended: " + open(f"{self.out}/{self.name}.qemu.log").read())
            s = socket.socket(socket.AF_UNIX)
            try:
                s.connect(path)
                return s
            except OSError:
                s.close()
                time.sleep(0.1)
        raise RuntimeError(f"no {path}")

    def qmp(self, cmd, **args):
        self.qmp_file.write(json.dumps({"execute": cmd, "arguments": args}) + "\n")
        self.qmp_file.flush()
        while True:
            r = json.loads(self.qmp_file.readline())
            if "error" in r:
                raise RuntimeError(r["error"])
            if "return" in r:
                return r["return"]

    def shot(self, name):
        with contextlib.suppress(RuntimeError):
            self.qmp("screendump", filename=f"{self.out}/{self.name}-{name}.png", format="png")

    def map_drawn(self):
        """The middle of the screen has a picture, not one plain colour. The bare ground is a pattern of even stripes: it can
        have few colours, but none of them covers half of it."""
        w, h, pixel = self.pixels()
        at = [pixel(x, y) for y in range(h // 5, h * 3 // 5, 7) for x in range(w // 4, w * 3 // 4, 7)]
        colours = collections.Counter(at)
        return len(colours) > 20 or len(colours) > 10 and max(colours.values()) < len(at) / 2

    def map_there(self):
        """The map itself, not the logo of the start: beside the middle, where only the map has a texture."""
        w, h, pixel = self.pixels()
        return len({pixel(x, y) for y in range(h // 5, h // 3, 3) for x in range(w // 4, w * 2 // 5, 3)}) > 20

    def screen_among_addresses(self, seconds=30):
        """The screen starts anew while an address of the machine comes and goes as fast as it can, for eight seconds: each time
        Chromium breaks off what it is about to load, if it hears of it (usr/lib/aow/browser). Gives how long the map took, or None."""
        self.sh("systemctl stop aow-kiosk; systemctl stop addresses 2>/dev/null; rm -f /run/user/901/aow-kiosk-fails", 60)
        self.sh("printf '%s\\n' 'd=$(ls /sys/class/net | grep -m1 ^e); n=0; end=$(($(date +%s) + 8))' 'while [ $(date +%s) -lt $end ]; do for i in 1 2 3 4 5; do"
                " ip addr add 10.99.0.1/32 dev $d; ip addr del 10.99.0.1/32 dev $d; n=$((n + 2)); done; done; echo $n >/run/addresses.n' >/run/addresses.sh;"
                " systemd-run -q --collect --unit=addresses sh /run/addresses.sh; systemctl start aow-kiosk", 60)
        begun = time.time()
        time.sleep(2)
        try:
            wait("the map", seconds, self.map_there, 0.3)
        except TimeoutError:
            return None
        return time.time() - begun

    def system_shown(self):
        """The System page: most of the middle is its own dark ground."""
        w, h, pixel = self.pixels()
        at = [pixel(x, y) for y in range(h // 5, h * 9 // 10, 7) for x in range(w // 4, w * 3 // 4, 7)]
        return sum(all(abs(a - b) < 4 for a, b in zip(p, (15, 17, 21))) for p in at) > len(at) * 0.4

    def at(self, x, y):
        """A place on the page (always 1280 wide) as a device position."""
        return (("x", int(x * 32767 / 1280)), ("y", int(y * 32767 * self.screen[0] / 1280 / self.screen[1])))

    def touch(self, x, y):
        """A finger on the touch screen."""
        def mtt(kind, number=1, axis="x", value=0):
            return {"type": "mtt", "data": {"type": kind, "slot": 0, "tracking-id": number, "axis": axis, "value": value}}
        self.qmp("input-send-event", events=[mtt("begin")] + [mtt("data", 1, a, v) for a, v in self.at(x, y)])
        time.sleep(0.1)
        self.qmp("input-send-event", events=[mtt("end", -1)])

    def keys(self, *names):
        for k in names:
            self.qmp("send-key", keys=[{"type": "qcode", "data": k}])
            time.sleep(0.3)

    def pixels(self):
        """(width, height, colour of a pixel)"""
        path = f"{self.out}/screen.ppm"
        self.qmp("screendump", filename=path)
        raw = pathlib.Path(path).read_bytes()
        os.unlink(path)
        head = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", raw)
        w, h, start = int(head.group(1)), int(head.group(2)), head.end()

        def pixel(x, y, n=1):
            at = start + (y * w + x) * 3
            return raw[at:at + 3 * n]
        return w, h, pixel

    def press(self, x, y, seconds=0.1):
        pos = [{"type": "abs", "data": {"axis": a, "value": v}} for a, v in self.at(x, y)]
        btn = lambda down: [{"type": "btn", "data": {"down": down, "button": "left"}}]     # noqa: E731
        self.qmp("input-send-event", events=pos)
        time.sleep(0.2)
        self.qmp("input-send-event", events=btn(True))
        time.sleep(seconds)
        self.qmp("input-send-event", events=btn(False))

    def sh(self, cmd, timeout=30):
        """Run a command in the guest's debug shell; returns its output, raises when it fails."""
        self.n += 1
        mark = f"M{self.n}K"
        self.ser.settimeout(0.05)
        with contextlib.suppress(OSError):
            while self.ser.recv(65536):
                pass
        # The marker is split in the command, so the echo of the command is never taken for it.
        self.ser.sendall(f"\x15{{ {cmd}\n}} 2>&1; echo \"{mark[:1]}\"\"{mark[1:]}:$?:\"\n".encode())
        buf, end = "", time.time() + timeout
        self.ser.settimeout(1)
        while time.time() < end:
            with contextlib.suppress(socket.timeout):
                buf += self.ser.recv(65536).decode(errors="replace")
            if m := re.search(rf"{mark}:(\d+):", buf):
                text = re.sub(r"\x1b\[[?0-9;]*[a-zA-Z]", "", buf[:m.start()]).replace("\r", "")
                if m.group(1) != "0":
                    raise RuntimeError(f"{cmd!r} -> {m.group(1)}: {text[-600:]}")
                return text
        raise TimeoutError(f"{cmd!r}: {buf[-600:]}")

    def ready(self, seconds=150):
        wait("a shell in the guest", seconds, lambda: "uid=0" in self.sh("id", 3))
        self.sh("stty -echo cols 4000; bind 'set enable-bracketed-paste off'; PS1=; PS2=; systemctl --version >/dev/null")

    def out_of(self, cmd, timeout=30):
        return self.sh(cmd, timeout).strip()

    def api(self, path, body=None, timeout=60, token="$(cat /run/aow/ui-token)"):
        data = f"-H 'Content-Type: application/json' -d '{json.dumps(body)}'" if body is not None else ""
        text = self.out_of(f'curl -s -m {timeout} -H "X-AOW-Token: {token}" {data} http://localhost:5180/api/{path}; echo',
                           timeout + 5)
        return json.loads(text[text.index("{"):text.rindex("}") + 1])

    def job(self, name, args=None, timeout=300):
        r = self.api(f"job/{name}", args or {})
        if "error" in r:
            return {"state": "failed", **r}
        r = wait(f"job {name}", timeout, lambda: (s := self.api(f"job/{name}")).get("state") != "running" and s, 1)
        if r["state"] != "done":
            self.journal()
        return r

    def program_up(self, seconds=120):
        return wait("the guidance program", seconds, lambda: self.api("state").get("app"), 1)

    def confirmed(self, seconds=150):
        return wait("a confirmed start", seconds,
                    lambda: self.out_of("systemctl show -P ActiveState aow-health") == "active", 2)

    def sleep_into(self, path):
        """The running machine, memory and all, into a file: VM(asleep=path) goes on from there."""
        self.qmp("stop")
        self.qmp("migrate", uri=f"exec:zstd -T0 -3 -c > {path}")
        wait("the machine in its file", 900, lambda: (s := self.qmp("query-migrate")["status"]) == "completed" or s == "failed" and 1 / 0)
        self.kill()

    def kill(self):
        """Pull the plug."""
        self.proc.kill()
        self.proc.wait()

    def off(self):
        self.sh("systemctl poweroff --no-block")
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.proc.wait(60)
            return True
        self.kill()
        return False

    def plug(self, path, name, speed=0):
        """speed: bytes in a second, for a stick that is to be caught in the middle of something."""
        file = {"driver": "file", "filename": path}
        if speed:
            self.qmp("object-add", **{"qom-type": "throttle-group", "id": name + "-slow", "limits": {"bps-total": speed}})
            file = {"driver": "throttle", "throttle-group": name + "-slow", "file": file}
        self.qmp("blockdev-add", **{"node-name": name, "driver": "raw", "file": file})
        self.qmp("device_add", driver="usb-storage", bus="xhci.0", drive=name, id=name, removable=True)
        wait("the plugged stick", 30, lambda: "vfat" in self.usb())
        self.sh("udevadm settle")

    def usb(self):
        return self.out_of("lsblk -nro TRAN,FSTYPE | grep ^usb || true")

    def journal(self, lines=60):
        """The guest's log into the records, for whatever went wrong."""
        with contextlib.suppress(Exception), open(f"{self.out}/journal-{self.name}.log", "a") as f:
            f.write(self.sh(f"journalctl -b --no-pager -o short-monotonic | tail -n {lines}", 60) + "\n=====\n")

    def unplug(self, name):
        self.qmp("device_del", id=name)
        wait("the stick to be gone", 30, lambda: not self.usb())
        time.sleep(1)
        with contextlib.suppress(RuntimeError):
            self.qmp("blockdev-del", **{"node-name": name})


SHELL = " systemd.debug_shell=/dev/ttyS0"
# (Mounted to read only it would keep the system itself from writing there at that moment.)
FIRST_PART = "$(ls /dev/disk/by-id/*AOWTEST*-part1 | head -n 1)"


class Gaps:
    """How evenly something comes: how many, and the longest wait between two. old: how often a steer module, which looks every
    40 ms (LOOP_TIME of its firmware), would have found nothing new."""

    def __init__(self):
        self.count, self.longest, self.last, self.old = 0, 0, None, 0

    def one(self):
        now = time.monotonic()
        if self.last is not None:
            self.longest = max(self.longest, now - self.last)
            self.old += int((now - self.last) / 0.04)
        self.count, self.last = self.count + 1, now

    def take(self):
        got = self.count, round(self.longest, 2)
        self.count, self.longest, self.old = 0, 0, 0
        return got


class Module:
    """A steer module on the cable, answering as the firmware of the all-in-one board does."""
    MAC = bytes.fromhex("0400e9112233")

    def __init__(self, ports, address):
        self.address, self.heard, self.to, self.silent = address, [], ("127.0.0.1", ports[0]), False
        self.last = {}          # the last message of each kind
        self.steered = Gaps()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", ports[1]))
        threading.Thread(target=self.run, daemon=True).start()

    def send(self, target, data):
        udp = struct.pack(">HHHH", 8888, 9999, 8 + len(data), 0) + data
        head = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0, socket.inet_aton(self.address), socket.inet_aton(target))
        total = sum(struct.unpack(">10H", head))
        while total >> 16:
            total = (total & 0xFFFF) + (total >> 16)
        head = head[:10] + struct.pack(">H", total ^ 0xFFFF) + head[12:]
        self.sock.sendto(b"\xff" * 6 + self.MAC + b"\x08\x00" + head + udp, self.to)

    def run(self):
        while True:
            frame = self.sock.recv(4096)
            if self.silent or len(frame) < 48 or frame[12:14] != b"\x08\x00" or frame[23] != 17 or frame[36:38] != b"\x22\xb8":
                continue
            source, target, data = socket.inet_ntoa(frame[26:30]), socket.inet_ntoa(frame[30:34]), frame[42:]
            net = self.address.rpartition(".")[0]
            if target not in ("255.255.255.255", net + ".255", self.address) or data[:3] != b"\x80\x81\x7f":
                continue        # not for this module, as its network chip sees it
            self.heard.append((source, target, data[3]))
            self.last[data[3]] = data
            if data[3] == 254:
                self.steered.one()
            own = socket.inet_aton(self.address)
            if data[3] == 200:
                self.send(net + ".255", bytes([128, 129, 126, 126, 5, 0, 0, 0, 0, 0, 71]))
            elif data[3] == 202:
                answer = bytes([128, 129, own[3], 203, 7]) + own + socket.inet_aton(source)[:3]
                self.send("255.255.255.255", answer + bytes([sum(answer[2:]) & 255]))


def prepare_stick(image, out):
    stick = f"{out}/stick.img"
    with gzip.open(image) as src, open(stick, "wb") as dst:
        shutil.copyfileobj(src, dst, 4 << 20)
    where = f"{stick}@@1M"
    cfg = subprocess.run(["mtype", "-i", where, "::/EFI/debian/grub.cfg"], check=True, capture_output=True, text=True).stdout
    pathlib.Path(f"{out}/grub.cfg").write_text(re.sub(r"(aow\.live=\S+)", r"\1" + SHELL, cfg))
    subprocess.run(["mcopy", "-o", "-i", where, f"{out}/grub.cfg", "::/EFI/debian/grub.cfg"], check=True)
    return stick


def install(out, stick, ports, secure, by_touch=False, guide=False, used=False, **kw):
    disk = f"{out}/disk.img"
    if not used:
        with open(disk, "wb") as f:
            f.truncate(16 * 1000 ** 3)
    vm = VM(out, "stick", disk, ports, stick=stick, secure=secure, **kw)
    vm.ready(240)
    wait("the installer page", 120, lambda: "alive" in vm.sh("test -e /run/aow-system/page-alive && echo alive"))
    time.sleep(3)
    vm.shot("1-installer")
    check("stick: starts to the installer", vm.api("state")["live"])
    w, h, pixel = vm.pixels()
    check("stick: the page fills the screen", (w, h) == vm.screen and pixel(w - 20, h - 20) == pixel(20, 20) != bytes(3),
          (w, h, pixel(20, 20).hex(), pixel(w - 20, h - 20).hex()))
    disks = vm.api("disks")["disks"]
    check("stick: offers the empty disk and not itself", [d["serial"] for d in disks] == ["AOWTEST"], disks)
    refused = vm.job("install", {"mode": "install", "disk": disks[0]["disk"], "size": 1, "serial": "AOWTEST"})
    check("installer: refuses a disk that is not the confirmed one", refused.get("error") == "disk-gone", refused)
    # The stick is writable here, as in real life; snapshot=on keeps the image file itself unchanged.
    usb = next(d for d in json.loads(vm.out_of("lsblk -J -b -o NAME,PATH,SIZE,SERIAL,TRAN"))["blockdevices"]
               if d["tran"] == "usb")
    refused = vm.job("install", {"mode": "install", "disk": usb["path"], "size": usb["size"],
                                 "serial": usb["serial"] or ""})
    check("installer: refuses to erase the stick it runs from", refused.get("error") == "disk-is-stick", refused)
    begun = time.time()
    if by_touch:
        def language(want):
            try:
                return wait("the language", 6, lambda: vm.api("state")["settings"]["language"] == want, 1)
            except TimeoutError:
                return False
        # The button with the language opens the list: Hungarian is its twelfth, English its first.
        vm.touch(330, 123)
        time.sleep(1.5)
        vm.shot("0-languages")
        vm.touch(909, 284)
        check("touch screen: works", language("hu"))
        time.sleep(1)
        vm.press(330, 123)
        time.sleep(1.5)
        vm.press(371, 164)
        check("mouse: works", language("en"))
        time.sleep(1)
        vm.keys("ret")
        time.sleep(1)
        vm.keys(*["tab"] * 11, "ret")
        check("keyboard: works", language("hu"))
        vm.shot("0-keyboard")
        time.sleep(1)
        vm.press(330, 123)
        time.sleep(1.5)
        vm.press(371, 164)
        language("en")
        time.sleep(1)
        vm.touch(640, 252)
        time.sleep(2)
        vm.shot("2-disks")
        vm.press(640, 124)
        time.sleep(1.5)
        vm.shot("3-confirm")
        vm.press(516, 266, 1)
        time.sleep(1)
        state = json.loads(vm.out_of("cat /run/aow/result/install.json"))
        check("installer: a short press does not erase", state["state"] == "failed", state)
        vm.press(516, 266, 4)
        time.sleep(5)
        vm.shot("4-copying")
        res = wait("the installation", 600, lambda: (s := json.loads(vm.out_of("cat /run/aow/result/install.json")))["state"]
                   != "running" and s)
        time.sleep(2)
        vm.shot("5-ready")
    else:
        res = vm.job("install", {"mode": "install", "disk": disks[0]["disk"], "size": disks[0]["size"], "serial": "AOWTEST"}, 600)
    if not check("installer: installs", res["state"] == "done", res):
        print(vm.out_of("journalctl -b --no-pager -u 'aow-do@*' | tail -40"))
        raise RuntimeError("installation failed")
    print(f"     installed in {time.time() - begun:.0f} s")
    vm.sh(f"mkdir -p /mnt && mount {FIRST_PART} /mnt && sed -i 's|aow.data=[^ ]*|&{SHELL}|' "
          "/mnt/EFI/debian/grub.cfg && umount /mnt")
    if not guide:       # the first steps would cover the map
        vm.sh("mount /dev/disk/by-partlabel/AOW-DATA /mnt && sed -i 's/\"guide\": *true/\"guide\": false/; s/\"reports\": *\"\"/\"reports\": \"no\"/' /mnt/system/settings.json && umount /mnt")
    vm.off()
    return disk


def fills(vm, scale):
    """The page covers the whole screen, at the scale that suits it."""
    w, h, pixel = vm.pixels()
    corners = [pixel(x, y) for x in (6, w - 7) for y in (6, h - 7)]
    said = vm.out_of("journalctl -b --no-pager -o cat -t aow-kiosk | grep '^output=' | tail -n1")
    vm.shot(f"{w}x{h}")
    check(f"screen {vm.screen[0]}x{vm.screen[1]}: found and filled", (w, h) == vm.screen and bytes(3) not in corners
          and f" scale={scale} " in said, (w, h, [c.hex() for c in corners], said))


def boot(out, disk, ports, name, secure=False, **kw):
    vm = VM(out, name, disk, ports, secure=secure, **kw)
    vm.ready()
    return vm


def quiet_start(vm):
    """Watches the screen from switching on to the map: a user must not see lines of text on it."""
    seen, last, logo, name = [], None, False, False
    end = time.time() + 90
    while time.time() < end:
        with contextlib.suppress(RuntimeError, OSError, AttributeError):
            w, h, pixel = vm.pixels()
            # Text begins at the top left, where a logo never is.
            light = sum(min(pixel(x, y)) > 110 for y in range(0, h // 12, 2) for x in range(0, w // 6, 2))
            colours = [len({pixel(x, y) for y in range(h // 3, h * 2 // 3, 5) for x in range(a, b, 5)}) > 20
                       for a, b in ((w * 2 // 5, w * 3 // 5), (w // 6, w // 4))]     # the middle, and beside the logo
            if pixel(w // 100, h // 2) != b"\0\0\0":
                light = 0           # the page is there: what is light now belongs to it
            # The firmware of the virtual machine has a logo too, but no green one.
            logo = logo or any(p[1] > p[0] + 40 and p[1] > p[2] + 40 for p in
                               (pixel(x, y) for y in range(h // 3, h * 2 // 3, 8) for x in range(w * 2 // 5, w * 3 // 5, 8)))
            third = min(w, h) // 3
            if logo and pixel(w // 100, h // 2) == b"\0\0\0":
                name = name or sum(min(pixel(x, y)) > 180 for y in range(h // 2 + third * 54 // 100, h // 2 + third * 74 // 100, 2)
                                   for x in range(w // 2 - third // 2, w // 2 + third // 2, 2)) > 40
            if (w, h, light, *colours) != last:
                last = (w, h, light, *colours)
                seen.append((round(time.time() - vm.started, 1), *last))
                vm.shot(f"0-start-{len(seen):02}")
            if colours[1]:
                break
        time.sleep(0.2)
    print("     screen while starting (s, width, height, light pixels at the top left, middle, beside it):", seen, flush=True)
    check("start: the logo is shown", logo, seen)
    check("start: the name is under it", name)
    check("start: no lines of text", all(s[3] == 0 for s in seen), seen)


def fetch(port, path="/"):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=4) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


UI = pathlib.Path(__file__).resolve().parents[2] / "rootfs/usr/share/aow/ui"
LANGUAGES = ("en", *(p.stem[5:] for p in sorted(UI.glob("lang-*.json"))))


# What the program's page says about its connection: every link, and why one ended.
LINKS = "journalctl -b -u agopenweb -o short-monotonic --no-pager | grep -F '[Browser]' | tail -n 30 | cut -c1-260"


def language(vm):
    """The program and the system speak the same language, wherever it is changed."""
    def both(want):
        try:
            return wait("the language", 60, lambda: want == vm.api("state")["settings"]["language"] == json.loads(
                vm.out_of("cat /data/agopenweb/AgOpenWeb/appsettings.json"))["language"], 1)
        except TimeoutError:
            return False
    vm.job("settings", {"language": "hu"})
    vm.sh("systemctl restart aow-kiosk")
    check("language: the program takes the one of the system", both("hu"))
    time.sleep(3)
    vm.press(83, 93)
    time.sleep(1.5)
    vm.press(234, 196)
    time.sleep(1.5)
    vm.shot("lang-1-list")
    vm.press(234, 135)
    took = both("en")
    if not took:
        # On a busy test machine the page may just have lost the program and be connecting again;
        # what is pressed then is rightly not taken. The list is still open.
        print("     the first press was not taken; the page's own notes:", vm.out_of(LINKS), flush=True)
        vm.press(234, 135)
        took = both("en")
    check("language: the system takes the one chosen in the program", took)
    vm.shot("lang-2-english")
    vm.press(478, 84)
    # For Chinese the list of letters behind :lang= has rare ones no page uses; look for those in the texts.
    chinese = (UI / "lang-zh-hans.json").read_text(encoding="utf-8")
    need = {code: f"lang={code}" for code in LANGUAGES}
    need["zh-hans"] = "charset=" + " ".join(sorted({f"{ord(c):x}" for c in chinese if ord(c) > 0x2e80}))
    missing = [code for code, what in need.items() if not vm.out_of(f"fc-list ':{what}' family | head -n1")]
    check("language: letters for every language", not missing, missing)
    vm.press(28, 170)
    for code in ("ur", "ta", "gu", "ja", "zh-Hans", "uk", "vi"):
        vm.job("settings", {"language": code})
        time.sleep(5)       # the page looks every 3 s
        vm.shot(f"lang-{code}")
    vm.job("settings", {"language": "en"})
    time.sleep(3)
    vm.press(28, 60)


def scenario_main(a, out, ports):
    stick = prepare_stick(a.image, out)
    # The screen of a common 12 inch tablet, where the picture has to be enlarged.
    big = (1920, 1280)
    disk = install(out, stick, ports, True, by_touch=True, screen=big)
    vm = VM(out, "first", disk, ports, secure=True, screen=big, module=(ports[0] + 10, ports[0] + 11))
    quiet_start(vm)
    vm.ready()
    vm.program_up()
    secure = vm.out_of("od -An -t u1 -j4 -N1 /sys/firmware/efi/efivars/SecureBoot-*").strip()
    check("installed: starts with Secure Boot on", secure == "1", secure)
    check("installed: root is read-only squashfs", "squashfs" in vm.out_of("findmnt -no FSTYPE /run/aow/lower || grep aow/lower /proc/mounts || grep squashfs /proc/mounts"))
    check("installed: the map is drawn", wait("the map", 60, vm.map_drawn))
    vm.shot("1-guidance")
    fills(vm, 1.5)
    language(vm)
    vm.press(28, 170)
    time.sleep(3)
    vm.shot("2-system")
    vm.press(150, 40)       # "Before work", the first in the menu
    def red():
        w, h, pixel = vm.pixels()
        return sum(all(abs(a - b) < 12 for a, b in zip(pixel(x, y), BAD)) for y in range(h // 8, h * 3 // 4, 3) for x in range(w // 4, w // 3, 3))
    # As it comes the simulator is on and no module is there, and the page has to say so.
    check("before work: tells what is not right", wait("a red mark", 30, lambda: red() > 10))
    vm.shot("2-before-work")
    check("installed: start is confirmed", vm.confirmed())
    print("    ", vm.out_of("systemd-analyze time | head -n1"))
    print("     first browser at the program, seconds after the kernel:",
          vm.out_of("journalctl -b -u agopenweb -o short-monotonic --no-pager | grep -m1 'connected from' | cut -c1-14 || true"))
    failed = vm.out_of("systemctl --failed --no-legend --plain | cat")
    check("installed: no failed service", failed == "", failed)
    print("     memory:", vm.out_of("free -m | sed -n 2p"))
    print("     the page's connection:", vm.out_of(LINKS), flush=True)

    # Ready was reported, the watchdog is fed, and nothing restarts the program behind our back.
    time.sleep(45)
    unit = vm.out_of("systemctl show -P ActiveState,NRestarts agopenweb; systemctl show -P NRestarts aow-kiosk aow-system | cat").split()
    check("installed: the program is ready and stays up", sorted(unit) == ["0", "0", "0", "active"], unit)

    # Who can reach what over the cable
    check("network: the program answers on the cable", fetch(ports[0]) == 200)
    check("network: the System service does not answer on the cable", fetch(ports[2], "/health") == 0)
    check("network: SSH is off", fetch(ports[3]) == 0)
    check("api: refuses without the token", vm.api("state", token="wrong").get("error") == "forbidden")
    who = vm.out_of("ps -o user= -C AgOpenWeb.Desktop; ps -eo user,args | grep 'start.py server' | grep -v grep | cut -d' ' -f1")
    check("services run without root", "root" not in who, who)
    denied = vm.out_of("runuser -u aowsys -- systemctl --no-ask-password restart ssh.service 2>&1; "
                       "runuser -u aowsys -- systemctl --no-ask-password start aow-do@boot.service 2>&1; true")
    check("privileges: aowsys can not start other units", denied.lower().count("denied") + denied.count("authentication") >= 2, denied)

    # Module traffic
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    before = int(vm.out_of("awk '/^Udp:/{n++; if(n==2) print $2}' /proc/net/snmp"))
    for _ in range(50):
        udp.sendto(bytes([0x80, 0x81, 0x7E, 0xFD, 8] + [0] * 8 + [0x83]), ("127.0.0.1", ports[1]))
        time.sleep(0.01)
    after = int(vm.out_of("awk '/^Udp:/{n++; if(n==2) print $2}' /proc/net/snmp"))
    check("modules: UDP 9999 reaches the program", after - before >= 45, after - before)
    r = vm.job("cable")["result"]
    check("cable: says that no module speaks", r["state"] == "silent", r)
    stop = threading.Event()

    def speak():
        while not stop.wait(0.3):
            udp.sendto(bytes([0x80, 0x81, 0x7E, 126, 5, 0, 0, 0, 0, 0, 71]), ("127.0.0.1", ports[1]))
    threading.Thread(target=speak, daemon=True).start()
    r = vm.job("cable")["result"]
    stop.set()
    check("cable: finds a module", r["state"] == "ok" and [h["kinds"] for h in r["heard"] if h["ip"] == "192.168.5.2"] == [["steer"]], r)
    module = other_range(vm, (ports[0] + 10, ports[0] + 11))
    pcap = open(f"{out}/first.pcap", "rb").read()
    check("cable: asks the modules as AgIO does", bytes([255, 255, 255, 255]) in pcap and bytes([0x80, 0x81, 0x7F, 202, 3, 202, 202, 5, 0x47]) in pcap)
    check("modules: the program sends to 192.168.5.255:8888",
          bytes([192, 168, 5, 10, 192, 168, 5, 255]) + b"" in pcap and b"\x22\xb8" in pcap)

    # Crashes
    old = vm.out_of("pidof AgOpenWeb.Desktop")
    vm.sh("kill -KILL $(pidof AgOpenWeb.Desktop)")
    begun = time.time()
    new = wait("the program again", 40, lambda: (p := vm.out_of("pidof AgOpenWeb.Desktop || true")) and p != old and vm.api("state")["app"] and p, 0.5)
    check("crash: the program starts again by itself", new, f"{time.time() - begun:.0f} s")
    vm.sh("pkill -KILL -o chromium; rm -f /run/aow-system/page-alive")
    check("crash: the screen starts again by itself",
          wait("the page again", 60, lambda: "y" in vm.out_of("test -e /run/aow-system/page-alive && echo y || true"), 0.5))
    begun = time.time()         # a busy test machine takes its time to load the page
    drawn = wait("the map", 60, vm.map_drawn)
    check("crash: the map is drawn again", drawn, f"{time.time() - begun:.0f} s")
    vm.shot("3-after-crashes")

    # Frozen, not ended: the browser's processes stand still and nothing ends by itself.
    # The watch looks every 5 s; a screen it has not yet seen alive would get two minutes to start.
    time.sleep(12)
    old, begun = vm.out_of("systemctl show -P InvocationID aow-kiosk"), time.time()
    vm.sh("pkill -STOP chromium; rm -f /run/aow-system/page-alive")
    check("freeze: a frozen screen is started again",
          wait("the page again", 120, lambda: "y" in vm.out_of("test -e /run/aow-system/page-alive && echo y || true"), 1)
          and vm.out_of("systemctl show -P InvocationID aow-kiosk") != old, f"{time.time() - begun:.0f} s")
    check("freeze: the map is drawn again", wait("the map", 60, vm.map_drawn))

    # What went wrong is told: the crashes above, and a signal that was there and went away.
    # The page has just been loaded and tells its own signals at any moment: it holds still meanwhile,
    # shorter than what counts as frozen.
    vm.sh("pkill -STOP chromium")
    time.sleep(1)
    vm.api("links", {"gps": True, "steer": True})
    vm.api("links", {"gps": False, "steer": True})
    time.sleep(12)
    vm.api("links", {"gps": True, "steer": True})
    vm.sh("pkill -CONT chromium")
    vm.sh("echo '<3>I/O error, dev sdz, sector 8 op 0x0:(READ)' >/dev/kmsg")
    begun = time.time()
    rows = {(r["what"], r["name"]): r for r in vm.api("report")["rows"]}
    print("     asking for the report took", f"{time.time() - begun:.1f} s")
    check("report: names each fault, and no other", rows.keys() == {("program", ""), ("screen", ""), ("lost", "gps"), ("disk", "")}, rows)
    check("report: how long the signal was away", 8 <= rows.get(("lost", "gps"), {"seconds": 0})["seconds"] <= 25, rows)
    vm.press(28, 170)
    time.sleep(2)
    vm.press(150, 744)      # Service in the menu
    time.sleep(6)
    vm.shot("4-went-wrong")
    vm.press(28, 60)        # back to the map: how bright it is is looked at next
    time.sleep(3)
    m = vm.api("machine")
    check("service: the machine tells about itself", m["model"] and m["cpu"] and m["memory"] > 2e9 and m["size"] > m["free"] > 1e9, m)

    # No backlight here, as with a monitor on a cable: the page makes the picture darker.
    def light():
        w, h, pixel = vm.pixels()
        return sum(sum(pixel(x, y)) for y in range(5, h, 40) for x in range(5, w, 40))
    bright = light()
    vm.touch(28, vm.screen[1] * 1280 / vm.screen[0] - 20)     # the clock, for its slider
    time.sleep(2)
    vm.shot("quick")
    vm.job("settings", {"brightness": 30})
    vm.sh("systemctl restart aow-kiosk")
    check("monitor: gets darker without a backlight", wait("a darker picture", 60, lambda: vm.map_drawn() and light() < bright * 0.6), bright)
    vm.shot("dark")
    vm.job("settings", {"brightness": 100})
    vm.sh("systemctl restart aow-kiosk")
    wait("the page", 60, vm.map_drawn)

    hardware_buttons(vm)
    by_light(vm, light)
    wifi(vm)
    loose_contact(vm, module)
    pin_lock(vm)
    mobile(vm)
    have = vm.api("test")
    check("test page: what this machine has", have["wired"] == 1 and have["usb"] and have["light"] is None and not have["care"], have)

    # Settings that survive, then the plug is pulled in the middle of writing
    check("settings: saved", vm.job("settings", {"timezone": "Europe/Budapest", "country": "HU", "volume": 40})["state"] == "done")
    r = vm.api("wired", {"mode": "static", "address": "192.168.5.11", "prefix": 24})
    check("cable: another address", r.get("address") == "192.168.5.11" and "192.168.5.11" in vm.out_of("ip -4 addr"), r)
    vm.api("wired", {"mode": "auto"})
    check("cable: automatic address", wait("dhcp", 30, lambda: "dynamic" in vm.out_of("ip -4 addr show scope global")))
    vm.api("wired", {"mode": "static", "address": "192.168.5.10", "prefix": 24})
    svc = vm.job("service-on")
    check("service: SSH on, with a password", svc["state"] == "done" and wait("ssh", 15, lambda: vm.out_of("ss -ltn | grep -c :22")), svc)
    check("service: SSH off again", vm.job("service-off")["state"] == "done" and vm.out_of("ss -ltn | grep -c ':22 ' || true") == "0")
    vm.sh("runuser -u agopenweb -- mkdir -p /data/agopenweb/AgOpenWeb/Fields/Test && "
          "runuser -u agopenweb -- sh -c 'echo kept >/data/agopenweb/AgOpenWeb/Fields/Test/note.txt' && sync")
    for i in range(3):
        vm.sh("runuser -u agopenweb -- sh -c 'i=0; while :; do i=$((i+1)); head -c 300000 /dev/urandom "
              ">/data/agopenweb/AgOpenWeb/junk$((i%50)); done' >/dev/null 2>&1 &")
        time.sleep(15)      # by then this start is in the log on the disk (aow-watch.service)
        vm.kill()
        vm = boot(out, disk, ports, f"cut{i}", secure=True)
        vm.program_up()
        (own_wifi_again, known_wifi_first, own_wifi_when_alone)[i](vm)
    s = vm.api("state")
    check("power cut x3: starts, data and settings are there",
          "kept" in vm.out_of("cat /data/agopenweb/AgOpenWeb/Fields/Test/note.txt") and not s["dataFailed"]
          and s["settings"]["timezone"] == "Europe/Budapest", s)
    cuts = [r["count"] for r in vm.api("report")["rows"] if r["what"] == "cut"]
    check("report: every loss of power is in it", cuts == [3], cuts)
    print("     fsck:", vm.out_of("cat /run/aow/fsck.log")[-300:])
    check("log: earlier starts are kept", int(vm.out_of("journalctl --list-boots --no-pager | grep -c .")) >= 4)
    power_gone(vm)


def hardware_buttons(vm):
    """The volume buttons of a tablet: here those of the keyboard."""
    def sound():
        return vm.out_of("setpriv --reuid=kiosk --regid=kiosk --init-groups env XDG_RUNTIME_DIR=/run/user/901 wpctl get-volume @DEFAULT_AUDIO_SINK@")
    vm.job("settings", {"volume": 70})
    vm.keys("volumedown", "volumedown", "volumedown")
    check("buttons: the volume goes down", wait("less volume", 10, lambda: "0.55" in sound(), 0.5), sound())

    def bar():
        """The panel with the level lies on the map: its own colour (--panel) at both ends. Dark is not enough: the map is, at night."""
        w, _, pixel = vm.pixels()
        return all(abs(a - b) < 4 for x in (500, 640, 780) for a, b in zip(pixel(x * w // 1280, 72 * w // 1280), (22, 27, 36)))
    time.sleep(8)       # a page that was just loaded listens after 6 s (levels() in app.js)
    wait("no bar", 8, lambda: not bar(), 0.3)       # that of the steps before is gone
    vm.keys("volumeup")
    shown = False
    with contextlib.suppress(TimeoutError):
        shown = wait("the bar", 5, bar, 0.1)
    vm.shot("volume")
    check("buttons: a bar shows the level, and goes again", shown and wait("no bar", 8, lambda: not bar(), 0.3),
          vm.out_of("ls -l /run/aow/level.json; cat /run/aow/level.json; journalctl -u aow-buttons -u aow-system -n 8 --no-pager"))
    check("buttons: and up, and it is kept", wait("the setting", 10, lambda: vm.api("state")["settings"]["volume"] == 60, 0.5) and "0.60" in sound(), sound())
    # Many levels one after the other: the sound service must follow each.
    got = vm.out_of("cd /usr/lib/aow && python3 -c \"import helper, time; b = time.time(); r = [helper.set_volume(20 + i * 35 % 80) for i in range(40)]; "
                    "r += [helper.set_volume(60)]; print('levels', r.count(True), round(time.time() - b, 1))\" 2>&1", 180)
    print("     ", got, flush=True)
    check("buttons: the sound follows every level", "levels 41 " in got, got)
    vm.keys("audiomute")
    muted = wait("no sound", 10, lambda: "MUTED" in sound(), 0.5)
    vm.keys("audiomute")
    check("buttons: mute, and back", muted and wait("sound again", 10, lambda: "MUTED" not in sound() and "0.60" in sound(), 0.5), sound())


def other_range(vm, wires):
    """A module that keeps another address range: found, and one press later the program talks with it."""
    module = Module(wires, "192.168.1.126")
    time.sleep(3)
    check("other range: the program does not reach the module", not module.heard, module.heard[-3:])
    r = vm.job("cable")["result"]
    row = [h for h in r["heard"] if h["ip"] == module.address]
    check("other range: the check finds it and knows an address", r["state"] == "range" and r["use"] == "192.168.1.10"
          and row and row[0]["kinds"] == ["steer"] and not row[0]["same"], r)
    vm.api("wired", {"mode": "static", "address": r["use"] or "192.168.1.10", "prefix": 24, "gateway": ""})
    begun = time.time()
    check("other range: the program finds the module by itself then", wait(
        "the program's hello", 60, lambda: ("192.168.1.10", "192.168.1.255", 200) in module.heard, 0.5), f"{time.time() - begun:.0f} s")
    r = vm.job("cable")["result"]
    check("other range: the check is content now", r["state"] == "ok", r)
    module.address = "192.168.1.10"
    r = vm.job("cable")["result"]
    check("other range: two with the same address are told", r["state"] == "twice" and r["use"] == "192.168.1.11", r)
    module.address = "192.168.5.126"
    vm.api("wired", {"mode": "static", "address": "192.168.5.10", "prefix": 24, "gateway": ""})
    check("other range: and back", wait("the program's hello", 60, lambda: ("192.168.5.10", "192.168.5.255", 200) in module.heard, 0.5))
    return module


def loose_contact(vm, module):
    """A plug that is moved: the page tells at once which one, and the log tells it later."""
    def now():
        return vm.api("job/cable").get("step") or {}
    vm.api("job/cable", {"watch": True})
    check("contact: steady", wait("the module", 20, lambda: isinstance(now(), dict) and now().get("modules") == [["steer", 0, True]], 0.5), now())
    module.silent = True
    lost = wait("the module's silence", 15, lambda: now()["modules"] == [["steer", 1, False]] and now(), 0.5)
    check("contact: a module that falls silent", lost["cable"] == [0, True], lost)
    module.silent = False
    wait("the module", 15, lambda: now()["modules"] == [["steer", 1, True]], 0.5)
    vm.qmp("set_link", name="net0", up=False)
    gone = wait("the cable's loss", 15, lambda: now()["cable"] == [1, False] and now(), 0.5)
    time.sleep(4)
    vm.qmp("set_link", name="net0", up=True)
    back = wait("the cable", 20, lambda: now()["cable"] == [1, True] and now()["modules"][0][2] and now(), 0.5)
    check("contact: the cable itself, and no module is blamed", gone and back["modules"] == [["steer", 1, True]], back)
    vm.api("cable-stop", {})
    check("contact: ends when asked to", wait("the end", 10, lambda: vm.api("job/cable")["state"] == "done", 0.5))
    where = wait("the log", 20, lambda: [c for c in vm.api("report")["contact"] if c["where"] == "cable"])
    check("contact: the cable is named later, too", where[0]["count"] == 1, vm.api("report"))
    wait("the address again", 30, lambda: "192.168.5.10" in vm.out_of("ip -4 addr"))


def by_light(vm, light):
    """The brightness follows the light: here a made-up sensor, and a picture made darker by the page."""
    vm.sh("mkdir -p /run/fakelight/iio:device0 && echo 2000 >/run/fakelight/iio:device0/in_illuminance_input && "
          "mkdir -p /run/systemd/system/aow-buttons.service.d && printf '[Service]\\nEnvironment=AOW_IIO=/run/fakelight\\n' "
          ">/run/systemd/system/aow-buttons.service.d/fake.conf && systemctl daemon-reload && systemctl restart aow-buttons")
    vm.job("settings", {"auto": True, "brightness": 100, "dim": 25})
    check("light: bright by day", wait("the light", 40, lambda: vm.api("state")["light"] == 1))
    vm.press(28, 60)
    time.sleep(6)
    bright = light()
    vm.sh("echo 0 >/run/fakelight/iio:device0/in_illuminance_input")
    check("light: night is seen", wait("the dark", 15, lambda: vm.api("state")["light"] == 0))
    check("light: the picture gets darker", wait("a darker picture", 30, lambda: light() < bright * 0.6), (bright, light()))
    vm.job("settings", {"auto": False})
    check("light: switched off, it is as bright as before", wait("a bright picture", 30, lambda: light() > bright * 0.8), (bright, light()))


def pin_lock(vm):
    check("pin: set", vm.job("pin", {"pin": "2468"})["state"] == "done" and vm.api("state")["pin"])
    check("pin: only its service can read it, and the request is gone",
          vm.out_of("stat -c '%U %G %a' /data/system/pin.json; ls /run/aow-system/req").split()[:3] == ["root", "aowsys", "640"]
          and "pin.json" not in vm.out_of("ls /run/aow-system/req"))
    check("pin: what is locked is refused", vm.job("settings", {"poweroff": 5}).get("error") == "locked"
          and vm.api("wired", {"mode": "auto"}).get("error") == "locked" and vm.job("pin", {"pin": ""}).get("error") == "locked")
    check("pin: the rest is not", vm.job("settings", {"volume": 45})["state"] == "done")
    check("pin: a wrong one", vm.api("unlock", {"pin": "1111"}).get("error") == "pin-wrong")
    check("pin: the right one", vm.api("unlock", {"pin": "2468"}) == {} and vm.job("settings", {"poweroff": 5})["state"] == "done")
    vm.job("settings", {"poweroff": 0})
    check("pin: taken away", vm.job("pin", {"pin": ""})["state"] == "done" and not vm.api("state")["pin"])


def power_gone(vm):
    """A made-up battery and plug: the machine shuts down some minutes after the plug is out."""
    vm.sh("mkdir -p /run/fake/BAT0 /run/fake/AC && cd /run/fake && echo Battery >BAT0/type && echo Discharging >BAT0/status && "
          "echo 80 >BAT0/capacity && echo 100 >BAT0/charge_control_end_threshold && echo 95 >BAT0/charge_control_start_threshold && echo Mains >AC/type && echo 1 >AC/online && "
          "for u in aow-watch aow-system aow-do@; do mkdir -p /run/systemd/system/$u.service.d && "
          "printf '[Service]\\nEnvironment=AOW_SUPPLIES=/run/fake\\n' >/run/systemd/system/$u.service.d/fake.conf; done; "
          "systemctl daemon-reload; systemctl restart aow-watch aow-system")
    vm.program_up()
    limits = "grep -h . /run/fake/BAT0/charge_control_end_threshold /run/fake/BAT0/charge_control_start_threshold"
    check("charge: stops at 80 %", vm.api("state")["care"] and vm.job("settings", {"care": True})["state"] == "done"
          and vm.out_of(limits).split() == ["80", "75"], vm.out_of(limits))
    check("charge: and as before", vm.job("settings", {"care": False})["state"] == "done" and vm.out_of(limits).split() == ["100", "95"], vm.out_of(limits))
    vm.job("settings", {"poweroff": 2})
    wait("the watch", 60, lambda: "python3" in vm.out_of("ps -o comm= -p $(systemctl show -P MainPID aow-watch)"))
    time.sleep(8)
    check("power: nothing happens while it is there", vm.api("state")["power"] is None)
    vm.sh("echo 0 >/run/fake/AC/online")
    left = wait("the countdown", 20, lambda: vm.api("state")["power"])["left"]
    check("power: gone, it counts down", 90 <= left <= 120, left)
    vm.api("stay-on", {})
    check("power: the person can stop it", wait("no countdown", 15, lambda: vm.api("state")["power"] is None))
    vm.sh("echo 1 >/run/fake/AC/online; sleep 7; echo 0 >/run/fake/AC/online")
    begun = time.time()
    wait("the last minute", 90, lambda: 0 < (vm.api("state")["power"] or {"left": 0})["left"] < 50, 3)
    vm.shot("power-gone")
    try:
        vm.proc.wait(100)
    except subprocess.TimeoutExpired:
        vm.journal()
        vm.kill()
        check("power: shuts down by itself", False)
        return
    check("power: shuts down by itself", 100 < time.time() - begun < 170, f"{time.time() - begun:.0f} s")


def wifi(vm):
    """A made-up radio pair in the kernel: an access point on one, the terminal on the other."""
    try:
        vm.sh("modprobe mac80211_hwsim radios=2 && sleep 3 && nmcli device | cat")
        vm.sh("nmcli connection add type wifi ifname wlan1 con-name ap autoconnect no ssid 'Test: farm' "
              "802-11-wireless.mode ap 802-11-wireless.band bg wifi-sec.key-mgmt wpa-psk wifi-sec.psk secretpass1 "
              "ipv4.method shared && nft insert rule inet aow input iifname wlan1 accept && nmcli --wait 30 connection up ap", 45)
        nets = wait("the network in the list", 60, lambda: [n for n in vm.api("wifi/scan", {})["networks"] if n["ssid"] == "Test: farm"])
        check("wifi: found by the scan", "WPA2" in nets[0]["security"], nets)
        r = vm.api("wifi/connect", {"ssid": "Test: farm", "password": "wrongpass1", "security": "WPA2"}, 70)
        check("wifi: a wrong password is reported", r.get("error") == "wifi-failed", r)
        check("wifi: and not kept", "Test: farm" not in vm.api("wifi")["saved"])
        r = vm.api("wifi/connect", {"ssid": "Test: farm", "password": "secretpass1", "security": "WPA2"}, 70)
        check("wifi: connects", r == {}, r)
        check("wifi: has an address", wait("an address", 20, lambda: "10.42." in vm.out_of("ip -4 addr show wlan0")))
        via = vm.out_of("ip route get 1.1.1.1; ip route get 192.168.5.126")
        check("wifi and cable together: internet on WiFi, modules on the cable",
              re.search(r"1\.1\.1\.1 .*dev wlan0", via) and re.search(r"5\.126 dev e", via), via)
        closed = vm.out_of("nft list chain inet aow input")
        check("wifi: other devices are kept out until allowed", 'iifname "wl*"' not in closed)
        vm.job("settings", {"share": True})
        check("wifi: and let in when allowed", 'iifname "wl*" tcp dport 5174' in vm.out_of("nft list chain inet aow input"))
        page = vm.api("wifi")["page"]
        check("wifi: the page tells its address for a phone", re.fullmatch(r"http://10\.42\.\d+\.\d+:5174", page)
              and vm.out_of(f"curl -s -m 10 -o /dev/null -w '%{{http_code}}' {page}/") == "200", page)
        name = wait("the name", 20, lambda: vm.api("phone")["name"])
        check("wifi: and its name", name == "http://agopenos.local:5174" and vm.api("phone")["ssid"] == "Test: farm" and
              vm.out_of("curl -s -m 10 -o /dev/null -w '%{http_code}' -H 'Host: agopenos.local:5174' http://127.0.0.1:5174/") == "200", name)
        # What a phone does: it asks everybody on the network for this name, and again after a second (RFC 6762, 5.2): the one that has
        # just begun to answer for it first asks for a moment whether another machine has it.
        ask = ("import socket; s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(1); "
               "s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton('192.168.5.10')); "
               "s.sendto(bytes([0, 7, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 8]) + b'agopenos' + bytes([5]) + b'local' + bytes([0, 0, 1, 0, 1]), ('224.0.0.251', 5353)); "
               "print(socket.inet_ntoa(s.recv(999)[-4:]))")
        got = vm.out_of(f'for i in 1 2 3 4 5; do python3 -c "{ask}" 2>&1 | tail -n1 | tee /run/named; grep -q ^192 /run/named && break; done').split("\n")[-1]
        check("wifi: the name is answered", got == "192.168.5.10", got)
        vm.job("settings", {"share": False})
        check("wifi: and no more when others are kept out", wait("silence", 15, lambda: vm.api("phone")["name"] == "")
              and "5353" not in vm.out_of("nft list chain inet aow input"))
        vm.api("wifi/forget", {"ssid": "Test: farm"})
        check("wifi: forgotten", "Test: farm" not in vm.api("wifi")["saved"])
        vm.sh("nmcli connection delete ap | cat")

        # The terminal's own WiFi, and the other radio as the phone.
        check("own wifi: off as it comes", vm.job("hotspot")["result"]["on"] is False)
        r = vm.job("hotspot", {"on": True})
        check("own wifi: starts", r["state"] == "done" and r["result"]["on"], r)
        own = r["result"]
        card = json.loads(vm.out_of("cat /data/state/hotspot.json"))["card"]
        other = {"wlan0": "wlan1", "wlan1": "wlan0"}[card]
        wait("the phone to see it", 60, lambda: own["ssid"] in vm.out_of(f"nmcli -g SSID device wifi list ifname {other} --rescan yes | cat"), 3)
        vm.sh(f"nmcli --wait 40 device wifi connect {own['ssid']} password {own['password']} ifname {other} name phone", 60)
        check("own wifi: a phone gets an address", "10.42.0." in vm.out_of(f"ip -4 addr show {other}"))
        rules = vm.out_of("nft list chain inet aow input")
        check("own wifi: the page is open there, and nothing else is on other WiFi", f'iifname "{card}" tcp dport {{ 53, 5174 }}' in rules
              and 'iifname "wl*"' not in rules, rules)
        check("own wifi: is not in the list of saved networks", "own-wifi" not in vm.api("wifi")["saved"])
        check("own wifi: the password is not for everyone", vm.out_of("stat -c '%U %a' /data/state/hotspot.json /data/nm/own-wifi.nmconnection").split() == ["root", "600"] * 2)
        vm.sh("nmcli connection delete phone | cat")
        r = vm.job("hotspot", {"on": False})
        check("own wifi: ends", r["result"]["on"] is False and f'iifname "{card}"' not in vm.out_of("nft list chain inet aow input")
              and "own-wifi" not in vm.out_of("nmcli connection | cat"), r)
        check("own wifi: keeps its name and password", r["result"]["password"] == own["password"])
        vm.job("hotspot", {"on": True})         # and it stays on: the power is cut later
    except (TimeoutError, RuntimeError, KeyError) as e:
        check("wifi: test ran", False, e)
        vm.journal(200)
        print(vm.out_of("nmcli device | cat; journalctl -b --no-pager -u NetworkManager | tail -40"))


def own_wifi_again(vm):
    """The machine's own WiFi was on when the power went: it is on again without anybody touching it."""
    own = vm.job("hotspot")["result"]
    card = json.loads(vm.out_of("cat /data/state/hotspot.json"))["card"]
    check("own wifi: still switched on after a power cut", own["on"] and f'iifname "{card}" tcp dport {{ 53, 5174 }}' in
          vm.out_of("nft list chain inet aow input"), own["on"])
    vm.sh("modprobe mac80211_hwsim radios=2")
    check("own wifi: comes up by itself", wait("it", 60, lambda: f"{card}:own-wifi" in vm.out_of(
        "nmcli -t -f DEVICE,NAME connection show --active | cat")), vm.out_of("nmcli device | cat"))
    vm.job("hotspot", {"on": False})

    # Now with a WiFi it knows close by, both switches on, and the next loss of power: see known_wifi_first().
    vm.sh("nmcli connection add type wifi ifname wlan1 con-name ap ssid 'Test: farm' 802-11-wireless.mode ap 802-11-wireless.band bg "
          "wifi-sec.key-mgmt wpa-psk wifi-sec.psk secretpass1 ipv4.method shared ipv4.addresses 10.77.0.1/24 && nft insert rule inet aow input iifname wlan1 accept && "
          "nmcli --wait 30 connection up ap", 45)
    wait("the network in the list", 60, lambda: [n for n in vm.api("wifi/scan", {})["networks"] if n["ssid"] == "Test: farm"])
    r = vm.api("wifi/connect", {"ssid": "Test: farm", "password": "secretpass1", "security": "WPA2"}, 70)
    vm.job("settings", {"share": True})
    r = r or vm.job("hotspot", {"on": True})
    check("own wifi: takes the card when it is switched on", r.get("state") == "done" and active_wifi(vm).get("wlan0") == "own-wifi", (r, active_wifi(vm)))
    check("own wifi: is on when the power goes", json.loads(vm.out_of("cat /data/state/hotspot.json"))["on"] is True)
    vm.sh("sync")


def mobile(vm):
    """No modem here: that nothing runs without one, and that its service, once started, leaves the serial ports alone."""
    check("mobile: no modem, so nothing runs for it", vm.api("state")["modem"] is False and vm.out_of("systemctl is-active ModemManager || true") == "inactive")
    r = vm.api("mobile")
    check("mobile: off until it is switched on", r.get("on") is False and r.get("card") is None and not r.get("apn"), r)
    r = vm.api("mobile", {"on": True, "roaming": True, "apn": "internet.test"})
    check("mobile: the choice is kept", r.get("on") and r.get("roaming") and r.get("apn") == "internet.test"
          and "apn=internet.test" in vm.out_of("cat /data/nm/mobile.nmconnection"), r)
    r = vm.api("mobile", {"on": False, "roaming": False, "apn": ""})
    check("mobile: and off again", r.get("on") is False and r.get("roaming") is False and r.get("apn") == "", r)
    check("mobile: no PIN without a card", vm.api("mobile/pin", {"pin": "1234"}).get("error") == "mobile-none")
    # Debian's kernel has no made-up modem (wwan_hwsim), so the service is started by hand here.
    check("mobile: the rule that starts it for a modem is sound", vm.out_of("udevadm verify --no-summary /usr/lib/udev/rules.d/90-aow-modem.rules && echo sound").endswith("sound"))
    vm.sh("systemctl start ModemManager")
    said = vm.out_of("sleep 3; runuser -u aowsys -- mmcli -L 2>&1 || true")
    check("mobile: the page's service may ask the modem service", "No modems were found" in said, said)
    line = vm.out_of("tr '\\0' ' ' </proc/$(systemctl show -P MainPID ModemManager)/cmdline")
    check("mobile: it may touch no port but a modem's", "--filter-policy=allowlist-only" in line
          and vm.out_of("udevadm info -e | grep -c ID_MM_DEVICE_PROCESS || true") == "0", line)
    check("mobile: and holds no serial port", vm.out_of("ls -l /proc/$(systemctl show -P MainPID ModemManager)/fd | grep -c /dev/tty || true") == "0")
    vm.sh("systemctl stop ModemManager")


def active_wifi(vm):
    return dict(line.split(":", 1) for line in vm.out_of("nmcli -t -e no -f DEVICE,NAME connection show --active | grep ^wlan || true").splitlines())


def known_wifi_first(vm):
    """Both WiFi switches were on at the start: it joins the WiFi it knows all the same."""
    check("own wifi: stands back at the start", vm.job("hotspot")["result"]["on"] is False and vm.out_of("ls /run/aow/own-wifi-waits"))
    vm.sh("nft insert rule inet aow input iifname wlan1 accept; modprobe mac80211_hwsim radios=2")
    check("start with both switches on: joins the WiFi it knows", wait("the WiFi", 60, lambda: active_wifi(vm).get("wlan0") == "Test: farm"
          and "10.77." in vm.out_of("ip -4 addr show wlan0")), vm.out_of("nmcli device | cat"))
    check("own wifi: is off then, and says so", wait("off", 40, lambda: json.loads(vm.out_of("cat /data/state/hotspot.json"))["on"] is False)
          and vm.job("hotspot")["result"]["on"] is False)
    rules = vm.out_of("nft list chain inet aow input")
    check("other devices are let in on the WiFi as chosen", 'iifname "wl*" tcp dport 5174' in rules and 'iifname "wlan0"' not in rules, rules)
    # And for the next start the network it knows is gone.
    vm.job("hotspot", {"on": True})
    vm.sh("nmcli connection delete ap; sync")


def own_wifi_when_alone(vm):
    vm.sh("modprobe mac80211_hwsim radios=2")
    check("own wifi: comes up when no WiFi it knows is there", wait("it", 90, lambda: active_wifi(vm).get("wlan0") == "own-wifi")
          and 'iifname "wlan0" tcp dport { 53, 5174 }' in vm.out_of("nft list chain inet aow input"), vm.out_of("nmcli device | cat"))
    check("own wifi: and says so", vm.job("hotspot")["result"]["on"] is True)
    vm.job("hotspot", {"on": False})
    vm.job("settings", {"share": False})
    vm.api("wifi/forget", {"ssid": "Test: farm"})
    vm.sh("modprobe -r mac80211_hwsim || true")


def written(vm):
    """The work log and the data for finding a fault, on a stick."""
    app = "/data/agopenweb/AgOpenWeb"
    row = {"field": "Kis tábla", "job": "j", "kind": "vetés", "vehicle": "Kek", "tool": "Eke", "from": "07:00", "to": "09:00", "moving": 7200, "working": 3600, "metres": 9000, "area": 25000}
    days = {"2026-12-01": [row], "2026-11-30": [row, {**row, "sim": True}]}

    def packed(text):           # through the serial line in one piece
        return f"echo {base64.b64encode(text.encode()).decode()} | base64 -d"
    vm.sh(f"runuser -u agopenweb -- mkdir -p {app}/WorkLog {app}/Recordings")
    for day, rows in days.items():
        vm.sh(f"{packed(json.dumps(rows))} | runuser -u agopenweb -- tee {app}/WorkLog/{day}.json >/dev/null")
    r = vm.job("worklog")
    check("work log: is read", {d["day"] for d in r["result"]["days"]} >= set(days) and r["result"]["metric"], r)
    ask = {"titles": [f"T{i}" for i in range(11)], "name": "Work log"}
    check("work log: a month with nothing is told", vm.job("usb-worklog", {**ask, "month": "2020-01"}).get("error") == "worklog-empty")
    r = vm.job("usb-worklog", {**ask, "month": "2026-11"})

    def look(name, code):
        script = f"import zipfile\nz = zipfile.ZipFile('/run/look/{name}')\nassert z.testzip() is None\n{code}\n"
        return vm.out_of(f"mkdir -p /run/look && mount -o ro $(blkid -L DATA) /run/look && {packed(script)} | python3 -; umount /run/look")
    got = look(r["result"]["folder"], "print(z.read('xl/worksheets/sheet1.xml').decode().count('<row>'))") if r["state"] == "done" else ""
    check("work log: a table goes to the stick, without the simulator", r["state"] == "done" and got == "2", (r, got))

    vm.api("mark", {})
    vm.sh(f"runuser -u agopenweb -- sh -c 'echo drive >{app}/Recordings/2026-12-25_1.csv; ln -sf /data/system/settings.json {app}/Recordings/link.csv'")
    time.sleep(3)
    r = vm.job("usb-record", {"days": 1})
    names = look(r["result"]["folder"], "print(*z.namelist(), sep='|')").split("|") if r["state"] == "done" else []
    kinds = {n.split("/")[0] for n in names}
    check("fault data: all of it in one file", r["state"] == "done" and kinds >= {"README.txt", "version.json", "machine.txt", "faults.txt", "journal.txt", "system", "program", "drive", "worklog", "settings"}
          and "drive/link.csv" not in names, (r, sorted(kinds), names[:40]))
    if names:
        told = look(r["result"]["folder"], "print('MARKED' in z.read('faults.txt').decode(), [z.read(n).count(b'\\n') > 1 for n in z.namelist() if n.split('/')[0] in ('system', 'program')], "
                    "[any(len(z.read(n)) > 200 for n in z.namelist() if n.startswith(d)) for d in ('system/', 'program/')], "
                    "b'aow-system' in z.read('journal.txt') or b'server.py' in z.read('journal.txt') or len(z.read('journal.txt')) > 9999)")
        check("fault data: the marked moment and the traces are in it", told.startswith("True") and "False" not in told, told)
        print("     system trace:", vm.out_of("tail -n 2 /data/system/trace/*.csv | cut -c1-200"), flush=True)
        print("     program trace:", vm.out_of("tail -n 1 /data/agopenweb/trace/*.csv | cut -c1-300"), flush=True)
    check("work log: emptied", vm.job("worklog-clear")["result"]["days"] == [])


def make_stick(out, name, mib, files):
    path = f"{out}/{name}.img"
    with open(path, "wb") as f:
        f.truncate(mib << 20)
    subprocess.run(["mkfs.vfat", "-F", "32", "-n", "DATA", path], check=True, capture_output=True)
    for f in files:
        subprocess.run(["mcopy", "-i", path, f, "::/"], check=True)
    return path


def signed(out, name, key, manifest_type, version, files):
    """An update file with the build's own signature. files: {name: path}"""
    items = []
    for n, p in files.items():
        with open(p, "rb") as f:
            items.append({"name": n, "size": os.path.getsize(p), "sha256": hashlib.file_digest(f, "sha256").hexdigest()})
    man, sig = f"{out}/{name}.json", f"{out}/{name}.sig"
    pathlib.Path(man).write_text(json.dumps({"type": manifest_type, "version": version, "files": items}))
    subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", man, "-out", sig], check=True)
    with tarfile.open(f"{out}/{name}", "w", format=tarfile.GNU_FORMAT) as t:
        t.add(man, "manifest.json")
        t.add(sig, "manifest.sig")
        for n, p in files.items():
            t.add(p, n)
    return f"{out}/{name}"


# A loss of power while the log is written can leave a word in it that points to nowhere. This does that to "PRIORITY=3" in every closed file of the
# log, and prints how many starts were shut down properly: asked for alone, and together with something that leads there.
DAMAGE = r"""
import glob, json, struct, subprocess
subprocess.run(["journalctl", "--rotate"], check=True)
hurt = 0
for name in glob.glob("/var/log/journal/*/system@*"):
    with open(name, "rb") as f:
        d, at = bytearray(f.read()), 0
    while (at := d.find(b"PRIORITY=3", at + 1)) > 0:
        for head in (64, 72):       # of a word, without and with the two numbers of a compact file
            o = at - head
            if o > 0 and d[o] == 1 and struct.unpack_from("<Q", d, o + 8)[0] == head + 10 and struct.unpack_from("<Q", d, o + 56)[0] > 1:
                struct.pack_into("<Q", d, o + 48, 0x1234567)
                hurt += 1
    with open(name, "wb") as f:
        f.write(d)
def starts(*more):
    r = subprocess.run(["journalctl", "-q", "-o", "json", "MESSAGE_ID=98268866d1d54a499c4e98921d93bc40", *more], capture_output=True, text=True)
    return len({json.loads(x)["_BOOT_ID"] for x in r.stdout.splitlines() if "98268866d1d54a499c4e98921d93bc40" in x})
print(hurt, starts(), starts("+", "PRIORITY=3"))
"""


def scenario_update(a, out, ports):
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    parts = f"{out}/parts"
    os.makedirs(parts)
    subprocess.run(["mcopy", "-i", f"{stick}@@1M", "::/agopenos/vmlinuz", "::/agopenos/initrd.img",
                    "::/agopenos/rootfs.squashfs", parts], check=True)
    f = {n: f"{parts}/{n}" for n in ("vmlinuz", "initrd.img", "rootfs.squashfs")}
    junk = f"{out}/junk"
    pathlib.Path(junk).write_bytes(os.urandom(5 << 20))
    big = os.path.getsize(f["rootfs.squashfs"]) // (1 << 20) + 400

    vm = boot(out, disk, ports, "v1", screen=(800, 1280))
    vm.program_up()
    vm.confirmed()
    fills(vm, 1)
    check("update: none on an empty stick machine", vm.job("update", {"source": "usb"}).get("error") == "no-usb")

    # USB copies
    vm.sh("runuser -u agopenweb -- sh -c 'mkdir -p /data/agopenweb/AgOpenWeb/Fields/Egy && echo 1 >/data/agopenweb/AgOpenWeb/Fields/Egy/a'")
    pathlib.Path(f"{out}/border.kml").write_text("<kml/>")
    data = make_stick(out, "data", 300, [f"{out}/border.kml"])
    vm.plug(data, "data")
    vm.job("settings", {"volume": 35, "poweroff": 5})
    vm.api("wired", {"mode": "static", "address": "192.168.5.12", "prefix": 24, "gateway": ""})
    r = vm.job("usb-export", {"what": "full"})
    check("usb: export", r["state"] == "done" and r["result"]["files"] > 1, r)
    vm.sh("rm -r /data/agopenweb/AgOpenWeb/Fields/Egy")
    vm.job("settings", {"volume": 10, "poweroff": 0})
    vm.api("wired", {"mode": "static", "address": "192.168.5.10", "prefix": 24, "gateway": ""})
    r = vm.job("usb-import", {"what": "fields"})
    check("usb: import brings a field back", r["state"] == "done" and r["result"]["added"] == 1
          and vm.out_of("stat -c %U /data/agopenweb/AgOpenWeb/Fields/Egy/a") == "agopenweb", r)
    r = vm.job("usb-import", {"what": "full"})
    check("usb: full restore, field already there is kept", r["state"] == "done" and r["result"]["kept"] >= 1 and vm.program_up(), r)
    s, w = vm.api("state")["settings"], vm.api("wired")
    check("usb: and the system's settings with the cable address", (s["volume"], s["poweroff"], w["address"], w["mode"]) == (35, 5, "192.168.5.12", "static"), (s, w))
    vm.api("wired", {"mode": "static", "address": "192.168.5.10", "prefix": 24, "gateway": ""})
    r = vm.job("usb-logs")
    check("usb: logs", r["state"] == "done", r)
    head = vm.out_of("mkdir -p /run/look && mount -o ro $(blkid -L DATA) /run/look && "
                     f"head -n 30 '/run/look/{r['result']['folder']}'; umount /run/look")
    check("usb: the logs begin with what went wrong", "What went wrong" in head and "no summary" not in head, head)

    # The fields page: single fields, a KML file
    vm.sh("runuser -u agopenweb -- sh -c 'cd /data/agopenweb/AgOpenWeb/Fields && N=$(printf \"Kis t\\303\\241bla\") && mkdir -p \"$N\" Marad && echo 2 >\"$N/a\" && echo 3 >Marad/a'")
    r = vm.job("usb-export", {"what": "fields", "names": ["Kis tábla", "../../.."]})
    check("fields: one goes to the stick", r["state"] == "done" and r["result"]["files"] == 1, r)
    folder = r["result"]["folder"]
    r = vm.job("fields-delete", {"names": ["Kis tábla", "../Fields"]})
    check("fields: delete takes the chosen one only", r.get("result") == {"deleted": 1}
          and vm.out_of("ls /data/agopenweb/AgOpenWeb/Fields | grep -c -e 'Kis' -e Marad -e Egy") == "2", r)
    r = vm.job("fields-list", {"kept": True})
    kept = r["result"]["kept"][0] if r.get("result", {}).get("kept") else {}
    check("fields: a deleted one is kept", kept.get("from", "").startswith("deleted_") and [f["name"] for f in kept["fields"]] == ["Kis tábla"], r)
    r = vm.job("fields-restore", {"parts": [{"from": kept.get("from"), "names": ["Kis tábla"]}]})
    check("fields: and comes back", r.get("result") == {"added": 1, "kept": 0} and vm.out_of("cat /data/agopenweb/AgOpenWeb/Fields/Kis*/a") == "2", r)
    vm.job("fields-delete", {"names": ["Kis tábla"]})
    vm.sh("systemctl start aow-keep.service")
    r = vm.job("fields-list", {"kept": True})
    auto = [k for k in r["result"]["kept"] if k["from"].startswith("auto_")]
    check("fields: a copy of all is made by itself", auto and {"Egy", "Marad"} <= {f["name"] for f in auto[0]["fields"]}
          and "active" == vm.out_of("systemctl is-active aow-keep.timer"), r)
    r = vm.job("clock", {"time": "2031-05-06 07:08"})
    check("clock: set by hand", r["state"] == "done" and vm.out_of("date -u +%Y-%m") == "2031-05" and vm.out_of("cat /sys/class/rtc/rtc0/date") == "2031-05-06", r)
    vm.sh(f"date -u -s @{int(time.time())}")
    r = vm.job("fields-list", {"usb": True})
    lists = r.get("result", {})
    check("fields: the stick's fields and map files are listed", any(p["from"] == f"AgOpenOS/{folder}" and [f["name"] for f in p["fields"]] == ["Kis tábla"]
          for p in lists.get("stick", [])) and [f["name"] for f in lists.get("files", [])] == ["border.kml"], r)
    r = vm.job("usb-import", {"what": "chosen", "parts": [{"from": f"AgOpenOS/{folder}", "names": ["Kis tábla"]}, {"from": "../../etc", "names": ["x"]}],
                              "files": ["border.kml", "../etc/passwd"]})
    check("fields: the chosen ones come back", r.get("result") == {"added": 2, "kept": 0}
          and vm.out_of("cat /data/agopenweb/AgOpenWeb/Fields/Kis*/a") == "2"
          and vm.out_of("stat -c %U /data/agopenweb/AgOpenWeb/Import/border.kml") == "agopenweb", r)
    # Vehicles and tools the same way: beside the fields, never over one that is here.
    app = "/data/agopenweb/AgOpenWeb"
    vm.sh(f"runuser -u agopenweb -- sh -c 'mkdir -p {app}/Vehicles {app}/Tools; cd {app}/Vehicles && echo {{}} >Kek.json && echo {{}} >Kek.AutoSteer.json && echo {{}} >../Tools/Eke.json'")
    r = vm.job("usb-export", {"what": "fields", "vehicles": ["Kek", "../../x"], "tools": ["Eke"]})
    check("machines: one vehicle and one tool go to the stick", r["state"] == "done" and r["result"]["files"] == 3, r)
    place = f"AgOpenOS/{r['result']['folder']}"
    vm.sh(f"cd {app}/Vehicles && rm Kek.AutoSteer.json && echo '{{\"a\":1}}' >Kek.json")
    r = vm.job("usb-import", {"what": "chosen", "parts": [{"from": place, "vehicles": ["Kek"], "tools": ["Eke"]}]})
    check("machines: another one of the same name comes beside it", r.get("result") == {"added": 1, "kept": 1}
          and vm.out_of(f"cat '{app}/Vehicles/Kek (2).json' '{app}/Vehicles/Kek (2).AutoSteer.json'").split() == ["{}", "{}"]
          and vm.out_of(f"cat {app}/Vehicles/Kek.json") == '{"a":1}'
          and vm.out_of(f"stat -c %U '{app}/Vehicles/Kek (2).json'") == "agopenweb", r)
    transfer(vm, out)
    written(vm)
    # The same stick by itself: switched on, copied; pulled out and in again, only what changed.
    vm.job("settings", {"stick": True})
    s = wait("the copy", 60, lambda: (s := vm.api("state")["stick"]).get("time") and s)
    first = vm.job("fields-list", {"usb": True})["result"]["stick"]
    own = f"AgOpenOS/auto_{vm.out_of('head -c 8 /etc/machine-id')}"
    check("stick: the fields are copied by themselves", any(p["from"] == own and p["of"] == "" and {"Egy", "Marad"} <= {f["name"] for f in p["fields"]}
          for p in first) and not s["busy"], first)
    check("stick: it is free to be pulled out", "/run/aow/usb" not in vm.out_of("cat /proc/mounts"))
    vm.unplug("data")
    wait("the stick to be forgotten", 15, lambda: "time" not in vm.api("state")["stick"])
    vm.sh("runuser -u agopenweb -- sh -c 'echo changed >/data/agopenweb/AgOpenWeb/Fields/Egy/a'")
    vm.plug(data, "data")
    wait("the copy", 60, lambda: vm.api("state")["stick"].get("time"))
    r = vm.out_of("cat /run/aow/result/usb-keep.json")
    check("stick: only what changed is copied again", json.loads(r)["result"]["files"] == 1, r)
    vm.job("settings", {"stick": False})
    # The other tractor has made its copy on it, too, and has another field of the same name.
    vm.sh(f"mount $(blkid -L DATA) /run/look && cd /run/look/AgOpenOS && cp -r ../{own} auto_0badcafe && cd auto_0badcafe && mv Fields/Marad Fields/Masik && echo theirs >Fields/Egy/a && "
          "echo '{\"type\": \"fields\", \"machine\": \"0badcafe\", \"name\": \"Fendt\"}' >export.json && cd / && umount /run/look")
    there = {p["from"]: (p["of"], sorted(f["name"] for f in p["fields"])) for p in vm.job("fields-list", {"usb": True})["result"]["stick"]}
    check("stick: the list says which machine a copy is of", there.get("AgOpenOS/auto_0badcafe", ("",))[0] == "Fendt" and "Masik" in there["AgOpenOS/auto_0badcafe"][1]
          and there.get(own, ("?",))[0] == "", there)
    r = vm.job("usb-import", {"what": "fields"})
    check("stick: from there the other machine's fields come, and nothing here is replaced", r.get("result", {}).get("added") == 1
          and vm.out_of("cat /data/agopenweb/AgOpenWeb/Fields/Egy/a") == "changed" and vm.out_of("ls /data/agopenweb/AgOpenWeb/Fields/Masik"), r)
    vm.job("fields-delete", {"names": ["Masik"]})
    second = make_stick(out, "second", 100, [f"{out}/border.kml"])
    vm.plug(second, "second")
    wait("both sticks", 30, lambda: vm.usb().count("vfat") == 2)
    r = vm.job("usb-export", {"what": "fields"})
    check("two sticks: it is said, and nothing is written", r.get("error") == "two-sticks", r)
    vm.qmp("device_del", id="second")
    wait("the second stick to be gone", 30, lambda: vm.usb().count("vfat") == 1)
    r = vm.job("usb-export", {"what": "full"})
    check("two sticks: with one of them it goes on", r["state"] == "done", r)
    backups = vm.job("fields-list", {"backups": True}).get("result", {}).get("backups", [])
    check("usb: the full backups are listed, the newest first", len(backups) == 2 and backups[0]["from"] == f"AgOpenOS/{r['result']['folder']}" > backups[1]["from"], backups)
    vm.job("settings", {"volume": 11})
    r = vm.job("usb-import", {"what": "full", "from": backups[-1]["from"]})
    check("usb: the chosen one is brought back", r["state"] == "done" and vm.api("state")["settings"]["volume"] == 35 and vm.program_up(), r)
    vm.job("settings", {"poweroff": 0})
    vm.api("wired", {"mode": "static", "address": "192.168.5.10", "prefix": 24, "gateway": ""})
    vm.unplug("data")

    # A forged and a damaged file
    subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", f"{out}/other.key"], check=True, capture_output=True)
    forged = signed(out, "forged.aowup", f"{out}/other.key", "system", "9", {"vmlinuz": junk})
    s = make_stick(out, "forged", 100, [forged])
    vm.plug(s, "forged")
    r = vm.job("update", {"source": "usb"})
    check("update: a foreign signature is refused", r.get("error") == "bad-signature", r)
    vm.unplug("forged")

    # A good one: the same system under another version goes to the other slot
    good = signed(out, "good.aowup", a.key, "system", "test-2", f)
    s = make_stick(out, "good", big, [good])
    os.unlink(good)
    vm.plug(s, "good")
    r = vm.job("update", {"source": "usb"}, 600)
    if not check("update: installs from a stick", r["state"] == "done", r):
        print(vm.out_of("journalctl -b --no-pager -u 'aow-do@*' | tail -40"))
    vm.off()
    # The driver switches off as soon as the map is there, before the new version has proven itself: that is no failed start.
    vm = boot(out, disk, ports, "v2-early", screen=(1366, 768))
    wait("the map of the new version", 90, lambda: "one more try" in vm.out_of("journalctl -b --no-pager -o cat -u aow-health | cat"), 1)
    vm.kill()
    vm = boot(out, disk, ports, "v2", screen=(1366, 768))
    vm.sh("systemctl stop aow-health")      # as if its program did not come up well
    vm.program_up()
    check("update: the new slot runs, also after it was switched off early", vm.out_of("grep -o 'aow.slot=.' /proc/cmdline") == "aow.slot=B")
    env = f"mkdir -p /mnt; mount {FIRST_PART} /mnt; head -c 1024 /mnt/agopenos/grubenv | tr '#' ' '; umount /mnt"
    bad = signed(out, "bad.aowup", a.key, "system", "test-3", {**f, "rootfs.squashfs": junk})
    s = make_stick(out, "bad", 400, [bad])
    vm.plug(s, "bad0")
    r = vm.job("update", {"source": "usb"}, 120)
    there = vm.out_of(f"mount {FIRST_PART} /mnt; ls /mnt/agopenos/A; umount /mnt").split()
    check("update: one on trial does not overwrite the good one", r.get("error") == "not-proven" and "aow_trial=1" in vm.out_of(env)
          and {"vmlinuz", "initrd.img", "version.json"} <= set(there), (r, vm.out_of(env), there))
    vm.unplug("bad0")
    vm.sh("systemctl start --no-block aow-health")
    rows = vm.api("report")["rows"]
    # Two starts before this one: the first was shut down properly, from the second the power was taken.
    check("report: the start that lost its power is a fault, a proper shutdown is not", [r["count"] for r in rows if r["what"] == "cut"] == [1], rows)
    vm.sh(f"echo {base64.b64encode(DAMAGE.encode()).decode()} | base64 -d >/run/damage.py")
    hurt, alone, together = map(int, vm.out_of("python3 /run/damage.py", 60).split())
    rows = vm.api("report")["rows"]
    check("report: the same with a log that the loss of power has damaged", hurt and together < alone and [r["count"] for r in rows if r["what"] == "cut"] == [1], (hurt, alone, together, rows))
    vm.confirmed()
    fills(vm, 0.95)
    check("update: confirmed after a good start", "aow_trial" not in vm.out_of(env), vm.out_of(env))

    # One that is signed but can not start: back by itself, without anybody touching it
    vm.plug(s, "bad")
    r = vm.job("update", {"source": "usb"}, 300)
    check("update: a broken system is written to the other slot", r["state"] == "done", r)
    vm.unplug("bad")
    vm.sh("systemctl reboot --no-block")
    time.sleep(20)
    vm.ready(240)
    vm.program_up()
    check("update: goes back by itself when the new one does not start",
          vm.out_of("grep -o 'aow.slot=.' /proc/cmdline") == "aow.slot=B" and "aow_failed=1" in vm.out_of(env), vm.out_of(env))
    vm.confirmed()
    told = vm.api("state")["fell"]
    check("update: and the page says so", told == {"of": "system", "version": "test-3", "fresh": True}, told)

    # The program alone: one that works, then one that does not start
    app = f"{out}/app.tar.gz"
    with tarfile.open(a.app) as t:
        with open(app, "wb") as o:
            shutil.copyfileobj(t.extractfile("app.tar.gz"), o)
    p = signed(out, "good.aowapp", a.key, "app", "app-2", {"app.tar.gz": app})
    s = make_stick(out, "app", 400, [p])
    vm.plug(s, "app")
    r = vm.job("update", {"source": "usb"})
    time.sleep(3)
    vm.program_up()
    check("program update: runs", r["state"] == "done" and "/data/apps/app-2" in vm.out_of("readlink /proc/$(pidof AgOpenWeb.Desktop)/exe"), r)
    shown = vm.api("state")["version"]["program"]
    check("program update: its version is shown", shown == "app-2", shown)
    wait("confirmation", 90, lambda: "trial" not in vm.out_of("cat /data/apps/state.json"))
    vm.unplug("app")
    if a.download:
        download(vm)
    broken = f"{out}/broken"
    os.makedirs(broken)
    pathlib.Path(f"{broken}/AgOpenWeb.Desktop").write_text("#!/bin/sh\nexit 1\n")
    os.chmod(f"{broken}/AgOpenWeb.Desktop", 0o755)
    with tarfile.open(f"{out}/broken.tar.gz", "w:gz") as t:
        t.add(broken, ".")
    before = vm.out_of("readlink /proc/$(pidof AgOpenWeb.Desktop)/exe")
    p = signed(out, "broken.aowapp", a.key, "app", "app-3", {"app.tar.gz": f"{out}/broken.tar.gz"})
    s = make_stick(out, "brk", 100, [p])
    vm.plug(s, "brk")
    vm.job("update", {"source": "usb"})
    wait("the fallback", 60, lambda: "app-3" not in vm.out_of("readlink /proc/$(pidof AgOpenWeb.Desktop)/exe || true"))
    check("program update: a broken one falls back by itself", vm.program_up())
    now = vm.out_of("readlink /proc/$(pidof AgOpenWeb.Desktop)/exe")
    check("program update: to the one that ran before", now == before and "/data/apps/" in now, (before, now))
    told = vm.api("state")["fell"]
    check("program update: and the page says so", told == {"of": "app", "version": "app-3", "fresh": True}, told)
    vm.unplug("brk")
    vm.off()


def transfer(vm, out):
    """Fields from and to another machine: that is this one, with the same code as on the terminal."""
    def closed():
        return vm.out_of(f"ss -ltn | grep -c ':{share.PORT} ' || true") == "0" and vm.out_of(f"nft list ruleset | grep -c 'dport {share.PORT}' || true") == "0"

    def listen(code):
        vm.api("job/fields-receive", {"code": code})
        wait("the listener", 20, lambda: vm.out_of(f"ss -ltn | grep -c ':{share.PORT} ' || true") != "0", 0.5)

    def ends():
        return wait("the end of the job", 30, lambda: (s := vm.api("job/fields-receive")).get("state") != "running" and s, 1)

    def give(code):
        try:
            return share.send(code, ["127.0.0.1"], files, lambda *_: None, vm.ports[0] + 12)
        except share.ShareError as e:
            return str(e)
    path = f"{out}/boundary"
    pathlib.Path(path).write_bytes(b"0123456789" * 300_000)
    files = [("Szomszéd/Boundary.txt", path), ("Szomszéd/sub/x", path)]
    check("transfer: nothing listens before", closed())
    listen("12345678")
    got = give("11112222")
    check("transfer: a wrong code is refused", got == "share-none", got)
    got, r = give("12345678"), ends()
    owner = vm.out_of("cd /data/agopenweb/AgOpenWeb/Fields/Szomsz* && stat -c '%U %s' Boundary.txt sub/x | sort -u")
    check("transfer: a field comes from another machine", got == r.get("result") == {"added": 1, "kept": 0} and owner == "agopenweb 3000000", (got, r, owner))
    check("transfer: nothing listens after", closed())
    listen("12345679")
    got = give("12345679")
    check("transfer: a field that is there is left alone", got == {"added": 0, "kept": 1} and ends()["state"] == "done", got)
    listen("12345670")
    vm.api("receive-stop", {})
    r = ends()
    check("transfer: can be called off", r["state"] == "failed" and closed() and vm.out_of("ls /data/agopenweb | grep -c incoming || true") == "0", r)

    into, said = f"{out}/received", []

    def receiver():
        with socket.create_server(("127.0.0.1", share.PORT)) as listener:
            try:
                share.finish(share.receive("87654321", into, 10 ** 9, listener, lambda *_: None, 60), {"added": 1, "kept": 0})
                said.append("done")
            except share.ShareError as e:
                said.append(str(e))
    t = threading.Thread(target=receiver)
    t.start()
    begun = time.time()
    r = vm.job("fields-send", {"names": ["Kis tábla", "../../.."], "code": "87654321"})
    t.join(90)
    there = [str(p.relative_to(into)) for p in pathlib.Path(into).rglob("*") if p.is_file()] if os.path.isdir(into) else []
    check("transfer: a field goes to another machine", r.get("result") == {"added": 1, "kept": 0} and said == ["done"]
          and there == ["Fields/Kis tábla/a"], (r, said, there))
    print("     sending took", f"{time.time() - begun:.1f} s")
    r = vm.job("fields-send", {"names": ["Kis tábla"], "code": "87654321"})
    check("transfer: says when there is no other machine", r.get("error") == "share-none", r)


def download(vm):
    """The program from the newest release on GitHub, the way the page does it."""
    vm.sh("ip route add default via 192.168.5.2; echo nameserver 192.168.5.3 >/etc/resolv.conf")
    vm.sh("sed -i 's/\"version\": *\"[^\"]*\"/\"version\":\"1.0.0\"/' /usr/share/aow/version.json /run/aow/app.json")
    r = vm.api("update/check", {})
    if not check("download: the newest release is found", r.get("newer") and {"app", "system"} == set(r["found"]), r):
        print(vm.out_of("journalctl -b -o cat --no-pager -u aow-system | tail -n5; ip route; cat /etc/resolv.conf; "
                        "getent hosts github.com; curl -sSIL -m 20 https://github.com/ 2>&1 | head -n3; true", 60))
        return
    check("download: the strip shows that there is one", vm.api("state")["newer"] == r["release"])
    vm.api("update/download", {"kind": "app"})
    s = wait("the download", 300, lambda: (s := vm.api("update"))["state"] != "running" and s)
    check("download: fetched", s["state"] == "done", s)
    r = vm.job("update", {"source": "download"})
    time.sleep(3)
    vm.program_up()
    tag = vm.api("update/check", {})
    check("download: installed and running", r["state"] == "done" and f"/data/apps/{tag['release'].lstrip('v')}/" in
          vm.out_of("readlink /proc/$(pidof AgOpenWeb.Desktop)/exe"), r)
    check("download: the program is not offered again", list(tag["found"]) == ["system"], tag)
    check("download: nothing is left behind", "gone" in vm.out_of("test -e /data/system/download/update.bin || echo gone"))
    wait("confirmation", 90, lambda: "trial" not in vm.out_of("cat /data/apps/state.json"))


def scenario_repair(a, out, ports):
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False, guide=True)
    vm = VM(out, "guide", disk, ports)
    vm.ready()
    vm.program_up()
    wait("the page", 60, lambda: "alive" in vm.sh("test -e /run/aow-system/page-alive && echo alive"))
    begun, shown = time.time(), False
    with contextlib.suppress(TimeoutError):         # six machines at once draw slowly
        shown = wait("the first steps", 40, vm.system_shown, 0.5)
    print(f"     drawn {time.time() - begun:.1f} s after the page was loaded", flush=True)
    time.sleep(1)
    vm.shot("1-first-steps")
    check("first steps: shown at the first start", shown and vm.api("state")["settings"]["guide"])
    vm.press(378, 232)      # next: WiFi
    time.sleep(4)
    vm.shot("2-wifi")
    vm.press(28, 60)        # to the map, and back
    check("first steps: the map is behind them", wait("the map", 60, lambda: vm.map_drawn() and not vm.system_shown()))
    vm.press(28, 170)
    with contextlib.suppress(TimeoutError):
        shown = False
        shown = wait("the first steps", 20, vm.system_shown, 0.5)
    vm.shot("3-again")
    check("first steps: they wait at the same place", shown and vm.api("state")["settings"]["guide"])
    vm.job("settings", {"guide": False})
    vm.off()
    vm = boot(out, disk, ports, "before", screen=(1024, 600))
    vm.program_up()
    vm.confirmed()
    fills(vm, 0.75)
    # A monitor that was unplugged is a new one for the compositor, with no scale of its own. No plug can be pulled here: the scale is taken away.
    randr = "runuser -u kiosk -- env XDG_RUNTIME_DIR=/run/user/901 WAYLAND_DISPLAY=wayland-0 wlr-randr"
    look = randr + " 2>&1 | grep -e Scale || true"
    # The watch looks every 5 s and may be quicker than a second look of ours at the lost scale. That it set the monitor again stands in the journal.
    times = lambda: int(vm.out_of("journalctl -b --no-pager -o cat -t aow-kiosk | grep -c '^output=' || true"))     # noqa: E731
    seen, was = [vm.out_of(look)], times()
    vm.sh(f"{randr} --output $({randr} | sed -n '1s/ .*//p') --scale 1")
    with contextlib.suppress(TimeoutError):
        wait("the scale", 20, lambda: times() > was and vm.out_of(look) == seen[0], 0.5)
    seen += [vm.out_of(look), was, times()]
    print("     the monitor:", seen, flush=True)
    check("a monitor that has lost its scale gets it again", "0.75" in seen[0] and seen[0] == seen[1] and seen[3] == seen[2] + 1 and vm.map_drawn(), seen)
    fills(vm, 0.75)
    vm.sh("runuser -u agopenweb -- sh -c 'echo kept >/data/agopenweb/AgOpenWeb/mine' && echo '{\"current\": \"1.0\"}' >/data/apps/state.json && echo '{}' >/data/system/pin.json && sync")
    check("shuts down by itself", vm.off())
    with open(disk, "r+b") as f:        # the start partition and both slots are lost
        for mib in (1, 600, 3700):
            f.seek(mib << 20)
            f.write(os.urandom(64 << 20))
    vm = VM(out, "repair", disk, ports, stick=stick)
    vm.ready(240)
    d = wait("the disk", 60, lambda: vm.api("disks")["disks"])[0]
    check("repair: the disk is recognised", d["agopenos"], d)
    r = vm.job("install", {"mode": "repair", "disk": d["disk"], "size": d["size"], "serial": d["serial"]}, 600)
    check("repair: done, and the data was found whole", r["state"] == "done" and r["result"]["data"] is True, r)
    vm.sh(f"mount /dev/nvme0n1p1 /mnt && sed -i 's|aow.data=[^ ]*|&{SHELL}|' /mnt/EFI/debian/grub.cfg && umount /mnt")
    vm.off()
    vm = boot(out, disk, ports, "after", memory=2048, screen=(2880, 1920))
    vm.program_up()
    check("repair: starts, the data is still there", vm.out_of("cat /data/agopenweb/AgOpenWeb/mine") == "kept")
    check("repair: the stick's own program is used", "gone" in vm.out_of("test -e /data/apps/state.json || echo gone"))
    check("repair: a forgotten PIN is gone", vm.api("state")["pin"] is False)
    check("2 GB of memory is enough to start", vm.confirmed())
    fills(vm, 2.25)
    print("     memory:", vm.out_of("free -m | sed -n 2,3p"))
    vm.sh("mount /dev/nvme0n1p1 /mnt && sed -i 's/^set default=0/set default=1/' /mnt/EFI/debian/grub.cfg && umount /mnt")
    vm.off()
    vm = boot(out, disk, ports, "safe")
    vm.program_up()
    check("safe graphics: has a picture", vm.confirmed(240))
    vm.shot("1-safe")
    check("safe graphics: the map is drawn", vm.map_drawn())
    vm.off()


def scenario_bios(a, out, ports):
    """An old machine without UEFI, with a disk that was used before, and a power cut in the middle of the installation."""
    stick = prepare_stick(a.image, out)
    disk = f"{out}/disk.img"
    with open(disk, "wb") as f:
        f.truncate(16 * 1000 ** 3)
    subprocess.run(["sfdisk", "-q", disk], check=True, text=True, input="label: dos\nstart=2048, size=1G, type=7, bootable\nsize=4G, type=83\nsize=2G, type=82\n")
    old = f"{out}/old.img"
    with open(old, "wb") as f:
        f.truncate(4 << 30)
    subprocess.run(["mkfs.ext4", "-q", "-F", "-L", "OLD", old], check=True)
    subprocess.run(["dd", f"if={old}", f"of={disk}", "bs=1M", "seek=1025", "conv=notrunc,sparse", "status=none"], check=True)
    os.unlink(old)
    vm = VM(out, "cut-stick", disk, ports, stick=stick, bios=True)
    vm.ready(240)
    check("old BIOS: the stick starts", "no" in vm.out_of("test -d /sys/firmware/efi && echo yes || echo no"))
    d = wait("the disk", 60, lambda: vm.api("disks")["disks"])[0]
    vm.api("job/install", {"mode": "install", "disk": d["disk"], "size": d["size"], "serial": d["serial"]})
    wait("the middle of it", 300, lambda: 0.2 < (vm.api("job/install").get("progress") or 0) < 0.9, 0.5)
    vm.kill()
    install(out, stick, ports, False, used=True, bios=True)
    check("used disk: installed after a power cut in the middle of it", True)
    env = f"mkdir -p /mnt; mount {FIRST_PART} /mnt; head -c 1024 /mnt/agopenos/grubenv | tr '#' ' '; umount /mnt"
    vm = boot(out, disk, ports, "bios", bios=True)
    vm.program_up()
    check("old BIOS: starts from the disk", "no" in vm.out_of("test -d /sys/firmware/efi && echo yes || echo no"))
    vm.confirmed()
    vm.shot("1-map")
    check("old BIOS: the map is drawn", vm.map_drawn())
    check("old BIOS: the start is confirmed", "aow_starts" not in vm.out_of(env), vm.out_of(env))
    junk = f"{out}/junk"
    pathlib.Path(junk).write_bytes(os.urandom(5 << 20))
    names = ("vmlinuz", "initrd.img")
    subprocess.run(["mcopy", "-i", f"{stick}@@1M", *(f"::/agopenos/{n}" for n in names), out], check=True)
    bad = signed(out, "bad.aowup", a.key, "system", "test-3", {**{n: f"{out}/{n}" for n in names}, "rootfs.squashfs": junk})
    vm.plug(make_stick(out, "bad", 400, [bad]), "bad")
    r = vm.job("update", {"source": "usb"}, 300)
    check("old BIOS: an update is written", r["state"] == "done", r)
    vm.unplug("bad")
    vm.sh("systemctl reboot --no-block")
    time.sleep(20)
    vm.ready(240)
    vm.program_up()
    check("old BIOS: a system that does not start gives way to the one before",
          vm.out_of("grep -o 'aow.slot=.' /proc/cmdline") == "aow.slot=A" and "aow_failed=1" in vm.out_of(env), vm.out_of(env))

    def gives_way(what, spoil=":", of="old BIOS"):
        """The one that does not start is no new one on trial, but the one that is always started. And nobody has a keyboard."""
        vm.confirmed()
        vm.sh(f"mount {FIRST_PART} /mnt; {spoil}; python3 -B -c 'import sys; sys.path.insert(0, \"/usr/lib/aow\"); import helper; "
              "helper.grubenv_write(\"/mnt/agopenos/grubenv\", {\"aow_slot\": \"B\"})'; umount /mnt")
        chosen, begun = vm.out_of(env), time.monotonic()
        vm.sh("systemctl reboot --no-block")
        time.sleep(15)
        with contextlib.suppress(TimeoutError):
            vm.ready(300)
            vm.program_up()
        now = vm.out_of("grep -o 'aow.slot=.' /proc/cmdline")
        print(f"     {what}: {now} after {time.monotonic() - begun:.0f} s", flush=True)
        check(f"{of}: {what}", "aow_slot=B" in chosen and now == "aow.slot=A", (chosen, now, vm.out_of(env)))
    gives_way("a system that has become damaged gives way to the other one by itself")
    gives_way("and at once when its kernel can not be read", "truncate -s 5000 /mnt/agopenos/B/vmlinuz")
    check("old BIOS: and that one stays", vm.confirmed() and "aow_slot=A" in vm.out_of(env), vm.out_of(env))
    fell = vm.api("state")["fell"]
    check("old BIOS: and it is told which version did not start", fell and (fell["of"], fell["version"]) == ("system", "test-3"), fell)

    # The monitor is off, and a phone works with the program: the third start in a row that nobody can confirm.
    vm.sh(f"mount {FIRST_PART} /mnt; cp /mnt/EFI/debian/grub.cfg /mnt/was.cfg; sed -i 's|aow.data=[^ ]*|& video=Virtual-1:d|' /mnt/EFI/debian/grub.cfg; "
          "python3 -B -c 'import sys; sys.path.insert(0, \"/usr/lib/aow\"); import helper; "
          "helper.grubenv_write(\"/mnt/agopenos/grubenv\", {\"aow_slot\": \"A\", \"aow_starts\": \"2\"})'; umount /mnt")
    vm.sh("systemctl reboot --no-block")
    time.sleep(15)
    vm.ready(300)
    vm.sh(f"mount -o ro {FIRST_PART} /mnt || true")      # busy when the system wants to write there
    wait("the program", 120, lambda: "200" in vm.out_of("curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:5174/ || true"), 1)
    time.sleep(7)
    vm.sh("umount /mnt || true")
    print("     while that was busy:", vm.out_of("journalctl -b -q -o cat -u aow-health | tail -n 3"), flush=True)
    with contextlib.suppress(TimeoutError):
        wait("all of its tries again", 60, lambda: "aow_starts=3" not in vm.out_of(env), 3)
    page = vm.out_of("cat /sys/class/drm/card*-*/status; echo; date +%s; stat -c %Y /run/aow-system/page-alive; systemctl show -P ActiveState aow-health aow-kiosk").split()
    print("     without a monitor:", page, vm.out_of(env).split(), flush=True)
    check("old BIOS: without a monitor it does not give way to the other version", "connected" not in page and "aow_slot=A" in vm.out_of(env) and "aow_starts=3" not in vm.out_of(env), (page, vm.out_of(env)))
    vm.sh(f"mount {FIRST_PART} /mnt; mv /mnt/was.cfg /mnt/EFI/debian/grub.cfg; umount /mnt")
    vm.off()
    vm = boot(out, disk, ports, "uefi")       # the same disk in a newer machine
    vm.program_up()
    check("installed on an old machine: starts on one with UEFI, too", "yes" in vm.out_of("test -d /sys/firmware/efi && echo yes || echo no"))
    gives_way("when its kernel can not be read it gives way at once, too", of="UEFI")       # (the one in B is still damaged)
    check("UEFI: and that one stays", vm.confirmed() and "aow_slot=A" in vm.out_of(env) and "aow_failed=1" in vm.out_of(env), vm.out_of(env))
    vm.off()


def find_sign(raw, width):
    """The yellow sign in a picture: rows with one unbroken yellow line, so that an icon with some yellow in it does not count."""
    rows = []
    for y in range(len(raw) // (width * 3)):
        run = 0
        for x in range(width + 1):
            r, g, b = raw[(y * width + x) * 3:(y * width + x) * 3 + 3] if x < width else (0, 0, 0)
            if abs(r - 224) < 14 and abs(g - 164) < 14 and abs(b - 40) < 25:
                run += 1
            else:
                if run >= 40:
                    rows.append((x - run, x - 1, y))
                run = 0
    return (min(r[0] for r in rows), max(r[1] for r in rows), rows[0][2], rows[-1][2]) if rows else None


def scenario_remote(a, out, ports):
    """Remote help: another computer (this one, on a made-up screen) sees the map and clicks on it."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    vm = boot(out, disk, ports, "remote")
    vm.program_up()
    wait("the map", 60, vm.map_drawn)
    check("remote: off by itself", vm.out_of("pidof rustdesk || true") == "" and vm.api("state")["remote"] is None)
    vm.press(28, 170)
    time.sleep(2)
    # With internet, as in real life; what RustDesk's own servers answer is only printed.
    vm.api("wired", {"mode": "auto"})
    wait("an address", 30, lambda: "dynamic" in vm.out_of("ip -4 addr show scope global"))
    r = vm.job("remote-on")
    got = r.get("result", {})
    check("remote: on, with a number and a password", re.fullmatch(r"\d{6,}", str(got.get("id"))) and len(got.get("password", "")) == 14, r)
    check("remote: the password is not in the log", vm.out_of(f"journalctl -b --no-pager | grep -c -e '{got.get('password', 'none')}' || true") == "0")
    print("    ", {**got, "password": "..."}, vm.out_of("loginctl; ps -eo user,args | grep [r]ustdesk; free -m | sed -n 2p"), flush=True)
    vm.shot("1-switched-on")
    vm.press(28, 60)        # the program again, so the helper finds the map
    # Straight to this machine instead of over RustDesk's servers: the test must not depend on them.
    vm.sh("nft insert rule inet aow input tcp dport 21118 accept")

    def logs():
        print(vm.out_of("journalctl -b -u aow-remote --no-pager | tail -n 60; cat /data/rustdesk/RustDesk2.toml; ss -ltnp | cat; "
                        "for f in $(find /root/.local /data/kiosk/.local -name '*.log' | grep -i rustdesk); do echo \"== $f\"; tail -n 60 $f; done; true", 60)[-30000:])
    try:
        wait("the direct port", 60, lambda: vm.out_of("rustdesk --option direct-server Y >/dev/null; ss -ltn | grep -c :21118 || true", 20) != "0", 3)
    except TimeoutError:
        logs()
        raise
    env = {**os.environ, "DISPLAY": ":77", "HOME": f"{out}/home", "XDG_RUNTIME_DIR": f"{out}/home"}
    os.makedirs(f"{out}/home", mode=0o700)
    tools = [subprocess.Popen(["Xvfb", ":77", "-screen", "0", "1500x1000x24"], env=env)]
    time.sleep(2)
    tools.append(subprocess.Popen(["openbox"], env=env))
    tools.append(subprocess.Popen(["rustdesk", "--connect", f"127.0.0.1:{ports[4]}", "--password", got["password"]],
                                  env=env, stdout=open(f"{out}/client.log", "w"), stderr=subprocess.STDOUT))

    def helper_sees():
        """The strip's sign and a map; the dark map of the night has only about 40 colours here."""
        raw = subprocess.run(["import", "-window", "root", "-depth", "8", "rgb:-"], env=env, capture_output=True).stdout
        return len({raw[(y * 1500 + x) * 3:][:3] for y in range(350, 650, 7) for x in range(400, 1100, 7)}) > 20 and find_sign(raw, 1500)
    try:
        seen = wait("the helper's picture", 60, helper_sees)
    except TimeoutError:
        seen = False
    for i in range(3):
        subprocess.run(["import", "-window", "root", f"{out}/helper-{i}.png"], env=env)
        vm.shot(f"2-connected-{i}")
        time.sleep(3)
    check("remote: the helper sees the map", seen)
    # The yellow sign on the strip tells where in the helper's window the page is, and how large.
    raw = subprocess.run(["import", "-window", "root", "-depth", "8", "rgb:-"], env=env, capture_output=True).stdout
    sign = find_sign(raw, 1500)
    if sign:
        left, right, low, high = sign
        s = (right - left + 1) / 55
        x, y = left + 28 * s, (low + high) / 2 - 476 * s
        print(f"     the helper's sign: {left}-{right} x {low}-{high}, click at {x:.0f},{y:.0f}")
        subprocess.run(["xdotool", "mousemove", str(int(x)), str(int(y)), "sleep", "0.5", "click", "1"], env=env)
        time.sleep(4)

    def plain():
        w, h, pixel = vm.pixels()
        return len({pixel(x, y) for y in range(h * 7 // 8, h - 10, 5) for x in range(w * 3 // 5, w * 4 // 5, 5)}) < 5
    check("remote: a click of the helper opens the System page", sign and plain())
    subprocess.run(["import", "-window", "root", f"{out}/helper-clicked.png"], env=env)
    vm.shot("3-clicked")
    vm.press(28, 60)
    time.sleep(2)
    logs()
    print(subprocess.run(["xdotool", "search", "--name", ".", "getwindowname", "%@"], env=env, capture_output=True, text=True).stdout)
    check("remote: the person at the machine still sees the map", vm.map_drawn())
    check("remote: the strip shows that it is on", vm.api("state")["remote"])
    check("remote: off again", vm.job("remote-off")["state"] == "done" and vm.out_of("pidof rustdesk || true") == "")
    check("remote: no failed service", (failed := vm.out_of("systemctl --failed --no-legend --plain | cat")) == "", failed)
    for t in tools:
        t.terminate()
    vm.off()


class Page:
    """A page of the guidance program without a screen: takes control and sends its commands."""

    def __init__(self, port, claims=False):
        """claims: takes a free seat again by itself, as the program's own page does (control.js, claimSeatIfFree)."""
        self.claims = claims
        self.sock = socket.create_connection(("127.0.0.1", port), 10)
        self.sock.sendall(f"GET /ws HTTP/1.1\r\nHost: localhost:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        head = self.sock.recv(4096)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise RuntimeError(f"no WebSocket: {head[:200]}")
        self.lock, self.open, self.told, self.heard = threading.Lock(), True, Gaps(), b""
        self.sizes, self.kind, self.left, self.head = collections.Counter(), 0, 0, b""
        self.toasts, self.toast = [], b""       # (what the driver is told, whether it stays until it is tapped)
        self.first = head.partition(b"\r\n\r\n")[2]     # what came together with the answer
        for work in (self._drain, self._present):
            threading.Thread(target=work, daemon=True).start()

    def _drain(self):
        with contextlib.suppress(OSError):
            self.sock.settimeout(None)
            if self.first:
                self._weigh(self.first)
            while got := self.sock.recv(1 << 20):
                self.heard = (self.heard + got)[-4_000_000:]
                self._weigh(got)

    def _weigh(self, got):
        """How many bytes came of every kind of message; the kind is a message's first byte (WireCodec.cs)."""
        at = 0
        while at < len(got):
            if self.left:
                n = min(self.left, len(got) - at)
                self.sizes[self.kind] += n
                if self.kind == 23:
                    self.toast += got[at:at + n]
                    if n == self.left:      # i32 length, the text, u8 stays
                        self.toasts.append((self.toast[4:-1].decode(errors="replace"), self.toast[-1] == 1))
                        self.toast = b""
                self.left, at = self.left - n, at + n
                continue
            self.head += got[at:at + 1]
            at += 1
            more = {126: 2, 127: 8}.get(self.head[1] & 127, 0) if len(self.head) > 1 else 0
            if len(self.head) < 2 or len(self.head) < 2 + more:
                continue
            size = int.from_bytes(self.head[2:2 + more], "big") if more else self.head[1] & 127
            if size and len(self.head) == 2 + more:     # and the first byte of what it carries
                continue
            if size:
                self.kind, self.left = self.head[-1], size - 1
                self.sizes[self.kind] += 1
                if self.kind == 2:      # where the tractor is, ten times a second
                    self.told.one()
            self.head = b""

    def weights(self):
        got, self.sizes = self.sizes, collections.Counter()
        return dict(got.most_common(4))

    def _present(self):
        with contextlib.suppress(OSError):
            for beat in itertools.count():
                if not self.open:
                    break
                self.send("control.presence")
                if self.claims and beat % 4 == 0:       # refused while another screen has it
                    self.send("control.acquire|Browser")
                time.sleep(0.5)

    def send(self, *commands):
        for text in commands:
            data = text.encode()
            head = bytes([0x81, 0x80 | len(data)]) if len(data) < 126 else b"\x81\xfe" + len(data).to_bytes(2, "big")
            with self.lock:
                self.sock.sendall(head + bytes(4) + data)

    def close(self):
        self.open = False
        with contextlib.suppress(OSError), self.lock:
            self.sock.sendall(b"\x88\x82" + bytes(4) + b"\x03\xe8")       # leaves as a page does
        time.sleep(1)
        self.sock.close()


def scenario_together(a, out, ports):
    """Two machines on one field: this image in a virtual machine, and the same program again on this
    computer. They find each other through the relay only, with made-up places."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    here = pathlib.Path(__file__).resolve().parents[2]
    where, relay_port, place = f"{out}/friend", ports[0] + 20, (52.3, 10.2)
    os.makedirs(f"{where}/app")
    os.makedirs(f"{where}/data")
    with tarfile.open(a.app) as t, tarfile.open(fileobj=t.extractfile("app.tar.gz"), mode="r|gz") as inner:
        inner.extractall(f"{where}/app", filter="data")
    program = next(pathlib.Path(where, "app").rglob("AgOpenWeb.Desktop"))
    pipe = f"/tmp/aow-friend-{os.getpid()}.sock"
    running = []

    def start(args, log, **kw):
        p = subprocess.Popen(args, stdout=open(f"{out}/{log}.log", "a"), stderr=subprocess.STDOUT, **kw)
        running.append(p)
        return p

    def relay():
        return start([sys.executable, str(here / "relay/relay.py"), "--host", "127.0.0.1", "--port", str(relay_port)], "relay")

    def friend(what, **more):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(10)
            s.connect(pipe)
            s.sendall(json.dumps({"do": what, **more}).encode() + b"\n")
            with s.makefile("rb") as f:
                return json.loads(f.readline())

    def terminal(what, **more):
        return vm.api("together", {"do": what, **more})

    def one(state):
        return (state.get("friends") or [{}])[0]

    def until(what, seconds, fn):
        got = {}
        try:
            check(what, wait(what, seconds, lambda: got.update(v=fn()) or got["v"], 1))
        except TimeoutError:
            check(what, False, f"terminal {json.dumps(one(terminal('status')))[:700]} friend {json.dumps(one(friend('status')))[:700]}")

    try:
        server = relay()
        start([str(program), "--headless"], "friend", cwd=program.parent, env={
            **os.environ, "AGOPENWEB_DATA": f"{where}/data", "HOME": f"{where}/data", "AOW_TOGETHER": pipe, "DOTNET_EnableDiagnostics": "0"})
        vm = boot(out, disk, ports, "together")
        vm.program_up()
        wait("the map", 60, vm.map_drawn)
        wait("the second program", 90, lambda: os.path.exists(pipe) and fetch(5174) == 200)
        check("together: off by itself", not terminal("status")["on"] and not friend("status")["on"])
        terminal("set", on=True, name="Red", relay=f"ws://192.168.5.2:{relay_port}")
        friend("set", on=True, name="Blue tractor", relay=f"ws://127.0.0.1:{relay_port}")

        # Known to each other once and for all, by a code.
        vm.press(28, 170)
        time.sleep(2)
        vm.press(150, 488)
        time.sleep(2)
        vm.shot("1-page")
        code = terminal("pair-show")["pair"]["code"]
        friend("pair-enter", code=code)
        until("together: a code makes them known to each other", 40, lambda: one(terminal("status")).get("name") == "Blue tractor" and one(friend("status")).get("name") == "Red")
        until("together: both see the other online", 30, lambda: one(terminal("status")).get("online") and one(friend("status")).get("online"))
        time.sleep(2)
        vm.shot("2-known")

        # The one in the virtual machine makes a field and works a strip to the north.
        vm.sh("systemctl stop aow-kiosk", 60)
        time.sleep(2)
        red = Page(ports[0])
        time.sleep(1)
        red.send("sim.stop", f"sim.setCoords|{place[0]},{place[1]}")
        time.sleep(1)
        red.send("field.new|North 40")
        time.sleep(3)
        red.send("field.startJob|North 40\tseeding\t\tseeding")
        until("together: the field is open", 20, lambda: terminal("status")["place"])
        red.send("section.manual", *["sim.speedUp"] * 30)
        time.sleep(25)
        red.send("sim.stop")

        def log():
            return [x for d in vm.job("worklog")["result"]["days"] for x in d["rows"] if x["field"] == "North 40"]
        until("work log: the program writes it", 50, log)
        done = (log() or [{}])[0]
        check("work log: time, way and area of the strip", done.get("sim") and done["metres"] > 20 and 0.75 < done["area"] / done["metres"] < 1.1 and done["moving"] >= done["working"] > 5, done)
        trace = vm.out_of("cat /data/agopenweb/trace/*.csv | grep -c ';North 40;' || true")
        check("recorder: the drive is in the program's trace", int(trace or 0) > 10, trace)

        # The other one is near, has no such field, and gets it.
        blue = Page(5174)
        time.sleep(1)
        blue.send("sim.stop", f"sim.setCoords|{place[0]},{place[1]}")
        until("together: the other sees the field", 30, lambda: one(friend("status")).get("field") == "North 40")
        friend("field", id=one(friend("status"))["id"])
        until("together: the field comes over", 60, lambda: one(friend("status")).get("here") == "North 40")
        blue.send("lists.refresh", "field.startJob|North 40\tseeding\t\tseeding")
        until("together: it opens there", 20, lambda: friend("status")["place"])
        check("together: joining", "error" not in friend("join", id=one(friend("status"))["id"]))
        until("together: both work together", 20, lambda: one(terminal("status")).get("joined") and one(friend("status")).get("joined"))
        until("together: the strip comes over", 20, lambda: len(one(friend("status", seen={})).get("strips", {}).get("rows", [])) >= 24)

        # Over the strip that was done: the sections stay off by themselves, and come on behind its end.
        blue.send("section.master", *["sim.speedUp"] * 30)
        time.sleep(6)
        off = [one(terminal("status"))["machine"] for _ in range(4) if not time.sleep(1)]
        check("together: sections are off where the other has worked", all(not m[11] for m in off) and off[-1][1] > off[0][1] + 5, off)
        until("together: and on again behind it", 60, lambda: one(terminal("status"))["machine"][11])
        # Then a strip of its own beside it.
        blue.send("section.master", "sim.stop", f"sim.setCoords|{place[0]},{place[1] + 14 / (111320 * math.cos(math.radians(place[0])))}")
        time.sleep(2)
        blue.send("section.manual", *["sim.speedUp"] * 30)
        time.sleep(16)
        # As it works: its sections on (yellow, by hand), and another kind of machine than the one here.
        blue.send("config.set|vehicle.type:2")
        until("together: the kind of the other machine and its sections", 15, lambda: (lambda f: f["machine"][10] == 2 and f["sections"] and set(f["sections"][2::3]) == {1})(one(terminal("status"))))
        blue.send("sim.stop")       # not far from the other one, so the map shows both
        red.send("config.set|vehicle.look:case")       # the make, as chosen in the window of the vehicle
        time.sleep(1)
        red.close()
        friend("set", look="claas,sprayer")
        vm.sh("systemctl start aow-kiosk", 60)
        wait("the map", 60, vm.map_drawn)
        until("together: how the other machine looks", 20, lambda: one(terminal("status"))["look"] == "claas,sprayer")
        until("together: how this one looks", 40, lambda: terminal("status")["look"] == "case,general")
        until("together: the driver sees strips of the other", 20, lambda: len(one(terminal("status", seen={})).get("strips", {}).get("rows", [])) >= 24)

        def seen():
            # Its name has a frame in a colour nothing else on the map has.
            w, h, pixel = vm.pixels()
            n = near(w, h, pixel, (47, 139, 255), 130, 46)
            print(f"     {n} points in the colour of the other machine", flush=True)
            return n > 40
        # The program tells that the sections went off with the page above; that can lie over the other machine: the driver closes it.
        time.sleep(3)
        w, h, pixel = vm.pixels()
        if (lambda c: c[0] > 180 and c[1] < 80 and c[2] < 80)(pixel(390, 600)):
            vm.touch(753, 609)
            time.sleep(1)
        until("together: the other machine is on the map", 40, seen)
        vm.shot("3-map")

        # The tilted view: the field ends in a sky, and the machines have body (the 3D button in the
        # menu of the views; the key 3 is the program's third section).
        def sky():
            w, h, pixel = vm.pixels()
            return sum((lambda c: c[2] > c[0] + 12 and c[2] >= c[1])(pixel(x, y)) for x in range(200, w - 200, 20) for y in range(50, 70, 5)) / len(range(200, w - 200, 20)) / 4
        before = sky()
        vm.press(94, 188)
        time.sleep(1)
        vm.press(197, 250)
        until("tilted: the field ends in a sky", 20, lambda: before < 0.2 and sky() > 0.6)
        until("tilted: the other machine is on it", 20, seen)
        vm.shot("3-map-views")
        vm.press(299, 250)      # flat again
        time.sleep(0.5)
        vm.press(94, 188)
        vm.press(28, 170)
        time.sleep(1)
        vm.press(150, 488)
        time.sleep(2)
        vm.shot("4-page-working")

        # The relay stops, and guidance does not care.
        server.kill()
        until("together: a lost link is told", 90, lambda: not one(terminal("status"))["online"])
        check("together: guidance goes on without it", vm.api("state").get("app") and terminal("status")["place"])
        relay()
        until("together: it comes back by itself", 90, lambda: one(terminal("status"))["online"] and one(terminal("status"))["joined"])
        print(vm.out_of("journalctl -b -u agopenweb --no-pager | grep -i together | tail -n 20 | cut -c1-240"), flush=True)
        check("together: nothing went wrong in the program", vm.out_of("journalctl -b -u agopenweb --no-pager | grep -c 'Exception' || true") == "0",
              vm.out_of("journalctl -b -u agopenweb --no-pager | grep -A6 'Exception' | tail -n 20 | cut -c1-240"))
        vm.off()
    finally:
        for p in running:
            p.kill()


def scenario_faults(a, out, ports):
    """What happens to a machine in a field: every time it has to be ready for work again, by itself."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    parts = f"{out}/parts"
    os.makedirs(parts)
    names = ("vmlinuz", "initrd.img", "rootfs.squashfs")
    subprocess.run(["mcopy", "-i", f"{stick}@@1M", *(f"::/agopenos/{n}" for n in names), parts], check=True)
    good = signed(out, "good.aowup", a.key, "system", "test-2", {n: f"{parts}/{n}" for n in names})
    size = os.path.getsize(good)
    mib = (size >> 20) + 400
    fields = "/data/agopenweb/AgOpenWeb/Fields"
    pid = "systemctl show -P MainPID agopenweb"

    def ready_for_work(vm, what):
        """The program, the modules' cable, the firewall and the page: all there, and nothing given up."""
        vm.program_up()
        rules = vm.out_of("nft list chain inet aow input || true")
        cable = wait("the cable", 40, lambda: "192.168.5.10" in vm.out_of("ip -4 addr"))
        failed = vm.out_of("systemctl --failed --no-legend --plain | grep -v aow-do@ | cat")
        check(what, cable and "policy drop" in rules and 'iifname "e*"' in rules and not failed, (failed, rules[-150:]))

    def start(job, args):
        vm.api(f"job/{job}", args)

    def end(job, seconds=90):
        try:
            return wait(job, seconds, lambda: (s := vm.api(f"job/{job}")).get("state") != "running" and s, 1)
        except TimeoutError:
            return {"state": "hangs"}

    def halfway(job):
        wait("the middle of it", 90, lambda: 0.05 < (vm.api(f"job/{job}").get("progress") or 0) < 0.9, 0.3)

    def stuck():
        return vm.out_of("grep -c ' /run/aow/usb ' /proc/mounts || true") != "0"

    vm = boot(out, disk, ports, "faults")
    vm.program_up()
    vm.confirmed()

    # Something in the machine stops or hangs
    was = vm.out_of(pid)
    vm.sh(f"kill -STOP $({pid})")
    wait("the watchdog", 100, lambda: vm.out_of(pid) not in (was, "0"))
    ready_for_work(vm, "the program hangs: it is started again")
    vm.sh("systemctl kill -s KILL aow-system NetworkManager aow-watch aow-buttons dbus; sleep 5")
    ready_for_work(vm, "the services are killed: all come back")

    # What went wrong is sent to whoever makes this system, but only after a yes, and without names
    box = f"{out}/box"
    for d in ("keys", "reports", "tools", "rootfs/usr/share/aow"):
        os.makedirs(f"{box}/{d}")
    for f in ("reports/worker.js", "reports/read.py", "reports/wrangler.toml", "tools/make-report-key.sh"):
        shutil.copy(f"{TOP}/{f}", f"{box}/{f}")
    subprocess.run(["sh", "tools/make-report-key.sh"], cwd=box, check=True)
    owner = re.search('OWNER = "(.+)"', open(f"{box}/reports/wrangler.toml").read())[1]
    with open(f"{box}/reports/address.json", "w") as f:
        json.dump({"address": f"http://127.0.0.1:{BOX}"}, f)
    letterbox = subprocess.Popen(["node", f"{TOP}/tests/letterbox.mjs", str(BOX), owner], stdout=subprocess.PIPE, text=True)
    letterbox.stdout.readline()
    crt = base64.b64encode(open(f"{box}/rootfs/usr/share/aow/report.crt", "rb").read()).decode()
    vm.sh(f"runuser -u agopenweb -- mkdir -p '{fields}/Titkos hely'; echo {crt} | base64 -d >/usr/share/aow/report.crt; "
          f"echo '{{\"address\": \"http://192.168.5.2:{BOX}\"}}' >/usr/share/aow/reports.json; echo 'opened Titkos hely at 47.49791234' >/dev/kmsg")

    def letters():
        r = subprocess.run([sys.executable, f"{box}/reports/read.py", f"{box}/got"], capture_output=True, text=True)
        return r.stdout.splitlines()[-1] if r.returncode == 0 else r.stderr
    vm.sh("systemctl start aow-send", 120)
    s = vm.api("state")
    check("fault data: nothing is sent without a yes", letters() == "0 there, 0 new" and s["reports"] and s["settings"]["reports"] == "no" and not s["sent"], s)
    vm.job("settings", {"reports": "yes"})
    vm.sh("systemctl start aow-send", 120)
    check("fault data: what was before the yes is not sent", letters() == "0 there, 0 new")
    vm.api("mark", {})
    time.sleep(3)
    vm.sh("systemctl start aow-send", 120)
    s, got = vm.api("state"), letters()
    check("fault data: sent after a yes", got == "1 there, 1 new" and s["sent"], (got, s, vm.out_of("journalctl -u aow-send -o cat --no-pager | tail -n 5")))
    text = "\n".join(open(os.path.join(d, f), encoding="utf-8").read() for d, _, names_ in os.walk(f"{box}/got") for f in names_)
    check("fault data: the fault is in it, and no name or place", "opened (name) at (n)" in text and "MARKED BY THE DRIVER" in text and "Titkos" not in text and "47.4979" not in text, text[:500])
    vm.sh("systemctl start aow-send", 120)
    check("fault data: once a day", letters() == "1 there, 0 new" and vm.out_of("systemctl is-active aow-send.timer") == "active")
    vm.job("settings", {"reports": "no"})
    vm.sh(f"rmdir '{fields}/Titkos hely'")
    letterbox.kill()

    # The stick is pulled out while something is copied
    vm.sh(f"runuser -u agopenweb -- sh -c 'for f in Egy Ketto; do mkdir -p {fields}/$f; for i in $(seq 40); do head -c 3000000 /dev/urandom >{fields}/$f/part$i; done; done'; sync", 60)
    data = make_stick(out, "pulled", 900, [])
    vm.plug(data, "p1", 12_000_000)
    start("usb-export", {"what": "fields"})
    time.sleep(6)
    vm.unplug("p1")
    r = end("usb-export")
    check("stick pulled while saving: is told as an error", r.get("error") == "usb-error", r)
    check("stick pulled while saving: nothing holds on to it", not stuck())
    vm.plug(data, "p2")
    r = vm.job("usb-export", {"what": "fields"})
    check("stick pulled while saving: the next time it works", r["state"] == "done", r)
    here = vm.out_of(f"cd {fields}; cat Egy/* Ketto/* | sha256sum")
    r = vm.job("fields-list", {"usb": True})
    check("stick pulled while saving: only the whole copy is offered", r["state"] == "done" and len(r["result"]["stick"]) == 1, r)
    vm.unplug("p2")
    vm.sh(f"rm -r {fields}/Egy {fields}/Ketto; echo 3 >/proc/sys/vm/drop_caches")
    vm.plug(data, "p3", 12_000_000)
    start("usb-import", {"what": "fields"})
    time.sleep(6)
    vm.unplug("p3")
    r = end("usb-import")
    check("stick pulled while bringing back: is told as an error", r.get("error") == "usb-error", r)
    check("stick pulled while bringing back: no half field is left", set(vm.out_of(f"find {fields} -mindepth 1 -maxdepth 1 -type d | while read f; do ls \"$f\" | wc -l; done").split()) <= {"40"}
          and ".import" not in vm.out_of(f"ls -A {fields}"), vm.out_of(f"ls -lA {fields}"))
    vm.plug(data, "p4")
    r = vm.job("usb-import", {"what": "fields"})
    check("stick pulled while bringing back: the next time it is all there", r["state"] == "done" and vm.out_of(f"cd {fields}; cat Egy/* Ketto/* | sha256sum") == here, r)
    vm.unplug("p4")

    # Updates that go wrong on the way
    damaged = f"{out}/damaged.aowup"
    shutil.copy(good, damaged)
    with open(damaged, "r+b") as f:
        f.seek(size * 2 // 3)
        byte = f.read(1)
        f.seek(size * 2 // 3)
        f.write(bytes([byte[0] ^ 1]))
    s = make_stick(out, "damaged", mib, [damaged])
    os.unlink(damaged)
    env = f"mkdir -p /mnt; mount {FIRST_PART} /mnt; head -c 1024 /mnt/agopenos/grubenv | tr '#' ' '; ls /mnt/agopenos/B; umount /mnt"
    vm.plug(s, "damaged")
    r = vm.job("update", {"source": "usb"}, 400)
    now = vm.out_of(env)
    check("damaged update: refused, and never started", r.get("error") == "bad-update" and "aow_trial" not in now and "version.json" not in now, (r, now))
    vm.unplug("damaged")
    os.unlink(s)
    s = make_stick(out, "good", mib, [good])
    vm.plug(s, "u1", 60_000_000)
    start("update", {"source": "usb"})
    halfway("update")
    vm.unplug("u1")
    r = end("update")
    now = vm.out_of(env)
    check("stick pulled while updating: is told, and nothing is started", r.get("error") == "usb-error" and "aow_trial" not in now and "version.json" not in now, (r, now))
    ready_for_work(vm, "stick pulled while updating: work goes on")
    vm.plug(s, "u2", 60_000_000)
    start("update", {"source": "usb"})
    halfway("update")
    vm.kill()
    vm = boot(out, disk, ports, "cut-update")
    ready_for_work(vm, "power cut while updating: starts as before")
    check("power cut while updating: from the old system", vm.out_of("grep -o 'aow.slot=.' /proc/cmdline") == "aow.slot=A")
    # Two updates one after the other: the first is ready to be started when the second one begins to overwrite it.
    vm.plug(s, "u3")
    r = vm.job("update", {"source": "usb"}, 400)
    vm.unplug("u3")
    vm.sh("systemctl restart --no-block aow-health; sleep 2")
    vm.confirmed()
    now = vm.out_of(env)
    check("update ready: the check of the running system does not take it back", r["state"] == "done" and "aow_slot=B" in now and "aow_trial=1" in now, (r, now))
    vm.plug(s, "u4", 60_000_000)
    start("update", {"source": "usb"})
    halfway("update")
    vm.kill()
    vm = boot(out, disk, ports, "cut-second")
    ready_for_work(vm, "power cut in a second update: starts at once")
    now = vm.out_of(env)
    check("power cut in a second update: the half written one is not started", vm.out_of("grep -o 'aow.slot=.' /proc/cmdline") == "aow.slot=A"
          and "aow_failed" not in now and "vmlinuz\n" not in now + "\n", now)
    app = f"{out}/app.tar.gz"
    with tarfile.open(a.app) as t, open(app, "wb") as o:
        shutil.copyfileobj(t.extractfile("app.tar.gz"), o)
    s2 = make_stick(out, "app", 400, [signed(out, "good.aowapp", a.key, "app", "app-2", {"app.tar.gz": app})])
    vm.plug(s2, "app")
    start("update", {"source": "usb"})
    wait("the unpacking", 60, lambda: vm.out_of("ls /data/apps/new/app 2>/dev/null | head -n 1"), 0.1)
    vm.kill()
    vm = boot(out, disk, ports, "cut-app")
    ready_for_work(vm, "power cut while the program is updated: starts")
    vm.plug(s2, "app2")
    r = vm.job("update", {"source": "usb"})
    time.sleep(3)
    vm.program_up()
    check("power cut while the program is updated: the next time it works", r["state"] == "done" and "/data/apps/app-2" in vm.out_of(f"readlink /proc/$({pid})/exe"), r)
    vm.unplug("app2")

    # Not a byte is free
    vm.job("settings", {"timezone": "Europe/Budapest", "volume": 35})
    vm.sh("""echo '{"on": true, "card": "wlan0", "ssid": "AgOpenOS-1234", "password": "abcdefgh23"}' >/data/state/hotspot.json; systemctl restart aow-boot; sync""")
    own = vm.out_of("cat /data/nm/own-wifi.nmconnection")
    vm.sh("dd if=/dev/zero of=/data/filler bs=4M 2>/dev/null; dd if=/dev/zero of=/data/filler2 bs=4k 2>/dev/null; sync; df -B1 /data", 280)
    for volume in (50, 51, 52):     # a block or two may get free again: what counts is that it says what is true
        vm.sh("dd if=/dev/zero of=/data/filler2 bs=4k oflag=append conv=notrunc 2>/dev/null; true")
        before = vm.api("state")["settings"]["volume"]
        r = vm.job("settings", {"volume": volume})
        now = json.loads(vm.out_of("cat /data/system/settings.json"))["volume"]
        check(f"storage full: says truly whether a setting was saved ({r.get('error', 'saved')})",
              (r.get("error"), now) in (("disk-full", before), (None, volume)), (before, now, r))
    check("storage full: no scraps", vm.out_of("find /data/state /data/system /data/apps -name '*.tmp' | wc -l") == "0")
    vm.kill()
    vm = boot(out, disk, ports, "full")
    ready_for_work(vm, "storage full: starts, and is ready for work")
    s = vm.api("state")
    check("storage full: the settings are there", s["settings"]["timezone"] == "Europe/Budapest" and "Budapest" in vm.out_of("readlink /etc/localtime"), s)
    check("storage full: is shown", wait("the warning", 40, lambda: "full" in vm.api("state")["warn"]))
    check("storage full: its own WiFi is not lost", vm.out_of("cat /data/nm/own-wifi.nmconnection") == own)
    vm.sh("rm /data/filler /data/filler2")
    vm.api("wired", {"mode": "static", "address": "192.168.5.10", "prefix": 24, "gateway": "192.168.5.7"})
    vm.sh("systemctl restart aow-boot")      # a start with the address that was typed in
    check("storage full: with room again it saves", vm.job("settings", {"volume": 50})["state"] == "done")

    # What was saved is damaged
    vm.sh("""echo '[1]' >/data/system/settings.json; echo '"x"' >/data/state/hotspot.json; echo '[]' >/data/apps/state.json; echo '[]' >/data/system/charge.json; echo '7' >/data/system/pin.json; """
          "head -c 400 /dev/zero >/data/nm/modules.nmconnection; head -c 99 /dev/urandom >/data/nm/own-wifi.nmconnection; mkdir -p /data/system/download; echo '[]' >/data/system/download/looked.json; sync")
    vm.kill()
    vm = boot(out, disk, ports, "damaged-state")
    ready_for_work(vm, "damaged settings: starts, and is ready for work")
    check("damaged settings: the cable's address is as it was typed in", vm.api("wired").get("gateway") == "192.168.5.7", vm.api("wired"))
    check("damaged settings: can be set anew", vm.job("settings", {"volume": 45})["state"] == "done" and vm.api("state")["settings"]["volume"] == 45)

    # The clock is wrong, and jumps
    for when in ("2001-01-01", "2061-06-01"):
        vm.sh(f"systemctl stop systemd-timesyncd; date -s '{when} 08:00'; sleep 4")
        check(f"the clock says {when[:4]}: jobs still end", vm.job("settings", {"volume": 40 if when[0:2] == "20" and when[2] == "0" else 41}, 40)["state"] == "done")
        ready_for_work(vm, f"the clock says {when[:4]}: work goes on")

    # The storage gives up: the kernel then lets nobody write any more
    vm.sh("echo u >/proc/sysrq-trigger; sleep 2; ! touch /data/x 2>/dev/null")     # what a disk error does, too
    check("storage read-only: is shown", vm.api("state")["dataFailed"] is True)
    r = vm.job("settings", {"volume": 20}, 40)
    check("storage read-only: a setting that can not be saved is told", r["state"] == "failed", r)
    ready_for_work(vm, "storage read-only: work goes on")
    vm.kill()


LOOK_AT_FIELDS = """
import hashlib, json, os, sys, zlib
def painted(tile):
    "The worked cells of 10 cm in it: as AgOpenWeb writes them, see its CoverageTileStore."
    size, crc = (int.from_bytes(tile[n:n + 4], "little") for n in (24, 28))
    data = tile[32:]
    if tile[:4] != b"COVT" or tile[4:6] != bytes([1, 0]) or len(data) != size or zlib.crc32(data) != crc:
        raise ValueError
    if tile[6] == 0:
        return int.from_bytes(data, "little").bit_count()
    return sum(int.from_bytes(data[i:i + 2], "little") * data[i + 2].bit_count() for i in range(0, size, 3))
top, bad, out = "/data/agopenweb/AgOpenWeb/Fields", [], {}
for name in sorted(os.listdir(top)):
    sums, tiles = {}, 0
    for root, _, files in os.walk(top + "/" + name):
        for f in files:
            p = root + "/" + f
            data = open(p, "rb").read()
            if f.endswith((".json", ".geojson")):
                try:
                    json.loads(data)
                except ValueError:
                    bad.append(p + " " + str(len(data)))
            elif not data:
                bad.append(p + " empty")
            if ".corrupt" in f:
                bad.append(p)
            sums[os.path.relpath(p, top)] = hashlib.sha256(data).hexdigest()[:12]
            if "/coverage/d/" in p and f.endswith(".tile"):
                try:
                    tiles += painted(data)
                except ValueError:
                    bad.append(p + " tile")
    out[name] = {"files": sums, "coverage": tiles}
print(json.dumps({"bad": bad, "fields": out}))
"""


def scenario_cuts(a, out, ports, seed=1, cuts=26):
    """The power goes at random moments, while a tractor works and the system saves, copies and updates.
    What was on the disk before has to be there afterwards, byte for byte, and what was told as saved, too."""
    dice = random.Random(seed)
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    parts = f"{out}/parts"
    os.makedirs(parts)
    names = ("vmlinuz", "initrd.img", "rootfs.squashfs")
    subprocess.run(["mcopy", "-i", f"{stick}@@1M", *(f"::/agopenos/{n}" for n in names), parts], check=True)
    system = signed(out, "again.aowup", a.key, "system", "test-2", {n: f"{parts}/{n}" for n in names})
    update = make_stick(out, "update", (os.path.getsize(system) >> 20) + 400, [system])
    data = make_stick(out, "data", 1200, [])
    os.unlink(system)

    def look(vm):
        # In pieces: the terminal takes no line of any length.
        code = base64.b64encode(LOOK_AT_FIELDS.encode()).decode()
        return json.loads(vm.out_of(f"echo {code} | base64 -d >/tmp/look.py; python3 /tmp/look.py", 60))

    def close(vm):
        """After a power cut the program opens the field again that was worked on, and goes on writing to it. Closed by the
        driver nothing of it may be less, and from then on nobody writes to it any more. Returns the page and what is there."""
        page = in_control(vm)
        before = look(vm)["fields"]
        page.send("field.close")
        time.sleep(6)
        after = look(vm)["fields"]
        return page, after, [n for n, f in before.items() if n not in after or after[n]["coverage"] < f["coverage"] * 0.9]

    vm = boot(out, disk, ports, "cut0")
    vm.program_up()
    kept, volume, tried, lost = {}, vm.api("state")["settings"]["volume"], None, []
    for i in range(1, cuts + 1):
        vm.program_up()
        failed = vm.out_of("systemctl --failed --no-legend --plain | grep -v aow-do@ | cat")
        s, now = vm.api("state"), look(vm)
        faults = [f"service {failed}"] if failed else []
        faults += ["the data partition"] if s["dataFailed"] else []
        faults += [f"damaged: {b}" for b in now["bad"]]
        if s["settings"]["volume"] not in (volume, tried):
            faults.append(f"volume {s['settings']['volume']}, saved {volume}, asked {tried}")
        volume, tried = s["settings"]["volume"], None
        for name, was in kept.items():
            there = now["fields"].get(name)
            if there is None:
                faults.append(f"field {name} is gone")
            elif was["done"] and there["files"] != was["files"]:
                faults.append(f"field {name} changed: {sorted(set(was['files'].items()) ^ set(there['files'].items()))[:4]}")
            elif there["coverage"] < was["coverage"] * 0.9:
                faults.append(f"field {name}: work of {was['coverage']} cells, now {there['coverage']}")
        page, fields, less = close(vm)
        faults += [f"field {n}: less of it after it was closed" for n in less]
        print(f"     cut {i - 1}: {'; '.join(faults) or 'all there'} ({len(now['fields'])} fields, slot {vm.out_of('grep -o aow.slot=. /proc/cmdline')})", flush=True)
        if faults:
            lost.append((i - 1, faults))
            vm.journal(300)
        kept = {n: {**f, "done": True} for n, f in fields.items()}

        # A new field, a job, and a tractor that works.
        page.send("sim.stop", f"sim.setCoords|{52 + i / 100},{10 + seed / 10}")
        time.sleep(0.5)
        name = f"Cut {i}"
        page.send(f"field.new|{name}")
        try:
            wait("the field", 15, lambda: vm.out_of(f"ls '/data/agopenweb/AgOpenWeb/Fields/{name}' 2>/dev/null"), 0.5)
        except TimeoutError:        # without it this cut would try nothing
            print(f"     cut {i}: the new field was not made", flush=True)
            lost.append((i, ["the new field was not made"]))
            vm.journal(600)
        time.sleep(1)
        page.send(f"field.startJob|{name}\tseeding\t\tseeding", "section.manual", *["sim.speedUp"] * 30)
        what = ("work", "save", "settings", "copy", "restore", "update", "delete")[i % 7]
        plugged = None
        if what in ("copy", "restore", "update"):
            plugged = "stick"
            vm.plug(update if what == "update" else data, plugged)
        # Some cuts come before the first saving of the work, some after it.
        time.sleep(dice.uniform(0, 3) if i % 2 else dice.uniform(31, 40))
        on_disk = look(vm)["fields"].get(name)
        if on_disk:
            kept[name] = {**on_disk, "done": False}
        if what == "save":
            page.send("field.close")
        elif what == "settings":
            for _ in range(dice.randrange(1, 6)):
                tried = dice.randrange(5, 100)
                if vm.job("settings", {"volume": tried})["state"] == "done":
                    volume, tried = tried, None
            tried = dice.randrange(5, 100)
            vm.api("job/settings", {"volume": tried})
        elif what == "copy":
            vm.api("job/usb-export", {"what": "full"})
        elif what == "restore":
            vm.api("job/usb-import", {"what": "fields"})
        elif what == "update":
            vm.api("job/update", {"source": "usb"})
        elif what == "delete":      # the driver deletes one, and it goes to the copies
            gone = next((n for n in kept if n != name), None)
            if gone:
                vm.api("job/fields-delete", {"names": [gone]})
                kept.pop(gone)
        time.sleep(dice.uniform(0, 25 if what == "update" else 4))
        vm.kill()
        page.open = False
        vm = boot(out, disk, ports, f"cut{i}")
    vm.program_up()
    now = look(vm)
    left = [n for n in kept if n not in now["fields"]]
    check(f"{cuts} power cuts at random moments: every field, work and setting is there", not lost and not left and not now["bad"], (lost, left, now["bad"]))
    vm.confirmed()

    # There and back again: all of it to a stick, gone from the machine, and back, byte for byte.
    vm.plug(data, "stick")
    page, before, less = close(vm)
    page.open = False
    # It was open, so closing it writes into its job. Without that the program has it open still, and writes to it after it was brought back.
    job = f"{name}/jobs/seeding/job.json"
    closed = now["fields"][name]["files"].get(job) != before[name]["files"].get(job)
    if less or not closed:
        vm.journal(400)
    check("the last field closed: nothing of it is less", closed and not less, (less, "closed" if closed else "not closed"))
    r = vm.job("usb-export", {"what": "full"}, 300)
    vm.sh("systemctl stop agopenweb; rm -r /data/agopenweb/AgOpenWeb/Fields; systemctl start agopenweb", 60)
    b = vm.job("usb-import", {"what": "full"}, 300)
    after = look(vm)["fields"]
    if before != after:
        vm.journal(400)
    check("saved to a stick and brought back: every byte is the same", r["state"] == b["state"] == "done" and before == after and len(before) > 5,
          (r, b, [n for n in before if before[n] != after.get(n)]))
    vm.off()


def scenario_cuts2(a, out, ports):
    scenario_cuts(a, out, ports, seed=2)


def at_rest(vm):
    """What the machine does while nobody touches it: that empties the battery."""
    def look():
        got = {}
        for line in vm.out_of("for u in $(systemctl list-units --type=service --state=running --plain --no-legend | cut -d' ' -f1) user@901.service; do "
                              "echo $u $(systemctl show -P CPUUsageNSec $u); done; grep -E '^(ctxt|processes)' /proc/stat").splitlines():
            name, _, value = line.partition(" ")
            if value.strip().isdigit():
                got[name] = int(value)
        return time.time(), got
    time.sleep(25)          # what belongs to the start is over
    (t0, a), _, (t1, b) = look(), time.sleep(60), look()
    print(f"AT REST for {t1 - t0:.0f} s: {(b['processes'] - a['processes']) / (t1 - t0) * 60:.0f} programs started a minute, "
          f"{(b['ctxt'] - a['ctxt']) / (t1 - t0):.0f} switches a second", flush=True)
    for name in sorted(a, key=lambda n: a[n] - b.get(n, a[n])):
        if name.endswith(".service") and (used := (b.get(name, a[name]) - a[name]) / 1e9 / (t1 - t0) * 100) >= 0.05:
            print(f"     {used:6.2f} % of a core  {name}", flush=True)


def sentences(east=0.0, north=0.0, course=0.0, speed=0.0):
    """What a receiver with an RTK fix says ten times a second; metres from the field's corner, km/h."""
    now = time.strftime("%H%M%S", time.gmtime()) + f".{int(time.time() * 10) % 10}0"
    for text in (f"GNGGA,{now},47{30 + north / 1853.2:010.7f},N,019{east / 1253.6:010.7f},E,4,20,0.6,120.0,M,40.0,M,1.0,0001",
                 f"GNVTG,{course:.1f},T,,M,{speed / 1.852:.2f},N,{speed:.2f},K,D"):
        total = 0
        for c in text.encode():
            total ^= c
        yield f"${text}*{total:02X}\r\n".encode()


def rows(metres, length=600.0, width=5.5):
    """Where a tractor is after so many metres of rows beside each other with a half circle between them: (east, north, course)."""
    turn = math.pi * width / 2
    n, s = divmod(metres, length + turn)
    up = int(n) % 2 == 0
    if s < length:
        return n * width, s if up else length - s, 0.0 if up else 180.0
    a = (s - length) / turn * math.pi
    out = math.sin(a) * width / 2
    return n * width + (1 - math.cos(a)) * width / 2, length + out if up else -out, (math.degrees(a) if up else 180 - math.degrees(a)) % 360


STILL = """
import time
last = time.monotonic()
while True:
    time.sleep(0.05)
    now = time.monotonic()
    if now - last > 0.25:
        with open("/tmp/still", "a") as f:
            f.write(f"{now:.1f} {now - last:.2f}\\n")
    last = now
"""
MEASURE = r"""
import glob, json, os, re, subprocess, sys, time
def read(p):
    try:
        return open(p).read()
    except OSError:
        return ""
out = {"free": int(re.search(r"MemAvailable:\s+(\d+)", read("/proc/meminfo")).group(1)) >> 10, "load": read("/proc/loadavg").split()[0],
       "bytes": sum(os.path.getsize(f) for f in glob.glob("/data/agopenweb/AgOpenWeb/Fields/Day/**/coverage/d/**", recursive=True) if os.path.isfile(f)),
       "disk": os.statvfs("/data").f_bavail * 4 >> 10}
kinds = {k: int(v) >> 10 for k, v in re.findall(r"^(\w+):\s+(\d+) kB", read("/proc/meminfo"), re.M)}
out["where"] = {k: kinds[k] for k in ("MemFree", "Cached", "Shmem", "AnonPages", "SUnreclaim", "SReclaimable", "KernelStack", "PageTables", "Percpu")}
for line in read("/proc/mounts").splitlines():
    _, at, kind = line.split()[:3]
    if kind == "tmpfs" and (used := os.statvfs(at)).f_blocks and (n := (used.f_blocks - used.f_bfree) * used.f_frsize >> 20):
        out["where"][at] = n
for name, unit in (("program", "agopenweb"), ("screen", "aow-kiosk"), ("page", "aow-system")):
    group = subprocess.run(["systemctl", "show", "-P", "ControlGroup", unit], capture_output=True, text=True).stdout.strip()
    pids = {p for f in glob.glob("/sys/fs/cgroup" + group + "/**/cgroup.procs", recursive=True) for p in read(f).split()} if group else set()
    if name == "screen":
        pids |= {p for p in os.listdir("/proc") if p.isdigit() and "chromium" in read("/proc/" + p + "/cmdline")}
    pss = ticks = threads = files = 0
    for p in pids:
        m = re.search(r"^Pss:\s+(\d+)", read("/proc/" + p + "/smaps_rollup"), re.M)
        pss += int(m.group(1)) if m else 0
        s = read("/proc/" + p + "/stat").rpartition(")")[2].split()
        if s:
            ticks += int(s[11]) + int(s[12])
            threads += int(s[17])
        try:
            files += len(os.listdir("/proc/" + p + "/fd"))
        except OSError:
            pass
    out[name] = [pss >> 10, ticks / 100, threads, files]
sizes = {}
for f in glob.glob("/run/user/901/**", recursive=True):
    if os.path.isfile(f):
        d = os.path.dirname(f)[14:]
        sizes[d] = sizes.get(d, 0) + os.path.getsize(f)
out["where"].update({d: n >> 20 for d, n in sizes.items() if n >> 20})
out["restarts"] = subprocess.run(["systemctl", "show", "-P", "NRestarts", "agopenweb", "aow-kiosk"], capture_output=True, text=True).stdout.split()
print(json.dumps(out))
"""


def moved(seen, end):
    """How many pixels the ground beside the tractor is away from where it is in the end. The map may still turn a little after a stop
    (a part of a degree, seen for more than a minute on a weak machine): that is not the tractor being somewhere else."""
    tall = len(end)

    def unlike(by):
        rows = range(max(0, by), min(tall, tall + by), 3)
        return sum(abs(p - q) for y in rows for p, q in zip(seen[y - by], end[y])) / len(rows)
    return abs(min(range(-60, 61), key=lambda by: (unlike(by), abs(by))))


def late(vm, name):
    """The tractor has just stopped: (seconds until the speed on the screen has stopped changing, until the map has).
    The speed is what the program told last, so that is how late the screen is."""
    def look():
        w, h, pixel = vm.pixels()
        return ([pixel(x, y) for x in range(1056, 1108) for y in range(4, 30)],
                [[sum(pixel(x, y)) for x in range(560, 650, 3)] for y in range(260, 560)])
    begun, before, last, shots, maps = time.monotonic(), look(), [0.0, 0.0], [2, 10, 30], []
    while (now := time.monotonic() - begun) < max(32, min(last[0] + 15, 120)):
        time.sleep(0.4)
        seen = look()
        maps.append((round(time.monotonic() - begun, 1), seen[1]))
        if sum(a != b for a, b in zip(seen[0], before[0])) > 20:
            last[0] = maps[-1][0]
        before = seen
        if shots and now > shots[0]:
            vm.shot(f"stopped-{name}-{shots.pop(0)}")
    away = [(at, moved(ground, maps[-1][1])) for at, ground in maps]
    last[1] = max((at for at, by in away if by > 4), default=0.0)
    print(f"     {name}: after the stop the speed changed for {last[0]} s, the map moved for {last[1]} s {away[:8]}", flush=True)
    return last


def work(vm, module, state, hours, every=300, ready=lambda: None, pace=1):
    """Drives and looks. state: what is known so far, for the second half on another computer. pace: so many times 8 km/h."""
    going, halt = threading.Event(), threading.Event()
    going.set()

    def drive():
        begun, metres, then = time.monotonic(), state["metres"], time.monotonic()
        while going.is_set():
            now = time.monotonic()
            if not halt.is_set():
                metres += (now - then) * pace * 8 / 3.6
                state["metres"] = metres
            then = now
            for s in sentences(*rows(metres), 0.0 if halt.is_set() else 8.0 * pace):
                module.send("192.168.5.255", s)
            time.sleep(max(0.01, 0.1 - (time.monotonic() - begun) % 0.1))
        state["metres"] = metres
    wheels = threading.Thread(target=drive, daemon=True)
    wheels.start()

    def into():
        """How many metres after the last turn; nothing before the first."""
        return state["metres"] % (600 + math.pi * 5.5 / 2) if state["metres"] > 600 else None

    def straight():
        return into() is None or 100 < into() < 500

    def turned():
        """The machine has just come out of a turn. That is the hardest place to stop: the map has to have turned with it, and up to
        AgOpenWeb 26.12.28.1 it turned a part of the way with each picture, so on a weak machine it took ten seconds longer."""
        return into() is not None and into() < 5

    # When the steering waited: was it the program, the whole virtual machine, or this computer? Only told, not taken off.
    here = Gaps()

    def stand():
        while going.is_set():
            here.one()
            time.sleep(0.01)
    threading.Thread(target=stand, daemon=True).start()
    vm.sh(f"echo {base64.b64encode(STILL.encode()).decode()} | base64 -d >/tmp/still.py; systemd-run -q --unit=still python3 /tmp/still.py 2>/dev/null || true")
    code = base64.b64encode(MEASURE.encode()).decode()
    vm.sh(f"echo {code} | base64 -d >/tmp/measure.py")
    if not state["looks"]:
        time.sleep(20)
        driver(vm, "field.new|Day", 3, "field.startJob|Day\tseeding\t\tseeding", 1)
        sections_on(vm)
        saved = lambda: json.loads(vm.out_of("python3 /tmp/measure.py", 60))["bytes"]      # noqa: E731
        first = wait("the first worked ground", 90, saved)
        wait("more and more worked ground", 150, lambda: saved() > first + 500, 10)
        vm.shot("work-begins")
    else:       # the signal was away while the machine moved to this computer, so the sections went off
        sections_on(vm)
    page = Page(vm.ports[0])       # a phone beside the screen, which only looks
    wait("a straight stretch", 200, straight, 0.2)
    halt.set()          # what a stop looks like while nothing can be late yet
    state["early"] = late(vm, "early")
    halt.clear()
    ready()
    time.sleep(2)
    last, end = None, time.monotonic() + hours * 3600
    page.told.take(), module.steered.take(), here.take()
    while time.monotonic() < end:
        begun = time.monotonic()
        time.sleep(every)
        module.heard.clear()
        now = json.loads(vm.out_of("python3 /tmp/measure.py", 60))
        took = time.monotonic() - begun
        now["told"], now["steered"], now["here"] = page.told.take(), module.steered.take(), here.take()[1]
        now["cpu"] = {n: round((now[n][1] - last[n][1]) / took * 100, 1) for n in ("program", "screen", "page")} if last else None
        last = now
        now["sizes"] = page.weights()
        state["looks"].append(now)
        print(f"WORK {len(state['looks']) * every / 3600:.2f} h: memory program {now['program'][0]} screen {now['screen'][0]} page {now['page'][0]} free {now['free']} MB; worked {now['bytes']} bytes; "
              f"cpu % {now['cpu']}; map frames {now['told']} steering {now['steered']} (count, longest wait s), this computer stood still for {now['here']} s; threads {now['program'][2]} files {now['program'][3]}; load {now['load']}; MB {now['where']}; bytes by kind {now['sizes']}", flush=True)
    vm.shot(f"work-{len(state['looks'])}")
    # Where a late picture waits: Recv-Q is with the browser, Send-Q with the program's side of the link.
    print(vm.out_of("ss -tn '( sport = 5174 or dport = 5174 )'"), flush=True)
    print("     the machine itself stood still (when, for how long):", vm.out_of("cat /tmp/still 2>/dev/null; true").split("\n"), flush=True)
    wait("the end of a turn", 400, turned, 0.05)
    halt.set()
    state["late"] = late(vm, "late")
    going.clear()
    wheels.join()
    page.close()


CONTROL = "journalctl -b -u agopenweb -o cat | grep -cE 'has control|took control' || true"


def in_control(vm, kind=Page):
    """A page that has the control. Only one has it, so the screen's own makes room for it. While work is on, the program keeps
    the place of a screen that went for it, ten seconds long: no other page gets it then, and what it asks for is refused."""
    vm.sh("systemctl stop aow-kiosk", 60)
    had = int(vm.out_of(CONTROL))
    page = kind(vm.ports[0], claims=True)
    wait("the control", 40, lambda: int(vm.out_of(CONTROL)) > had, 0.5)
    return page


def driver(vm, *commands):
    """What is asked for beside the screen."""
    page = in_control(vm)
    time.sleep(1.5)
    for c in commands:
        if isinstance(c, str):
            page.send(c)
        else:
            time.sleep(c)
    time.sleep(0.5)
    page.close()
    vm.sh("systemctl start aow-kiosk")


def sections_off(vm):
    """The sections stand red at the bottom of the map."""
    w, h, pixel = vm.pixels()
    return any(all(abs(a - b) < 14 for a, b in zip(pixel(x, 692), (217, 51, 49))) for x in range(652, 684))


def sections_on(vm):
    """The hand at the right of the map, with a finger. The program switches the sections off when the control is
    given away or stays lost, so this has to come from the screen itself, once its page is calm."""
    time.sleep(20)
    if sections_off(vm):
        vm.touch(1244, 412)
        time.sleep(3)
        if sections_off(vm):
            vm.shot("sections-off")
            raise RuntimeError("the sections are still off")


def scenario_crash(a, out, ports):
    """The guidance program dies, hangs, or loses its power in the middle of a job: the driver goes on with that job, and opens nothing."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    begun, driving = time.monotonic(), True

    def drive():
        while driving:
            for s in sentences(*rows((time.monotonic() - begun) * 10 / 3.6), 10.0):
                with contextlib.suppress(OSError):
                    module.send("192.168.5.255", s)
            time.sleep(0.1)

    def done(vm):
        """What of the job is on the disk: (its folder, bytes of worked ground)."""
        got = vm.out_of("cd /data/agopenweb/AgOpenWeb/Fields && find . -path '*overage*' -type f -printf '%s %h\\n' | awk '{s[$2]+=$1} END {for (k in s) print s[k], k}' | sort -k2")
        jobs = {}
        for row in got.splitlines():
            if row[:1].isdigit():       # a job may keep its ground in several folders; they come and go
                size, folder = row.split(" ", 1)
                job = re.split(r"(?i)/[^/]*coverage", folder)[0]
                jobs[job] = jobs.get(job, 0) + int(size)
        return jobs

    threading.Thread(target=drive, daemon=True).start()
    vm = boot(out, disk, ports, "crash", module=wires)
    vm.program_up()
    program_settings(vm, simulatorEnabled=False)
    time.sleep(10)
    driver(vm, "field.new|Crash", 3, "field.startJob|Crash\tseeding\t\tseeding", 1)
    sections_on(vm)
    first = wait("the first saved work", 90, lambda: done(vm))
    before = wait("more and more worked ground", 120, lambda: (now := done(vm)) and sum(now.values()) > sum(first.values()) and now, 5)
    for what, how in (("dies", "systemctl kill -s KILL agopenweb"), ("hangs", "systemctl kill -s STOP agopenweb"), ("loses its power", "")):
        if how:
            pid = vm.out_of("systemctl show -P MainPID agopenweb")
            vm.sh(how)
            stopped = time.time()
            wait("the end of the old one", 90, lambda: vm.out_of("systemctl show -P MainPID agopenweb") not in (pid, "0"), 0.5)
        else:
            vm.kill()
            stopped = time.time()
            vm = boot(out, disk, ports, "crash-power", module=wires)
        vm.program_up()
        print(f"     {what}: ready after {time.time() - stopped:.0f} s", flush=True)
        kept = done(vm)
        check(f"the program {what} during a job: what was worked is there", all(kept.get(k, 0) >= n * 0.9 for k, n in before.items()), (before, kept))
        time.sleep(5)
        sections_on(vm)            # what a driver does after a stop: the sections on again
        time.sleep(75)          # it is saved every 30 s
        vm.shot("after-" + what.replace(" ", "-"))
        after = done(vm)
        check(f"the program {what} during a job: the same job goes on by itself", len(after) == 1 and all(after.get(k, 0) > n for k, n in kept.items()), (kept, after))
        before = after or before
    # It goes before everything else. When threads of its own take every processor, the steering has to go on, and the rest has to get enough to end it.
    wild = "while :; do :; done"
    vm.sh(f"echo 'echo $$ >/sys/fs/cgroup$(systemctl show -P ControlGroup agopenweb)/cgroup.procs; for i in $(seq $(nproc)); do sh -c \"{wild}\" & done; wait' >/run/wild.sh; "
          "systemd-run -q --collect --unit=wild sh /run/wild.sh")
    time.sleep(2)
    ended = "journalctl -b -u agopenweb -o cat | grep -c 'browser control ended' || true"
    alone = int(vm.out_of(ended))
    module.steered.take()
    asked = time.monotonic()
    answers = 0
    while time.monotonic() < asked + 20:
        answers += "settings" in vm.api("state")
    took, old = time.monotonic() - asked, module.steered.old
    count, longest = module.steered.take()
    print(f"     runs wild: steering {count / took:.0f} a second, longest wait {longest} s, nothing new for the module in {old / (took / 0.04) * 100:.2f} %, the system answered {answers} times", flush=True)
    check("the program runs wild: the steering goes on, as often as the module looks", count / took > 25 and longest < 0.5, (count / took, longest))
    check("the program runs wild: the system still answers", answers > 5, answers)
    check("the program runs wild: it still hears its screen, so the work goes on", int(vm.out_of(ended)) == alone and not sections_off(vm),
          vm.out_of("journalctl -b -u agopenweb -o cat | grep -E 'Control' | cut -c1-200 | tail -n 6"))
    there = int(vm.out_of(f"grep -lF '{wild}' $(sed 's:.*:/proc/&/cmdline:' /sys/fs/cgroup$(systemctl show -P ControlGroup agopenweb)/cgroup.procs) | wc -l"))
    began = time.monotonic()
    vm.sh(f"pkill -KILL -f '{wild}' || true; systemctl stop wild || true")
    check("the program runs wild: it can be ended", there > 1 and time.monotonic() - began < 10 and vm.out_of(f"pgrep -fc '{wild}' || true") == "0", (there, time.monotonic() - began))
    empty = vm.out_of("find /data/agopenweb/AgOpenWeb -type f -size 0 | head")
    check("crashes during a job: no file of the program is left empty", not empty, empty)
    # Not a byte is free while the tractor works: the driver has to know, or drives on for nothing.
    page = Page(ports[0])
    vm.sh("dd if=/dev/zero of=/data/filler bs=4M 2>/dev/null; dd if=/dev/zero of=/data/filler2 bs=4k 2>/dev/null; sync", 280)
    told = False
    with contextlib.suppress(TimeoutError):
        told = wait("the warning", 100, lambda: any("the storage is full" in text for text, _ in page.toasts), 0.2)
    check("storage full during a job: the driver is told", told, page.toasts)
    full = done(vm)
    check("storage full during a job: what was worked is still there", all(full.get(k, 0) >= n * 0.9 for k, n in after.items()), (after, full))
    vm.sh("rm /data/filler /data/filler2")
    time.sleep(45)
    freed = done(vm)
    check("storage full during a job: with room again it is saved, by itself", sum(freed.values()) > sum(full.values()), (full, freed))
    page.close()
    # Switched off as one does in the evening: nothing is open in the morning.
    vm.off()
    vm = boot(out, disk, ports, "crash-morning", module=wires)
    vm.program_up()
    kept = done(vm)
    sections_on(vm)
    time.sleep(45)
    check("switched off as usual: no job goes on by itself", kept and done(vm) == kept, (kept, done(vm)))
    driving = False
    vm.journal(1500)
    vm.off()


def scenario_day(a, out, ports):
    """The first half of eight hours of work, on a machine with 2 GB; the second goes on on another computer: scenario_evening."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    vm = boot(out, disk, ports, "day", module=wires, travels=True, memory=2048)
    vm.program_up()
    program_settings(vm, simulatorEnabled=False)
    vm.confirmed()
    state = {"metres": 0.0, "looks": []}
    work(vm, module, state, a.hours / 2)
    vm.sleep_into(f"{out}/asleep")
    pathlib.Path(f"{out}/day.json").write_text(json.dumps(state))
    subprocess.run(["zstd", "-q", "-T0", "-1", "--rm", disk], check=True)
    check("the first half of the day", all(n == "0" for n in state["looks"][-1]["restarts"] if n), state["looks"][-1]["restarts"])


def weaken(vm):
    """All the processors of the machine together do as much as one of this computer from now on."""
    group = "/sys/fs/cgroup/aow-weak"
    subprocess.run(["sudo", "sh", "-ec", f"echo +cpu >/sys/fs/cgroup/cgroup.subtree_control; mkdir -p {group}; echo '10000 10000' >{group}/cpu.max; "
                    f"echo {vm.proc.pid} >{group}/cgroup.procs"], check=True)


def scenario_weak(a, out, ports):
    """A cheap tablet with 2 GB: all of its processors together do as much as one of this computer, and here they
    draw the map, too. The picture may get slower then, the steering not."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    vm = boot(out, disk, ports, "weak", module=wires, memory=2048)
    vm.program_up()
    program_settings(vm, simulatorEnabled=False)
    vm.confirmed()

    def slow():
        weaken(vm)
        time.sleep(30)
    def weights():
        return vm.out_of("cd /sys/fs/cgroup; cat guidance.slice/cpu.weight user.slice/cpu.weight system.slice/cpu.weight; systemctl show -P ControlGroup agopenweb; systemctl show -P Slice aow-ask; systemctl show -P CPUWeight helper.slice").split()
    first = ["1000", "400", "100", "/guidance.slice/agopenweb.service", "helper.slice", "80"]
    with contextlib.suppress(TimeoutError):
        wait("the first right to the processor", 60, lambda: weights() == first, 2)
    check("weak machine: once the machine has started the guidance goes before the picture, and the helper comes last", weights() == first, weights())
    state = {"metres": 0.0, "looks": []}
    work(vm, module, state, 0.2, 120, slow)
    looks = state["looks"]
    held = dict(line.split() for line in pathlib.Path("/sys/fs/cgroup/aow-weak/cpu.stat").read_text().splitlines())
    check("weak machine: it was held back nearly all the time", int(held["nr_throttled"]) > int(held["nr_periods"]) * 0.7, held)
    per_second, longest = min(v["steered"][0] for v in looks) / 120, max(v["steered"][1] for v in looks)
    check(f"weak machine: steering commands as often as ever ({per_second:.0f} a second)", per_second > 95, [v["steered"] for v in looks])
    check(f"weak machine: the steering never waits for long ({longest} s)", longest < 0.5, [v["steered"] for v in looks])
    frames, gap = min(v["told"][0] for v in looks) / 120, max(v["told"][1] for v in looks)       # another page, which draws nothing
    check(f"weak machine: a page gets the position ({frames:.1f} times a second, longest wait {gap} s)", frames > 9 and gap < 1, [v["told"] for v in looks])
    kept_up(vm, state, "weak machine")
    # Agronika's first answer after a start reads all that she knows in that language. The page waits eight seconds for it, so here it is asked past it, to see how long it really takes.
    vm.sh("""cat >/run/first.py <<'E'
import json, socket, sys, time
for do, more in (("open", {}), ("find", {"text": "miert nem kormanyoz"}), ("open", {})):
    s = socket.socket(socket.AF_UNIX); s.settimeout(60); began = time.time(); s.connect("/run/aow-ask/ask.sock")
    s.sendall(json.dumps({"do": do, "lang": "hu", "state": {"app": True}, **more}).encode() + b"\\n")
    print(round(time.time() - began, 1) if s.makefile("rb").readline().startswith(b"{") else None)
E
systemctl stop aow-ask.service""")
    took = [float(n) for n in vm.out_of("python3 /run/first.py", 200).split()]
    used = int(vm.out_of("systemctl show -P MemoryPeak aow-ask.service")) >> 20
    check(f"weak machine: Agronika opens for the first time in {took[0]} s, answers a question in {took[1]} s and opens again in {took[2]} s ({used} MB)", took[0] < 5 and took[1] < 5 and took[2] < 1, took)
    check("weak machine: nothing had to be started again", all(n == "0" for n in looks[-1]["restarts"] if n), looks[-1]["restarts"])
    vm.journal(3000)
    vm.off()


def kept_up(vm, state, name):
    """The screen gets everything in time: its picture is not late, and it was never cut off for being behind."""
    early, now = state["early"], state["late"]
    check(f"{name}: the screen says at once that the tractor stands ({now[0]} s, at the beginning {early[0]} s)", 0 < now[0] < 4, (early, now))
    check(f"{name}: the map stands as soon as at the beginning ({now[1]} s, at the beginning {early[1]} s)", now[1] < early[1] + 5, (early, now))
    cut = vm.out_of("journalctl -b -u agopenweb -o cat | grep -E 'cut off|it took nothing' | tail -n 3; true", 60).strip()
    check(f"{name}: the screen was never cut off", not cut, cut)


def scenario_lost(a, out, ports):
    """The screen loses the program for a moment in the middle of the work: that switches the sections off, and the driver has to be told."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    begun, driving = time.monotonic(), True

    def drive():
        while driving:
            for s in sentences(*rows((time.monotonic() - begun) * 10 / 3.6), 10.0):
                module.send("192.168.5.255", s)
            time.sleep(0.1)
    threading.Thread(target=drive, daemon=True).start()
    vm = boot(out, disk, ports, "lost", module=wires)
    vm.program_up()
    program_settings(vm, simulatorEnabled=False)
    time.sleep(10)
    driver(vm, "field.new|Lost", 3, "field.startJob|Lost\tseeding\t\tseeding", 1)
    sections_on(vm)             # the screen first: the first page there has the control
    page = Page(ports[0])       # a phone beside the screen, which only looks
    ended = "journalctl -b -u agopenweb -o cat | grep -c 'the sections turned off: browser control ended' || true"
    # For ten seconds the work goes on without its screen; the one that comes back in time finds it still on.
    # Away for longer, everything goes off. Whichever it was, the driver has to be told, and told right.
    went_on, went_off = {"told: on": True, "told: off": False, "turned off": False, "red": False}, {"told: on": False, "told: off": True, "turned off": True, "red": True}
    for what, how, right in (("freezes for five seconds", "pkill -STOP chromium; sleep 5; pkill -CONT chromium", [went_on]),
                             ("loses its link", "ss -K 'dst 127.0.0.1 and dport = 5174'", [went_on]),
                             ("stands still for fifteen seconds", "pkill -STOP chromium; sleep 15; pkill -CONT chromium", [went_off]),
                             ("ends and is started again", "pkill -KILL -o chromium", [went_on, went_off])):   # it may come too late
        sections_on(vm)
        time.sleep(5)
        held, offs, seen, begun = int(vm.out_of(CONTROL)), int(vm.out_of(ended)), len(page.toasts), time.monotonic()
        did = vm.out_of(how + " 2>&1; true", 60)
        on = off = again = False
        for n in range(20 if len(right) == 1 else 80):
            # Only what is put before the driver now: every page also gets the program's log, with what was said before. And
            # what was turned off has to stay there until it is tapped; that the work went on is told in passing.
            on, off = (any(word in text and stays is long for text, stays in page.toasts[seen:]) for word, long in (("went on working", False), ("turned off at", True)))
            if not again and int(vm.out_of(CONTROL)) > held:
                again = round(time.monotonic() - begun, 1)
            if n in (3, 8, 19):     # what the driver sees, and for how long
                vm.shot(f"{what.split()[0]}-{n}")
            if len(right) > 1 and (on or off) and again:
                break
            time.sleep(0.5)
        time.sleep(3)
        got = {"told: on": on, "told: off": off, "turned off": int(vm.out_of(ended)) > offs, "red": sections_off(vm)}
        print(f"     the screen {what}: the control again after {again} s, the work went {'on' if got == went_on else 'off'}", flush=True)
        check(f"the screen {what}: it really lost the control, and has it again", again, held)
        check(f"the screen {what}: the work goes {' or '.join('on' if r is went_on else 'off' for r in right)}, and the driver is told so", got in right, (got, did, page.toasts[seen:]))
    page.close()
    driving = False
    vm.journal(1500)
    vm.off()


def scenario_acres(a, out, ports):
    """As much worked ground as in a long day, in three quarters of an hour: ten times as fast."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    vm = boot(out, disk, ports, "acres", module=wires, memory=2048)
    vm.program_up()
    program_settings(vm, simulatorEnabled=False)
    vm.confirmed()
    state = {"metres": 0.0, "looks": []}
    work(vm, module, state, 0.8, 120, pace=10)
    looks = state["looks"]
    kept_up(vm, state, "a day's worked ground")
    grown = [v["bytes"] for v in looks]
    check("a day's worked ground: saved all the time", all(y > x for x, y in zip(grown, grown[1:])), grown)
    first, last = (sum(v["sizes"].values()) / 120 / 1024 for v in (looks[1], looks[-1]))
    check(f"a day's worked ground: a page is not sent more and more ({first:.0f} -> {last:.0f} KB a second)", last < first * 3 + 50, [v["sizes"] for v in looks])
    vm.journal(3000)
    vm.off()


def scenario_evening(a, out, ports):
    """Goes on where scenario_day stopped: the same running machine, its files are in --day."""
    ports = tuple(p - 1000 for p in ports)      # as they were
    for name in ("asleep", "day.json", "vars.fd", "disk.img.zst"):
        shutil.move(f"{a.day}/{name}", f"{out}/{name}")
    subprocess.run(["zstd", "-q", "-d", "--sparse", "--rm", f"{out}/disk.img.zst"], check=True)
    state = json.loads(pathlib.Path(f"{out}/day.json").read_text())
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    vm = VM(out, "evening", f"{out}/disk.img", ports, module=wires, travels=True, memory=2048, asleep=f"{out}/asleep")
    wait("the machine from its file", 300, lambda: vm.qmp("query-status")["status"] != "inmigrate")
    vm.qmp("cont")
    wait("its shell", 60, lambda: "uid=0" in vm.sh("id", 5))
    work(vm, module, state, a.hours / 2)
    looks = state["looks"]
    pathlib.Path(f"{out}/looks.log").write_text("\n".join(map(json.dumps, looks)))
    n = max(2, len(looks) // 8)         # an hour of eight
    early, late = looks[n // 2:n // 2 + n], looks[-n:]      # not the first half hour: the start is still in it

    def middle(part, fn):
        return statistics.median(fn(x) for x in part if x["cpu"])
    for name, more in (("program", 120), ("screen", 150), ("page", 15)):
        x, y = (middle(p, lambda v: v[name][0]) for p in (early, late))
        check(f"{a.hours} h of work: the memory of the {name} does not grow away ({x:.0f} -> {y:.0f} MB)", y - x <= more, (x, y))
        x, y = (middle(p, lambda v: v["cpu"][name]) for p in (early, late))
        check(f"{a.hours} h of work: the {name} needs no more of the processor ({x:.1f} -> {y:.1f} %)", y <= x * 1.3 + 2, (x, y))
    for name, kind in ((2, "threads"), (3, "open files")):
        x, y = (middle(p, lambda v: v["program"][name]) for p in (early, late))
        check(f"{a.hours} h of work: no more {kind} ({x:.0f} -> {y:.0f})", y <= x + 10, (x, y))
    for what in ("told", "steered"):
        x, y = (middle(p, lambda v: v[what][0]) for p in (early, late))
        check(f"{a.hours} h of work: as many {'pictures of the map' if what == 'told' else 'steering commands'} at the end ({x:.0f} -> {y:.0f})", y >= x * 0.9 > 0, (x, y))
    grown = [v["bytes"] for v in looks]
    check(f"{a.hours} h of work: the worked ground is saved all the time", all(y > x for x, y in zip(grown, grown[1:])), grown)
    longest = max(v["steered"][1] for v in looks)
    check(f"{a.hours} h of work: the steering never waits for long ({longest} s)", longest < 1, [v["steered"][1] for v in looks])
    check(f"{a.hours} h of work: nothing had to be started again", all(n == "0" for n in looks[-1]["restarts"] if n), looks[-1]["restarts"])
    kept_up(vm, state, f"{a.hours} h of work")
    vm.program_up()
    driver(vm, "field.close", 5)
    vm.journal(3000)
    vm.off()


class Receiver:
    """A GNSS receiver on a USB cable (QEMU's FTDI adapter)."""
    name = "gps"

    def __init__(self, vm):
        self.vm, path = vm, f"{vm.out}/{self.name}.sock"
        vm.qmp("chardev-add", id=self.name, backend={"type": "socket", "data": {
            "addr": {"type": "unix", "data": {"path": path}}, "server": True, "wait": False}})
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(path)
        self.sock.setblocking(False)
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            with contextlib.suppress(BlockingIOError):
                self.sock.sendall(b"".join(sentences()))
            with contextlib.suppress(BlockingIOError):
                self.sock.recv(65536)
            time.sleep(0.1)

    def plug(self):
        for _ in range(100):
            try:
                return self.vm.qmp("device_add", driver="usb-serial", bus="xhci.0", chardev=self.name, id=self.name, **{"always-plugged": True})
            except RuntimeError as e:       # the old one is not quite gone yet
                if "in use" not in str(e) and "uplicate" not in str(e):
                    raise
                time.sleep(0.1)
        raise RuntimeError("the receiver can not be plugged")

    def pull(self):
        self.vm.qmp("device_del", id=self.name)


def program_settings(vm, **change):
    """The guidance program's own settings, changed while it does not run."""
    code = ("import json; p = '/data/agopenweb/AgOpenWeb/appsettings.json'; d = json.load(open(p)); c = json.loads(" + repr(json.dumps(change)) + "); "
            "[d.__setitem__(next((k for k in d if k.lower() == n.lower()), n), v) for n, v in c.items()]; open(p, 'w').write(json.dumps(d))")
    vm.sh("systemctl stop agopenweb")
    vm.sh(f"echo {base64.b64encode(code.encode()).decode()} | base64 -d | python3 - && systemctl start agopenweb", 60)
    vm.program_up()


def fresh_pages(log):
    """The pages that this start of the program gave out, from its log with the seconds since the start of the machine."""
    listens, pages = None, set()
    for line in log.splitlines():
        if not (at := re.match(r"\[ *([\d.]+)\]", line)):
            continue
        if listens is None and "Hosting starting" in line:
            listens = float(at[1])
        m = re.search(r"page: page (\w+) loaded ([\d.]+) s ago", line)
        if m and listens is not None and float(at[1]) - float(m[2]) > listens:
            pages.add(m[1])
    return sorted(pages)


def scenario_links(a, out, ports):
    """Everything that is on a cable or on the air goes away in the middle of the work, and has to come back by itself."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    vm = boot(out, disk, ports, "links", module=wires, pull=True)
    vm.program_up()
    program_settings(vm, simulatorEnabled=False)      # while it is on, nobody misses a receiver

    def back(name, seconds, fn, detail=None):
        begun = time.time()
        try:
            ok = wait(name, seconds, fn, 1)
        except TimeoutError:
            ok = False
        check(f"{name}" + ("" if "noticed" in name else ": back by itself"), ok, "" if ok else detail and vm.out_of(detail))
        print(f"     {name}: after {time.time() - begun:.0f} s", flush=True)
        return ok

    def told(what):
        return vm.out_of(f"journalctl -b --no-pager -o cat | grep -c '^link {what}' || true")

    # The program starts anew just as the screen has loaded it, or is about to: the screen follows at once.
    # A page from before links itself to the new program at first, and is then loaded once more: it may be another version.
    # So what counts are the pages it gave out itself: those loaded since it listens. The last ones of the program before
    # it can be younger than its process.
    def screens():
        return fresh_pages(vm.out_of("journalctl --no-pager -o short-monotonic _SYSTEMD_INVOCATION_ID=$(systemctl show -P InvocationID agopenweb) | cat"))
    for after in (0, 0.5, 1, 1.5, 2, 3):
        vm.sh("systemctl restart aow-system aow-kiosk", 60)
        wait("the service of the page", 30, lambda: vm.api("state").get("settings"), 0.1)
        time.sleep(after)
        vm.sh("systemctl restart agopenweb", 60)
        back(f"the screen after a restart of the program ({after} s)", 20, screens, "journalctl -b --no-pager -o cat | grep -a Browser | tail -n 5")
        time.sleep(12)
        check(f"the screen loads the program once ({after} s)", len(screens()) == 1, screens())
    took = [vm.screen_among_addresses() for _ in range(4)]
    vm.shot("among-addresses")
    check("the screen starts while addresses come and go", all(took), took)
    print("     the screen, while addresses come and go: after", ", ".join(f"{t:.0f} s" if t else "never" for t in took), flush=True)
    vm.sh("systemctl stop aow-kiosk; mv /usr/share/aow/ui/qr.js /run/qr.js; systemctl start aow-kiosk", 60)
    begun = time.time()

    def stays():
        """For five seconds: while the page loads itself again and again, the map never stands so long."""
        until = time.time() + 5
        while time.time() < until:
            if not vm.map_there():
                return False
            time.sleep(0.2)
        return True
    try:
        wait("the map without one of the page's files", 40, stays, 0.5)
        there = time.time() - begun
    except TimeoutError:
        there = None
    vm.shot("file-missing")
    check("a file of the page that is gone for good does not keep the map away", there, there)
    vm.sh("mv /run/qr.js /usr/share/aow/ui/qr.js; systemctl restart aow-kiosk", 60)
    wait("the whole page again", 40, vm.map_there, 0.5)

    # The receiver and the steer module, both on the cable.
    speaks = threading.Event()
    speaks.set()

    def speak():
        while True:
            if speaks.is_set():
                for s in sentences():
                    module.send("192.168.5.255", s)
            time.sleep(0.1)
    threading.Thread(target=speak, daemon=True).start()
    time.sleep(20)
    speaks.clear()
    begun = "journalctl -b --no-pager -o cat | grep '^link ' | cat; ss -uanp | cat"
    back("GPS on the cable falls silent, which is noticed", 40, lambda: told("lost: gps") == "1", begun)
    speaks.set()
    back("GPS on the cable", 30, lambda: told("back: gps") == "1", "journalctl -b --no-pager -o cat | grep '^link ' | cat")

    # The network card itself: an adapter on USB whose plug is loose, or a cable's end.
    hello = ("192.168.5.10", "192.168.5.255", 200)
    for away in (3, 60):
        vm.qmp("device_del", id="net0")
        wait("the card to be gone", 30, lambda: "192.168.5.10" not in vm.out_of("ip -4 addr"))
        time.sleep(away)
        vm.qmp("device_add", driver="e1000e", netdev="h0", id="net0", bus="port1")
        module.heard.clear()
        back(f"modules after {away} s without the network card", 60, lambda: hello in module.heard,
             "ip addr; nmcli device | cat; journalctl -b --no-pager -u NetworkManager | tail -n 30")
        back(f"GPS after {away} s without the network card", 40, lambda: told("back: gps") == told("lost: gps"),
             "journalctl -b --no-pager -o cat | grep '^link ' | cat")
        check("the page is on the cable again, too", wait("the page", 30, lambda: fetch(ports[0]) == 200))

    # The service that looks after the networks dies.
    vm.sh("systemctl kill -s KILL NetworkManager; sleep 1")
    module.heard.clear()
    back("the networks after their service died", 60, lambda: hello in module.heard and vm.api("wifi") and
         vm.out_of("systemctl is-active NetworkManager || true") == "active", "systemctl status NetworkManager --no-pager | cat")

    # A phone that shares its internet over USB.
    vm.qmp("netdev_add", type="user", id="phone", net="10.9.0.0/24", host="10.9.0.2")

    def phone(on):
        if on:
            vm.qmp("device_add", driver="usb-net", bus="xhci.0", netdev="phone", id="phone")
        else:
            vm.qmp("device_del", id="phone")

    def by_phone():
        return " via 10.9.0.2 " in vm.out_of("ip route get 1.1.1.1 2>&1 | cat")
    phone(True)
    if back("internet from a phone on USB (first time)", 60, by_phone, "ip addr; ip route; nmcli device | cat"):
        for away in (1, 45):
            phone(False)
            wait("the phone to be gone", 20, lambda: not by_phone())
            time.sleep(away)
            phone(True)
            back(f"internet from a phone on USB after {away} s", 60, by_phone, "ip addr; ip route; nmcli device | cat")
    phone(False)
    speaks.clear()

    # The receiver on a USB cable of its own.
    program_settings(vm, serialLinks=[{"use": "gps", "port": "/dev/ttyUSB0", "baud": 115200, "on": True}])
    receiver = Receiver(vm)

    def hears():
        said = vm.out_of("curl -s -m 5 -X POST -d '' 'http://127.0.0.1:5174/agio?what=com.look'")
        with contextlib.suppress(ValueError, KeyError, StopIteration):
            return next(row for row in json.loads(said)["links"] if row["use"] == "gps")["hears"]
        return False
    where = "ls -l /dev/ttyUSB* /dev/serial/by-id 2>&1; curl -s -m 5 -X POST -d '' 'http://127.0.0.1:5174/agio?what=com.look'; dmesg | tail -n 12"
    receiver.plug()
    back("GPS on USB (first time)", 40, hears, where)
    for i, away in enumerate((0, 0.3, 1, 5, 40, 0, 0)):
        receiver.pull()
        time.sleep(away)
        receiver.plug()
        time.sleep(4)           # what was heard before does not count
        back(f"GPS on USB after {away} s ({i + 1})", 40, hears, where)
    receiver.pull()

    # WiFi
    vm.sh("modprobe mac80211_hwsim radios=2 && sleep 3")
    vm.sh("nmcli connection add type wifi ifname wlan1 con-name ap autoconnect no ssid 'Test: farm' 802-11-wireless.mode ap "
          "802-11-wireless.band bg wifi-sec.key-mgmt wpa-psk wifi-sec.psk secretpass1 ipv4.method shared ipv4.addresses 10.77.0.1/24")

    def ap(up=True, password="secretpass1"):
        if up:
            vm.sh(f"nmcli connection modify ap wifi-sec.psk {password}; nft insert rule inet aow input iifname wlan1 accept; "
                  "nmcli --wait 30 connection up ap", 45)
        else:
            vm.sh("nmcli connection down ap | cat")

    def joined():
        return "10.77." in vm.out_of("ip -4 addr show wlan0 2>&1 | cat")
    ap()
    wait("the network in the list", 60, lambda: [n for n in vm.api("wifi/scan", {})["networks"] if n["ssid"] == "Test: farm"])
    r = vm.api("wifi/connect", {"ssid": "Test: farm", "password": "secretpass1", "security": "WPA2"}, 70)
    check("WiFi: connected", r == {} and wait("an address", 20, joined), r)
    log = "nmcli device | cat; journalctl -b --no-pager -u NetworkManager -u wpa_supplicant | tail -n 40"
    for away in (5, 90):
        ap(False)
        wait("WiFi to be gone", 60, lambda: not joined())
        time.sleep(away)
        ap()
        back(f"WiFi after {away} s", 100, joined, log)
    # At the edge of its reach the greeting with the password fails again and again, as if the password were wrong.
    ap(password="another-one")
    time.sleep(150)
    ap()
    back("WiFi after 150 s of failed greetings", 100, joined, log)
    vm.sh("pkill -KILL wpa_supplicant; sleep 2")
    ap()
    back("WiFi after its service died", 100, joined, log)
    vm.sh("modprobe -r mac80211_hwsim; sleep 5; modprobe mac80211_hwsim radios=2; sleep 3")
    ap()
    back("WiFi after its card was gone", 100, joined, log)
    failed = vm.out_of("systemctl --failed --no-legend --plain | grep -v aow-do@ | cat")
    check("nothing gave up meanwhile", not failed, failed)
    vm.journal(3000)
    vm.off()


# A Proemion CANlink on the network, as its driver in the task controller expects it (Byte Command Protocol): 43, length,
# command, data, XOR of all, 0D. 56 asks for the bit rate, 57 sets it (4: 250 kbit/s), 02 is a frame with a long id.
CANLINK = """
import socket, sys
def told(command, data):
    b = bytes([0x43, 1 + len(data), command]) + data
    x = 0
    for c in b:
        x ^= c
    return b + bytes([x, 0x0D])
s = socket.create_server(("127.0.0.1", 30000))
while True:
    c, _ = s.accept()
    buffer, rate = b"", 6
    print("joined", flush=True)
    try:
        while got := c.recv(4096):
            buffer += got
            while len(buffer) > 4 and len(buffer) >= buffer[1] + 4:
                pdu, buffer = buffer[:buffer[1] + 4], buffer[buffer[1] + 4:]
                if pdu != told(pdu[2], pdu[3:-2]):
                    print("wrong", pdu.hex(), flush=True)
                if pdu[2] in (0x56, 0x57):
                    rate = pdu[3] if pdu[2] == 0x57 else rate
                    print("rate", rate, flush=True)
                    c.sendall(told(pdu[2], bytes([rate, 0])))
                elif pdu[2] == 2:
                    print("frame", pdu[3:7].hex(), flush=True)
    except OSError:
        pass
"""


def wireless(vm, ask):
    """An adapter on the network, chosen by its address. Its WiFi comes only after the program: at first nobody is there."""
    def said():
        return vm.out_of("cat /run/canlink.log 2>/dev/null | sort | uniq -c | sort -rn | head -n 20")

    def link():
        vm.sh(f"echo {base64.b64encode(CANLINK.encode()).decode()} | base64 -d >/run/canlink.py; (setsid python3 /run/canlink.py >/run/canlink.log 2>&1 &)")
    program_settings(vm, isobusRuns=True, isobusAdapter="Proemion", isobusAddress="127.0.0.1")
    time.sleep(20)
    link()
    with contextlib.suppress(TimeoutError):
        wait("the adapter on the network", 60, lambda: "frame" in said())
    check("isobus: an adapter on the network that comes later is joined", "frame" in said() and "rate 4" in said() and "wrong" not in said(), (said(), ask("iso.look")))
    vm.sh("pkill -f canlink.py; rm /run/canlink.log; sleep 15")
    link()
    with contextlib.suppress(TimeoutError):
        wait("it again", 60, lambda: "frame" in said())
    check("isobus: and again after it was away", "frame" in said(), (said(), ask("iso.look")))
    before = vm.out_of("pidof AOG-TaskController || true")
    vm.sh("ip link set can0 down; sleep 1; systemctl restart aow-can@can0; sleep 8")
    check("isobus: a card beside it does not disturb it", before and before == vm.out_of("pidof AOG-TaskController || true"), (before, ask("iso.look")))
    began = time.monotonic()
    vm.sh("systemctl stop agopenweb", 60)
    took = time.monotonic() - began
    check("isobus: the task controller ends with the program", took < 12 and not vm.out_of("pidof AOG-TaskController || true"), took)
    vm.sh("pkill -f canlink.py; systemctl start agopenweb", 60)
    program_settings(vm, isobusAdapter="SocketCAN", isobusAddress="")


def isobus(vm):
    """A CAN adapter is switched on by itself, the task controller of the program speaks on it, and does so again after it was away."""
    def ask(what):
        return vm.out_of(f"curl -s -m 5 -X POST -d '' 'http://127.0.0.1:5174/agio?what={what}'")

    def cards():
        return vm.out_of("ip -d link show type can | cat")

    def ready():
        return cards().count("bitrate 250000") == 2 and cards().count("state UP") == 2
    with contextlib.suppress(TimeoutError):
        wait("the CAN cards", 30, ready)
    check("isobus: the adapter is ready, at 250 kbit/s", ready(), cards() + vm.out_of("journalctl -b -o cat -u 'aow-can@*' | cat; lspci -k | grep -i -A3 can | cat; systemctl --failed | cat"))
    check("isobus: the test page tells of it", len(vm.api("test")["can"]) == 2, vm.api("test"))

    def heard():
        """The other end of the cable: what comes within 15 s."""
        return int(vm.out_of("timeout 15 candump -L can1 >/run/candump; wc -l </run/candump", 40) or 0)
    program_settings(vm, isobusRuns=True)       # as the button "Start" leaves it
    time.sleep(5)
    n = heard()
    check("isobus: the task controller speaks on the bus", n > 3, (n, ask("iso.look")))
    # A bus without another device: nothing leaves the queue.
    check("isobus: the test page does not complain", not vm.api("test")["canSilent"], vm.out_of("tc -s qdisc show"))
    vm.sh("tc qdisc replace dev can0 root tbf rate 8bit burst 16 limit 100000")
    with contextlib.suppress(TimeoutError):
        wait("the silent bus to be seen", 30, lambda: vm.api("test")["canSilent"])
    check("isobus: the test page says that nobody answers", vm.api("test")["canSilent"], vm.out_of("tc -s qdisc show"))
    vm.sh("tc qdisc del dev can0 root")
    vm.sh("d=$(readlink -f /sys/class/net/can0/device); echo $d >/run/can; echo 1 >$d/remove; sleep 5; echo 1 >/sys/bus/pci/rescan")
    with contextlib.suppress(TimeoutError):
        wait("the CAN card again", 30, ready)
    time.sleep(12)
    n = heard()
    check("isobus: and again after the adapter was away", ready() and n > 3, (n, cards(), ask("iso.look"), vm.out_of("journalctl -b -o cat -u 'aow-can@*' | cat")))
    wireless(vm, ask)
    program_settings(vm, isobusRuns=False)
    # The cheap ones are a serial port: here the test itself is a USB-CAN analyzer, plugged into a USB socket.
    s = socket.socket(socket.AF_UNIX)
    s.connect(f"{vm.out}/adapter.sock")
    heard = bytearray()

    def listen():
        with contextlib.suppress(OSError):
            while got := s.recv(4096):
                heard.extend(got)
    threading.Thread(target=listen, daemon=True).start()
    with contextlib.suppress(TimeoutError):
        wait("the serial port", 30, lambda: vm.api("test")["canPorts"])
    found = vm.api("test")["canPorts"]
    time.sleep(5)
    check("isobus: a serial port is offered, and not touched unasked", len(found) == 1 and not found[0]["on"] and not heard and "can2" not in vm.out_of("ls /sys/class/net"),
          (found, bytes(heard[:80])))
    # The socket belongs to a CAN adapter, and now something else is in it, as the cable to the terminal of a spreader.
    vm.job("settings", {"can": found[0]["id"].partition("+")[0] + "+1a86:7523:0264" if found else ""})
    time.sleep(5)
    found = vm.api("test")["canPorts"]
    check("isobus: something else in the socket of the CAN adapter is not touched", len(found) == 1 and "+" in found[0]["id"] and not found[0]["on"] and not heard
          and "can2" not in vm.out_of("ls /sys/class/net"), (found, bytes(heard[:80])))
    vm.job("settings", {"can": found[0]["id"] if found else ""})
    with contextlib.suppress(TimeoutError):
        wait("its CAN card", 30, lambda: "can2" in vm.out_of("ls /sys/class/net") and b"\xaa\x55\x12\x05\x02" in heard)
    vm.sh("(timeout 6 candump -L can2 >/run/candump) & sleep 2")
    s.sendall(bytes.fromhex("aae28026ea1801fe55"))
    vm.sh("sleep 1; cansend can2 0CF00400#1122; sleep 4")
    said = vm.out_of("cat /run/candump")
    check("isobus: a serial adapter becomes a card, both ways", b"\xaa\x55\x12\x05\x02" in heard and bytes.fromhex("aae20004f00c112255") in heard
          and "18EA2680#01FE" in said, (said, bytes(heard[-200:]), vm.out_of("journalctl -b -o cat -u 'aow-canserial@*' | cat; ls -l /dev/serial/by-path; ip link")))
    s.shutdown(socket.SHUT_RDWR)
    s.close()
    with contextlib.suppress(TimeoutError):
        wait("the card gone", 20, lambda: "can2" not in vm.out_of("ls /sys/class/net"))
    check("isobus: pulled, its card goes too", "can2" not in vm.out_of("ls /sys/class/net"), vm.out_of("ip link"))
    vm.job("settings", {"can": ""})


def help_menu(vm, out):
    """The links of the program's help: the documentation opens in here, the others as a code for a phone."""
    def back():
        w, h, pixel = vm.pixels()
        return all(p[2] > 180 and p[0] < 100 for p in (pixel(70, 14), pixel(140, 14)))      # the blue button

    def link(y, name, menu=((92, 96), (315, 553))):
        for x, at in (*menu, (315, y)):
            vm.touch(x, at)
            time.sleep(2)
            if at == 553:
                vm.shot(name + "-menu")
        time.sleep(8)
        vm.shot(name)
    wait("the page", 90, vm.map_drawn)
    time.sleep(3)
    link(142, "help-0-no-internet")         # the cable of the modules is no way into the internet
    w, h, pixel = vm.pixels()
    check("help: without internet it is said", back() and pixel(58, 108)[0] > 180 > 100 > pixel(58, 108)[1], pixel(58, 108))
    vm.touch(106, 36)
    time.sleep(2)
    vm.sh("ip route add default via 192.168.5.2; echo nameserver 192.168.5.3 >/etc/resolv.conf")
    link(142, "help-1-documentation", ())       # the menu is still open
    w, h, pixel = vm.pixels()
    colours = len({pixel(x, y) for x in range(80, 1260, 7) for y in range(90, 780, 7)})
    check("help: the documentation opens", back() and colours > 40, (back(), colours))
    vm.touch(106, 36)
    time.sleep(2)
    check("help: and back again", not back())
    link(196, "help-2-phone", ())
    got = subprocess.run(["zbarimg", "-q", "--raw", f"{out}/{vm.name}-help-2-phone.png"], capture_output=True, text=True).stdout.strip()
    check("help: another link comes as a code for the phone", got == "https://github.com/trueAnonymous808/AgOpenWeb", got)
    vm.touch(865, 442)


def scenario_wifi(a, out, ports):
    """Routers that are not as simple as the hotspot of a phone."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    vm = boot(out, disk, ports, "wifi", can=True)
    vm.program_up()
    isobus(vm)
    help_menu(vm, out)
    check("country: chosen", vm.job("settings", {"country": "HU"})["state"] == "done")
    vm.sh("sync")
    vm.off()
    vm = boot(out, disk, ports, "wifi-2")
    vm.program_up()
    # A card whose driver comes after everything else, as a WiFi stick does and now and then a built-in one.
    vm.sh("modprobe mac80211_hwsim radios=2 && sleep 3")
    said = "iw reg get | grep -m1 ^country"
    with contextlib.suppress(TimeoutError):
        wait("the country", 30, lambda: "HU" in vm.out_of(said))
    check("country: holds for a card that comes late", "country HU" in vm.out_of(said), vm.out_of("iw reg get | cat"))

    def router(name, more, dhcp=True, password="secretpass1", first=""):
        """An access point beside NetworkManager, so that it can be as odd as a real one."""
        vm.sh("pkill -F /run/ap.pid; pkill -F /run/ap-dhcp.pid; nmcli device set wlan1 managed no; sleep 1; true")
        wait("WiFi to be gone", 60, lambda: not joined())       # or the old connection would pass for a new one
        conf = first + f'\nnetwork={{\n ssid="{name}"\n mode=2\n frequency=2437\n proto=RSN\n pairwise=CCMP\n psk="{password}"\n {more}\n}}\n'
        code = base64.b64encode(conf.encode()).decode()
        vm.sh(f"echo {code} | base64 -d >/run/ap.conf; wpa_supplicant -B -P /run/ap.pid -i wlan1 -D nl80211 -c /run/ap.conf -f /run/ap.log; "
              "ip addr replace 10.77.0.1/24 dev wlan1; nft insert rule inet aow input iifname wlan1 accept")
        if dhcp:
            vm.sh("dnsmasq --conf-file=/dev/null --port=0 --interface=wlan1 --bind-interfaces --dhcp-range=10.77.0.50,10.77.0.90,1h "
                  "--dhcp-leasefile=/run/ap.leases --pid-file=/run/ap-dhcp.pid")
        return wait(f"{name} in the list", 60, lambda: next((n for n in vm.api("wifi/scan", {})["networks"] if n["ssid"] == name), None))

    def joined():
        return "10.77." in vm.out_of("ip -4 addr show wlan0 2>&1 | cat")

    def join(net, password="secretpass1"):
        begun = time.time()
        got = vm.api("wifi/connect", {"ssid": net["ssid"], "password": password, "security": net["security"]}, 130)
        print(f"     {net['ssid']} ({net['security']}): {got} after {time.time() - begun:.0f} s", flush=True)
        return got
    log = "cat /run/ap.log | tail -n 15; journalctl -b --no-pager -o cat -u NetworkManager -u wpa_supplicant | tail -n 30"
    net = router("Plain", "key_mgmt=WPA-PSK")
    got = join(net)
    check("router with WPA2: joined", got == {} and joined(), (got, vm.out_of(log)))
    vm.api("wifi/forget", {"ssid": "Plain"})
    # A router that names a country Linux has no rules for: 3 s after the joining the kernel forgets the one we chose.
    net = router("Abroad", "key_mgmt=WPA-PSK", first="ap_vendor_elements=0706455520010d14")
    vm.sh("(for i in $(seq 120); do iw reg get | grep -m1 ^country | cut -c9-10 >>/run/countries; sleep 0.5; done) >/dev/null 2>&1 &")
    got = join(net)
    check("router from a country nobody knows: joined", got == {} and joined(), (got, vm.out_of(log)))
    time.sleep(20)
    seen = vm.out_of("uniq /run/countries").split()
    print(f"     the country meanwhile: {seen}", flush=True)
    check("router from a country nobody knows: ours was forgotten, as on a real machine", "00" in seen, vm.out_of("iw reg get | cat; dmesg | grep -i regul | tail"))
    check("router from a country nobody knows: ours holds again", seen[-1:] == ["HU"], seen)
    vm.api("wifi/forget", {"ssid": "Abroad"})
    # Many routers offer WPA2 and WPA3 together, and with some of them only the older one works.
    mixed = 'key_mgmt=WPA-PSK SAE\n ieee80211w=1\n sae_password="not-the-same"'
    net = router("Mixed", mixed)
    check("router with WPA2 and WPA3: offers both", "WPA2" in net["security"] and "WPA3" in net["security"], net)
    begun = time.time()
    got = join(net)
    check("router whose WPA3 does not work: joined all the same", got == {} and joined(), (got, vm.out_of(log)))
    check("router whose WPA3 does not work: within 20 s", time.time() - begun < 20, vm.out_of(log))
    vm.api("wifi/forget", {"ssid": "Mixed"})
    # It worked when it was joined first; since then the router was updated.
    net = router("Later", 'key_mgmt=WPA-PSK SAE\n ieee80211w=1')
    got = join(net)
    check("router with WPA2 and WPA3 that both work: joined", got == {} and joined(), (got, vm.out_of(log)))
    router("Later", mixed)
    begun = time.time()
    with contextlib.suppress(TimeoutError):
        wait("the WiFi", 150, joined, 2)
    print(f"     joined after {time.time() - begun:.0f} s", flush=True)
    check("known router whose WPA3 stopped working: joined again by itself", joined(), vm.out_of(log))
    check("known router whose WPA3 stopped working: within 45 s", time.time() - begun < 45, vm.out_of(log))
    vm.api("wifi/forget", {"ssid": "Later"})
    net = router("Wrong", "key_mgmt=WPA-PSK")
    got = join(net, "not-this-one")
    check("wrong password: said", got.get("error") == "wifi-failed", got)
    check("another router: joined", join(router("Elsewhere", "key_mgmt=WPA-PSK")) == {} and joined(), vm.out_of(log))      # stays known
    # A router that lets us in at once and is silent when asked for an address, as one was seen to do for ten minutes.
    net = router("Silent", "key_mgmt=WPA-PSK")
    got = join(net)
    ip = vm.out_of("ip -4 -o addr show wlan0 | grep -o '10[.]77[.][0-9.]*' | head -n 1")

    def noted():        # under this network: the ones before it had the same address
        kept = json.loads(vm.out_of("cat /data/system/addresses.json 2>/dev/null || echo {}"))
        return kept.get(vm.out_of("nmcli -g connection.uuid connection show Silent"), {}).get("address", "").startswith(ip + "/")
    with contextlib.suppress(TimeoutError):
        wait("the address to be noted", 40, noted)
    check("silent router: its address is remembered", got == {} and noted(), (got, ip, vm.out_of("cat /data/system/addresses.json 2>&1 || true")))
    lent = "journalctl -b --no-pager -o cat -u aow-watch | grep -a 'the router' | tail -n 5"

    def silent(more="true"):
        router("Silent", "key_mgmt=WPA-PSK", dhcp=False)
        vm.sh(more)
        begun = time.time()
        with contextlib.suppress(TimeoutError):
            wait("the WiFi", 40, lambda: "up" in vm.out_of("cat /sys/class/net/wlan0/operstate"), 0.5)
        return begun
    begun = silent()
    with contextlib.suppress(TimeoutError):
        wait("an address", 40, joined, 0.5)
    print(f"     an address after {time.time() - begun:.0f} s", flush=True)
    check("silent router: goes on with the address from last time", ip in vm.out_of("ip -4 addr show wlan0"), vm.out_of(f"{lent}; {log}"))
    mine = next((n for n in vm.api("wifi")["networks"] if n["ssid"] == "Silent"), {})
    check("silent router: the list calls that connected", mine.get("active") and mine.get("waits") is False, mine)
    with contextlib.suppress(TimeoutError):
        wait("the sign in the strip", 20, lambda: (vm.api("state")["wifi"] or {}).get("waits") is False)
    sign = vm.api("state")["wifi"]
    check("silent router: the strip shows it, too", (sign or {}).get("ssid") == "Silent" and sign["waits"] is False, sign)
    check("silent router: the router is reached", "default via 10.77.0.1 dev wlan0" in vm.out_of("ip route")
          and ":" in vm.out_of("python3 -c 'import sys; sys.path.insert(0, \"/usr/lib/aow\"); import address; print(address.who_has(\"wlan0\", \"10.77.0.1\"))'"),
          vm.out_of("ip addr show wlan0; ip route"))      # no ping: the router is this same machine, which answers itself on another way
    time.sleep(60)          # NetworkManager gives up asking after 45 s
    check("silent router: the address stays", ip in vm.out_of("ip -4 addr show wlan0"), vm.out_of(f"{lent}; {log}"))
    begun = time.time()     # from the yard to the field: this router goes, and one is there that is known as well
    try:
        router("Elsewhere", "key_mgmt=WPA-PSK")
        wait("the other WiFi", 60, lambda: joined() and "Elsewhere" in vm.out_of("nmcli -t -f DEVICE,CONNECTION device"))
    except TimeoutError as e:
        print(f"     {e}", flush=True)
    print(f"     in the other WiFi after {time.time() - begun:.0f} s", flush=True)
    check("silent router gone: another WiFi is joined by itself", joined() and "Elsewhere" in vm.out_of("nmcli -t -f DEVICE,CONNECTION device"), vm.out_of(f"{lent}; {log}"))
    silent()
    with contextlib.suppress(TimeoutError):
        wait("an address", 40, joined, 0.5)
    check("silent router: goes on with the old address once more", ip in vm.out_of("ip -4 addr show wlan0"), vm.out_of(f"{lent}; {log}"))
    vm.sh("dnsmasq --conf-file=/dev/null --port=0 --interface=wlan1 --bind-interfaces --dhcp-range=10.77.0.50,10.77.0.90,1h "
          "--dhcp-leasefile=/run/ap.leases --pid-file=/run/ap-dhcp.pid")
    check("silent router: the connection holds when the router speaks again", ip in vm.out_of("sleep 40; ip -4 addr show wlan0", 60), vm.out_of(f"{lent}; {log}"))
    begun = silent(f"ip addr add {ip}/32 dev wlan1")
    time.sleep(25)
    check("silent router: an address somebody else has now is not taken", not joined(), vm.out_of(f"{lent}; {log}"))
    vm.sh(f"ip addr del {ip}/32 dev wlan1")
    for known in "Silent", "Elsewhere":
        vm.api("wifi/forget", {"ssid": known})
    net = router("NoAddress", "key_mgmt=WPA-PSK", dhcp=False)
    body = json.dumps({"ssid": net["ssid"], "password": "secretpass1", "security": net["security"]})
    vm.sh(f"(curl -s -m 130 -H \"X-AOW-Token: $(cat /run/aow/ui-token)\" -H 'Content-Type: application/json' -d '{body}' http://localhost:5180/api/wifi/connect >/run/join) >/dev/null 2>&1 &")

    def mine():
        return next((n for n in vm.api("wifi")["networks"] if n["ssid"] == "NoAddress" and n["active"]), {})
    with contextlib.suppress(TimeoutError):
        wait("to be let in", 40, lambda: "up" in vm.out_of("cat /sys/class/net/wlan0/operstate") and mine())
    now = mine()
    check("router that gives no address: the list does not call that connected", now.get("waits") is True, now or vm.out_of(log))
    with contextlib.suppress(TimeoutError):
        wait("the answer", 120, lambda: vm.out_of("cat /run/join"))
    got = json.loads(vm.out_of("cat /run/join") or "{}")
    check("router that gives no address: said", got.get("error") == "wifi-no-address", got)
    heard = "journalctl -b --no-pager -o cat -u aow-watch | grep -a 'no address for' | tail -n 1"
    with contextlib.suppress(TimeoutError):
        wait("the line about it", 40, lambda: "asked" in vm.out_of(heard))
    line = vm.out_of(heard)
    print(f"     {line}", flush=True)
    check("router that gives no address: the log tells that it was asked again and again and did not answer",
          bool(re.search(r"asked ([2-9]|\d\d) times, answered 0 times", line)) and "not counted" not in line, line or vm.out_of("journalctl -b --no-pager -u aow-watch | tail -n 20"))
    vm.journal(3000)
    vm.off()


AIR = r"""
# Three made-up cards: ours, and a router on each of the other two. Those stand in a network of their own, where nothing of ours
# sees them. Runs before the networks do.
modprobe mac80211_hwsim radios=3
for i in $(seq 100); do [ -e /sys/class/net/wlan2 ] && break; sleep 0.1; done
ip netns add yard
for n in 1 2; do
	iw phy $(cat /sys/class/net/wlan$n/phy80211/name) set netns name yard
	[ -e /data/trial/ap$n.conf ] || continue
	ip netns exec yard wpa_supplicant -B -P /run/ap$n.pid -i wlan$n -D nl80211 -c /data/trial/ap$n.conf -f /run/ap$n.log
	ip -n yard addr replace 10.7$n.0.1/24 dev wlan$n
	for i in $(seq 50); do grep -q AP-ENABLED /run/ap$n.log && touch /run/ap$n.on && break; sleep 0.1; done
	[ ! -e /data/trial/ap$n.dhcp ] || ip netns exec yard dnsmasq --conf-file=/dev/null --port=0 --interface=wlan$n --bind-interfaces \
		--dhcp-range=10.7$n.0.50,10.7$n.0.90,1h --dhcp-leasefile=/run/ap$n.leases --pid-file=/run/ap$n-dhcp.pid
done
(until ip -4 -o addr show wlan0 2>/dev/null | grep -q ' 10[.]7[12]'; do sleep 0.3; done; cut -d ' ' -f 1 /proc/uptime >/run/joined) &
exit 0
"""


def scenario_air(a, out, ports):
    """WiFi that is there from the first moment, card and router, as on every real machine; and modules on an adapter that looks like a phone."""
    units = {"systemd.extra-unit.trial-air.service": "[Unit]\nDefaultDependencies=no\nAfter=local-fs.target systemd-udevd.service\nBefore=NetworkManager.service wpa_supplicant.service\n"
             "[Service]\nType=oneshot\nRemainAfterExit=yes\nExecStart=/bin/sh /data/trial/air.sh\n",
             "systemd.unit-dropin.multi-user.target": "[Unit]\nWants=trial-air.service\n"}
    log = "for n in 1 2; do tail -n 12 /run/ap$n.log; done 2>&1; journalctl -b --no-pager -o short-monotonic -u NetworkManager -u wpa_supplicant -u aow-watch | tail -n 60"

    def router(vm, n, name, more, dhcp=True):
        # ap_scan=2: on the air at once. Else it searches all the channels first, and is not there yet when ours are looked for.
        conf = f'ap_scan=2\nnetwork={{\n ssid="{name}"\n mode=2\n frequency=2437\n proto=RSN\n pairwise=CCMP\n psk="secretpass1"\n {more}\n}}\n'
        vm.sh(f"mkdir -p /data/trial; echo {base64.b64encode(conf.encode()).decode()} | base64 -d >/data/trial/ap{n}.conf; {'touch' if dhcp else 'rm -f'} /data/trial/ap{n}.dhcp")

    def network(vm):
        return vm.out_of("nmcli -t -f DEVICE,CONNECTION,STATE device | grep '^wlan0:' | cat")

    def again(name, vm):
        vm.sh("sync")
        vm.off()
        vm = boot(out, disk, ports, name, units=units)
        with contextlib.suppress(TimeoutError):         # the shell is there before the networks are
            wait("the networks", 30, lambda: vm.out_of("systemctl is-active NetworkManager.service || true") == "active", 0.5)
        when = vm.out_of("for u in trial-air.service=ActiveEnter NetworkManager.service=ExecMainStart; do systemctl show --value -p ${u#*=}TimestampMonotonic ${u%=*}; done").split()
        check(f"{name}: the routers are there before the networks", len(when) == 2 and 0 < int(when[0]) < int(when[1])
              and "10.71.0.1" in vm.out_of("ip -n yard -4 -o addr show 2>&1 | cat") and "on" in vm.out_of("ls /run | grep ap1.on || true"),
              (when, vm.out_of("systemctl status trial-air.service --no-pager 2>&1 | cat; cat /run/ap1.log")))
        return vm
    disk = install(out, prepare_stick(a.image, out), ports, False)
    vm = boot(out, disk, ports, "air")
    vm.program_up()

    # Modules on an adapter for a cable that says it is what a phone would be.
    wired = vm.out_of("nmcli -t -f DEVICE,CONNECTION device | sed -n 's/:modules$//p'")
    alike = "for d in /sys/class/net/*; do case $(readlink -f $d/device/driver) in *cdc_*|*rndis*) ip -4 -o addr show ${d##*/};; esac; done"

    def comes(what, seconds, address, on):
        begun = time.time()
        with contextlib.suppress(TimeoutError):
            wait(what, seconds, lambda: address in vm.out_of(on))
        print(f"     {what}: after {time.time() - begun:.0f} s", flush=True)
        check(what, address in vm.out_of(on), vm.out_of("nmcli device; journalctl -b --no-pager -o short-monotonic -u NetworkManager -u aow-watch | grep -v 'dhcp-options\\|policy' | tail -n 40"))
    vm.qmp("set_link", name="net0", up=False)
    wait("the cable to be gone", 30, lambda: "192.168.5.10" not in vm.out_of(f"ip -4 -o addr show {wired}"))
    vm.qmp("netdev_add", type="hubport", id="alone", hubid=7)
    vm.qmp("device_add", driver="usb-net", bus="xhci.0", netdev="alone", id="alone")
    comes("adapter that looks like a phone: serves the modules", 60, "192.168.5.10/24", alike)
    r = vm.job("cable")
    check("adapter that looks like a phone: the check of the cable knows it", r.get("result", {}).get("state") not in (None, "no-card"), r)
    # The same from an LTE stick that is slow to start: it has taken the address the modules' own cable needs, which comes only now.
    vm.qmp("set_link", name="net0", up=True)
    comes("stick that was slow: the modules' cable gets its address", 60, "192.168.5.10/24", f"ip -4 -o addr show {wired}")
    # And without that cable it gives internet as soon as it can.
    vm.qmp("set_link", name="net0", up=False)
    comes("adapter that looks like a phone: serves the modules again", 90, "192.168.5.10/24", alike)
    vm.qmp("netdev_add", type="user", id="late", net="10.9.0.0/24", host="10.9.0.2")
    vm.qmp("netdev_add", type="hubport", id="late-port", hubid=7, netdev="late")
    comes("stick that was slow: gives internet after all", 150, " 10.9.0.", alike)
    vm.qmp("set_link", name="net0", up=True)
    comes("stick that was slow: and the modules' cable goes on", 40, "192.168.5.10/24", f"ip -4 -o addr show {wired}")
    vm.qmp("device_del", id="alone")
    time.sleep(3)

    vm.sh(f"mkdir -p /data/trial; echo {base64.b64encode(AIR.encode()).decode()} | base64 -d >/data/trial/air.sh")
    router(vm, 1, "Yard", "key_mgmt=WPA-PSK SAE\n ieee80211w=1")
    router(vm, 2, "Phone", "key_mgmt=WPA-PSK")
    vm.sh("sh /data/trial/air.sh")
    for name in "Phone", "Yard":
        net = wait(f"{name} in the list", 60, lambda: next((n for n in vm.api("wifi/scan", {})["networks"] if n["ssid"] == name), None))     # noqa: B023
        got = vm.api("wifi/connect", {"ssid": name, "password": "secretpass1", "security": net["security"]}, 130)
        check(f"both routers: {name} joined", got == {} and name in network(vm), (got, vm.out_of(log)))
    phone = vm.out_of("nmcli -g connection.timestamp connection show Phone")
    r = vm.job("hotspot", {"on": True})
    check("own wifi: is on when it is switched off", r.get("result", {}).get("on") is True, r)

    # The router was changed meanwhile: it still says WPA3 and WPA2, and refuses the first.
    router(vm, 1, "Yard", 'key_mgmt=WPA-PSK SAE\n ieee80211w=1\n sae_password="not-the-same"')
    vm.sh("rm /data/trial/ap2.*")
    vm = again("refused", vm)
    with contextlib.suppress(TimeoutError):
        wait("the WiFi", 90, lambda: vm.out_of("cat /run/joined 2>/dev/null || true"))
    after = float(vm.out_of("cat /run/joined 2>/dev/null || echo 999")) - int(vm.out_of("systemctl show -P ExecMainStartTimestampMonotonic aow-watch")) / 1e6
    print(f"     joined {after:.1f} s after the watch was started", flush=True)
    check("at the start: a known router that refuses WPA3 is joined within 22 s", after < 22 and "Yard" in network(vm), (after, vm.out_of(log)))
    with contextlib.suppress(TimeoutError):
        wait("our own to be off", 40, lambda: json.loads(vm.out_of("cat /data/state/hotspot.json"))["on"] is False)
    check("at the start: our own WiFi does not take the card from it", json.loads(vm.out_of("cat /data/state/hotspot.json"))["on"] is False and "Yard" in network(vm), network(vm))
    kept = vm.out_of("nmcli -g connection.timestamp connection show Phone")
    check("at the start: it is still known which WiFi worked, and when", kept == phone != "0", (phone, kept))

    # The router of the yard lets everybody in and gives no address, and the phone in the cab shares its internet.
    router(vm, 1, "Yard", "key_mgmt=WPA-PSK", dhcp=False)
    router(vm, 2, "Phone", "key_mgmt=WPA-PSK")
    vm.sh("rm -f /data/system/addresses.json")
    vm = again("silent", vm)
    with contextlib.suppress(TimeoutError):
        wait("the other WiFi", 180, lambda: vm.out_of("cat /run/joined 2>/dev/null || true"))
    print(f"     an address after {vm.out_of('cat /run/joined 2>/dev/null || echo no')} s", flush=True)
    first = vm.out_of("journalctl -b --no-pager -o cat -u NetworkManager | grep -m1 -o \"starting connection '[YP][a-z]*'\" | cat")
    check("at the start: the WiFi that was used last is tried first", "Yard" in first, first or vm.out_of(log))
    check("a router without addresses is left for another WiFi we know", "Phone" in network(vm), (network(vm), vm.out_of(log)))
    time.sleep(75)
    check("and it stays there", "wlan0:Phone:connected" in network(vm), (network(vm), vm.out_of(log)))
    vm.journal(3000)
    vm.off()


def scenario_older(a, out, ports):
    """From the newest release to this build, with a farmer's things on it: all of it at once, and the guidance program alone."""
    if not a.older:
        return check("older: there is no release with our signature to start from", True)
    top = "/data/agopenweb/AgOpenWeb"

    def look(vm):
        code = base64.b64encode(LOOK_AT_FIELDS.encode()).decode()
        return json.loads(vm.out_of(f"echo {code} | base64 -d >/tmp/look.py; python3 /tmp/look.py", 60))

    def machines(vm):
        """The file of the vehicle, without what the program itself writes at every end."""
        return json.loads(vm.out_of(f"cat {top}/Vehicles/Kek.json"))

    def work(vm, *begin):
        vm.sh("systemctl stop aow-kiosk", 60)
        page = Page(ports[0], claims=True)
        time.sleep(1.5)
        for c in begin:
            page.send(c)
            time.sleep(3)
        page.send("section.manual", *["sim.speedUp"] * 30)
        time.sleep(35)
        page.send("field.close")
        time.sleep(6)
        page.close()
        vm.sh("systemctl start aow-kiosk")
        return look(vm)

    stick = prepare_stick(a.older, out)
    disk = install(out, stick, ports, False)
    vm = boot(out, disk, ports, "older")
    vm.program_up()
    vm.confirmed()
    was = vm.api("state")["version"]
    old_app = vm.out_of("readlink /proc/$(pidof AgOpenWeb.Desktop)/exe")
    vm.job("settings", {"volume": 35, "poweroff": 5, "language": "hu"})
    vm.api("wired", {"mode": "static", "address": "192.168.5.10", "prefix": 24, "gateway": "192.168.5.7"})      # the ports lead to .10
    before = work(vm, "profile.new|vehicle\tKek", "sim.stop", "sim.setCoords|52.5,10.5", "field.new|Kis tábla", "field.startJob|Kis tábla\tseeding\t\tseeding")
    vehicle = machines(vm)
    field = before["fields"].get("Kis tábla", {"coverage": 0, "files": {}})
    check("older: a field with work on it", field["coverage"] > 0 and not before["bad"], before)
    job = vm.out_of(f"ls '{top}/Fields/Kis tábla/jobs'")
    vm.sh("sync")
    vm.off()
    second = f"{out}/second.img"
    subprocess.run(["cp", "--sparse=always", disk, second], check=True)

    def still(vm, how, known=()):
        s, w, now = vm.api("state"), vm.api("wired"), look(vm)
        check(f"{how}: the fields are there, byte for byte", now["fields"].get("Kis tábla") == field and not now["bad"], (field, now))
        check(f"{how}: the settings too", (s["settings"]["volume"], s["settings"]["poweroff"], s["settings"]["language"], w["gateway"]) == (35, 5, "hu", "192.168.5.7"), (s["settings"], w))
        there = machines(vm)
        check(f"{how}: the vehicle keeps its values", all(there.get(k) == v for k, v in vehicle.items()), (vehicle, there))
        again = work(vm, "sim.stop", f"field.resumeJob|Kis tábla\t{job}", "sim.setCoords|52.5,10.5008")      # opening it puts the tractor where the field begins
        more = again["fields"].get("Kis tábla", {"coverage": 0})["coverage"]
        # Beside what was worked before: all of that is there, and the new has come to it.
        check(f"{how}: the old job is gone on with", more > field["coverage"] * 1.2 and not again["bad"] and vm.out_of(f"ls '{top}/Fields/Kis tábla/jobs'") == job,
              (field["coverage"], more, again["bad"]))
        rows = [(r["what"], r.get("name")) for r in vm.api("report")["rows"]]
        if not check(f"{how}: nothing went wrong", not {w for w, name in rows if name not in known} & {"program", "part", "memory", "disk"}, rows):
            vm.journal(3000)

    name = os.path.basename(a.image).removesuffix(".img.gz")
    where = os.path.dirname(os.path.abspath(a.image))
    system = f"{where}/{name}.aowup"
    version = name.removeprefix("agopenos-")
    vm = boot(out, disk, ports, "older-system")
    vm.program_up()
    vm.plug(make_stick(out, "system", (os.path.getsize(system) >> 20) + 200, [system]), "system")
    r = vm.job("update", {"source": "usb"}, 600)
    check("older, the whole system: installs", r["state"] == "done", r)
    vm.off()
    vm = boot(out, disk, ports, "older-system-new")
    vm.program_up()
    vm.confirmed()
    now = vm.api("state")["version"]
    check("older, the whole system: the new one runs", now["version"] == version != was["version"], (was, now))
    still(vm, "older, the whole system")
    vm.shot("older-system")
    vm.off()
    os.unlink(f"{out}/system.img")

    vm = boot(out, second, ports, "older-program")
    vm.program_up()
    vm.plug(make_stick(out, "program", (os.path.getsize(a.app) >> 20) + 100, [a.app]), "program")
    r = vm.job("update", {"source": "usb"}, 300)
    time.sleep(3)
    vm.program_up()
    new_app = vm.out_of("readlink /proc/$(pidof AgOpenWeb.Desktop)/exe")
    check("older, the program alone: runs on the released system", r["state"] == "done" and new_app != old_app and version in new_app, (r, old_app, new_app))
    wait("confirmation", 90, lambda: "trial" not in vm.out_of("cat /data/apps/state.json"))
    # Up to 26.12.27 a system says that its check of the start broke off, when an update had it begin anew.
    still(vm, "older, the program alone", ("aow-health",))
    vm.shot("older-program")
    vm.off()


# In the machine: works out an expression in the page of the kiosk's own Chromium, in ours ("5180") or in the program's inside it ("5174").
INSIDE = r"""
import base64, json, os, socket, sys, urllib.request
where, code = sys.argv[1], base64.b64decode(sys.argv[2]).decode()
page = next(p for p in json.load(urllib.request.urlopen("http://127.0.0.1:9222/json/list", timeout=10)) if p["type"] == "page")
s = socket.create_connection(("127.0.0.1", 9222), 30)
s.sendall(("GET /" + page["webSocketDebuggerUrl"].split("/", 3)[3] + " HTTP/1.1\r\nHost: 127.0.0.1:9222\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
           "Sec-WebSocket-Key: " + base64.b64encode(os.urandom(16)).decode() + "\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
f = s.makefile("rb")
while f.readline().strip():
    pass
def ask(n, method, **params):
    data = json.dumps({"id": n, "method": method, "params": params}).encode()
    s.sendall((bytes([0x81, 0x80 | len(data)]) if len(data) < 126 else b"\x81\xfe" + len(data).to_bytes(2, "big")) + bytes(4) + data)
    seen = []
    while True:
        whole = b""
        while True:
            a, b = f.read(2)
            whole += f.read(int.from_bytes(f.read({126: 2, 127: 8}[b]), "big") if b > 125 else b)
            if a & 0x80:
                break
        m = json.loads(whole)
        if m.get("id") == n:
            return m, seen
        seen.append(m)
_, seen = ask(1, "Runtime.enable")
rooms = [m["params"]["context"] for m in seen if m.get("method") == "Runtime.executionContextCreated"]
room = next((c["id"] for c in rooms if c["origin"].endswith(":" + where) and c["auxData"].get("isDefault")), None)
m = ask(2, "Runtime.evaluate", contextId=room, expression=code, awaitPromise=True, returnByValue=True)[0] if room else {"no": [c["origin"] for c in rooms]}
print("@@=>" + json.dumps(m.get("result", {}).get("result", {}).get("value") if "exceptionDetails" not in m.get("result", {"exceptionDetails": 1}) else {"broken": m}))
"""


class Inside:
    """What stands in the page on the machine's own screen. Only the trial opens this way in: the image keeps it shut."""

    def __init__(self, vm):
        self.vm = vm
        vm.sh(f"echo {base64.b64encode(INSIDE.encode()).decode()} | base64 -d >/run/inside.py")
        vm.sh("""sed -i 's/"DeveloperToolsAvailability": 2/"DeveloperToolsAvailability": 1/' /etc/chromium/policies/managed/aow.json"""
              " && sed -i 's|/usr/bin/chromium --ozone|/usr/bin/chromium --remote-debugging-port=9222 --ozone|' /usr/lib/aow/browser"
              " && grep -q remote-debugging /usr/lib/aow/browser && systemctl restart aow-kiosk", 60)
        wait("the page", 90, vm.map_there)
        wait("the way into the page", 60, lambda: self.program("typeof transport") == "object", 1)

    def look(self, code, where="5180", timeout=30):
        said = self.vm.out_of(f"python3 -B /run/inside.py {where} {base64.b64encode(code.encode()).decode()} 2>&1 | tail -n 3; true", timeout)
        return json.loads(said[said.rindex("@@=>") + 4:]) if "@@=>" in said else {"broken": said}

    def program(self, code, timeout=30):
        return self.look(code, "5174", timeout)

    def spot(self, css, says="", n=0):
        """The middle of the n-th part that is seen of what css finds and that has this text in it; it is brought into sight first."""
        at = self.look(f"""(() => {{ const e = [...document.querySelectorAll({json.dumps(css)})].filter(e => e.getClientRects().length && e.textContent.includes({json.dumps(says)}))[{n}];
            if (!e) return null; e.scrollIntoView({{ block: 'nearest' }}); const r = e.getBoundingClientRect(), z = innerWidth / 1280; return [(r.x + r.width / 2) / z, (r.y + r.height / 2) / z]; }})()""")
        return at if isinstance(at, list) else None

    def touch(self, css, says="", n=0, seconds=15):
        """Waits until it is there and stands still, then a finger on it."""
        last = []

        def still():
            last.append(self.spot(css, says, n))
            return len(last) > 1 and last[-1] and last[-1] == last[-2] and last[-1]
        try:
            at = wait(f"{css} {says}", seconds, still, 0.1)
        except TimeoutError:
            self.vm.shot("not-there")
            raise RuntimeError(f"not in the page: {css} {says!r}: " + str(self.look("document.querySelector('#aoa-panel')?.innerText.slice(0, 600)"))) from None
        self.vm.touch(*at)


def scenario_ask(a, out, ports):
    """The "?" (AgOpenAI), in an image that was built with it: by touch over the map, what the page tells it, and that nothing else needs it."""
    disk = install(out, prepare_stick(a.image, out), ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    module.silent = True
    vm = boot(out, disk, ports, "ask", module=wires)
    vm.program_up()
    vm.confirmed()

    def runs():
        return vm.out_of("systemctl is-active aow-ask.service || true")

    def titles(lang):
        r = vm.api("ask", {"do": "open", "lang": lang, "state": {"app": True}})
        return [q["ask"] for t in r.get("topics", []) for q in t["all"]]
    check("ask: its licence comes with it", "Apache License" in vm.out_of("cat /usr/share/doc/agopenai/copyright 2>&1 | head -n 5"))
    check("ask: nothing of it runs before the first question", vm.api("state")["ask"] and runs() == "inactive", runs())
    began = time.time()
    first = titles("en")
    print(f"     the first answer after {time.time() - began:.1f} s", flush=True)
    check("ask: the first question starts it", len(first) > 100 and runs() == "active", len(first))
    began = time.time()
    other = {lang: titles(lang) for lang in ("hu", "ur", "zh-Hans")}
    print(f"     three more languages in {time.time() - began:.1f} s", flush=True)
    check("ask: every question in other languages, too", all(len(t) == len(first) and t != first for t in other.values()), {k: len(t) for k, t in other.items()})
    print(f"     one language right after the other: {int(vm.out_of('systemctl show -P MemoryPeak aow-ask.service')) >> 20} MB at most", flush=True)
    # It gets by with 80 MB: no more is there for it from here on. One language after the other, as fast as somebody can choose them: behind each answer it makes what only a question needs.
    # When it is killed, the next question starts it anew, and nobody sees it: so it has to be the same process all the time.
    vm.sh("systemctl stop aow-ask.service; systemctl set-property --runtime aow-ask.service MemoryMax=80M MemorySwapMax=0")
    processes = set()
    for lang in ("en", "hu", "ur", "zh-Hans", "hu"):
        titles(lang)
        time.sleep(4)
        processes.add(vm.out_of("systemctl show -P MainPID aow-ask.service").strip())
    used = vm.out_of("cd /sys/fs/cgroup/helper.slice/aow-ask.service; cat memory.max memory.peak; journalctl -b -k -o cat | grep -c 'Killed process' || true").split()
    check(f"ask: it needs little memory ({int(used[1]) >> 20} MB at most)", used[0] == str(80 << 20) and used[2] == "0" and len(processes) == 1 and "0" not in processes, (used, processes))
    r = vm.api("ask", {"do": "tape", "lang": "hu", "state": {"app": True}, "places": [[8, -8]] * 3, "tool": {"offset": 0.1, "overlap": 0, "turns": False}})
    check("ask: joints measured with a tape tell how the implement's offset has to be", (r["answer"].get("set") or {}).get("all", [[]])[0][2:4] == [0.1, 0.14], r)
    seen = vm.out_of("systemd-analyze security --no-pager aow-ask.service | tail -n 1")
    print("    ", seen, flush=True)

    # By touch, over the map that goes on being drawn.
    vm.job("settings", {"language": "hu"})
    wait("the page", 90, vm.map_drawn)
    page = Inside(vm)
    time.sleep(5)
    MARK, QUESTION = "#st-ask", "#aoa-panel h2 + button.aoa-q"      # the first question of the list

    def panel():
        return page.look("!document.querySelector('#aoa-panel').hidden") is True

    def open_():
        page.touch(MARK)
        wait("the panel", 15, lambda: page.spot(QUESTION), 0.3)
    open_()
    time.sleep(1)
    vm.shot("ask-open")
    check("ask: the panel opens by touch", panel())
    page.touch(QUESTION)
    answer = wait("the answer", 15, lambda: page.look("document.querySelector('#aoa-panel .aoa-a')?.innerText"), 0.5)
    vm.shot("ask-answer")
    check("ask: and stays with the answer", panel() and len(answer) > 40, answer)
    page.touch(MARK)
    time.sleep(1)
    check("ask: the same button closes it", not panel())

    # What the page tells, heard in the helper's place, and what the rules make of it.
    vm.sh("systemctl stop aow-ask.socket aow-ask.service")
    off = vm.api("ask", {"do": "open", "lang": "en", "state": {}})
    check("ask: without it, it is said and the rest goes on", off.get("error") == "ask-off" and vm.api("state")["app"], off)
    vm.sh("""cat >/run/ear.py <<'E'
import os, socket
os.makedirs("/run/aow-ask", exist_ok=True)
s = socket.socket(socket.AF_UNIX); s.bind("/run/aow-ask/ask.sock"); os.chmod("/run/aow-ask/ask.sock", 0o666); s.listen()
while True:
    c = s.accept()[0]; open("/run/ear", "wb").write(c.makefile("rb").readline()); c.sendall(b'{"error": "internal"}\\n'); c.close()
E
rm -f /run/aow-ask/ask.sock; systemd-run -q --unit=ear python3 /run/ear.py""")

    def why():
        vm.sh("rm -f /run/ear")
        page.touch(MARK)
        time.sleep(2)
        page.touch(MARK)
        time.sleep(1)
        return vm.out_of("cd /usr/lib/aow && python3 -B -c 'import json; from aoa import rules; s = json.load(open(\"/run/ear\"))[\"state\"]; print(rules.steering(rules.clean(s)), json.dumps(s))'")
    time.sleep(4)
    got = why()
    check("ask: why does it not steer: no line", got.startswith("no-line "), got)
    told = json.loads(got.partition(" ")[2] or "{}")
    print("     the tractor check:", {k: told.get(k) for k in ("tune", "checks", "tuned", "held", "inches")}, flush=True)
    check("ask: the page tells what the program found out about the tractor",
          all(isinstance(told.get(k), kind) for k, kind in (("tune", bool), ("inches", bool), ("checks", str), ("tuned", str), ("held", str))), got)

    # A question in the driver's own words, and settings that change at a touch, all by finger. In the helper's place stands one that
    # writes down what it is asked, answers as the real one, and has something to set.
    vm.sh("systemctl stop ear; rm -f /run/aow-ask/ask.sock")
    vm.sh("""cat >/run/ear2.py <<'E'
import json, os, socket, sys
sys.path.insert(0, "/usr/lib/aow")
from aoa.helper import Helper
app = open("/run/aow/app-dir").read().strip() if os.path.exists("/run/aow/app-dir") else "/opt/agopenweb"
helper = Helper("/usr/share/aow/aoa", "/usr/share/aow/ui", app + "/i18n")
s = socket.socket(socket.AF_UNIX); s.bind("/run/aow-ask/ask.sock"); os.chmod("/run/aow-ask/ask.sock", 0o666); s.listen()
while True:
    c = s.accept()[0]; req = json.loads(c.makefile("rb").readline()); a = helper.ask(req)
    with open("/run/asked", "a") as f:
        f.write(json.dumps(req) + "\\n")
    if req["do"] == "answer":
        tape = {"say": "x", "tape": 4, "all": [["tool.offset", "x", 0, 0.04]]}
        a["answer"].update(lead=[["x"]], list=[["look", "x"]], set=tape if os.path.exists("/run/tape") else {"say": "x", "off": 9, "all": [["proportionalGain", "x", 50, 31]]})
    c.sendall(json.dumps(a).encode() + b"\\n"); c.close()
E
systemd-run -q --unit=ear2 python3 -B /run/ear2.py""")

    def asked(do):
        lines = [json.loads(line) for line in vm.out_of("cat /run/asked 2>/dev/null; true").splitlines()]
        return [r for r in lines if r["do"] == do]
    module.silent = False
    # It reads all the helper knows before it listens, and what is asked before that is refused. The real one's door is kept by systemd.
    wait("the one that listens", 30, lambda: vm.out_of("ss -xlH src /run/aow-ask/ask.sock"), 0.5)
    open_()
    wait("the list of questions", 30, lambda: asked("open"), 0.5)
    if page.spot("#aoa-panel .aoa-keyed"):      # with a microphone the field comes at a touch
        page.touch("#aoa-panel .aoa-keyed")
    else:
        page.touch("#aoa-panel .aoa-ask input")
    for key in "gps":                           # on the panel's own keys
        n = page.look(f"[...document.querySelectorAll('#aoa-keys button')].filter(b => b.getClientRects().length).findIndex(b => b.textContent === '{key}')")
        page.touch("#aoa-keys button", n=n)
    vm.shot("ask-typed")
    begun = time.monotonic()
    page.touch("#aoa-keys .ok")
    typed = wait("the typed question", 20, lambda: asked("find"), 0.2)
    print(f"     asked after {time.monotonic() - begun:.1f} s: {json.dumps(typed)[:300]}", flush=True)
    check("ask: what is typed is understood on the machine itself", typed[0]["text"] == "gps" and (typed[0].get("sure") or [[""]])[0][0] == "no-gps", typed)
    check("ask: how it drove goes with a question, as sums only", "sums" in typed[0].get("drive", {}) and not {"looks", "drive", "gain"} & set(typed[0]["state"])
          and isinstance(typed[0]["state"].get("tuned"), str), typed)        # tuned: what the program changed by itself, in words

    def gain():
        return (module.last.get(252) or bytes(9))[5]

    def set_it():
        page.touch(QUESTION)
        SET = "#aoa-panel .aoa-a .aoa-main:not(.aoa-no)"
        wait("the button that sets it", 15, lambda: page.spot(SET), 0.3)
        vm.shot("ask-set")
        module.last.pop(252, None)
        page.touch(SET)
        return wait("the new setting at the module", 10, lambda: gain() == 31, 0.2)
    page.touch(MARK)
    time.sleep(1)
    module.last.pop(252, None)
    open_()
    time.sleep(2)
    check("ask: nothing is set by asking", not module.last.get(252), module.last.get(252))
    check("ask: a touch of the button sets it, up to the steer module", set_it(), module.last.get(252))
    time.sleep(1)
    vm.shot("ask-was-set")
    UNDO = "#aoa-panel .aoa-main.aoa-no:not(.aoa-say)"
    page.touch(UNDO)
    check("ask: and another one puts the old value back", wait("the old setting at the module", 10, lambda: gain() == 50, 0.2), module.last.get(252))
    time.sleep(2)
    check("ask: and it can be set again", set_it(), module.last.get(252))
    page.touch(MARK)

    # The implement's offset, when the joints of the passes were measured with a tape: it goes to the implement's own file.
    # Beside it the program keeps the one before as .bak.
    def offsets():
        return vm.out_of("grep -rhoiE --include='*.json' '\"offset\": *-?[0-9.]+' /data/agopenweb/AgOpenWeb/Tools/ | sort -u").split("\n")

    def offset(value):
        try:
            return wait("the implement's offset in its file", 15, lambda: [float(line.split(":")[1]) for line in offsets() if line] == [value], 0.5)
        except TimeoutError:
            return False
    time.sleep(1)
    vm.sh("touch /run/tape")
    open_()
    page.touch(QUESTION)
    wait("the button that sets it", 15, lambda: page.spot("#aoa-panel .aoa-a .aoa-main:not(.aoa-no)"), 0.3)
    vm.shot("ask-tape")
    check("ask: the implement's offset is not changed by asking", not any("0.04" in line for line in offsets()), offsets())
    page.touch("#aoa-panel .aoa-a .aoa-main:not(.aoa-no)")
    check("ask: a touch of the button sets the implement's offset, and it is kept", offset(0.04), offsets())
    # The way back stands there only when the page has heard from the program that it was set.
    time.sleep(2)
    vm.shot("ask-tape-set")
    page.touch(UNDO)
    check("ask: the page knows that the offset was set, and puts the old one back", offset(0), offsets())
    vm.sh("rm /run/tape")
    page.touch(MARK)
    module.last.clear()
    vm.sh("systemctl stop ear2; rm -f /run/aow-ask/ask.sock; systemd-run -q --unit=ear python3 /run/ear.py")
    # The program knows a screen that had control and lets it in again, until its own next start. So the other one comes first then.
    vm.sh("systemctl stop aow-kiosk; systemctl restart agopenweb", 120)
    vm.program_up()
    check("ask: what was set is still there after a new start of the program", wait("the setting after the start", 30, lambda: gain() == 31, 0.5), module.last.get(252))
    module.silent = True
    other = Page(vm.ports[0], claims=True)
    time.sleep(3)
    vm.sh("systemctl start aow-kiosk", 60)
    wait("the page", 90, vm.map_drawn)
    time.sleep(8)
    other.send("autosteer.toggle")      # refused: there is no line
    time.sleep(3)
    got = why()
    check("ask: why does it not steer: another screen has control", got.startswith("not-operator "), got)
    check("ask: the page tells why the program refused it", '"said": "AutoSteer not available - no active track"' in got, got)
    other.close()
    vm.sh("systemctl stop ear; rm -f /run/aow-ask/ask.sock; systemctl start aow-ask.socket")

    # The names of the buttons are those of the program that runs: a new start of it is one of the helper, too.
    titles("en")
    before = vm.out_of("systemctl show -P MainPID aow-ask.service")
    vm.sh("systemctl restart agopenweb", 120)
    vm.program_up()
    again = titles("en")
    now = vm.out_of("systemctl show -P MainPID aow-ask.service")
    check("ask: it starts again with the program", again == first and now not in ("0", before), (before, now))
    failed = vm.out_of("systemctl --failed --no-legend --plain")
    check("ask: no failed service", not failed, failed)
    vm.off()


def scenario_deeds(a, out, ports):
    """What the driver tells Agronika to do, in the program itself with its simulator: each of the deeds, then by a touch and in typed words."""
    disk = install(out, prepare_stick(a.image, out), ports, False)
    vm = boot(out, disk, ports, "deeds")
    vm.program_up()
    vm.confirmed()
    vm.job("settings", {"language": "hu"})
    wait("the page", 90, vm.map_drawn)
    page = Inside(vm)
    time.sleep(5)

    def send(*commands, pause=1.5):
        for c in commands:
            page.program(f"transport.send({json.dumps(c)})")
        time.sleep(pause)

    def told(name):
        """As the program itself has it, not as Agronika says."""
        return page.program({"steer": "tick.op.autoSteer", "auto": "tick.op.sectionAuto", "hand": "tick.op.sectionManual", "turns": "tick.op.youturn", "turning": "tick.op.executing", "contour": "tick.op.contour",
                             "headland": "tick.tools.headlandOn", "day": "config.display.isDayMode", "name": "tick.activeTrackName", "off": "Math.round(tick.op.nudgeOffset * 1000)", "flags": "scene?.flags?.length ?? 0",
                             "speed": "tick.pose.speed", "step": "config.autosteer.nudgeDistance", "sim": "statusBar.simEnabled", "set": "statusBar.simSpeedKph", "scale": "pxPerM", "tilt": "pitch", "steep": "MAX_PITCH",
                             "pick": "tick.tools.autoTrack", "skip": "tick.tools.skipRows", "tram": "tick.tools.tramMode > 0", "sections": "Array.from(tick.sections || [], c => c !== 0)"}[name])

    def do(deed, cm=None):
        began = time.monotonic()
        came = page.look(f"act({json.dumps(deed)}, {{ cm: {json.dumps(cm)}, until: Date.now() + 1500 }})")
        print(f"     {deed}{f' {cm} cm' if cm else ''}: {time.monotonic() - began:.1f} s {json.dumps(came, ensure_ascii=False)}", flush=True)
        return came if isinstance(came, dict) else {"broken": came}

    def does(deed, what, before, after, cm=None, **more):
        """It was so, it is done, and now it is so; asked again nothing is sent, because it is so already."""
        was = told(what)
        came = do(deed, cm)
        now = told(what)
        check(f"deed {deed}: done, and the program has it so", came.get("done") is True and came.get("was") is False and (was, now) == (before, after)
              and all(came.get(k) == v for k, v in more.items()), (was, came, now))
        if isinstance(after, bool):
            again = do(deed, cm)
            check(f"deed {deed}: asked again, it is so already and nothing changes", again.get("done") is True and again.get("was") is True and told(what) == after, (again, told(what)))
    how = wait("how everything is, in our page", 30, lambda: page.look("now()"), 1)
    check("deeds: our page knows how everything is in the program", how.get("mine") is True and how.get("steer") is False and how.get("able") is False and isinstance(how.get("step"), int), how)
    came = do("steer-on")
    words = "Az automata kormányzás nem kapcsolható be – nincs kiválasztott vonal"
    check("deeds: without a line the steering stays off, and the program's reason comes in the driver's language",
          came.get("done") is False and came.get("why") == "failed" and came.get("said") == words and told("steer") is False, came)
    came = do("headland-on")
    check("deeds: without a headland it is said, too", came.get("done") is False and came.get("said") and told("headland") is False, came)
    check("deeds: what is not on the list is not done", do("field-delete") == {"done": False, "why": "failed"})
    late = page.look("act('night', { cm: null, until: Date.now() - 1 })")
    check("deeds: what comes too late is not done any more", late == {"done": False, "why": "late"}, late)

    # A field of 400 x 600 m with a headland, and two lines; the tractor stands at its lower edge and looks up.
    send("sim.stop", "sim.reset", "field.new|Agronika", pause=4)
    send("field.startJob|Agronika\tseeding\t\tseeding", pause=4)
    send("boundary.fromMapPoints|-200,-60;200,-60;200,540;-200,540", "headland.wholeBoundary|20", "track.aPlus|90")
    first = told("name")
    send("track.aPlus|0")
    second = told("name")
    check("deeds: the field is there, with two lines", first and second and first != second, (first, second))
    send(*["sim.speedUp"] * 14, pause=3)
    vm.shot("field")
    print("     the program's own:", {n: told(n) for n in ("steer", "auto", "hand", "turns", "contour", "headland", "day", "off", "flags", "step", "speed")}, flush=True)

    does("line-next", "name", second, first, name=first)
    does("line-before", "name", first, second, name=second)
    does("steer-on", "steer", False, True)
    log = vm.out_of("journalctl -b --no-pager -o cat -u agopenweb | grep -c '\\[AutoSteer\\] On' || true")
    check("deed steer-on: the program's own log has it once", log == "1", log)
    step = told("step")
    does("line-right", "off", 0, step * 10, cm=step)
    does("line-left", "off", step * 10, step * 10 - round(step * 2.5), cm=step / 4)
    check("deeds: our page tells how far the line is shifted", wait("the news", 5, lambda: abs(page.look("now()")["off"] - step * 0.75) <= 1, 0.3))
    came = do("line-here")
    check("deed line-here: done", came.get("done") is True, came)
    if told("auto"):
        send("section.master")
    if told("hand"):
        send("section.manual")
    does("sections-on", "auto", False, True)
    does("sections-off", "auto", True, False)
    send("section.manual")
    came = do("sections-off")
    check("deed sections-off: also when they are switched by hand", came.get("done") is True and (told("hand"), told("auto")) == (False, False), came)
    if told("turns"):
        send("youturn.toggle")
    does("turns-on", "turns", False, True)
    does("turns-off", "turns", True, False)
    lay = told("off")
    does("line-right", "off", lay, lay + step * 10, cm=step)
    for side in "left", "right":
        came = do(f"turn-{side}")
        check(f"deed turn-{side}: the tractor turns", came.get("done") is True and told("turning") is True, came)
        busy = do(f"turn-{side}")
        check(f"deed turn-{side}: not again while it turns", busy.get("done") is False, busy)
        vm.shot(f"turn-{side}")
        wait("the end of the turn", 90, lambda: told("turning") is False, 1)
        time.sleep(8)
        check(f"deed turn-{side}: and it steers on after it", told("steer") is True)
        if side == "left":      # the driver's right is the other side now, and so is the line's
            came = do("line-back")
            check("deed line-back: undone after the turn, the line lies where it was, not one more step beside it",
                  came.get("done") is True and abs(abs(told("off")) - abs(lay)) <= 1, (lay, came, told("off")))
    send(*["sim.speedDown"] * 8)        # there is enough field for the rest then
    came = do("line-next")
    check("deed line-next: that the steering went off with it is told", came.get("done") is True and came.get("stopped") is True and told("steer") is False, came)
    do("line-before")
    does("steer-on", "steer", False, True)
    does("steer-off", "steer", True, False)
    if told("contour"):
        send("contour.toggle")
    does("contour-on", "contour", False, True)
    does("contour-off", "contour", True, False)
    if told("headland"):
        send("headland.toggle")
    does("headland-on", "headland", False, True)
    does("headland-off", "headland", True, False)
    does("flag", "flags", 0, 1)
    does("flag", "flags", 1, 2)
    if not told("day"):
        send("display.toggleTheme")
    does("night", "day", True, False)
    does("day", "day", False, True)

    # One section by its number, and all of them back as they were; the rows a turn skips; the nearest line by itself; tram lines; the line where it was made.
    does("sections-on", "auto", False, True)
    many = len(told("sections"))
    came = do("section-off", many)
    check("deed section-off: the last one is off and no other", came.get("done") is True and told("sections") == [True] * (many - 1) + [False], (came, told("sections")))
    some = told("sections")
    does("sections-off", "auto", True, False)
    came = do("sections-back")
    check("deed sections-back: as they were before, one of them off", came.get("done") is True and came.get("before") is (many > 1 or None) and told("sections") == some, (some, came, told("sections")))
    came = do("section-on", many)
    check("deed section-on: and on again", came.get("done") is True and all(told("sections")), (came, told("sections")))
    came = do("section-off", many + 1)
    check("deed section-off: one that is not there is not switched, and it is said how many there are", came.get("done") is False and came.get("few") == many and all(told("sections")), came)
    do("sections-off")
    if told("skip"):
        do("skip-off")
    does("skip", "skip", 0, 2, cm=2)
    does("skip-off", "skip", 2, 0)
    for deed, what in ("pick", "pick"), ("tram", "tram"):
        if told(what):
            do(f"{deed}-off")
        does(f"{deed}-on", what, False, True)
        does(f"{deed}-off", what, True, False)
    if told("off"):
        do("line-zero")
    does("line-right", "off", 0, step * 10, cm=step)
    does("line-zero", "off", step * 10, 0)
    # The map on this screen, and the simulator. What the control box says comes along, for "What does the box say now?"
    scale = told("scale")
    came = do("zoom-in")
    check("deed zoom-in: the map is nearer", came.get("done") is True and abs(told("scale") / scale - 1.7) < 0.01, (scale, came, told("scale")))
    do("zoom-out")
    check("deed zoom-out: and as it was", abs(told("scale") / scale - 1) < 0.01, (scale, told("scale")))
    came = do("deep")
    check("deed deep: the map is tilted", came.get("done") is True and told("tilt") == told("steep") > 0, (came, told("tilt")))
    vm.shot("deep")
    does("flat", "tilt", told("steep"), 0)
    box = page.look("told.box")
    check("deeds: our page knows what the control box says", isinstance(box, dict) and set(box) == {"angle", "roll", "pwm", "load"} and isinstance(box["angle"], (int, float)), box)
    came = do("sim-stop")
    check("deed sim-stop: its tractor stands", came.get("done") is True and told("set") == 0, (came, told("set")))
    came = do("sim-go")
    check("deed sim-go: and drives off at a working speed", came.get("done") is True and told("set") == 8 == page.look("now()")["simSpeed"], (came, told("set")))
    does("sim-off", "sim", True, False)
    does("sim-on", "sim", False, True)
    send("sim.stop", *["sim.speedUp"] * 6, pause=4)     # slowly again: there is enough field for the rest then

    # By finger: the tiles say how it is, and a touch does it.
    if not told("name"):
        send("track.cycle")

    # An order right after another one, through our page: Agronika still watches whether the steering stays on, but need not be waited for.
    came = page.look("(async () => { const more = () => ({ cm: null, until: Date.now() + 1500 }), on = act('steer-on', more()); for (let n = 0; n < 100 && !now()?.steer; n++) await sleep(20);"
                     " return [await act('night', more()), await on]; })()")
    check("deeds: an order right after another one is done, too", [r.get("done") for r in came] == [True, True] and (told("steer"), told("day")) == (True, False), came)
    do("steer-off")
    do("day")
    # The program says nothing for 1.3 s, as on a machine that is out of breath: after 0.8 s its page calls the link quiet, but it is not gone.
    vm.sh("systemd-run -q --collect --unit=silence sh -c 'sleep 3; systemctl kill --kill-whom=main -s STOP agopenweb; sleep 1.3; systemctl kill --kill-whom=main -s CONT agopenweb'")
    came = page.look("(async () => { for (let n = 0; n < 500 && now(); n++) await sleep(20); const quiet = !now(), r = await act('night', { cm: null, until: Date.now() + 1500 }); return { quiet, ...r }; })()")
    check("deeds: an order in a short silence of the program waits for it and is done", came.get("quiet") is True and came.get("done") is True and told("day") is False, came)
    do("day")
    page.touch("#st-ask")
    TILE = "#aoa-panel .aoa-tile"
    wait("the tiles", 20, lambda: page.look(f"document.querySelectorAll('{TILE}').length") == 10, 0.5)      # the tenth is the simulator's
    time.sleep(1.5)
    vm.shot("tiles")
    tile = lambda n: page.look(f"(b => [b.innerText.replace(/\\s+/g, ' ').trim(), b.classList.contains('on')])(document.querySelectorAll('{TILE}')[{n}])")      # noqa: E731
    before = tile(0)
    page.touch(TILE, n=0)
    wait("the steering", 10, lambda: told("steer") is True, 0.3)
    time.sleep(1.2)
    check("tile: a touch switches the steering on, and the tile says so", before[1] is False and tile(0)[1] is True and before[0] != tile(0)[0], (before, tile(0)))
    vm.shot("tile-on")
    page.touch(TILE, n=0)
    with contextlib.suppress(TimeoutError):
        wait("the steering off", 10, lambda: told("steer") is False, 0.3)
    check("tile: and off again", told("steer") is False)
    had = told("off")
    page.touch(TILE, n=4)
    time.sleep(0.5)     # two touches on one spot within 0.4 s count as one, and nobody reads the new buttons sooner
    page.touch("#aoa-panel .aoa-sides button", n=1)
    did = wait("what was done", 15, lambda: page.look("document.querySelector('#aoa-panel .aoa-did')?.innerText"), 0.3)
    check("tile: the line goes to the right by one step, and it says so", told("off") - had == step * 10 and str(step) in did, (had, told("off"), did))
    vm.shot("line-right")

    def order(words):
        page.touch("#st-ask")
        time.sleep(1)
        page.touch("#st-ask")
        wait("the tiles", 20, lambda: page.spot(TILE), 0.5)
        page.touch("#aoa-panel .aoa-keyed" if page.spot("#aoa-panel .aoa-keyed") else "#aoa-panel .aoa-ask input")
        for key in words:
            page.touch("#aoa-keys button", n=page.look(f"[...document.querySelectorAll('#aoa-keys button')].filter(b => b.getClientRects().length).findIndex(b => b.textContent === {json.dumps(key)})"))
        vm.shot("typed")
        page.touch("#aoa-keys .ok")
        said = wait("what came of it", 15, lambda: page.look("document.querySelector('#aoa-panel .aoa-did')?.innerText"), 0.3)
        print(f"     {words}: {said!r}", flush=True)
        return said
    said = order("kormany be")          # her keys have no accents, and she does without
    check("typed: it is done at once, and told", told("steer") is True and said, said)
    said = order("kormany ki")
    check("typed: and off again", told("steer") is False and said, said)

    # Another screen has the control: nothing is done from here, and it says why.
    vm.sh("systemctl stop aow-kiosk; systemctl restart agopenweb", 120)
    vm.program_up()
    other = Page(vm.ports[0], claims=True)
    time.sleep(3)
    vm.sh("systemctl start aow-kiosk", 60)
    wait("the page", 90, vm.map_there)
    wait("how everything is, in our page", 60, lambda: isinstance(page.look("now()"), dict) and "mine" in page.look("now()"), 1)
    time.sleep(3)
    came = do("night")
    check("deeds: another screen has the control: nothing is done, and that is the reason", came == {"done": False, "why": "control"} and told("day") is True, came)
    page.touch("#st-ask")
    wait("the tiles", 20, lambda: page.look(f"document.querySelectorAll('{TILE}').length") == 10, 0.5)      # the tenth is the simulator's
    check("deeds: and the tiles can not be touched then", page.look(f"[...document.querySelectorAll('{TILE}')].every(b => b.disabled)") is True)
    vm.shot("other-screen")
    other.close()
    failed = vm.out_of("systemctl --failed --no-legend --plain")
    check("deeds: no failed service", not failed, failed)
    vm.off()


# In the machine: a text said by the helper into a file, and a file given to it to be heard, as the page does it.
SPEAK = r"""
import array, base64, json, sys, time, urllib.error, urllib.request, wave
def ask(req):
    r = urllib.request.Request("http://localhost:5180/api/ask", json.dumps(req).encode(), {"X-AOW-Token": open("/run/aow/ui-token").read().strip(), "Content-Type": "application/json"})
    begun = time.monotonic()
    try:
        a = json.load(urllib.request.urlopen(r, timeout=60))
    except urllib.error.HTTPError as e:
        a = json.load(e)
    return round(time.monotonic() - begun, 2), a
def sound(path):
    with wave.open(path) as w:
        return w.getframerate(), array.array("h", w.readframes(w.getnframes()))[::w.getnchannels()]
def put(path, rate, s):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(s.tobytes())
what, lang, path, *text = sys.argv[1:]
if what == "say":
    took, all_, at, left = [], array.array("h"), 0, 1
    text = base64.b64decode(text[0]).decode()
    while left:
        t, a = ask({"do": "say", "lang": lang, "text": text, "at": at})
        if not a.get("sound"):
            sys.exit(print(json.dumps({"error": a})))
        open(path, "wb").write(base64.b64decode(a["sound"]))
        rate, s = sound(path)
        took.append(t); all_ += s; left = a["left"]; at += 1
    put(path, rate, array.array("h", bytes(rate)) + all_ + array.array("h", bytes(2 * rate)))       # half a second of silence before it, one after it
    print(json.dumps({"took": took, "seconds": round(len(all_) / rate, 1)}))
else:
    if what == "hear":      # from its first sound on, 15 seconds at most, with 16 kHz
        rate, s = sound(path)
        begins = next((i for i, x in enumerate(s) if abs(x) > 300), 0)
        s = s[max(0, begins - rate // 2):begins + 15 * rate]
        n = int(len(s) * 16000 / rate)
        out = array.array("h", (int(s[int(i * rate / 16000)] * (1 - i * rate / 16000 % 1) + s[min(int(i * rate / 16000) + 1, len(s) - 1)] * (i * rate / 16000 % 1)) for i in range(n)))
        put("/run/heard.wav", 16000, out)
    t, a = ask({"do": "hear", "lang": lang, "sound": base64.b64encode(open("/run/heard.wav", "rb").read()).decode(), "state": {}})
    print(json.dumps({"took": t, "heard": a.get("heard"), "answer": (a.get("answer") or {}).get("id"), "error": a.get("error") or a.get("sorry"), "begins": begins / rate if what == "hear" else None}))
"""


def scenario_speak(a, out, ports):
    """The helper behind the "?" speaks and hears, from fetching what it needs up to a spoken answer to a spoken question; and the steering does not notice it."""
    disk = install(out, prepare_stick(a.image, out), ports, False)
    wires = (ports[0] + 20, ports[0] + 21)
    module = Module(wires, "192.168.5.126")
    vm = boot(out, disk, ports, "speak", module=wires)
    vm.program_up()
    program_settings(vm, simulatorEnabled=False)
    vm.confirmed()
    vm.job("settings", {"language": "hu"})

    def opened(lang="hu"):
        r = vm.api("ask", {"do": "open", "lang": lang, "state": {"app": True}})
        return r.get("aloud"), r.get("speak")
    check("speak: before anything is fetched it only writes", opened() == (False, None), opened())
    now = vm.api("speech")
    check("speak: the page offers both", now["strong"] and [now[k] and now[k]["there"] for k in ("voice", "hear")] == [False, False], now)

    def fetched(what):
        begun = time.monotonic()
        vm.api("speech", {"do": "fetch", "what": what})
        r = wait(f"the {what}", 900, lambda: (s := vm.api("speech")["state"])["state"] != "running" and s, 2)
        print(f"     {what}: {now[what]['size'] / 1e6:.0f} MB in {time.monotonic() - begun:.0f} s", flush=True)
        return check(f"speak: {'its voice' if what == 'voice' else 'what it hears with'} is fetched", r["state"] == "done" and vm.api("speech")[what]["there"], (r, vm.out_of("journalctl -b -u aow-system -o cat --no-pager | tail -n 5")))
    # The cable of the modules is no way into the internet.
    vm.sh("ip route add default via 192.168.5.2; echo nameserver 192.168.5.3 >/etc/resolv.conf")
    if not fetched("voice"):
        raise RuntimeError("no voice")
    check("speak: with its voice it reads aloud", opened() == (True, None), opened())
    # What an earlier version heard with, as large as the new one: it is not taken for it, and goes when the new one is there.
    vm.sh("truncate -s 355615679 /data/speech/parakeet-tdt-0.6b-v3-q4_0.bin")
    check("speak: what was heard with before is not taken for the better one, and that is told", (opened(), vm.api("speech")["hear"]["there"], vm.api("state")["better"]) == ((True, None), False, True), vm.api("speech"))
    if not fetched("hear"):
        raise RuntimeError("nothing to hear with")
    check("speak: and hears", opened() == (True, "here"), opened())
    check("speak: in the languages it hears well enough only", opened("sr") == (False, None), opened("sr"))
    check("speak: nothing is left over", vm.out_of("ls /data/speech; ls /data/speech/voices").split() == ["parakeet-tdt-0.6b-v3-q4_0-agronika-1.bin", "voices", "hu_HU-berta-medium"], vm.out_of("ls -lR /data/speech"))

    def put():
        vm.sh(f"echo {base64.b64encode(SPEAK.encode()).decode()} | base64 -d >/run/speak.py")
    put()

    def say(text, path="/run/said.wav"):
        return json.loads(vm.out_of(f"python3 -B /run/speak.py say hu {path} {base64.b64encode(text.encode()).decode()}", 120))

    def hear(path="/run/said.wav", what="hear"):
        """what: "again" sends what was heard last once more, and does nothing else that takes time."""
        return json.loads(vm.out_of(f"python3 -B /run/speak.py {what} hu {path}", 120))
    question = "Miért nem kormányoz?"
    said, got = say(question), hear()
    print("     said:", said, "heard:", json.dumps(got, ensure_ascii=False), flush=True)
    check("speak: it understands its own voice", "kormány" in (got["heard"] or ""), got)
    peak = int(vm.out_of("systemctl show -P MemoryPeak aow-ask.service")) >> 20
    print(f"     memory: {peak} MB at most", flush=True)
    check("speak: and stays below its limit", peak < 690, peak)

    # The tractor drives, and somebody talks to the helper all the time.
    going, began = threading.Event(), time.monotonic()
    going.set()

    def drive():
        while going.is_set():
            for s in sentences(*rows((time.monotonic() - began) * 8 / 3.6), 8.0):
                module.send("192.168.5.255", s)
            time.sleep(max(0.01, 0.1 - (time.monotonic() - began) % 0.1))
    threading.Thread(target=drive, daemon=True).start()
    long = "A kormányzás most rendben van, a jel jó, és a traktor a vonalon halad. Ha mégis elromlik valami, kérdezz nyugodtan, és elmondom, mit tehetsz."

    def steering(name, act, seconds=40):
        """How evenly the commands come while act goes on again and again; how many of a hundred times the module finds nothing new."""
        times, end = [], time.monotonic() + seconds
        module.steered.take()
        begun = time.monotonic()
        while time.monotonic() < end:
            times.append(act())
        took, old = time.monotonic() - begun, module.steered.old
        count, longest = module.steered.take()
        old = round(old / (took / 0.04) * 100, 2)
        print(f"     {name}: steering {count / took:.0f} a second, longest wait {longest} s, nothing new for the module in {old} %; {json.dumps(times, ensure_ascii=False)[:700]}", flush=True)
        return count / took, longest, old

    def quietly(name, acts=("nothing", "reading aloud", "hearing")):
        for what, act in (("nothing", lambda: time.sleep(5)), ("reading aloud", lambda: say(long)), ("hearing", lambda: [(r := hear(what="again"))["took"], r["error"]])):
            if what in acts:
                per_second, longest, old = steering(f"{name}, {what}", act)
                check(f"speak: {name}, {what}: the module always has a new command ({per_second:.0f} a second, longest wait {longest} s, nothing new in {old} %)", old < 1 and longest < 0.2, (per_second, longest, old))
    time.sleep(20)
    quietly("two processors")

    # By sound and by finger: what is played into "mouth" comes out of a microphone, and what the loudspeaker gets is recorded.
    def session(cmd, unit=None):
        run = f"systemd-run -q --collect --unit={unit} --uid=kiosk --gid=kiosk -p Environment=XDG_RUNTIME_DIR=/run/user/901 " if unit else "setpriv --reuid=kiosk --regid=kiosk --init-groups env XDG_RUNTIME_DIR=/run/user/901 "
        return vm.out_of(run + cmd, 60)
    session("pw-loopback -m '[ FL FR ]' --capture-props='media.class=Audio/Sink node.name=mouth priority.session=10' "
            "--playback-props='media.class=Audio/Source node.name=ear priority.session=9000 priority.driver=9000'", "mouth")
    time.sleep(3)

    def part(what):
        """One that fails is told, and the others go on."""
        try:
            what()
        except Exception as e:      # noqa: BLE001
            check(f"speak: {what.__name__.replace('_', ' ')}", False, f"{type(e).__name__}: {e}")
            vm.shot(f"failed-{what.__name__}")
    print(session("wpctl status | sed -n '/Audio/,/Video/p'"), flush=True)
    check("speak: the microphone of the trial is the one in use", '"ear"' in session("wpctl inspect @DEFAULT_AUDIO_SOURCE@"), session("wpctl inspect @DEFAULT_AUDIO_SOURCE@ | head -n 30"))
    say(question)
    say("Hé, Agronika! Miért nem kormányoz?", "/run/called.wav")
    say("Válts át nappali nézetre!", "/run/order.wav")
    say("Igen!", "/run/yes.wav")
    # No real microphone gives nothing at all between two words, and what listens for the name was taught with real ones: a still room, five minutes long.
    vm.sh("python3 -c 'import array, random, wave; w = wave.open(\"/run/room.wav\", \"wb\"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); "
          "s = array.array(\"h\", (random.randint(-60, 60) for _ in range(160000))); w.writeframes(s.tobytes() * 30)'", 60)
    vm.sh("chmod a+r /run/*.wav; install -d -o kiosk /run/loud")
    session("pw-play --target mouth /run/room.wav", "room")
    wait("the page", 90, vm.map_drawn)
    page = Inside(vm)
    time.sleep(10)
    MARK, MIC = "#st-ask", "#aoa-panel .aoa-mic"

    def record():
        vm.sh("systemctl stop loud 2>/dev/null; rm -f /run/loud/x.wav")
        session("pw-record -P stream.capture.sink=true --target @DEFAULT_AUDIO_SINK@ --rate 22050 --channels 1 /run/loud/x.wav", "loud")

    def answered(name, play, before=lambda: None, meanwhile=lambda: None, looks=6):
        """What the loudspeaker says after this was played."""
        record()
        begun = time.monotonic()
        before()
        session(f"pw-play --target mouth {play}")
        asked = time.monotonic() - begun
        for i in range(looks):
            time.sleep(24 / looks)
            vm.shot(f"{name}-{i}")
            meanwhile()
        vm.sh("systemctl stop loud")
        r = hear("/run/loud/x.wav")
        print(f"     {name}: about {r['begins'] - asked:.1f} s after the question the loudspeaker said:", json.dumps(r, ensure_ascii=False), flush=True)
        return r

    def by_touch():
        page.touch(MARK)
        time.sleep(2)
        vm.shot("panel")
        page.touch(MIC)
        time.sleep(1.5)
        vm.shot("listens")

    def asked_by_touch():
        r = answered("touch", "/run/said.wav", by_touch)
        check("speak: a spoken question is answered aloud", len(r["heard"] or "") > 15, r)
    part(asked_by_touch)
    page.touch(MARK)
    time.sleep(1)

    def told_by_touch():
        """An order: up to what the program has after it, and the word that it is done. Heard badly it is asked back, aloud: then "Yes", when she listens again."""
        asked, did = [], []

        def yes():
            seen = page.look("(q => [q('.aoa-shall b')?.innerText, q('.aoa-did b')?.innerText, !!q('.aoa-mic.on')])(s => document.querySelector('#aoa-panel ' + s))")
            if not asked and seen[0] and seen[2]:
                asked.append(seen[0])
                session("pw-play --target mouth /run/yes.wav")      # at once: she waits six seconds
                record()        # what comes after it is what counts
            if seen[1] and not did:
                did.append(seen[1])
        day = "config.display.isDayMode"
        if page.program(day):
            page.program("transport.send('display.toggleTheme')")
            wait("the night", 10, lambda: page.program(day) is False, 0.3)
        # What she heard and when she listened, in seconds.
        page.look("""(() => { const real = fetch, begun = performance.now(), tell = (...what) => SEEN.push([+((performance.now() - begun) / 1000).toFixed(1), ...what]); window.SEEN = [];
            window.fetch = async (to, how) => { const r = await real(to, how), sent = String(how?.body || '');
              if (sent.includes('"do":"hear"')) r.clone().json().then(a => tell('heard', a.heard ?? null, a.deed?.id ?? null, a.error ?? a.sorry ?? null, a.yes ?? null), () => {}); return r; };
            let was; setInterval(() => { const on = !!document.querySelector('#aoa-panel .aoa-mic.on'); if (on !== was) tell(was = on, 'listens'); }, 50); return 1; })()""")
        r = answered("order", "/run/order.wav", by_touch, yes, 24)
        print("     asked back:", asked, "done:", did, page.look("SEEN"), "the Yes itself:", hear("/run/yes.wav"), flush=True)
        # The whole sentence, letter by letter: what listens to the loudspeaker may leave out one of two that sound as one ("napali"), "Éjszakai nézetre váltottam" is 0.8.
        aloud = difflib.SequenceMatcher(None, "nappali nézetre váltottam", (r["heard"] or "").lower().strip(" .")).ratio()
        check("speak: a spoken order is done in the program, and told aloud", page.program(day) is True and did == ["Nappali nézetre váltottam."] and aloud > 0.93
              and all("nappali" in a for a in asked), (page.program(day), round(aloud, 2), r, asked, did))
    part(told_by_touch)
    page.touch(MARK)
    time.sleep(1)

    def by_name():
        page.touch(MARK)
        page.touch("#aoa-panel .aoa-calls")
        time.sleep(1.5)
        vm.shot("name-asked")
        page.touch("#aoa-panel .aoa-body .aoa-main:not(.aoa-no)")
        time.sleep(2)
        page.touch(MARK)
        time.sleep(3)
        vm.shot("name-waits")

    def asked_by_name():
        r = answered("name", "/run/called.wav", by_name)
        check("speak: and by its name, with the panel closed", len(r["heard"] or "") > 15, r)
    part(asked_by_name)

    def her_page():
        """System > Agronika shows what was agreed to in her panel, and switches it, too. The sign on her button tells whether the microphone is open."""
        page.look("(helper.close(), show('system'), openPane('agronika'), 1)")
        shows = lambda: page.look("[document.querySelector('#pane .switch')?.classList.contains('on'), !!document.querySelector('#st-ask .aoa-ear.on')]")      # noqa: E731
        with contextlib.suppress(TimeoutError):
            wait("her page", 15, lambda: shows() == [True, True], 0.5)
        vm.shot("her-page")
        seen = [shows()]
        for on in False, True:
            page.touch("#pane .switch")
            with contextlib.suppress(TimeoutError):
                wait("the microphone", 15, lambda: shows() == [on, on], 0.5)        # noqa: B023
            seen.append(shows())
        check("speak: her page in System shows that she listens for her name, closes the microphone and opens it again", seen == [[True, True], [False, False], [True, True]], seen)
        page.look("(show('program'), 1)")
    part(her_page)
    vm.sh("systemctl stop room 2>/dev/null; true")

    def weak_machine():
        """The same disk in a machine with 2 GB, held back as in the scenario weak. There may be too little memory for hearing: then it has to say so."""
        nonlocal vm
        vm.journal(2000)
        vm.off()
        vm = boot(out, disk, ports, "speak-weak", module=wires, memory=2048)
        vm.program_up()
        vm.confirmed()
        wait("the page", 90, vm.map_drawn)
        put()
        weaken(vm)
        time.sleep(30)
        can = opened()
        print("     2 GB:", can, vm.out_of("grep MemAvailable /proc/meminfo"), flush=True)
        check("speak: weak machine: it reads aloud", can[0], can)
        print("     weak machine:", say(question), flush=True)
        if can[1]:
            print("     weak machine:", json.dumps(hear(), ensure_ascii=False), flush=True)
        quietly("weak machine", ("nothing", "reading aloud", "hearing") if can[1] else ("nothing", "reading aloud"))
        check("speak: weak machine: nothing had to be started again", set(vm.out_of("systemctl show -P NRestarts agopenweb aow-kiosk aow-system aow-ask").split()) == {"0"},
              vm.out_of("systemctl show -P NRestarts agopenweb aow-kiosk aow-system aow-ask"))
    part(weak_machine)
    going.clear()

    for what in ("hear", "voice"):
        vm.api("speech", {"do": "remove", "what": what})
    check("speak: what was fetched goes again", opened() == (False, None) and not vm.out_of("find /data/speech -type f"), vm.out_of("ls -lR /data/speech"))
    failed = vm.out_of("systemctl --failed --no-legend --plain")
    check("speak: no failed service", not failed, failed)
    vm.journal(2000)
    vm.off()


def scenario_start(a, out, ports):
    """How long a start takes, on a disk as slow as the eMMC of a cheap tablet. Not part of the usual run."""
    stick = prepare_stick(a.image, out)
    disk = install(out, stick, ports, False)
    times = []
    for i in range(3):
        vm = VM(out, f"start{i}", disk, ports, slow=",throttling.bps-read=150000000,throttling.iops-read=6000")
        wait("the map", 200, vm.map_there, 0.2)
        seen = time.time() - vm.started
        vm.ready()
        vm.confirmed()
        page = vm.out_of("journalctl -b -u agopenweb -o short-monotonic --no-pager | grep -m1 'connected from' | tr -d '[]' | awk '{print $1}'")
        times.append(seen)
        print(f"START {i}: map after {seen:.1f} s, page connected {page} s after the kernel started", flush=True)
        if i == 1:
            print(vm.out_of("systemd-analyze time; systemd-analyze blame --no-pager | head -n 25; "
                            "systemd-analyze critical-chain --no-pager aow-kiosk.service agopenweb.service; "
                            "ls -l /usr/share/aow/efi /usr/lib/aow; find /usr/lib/python3 -name '*.pyc' | wc -l; ls /usr/lib/aow/__pycache__ /usr/lib/python3.*/__pycache__ | wc -l; "
                            "for i in 1 2 3; do python3 -c 'import subprocess as s, time; b = time.time(); s.run([\"python3\", \"/usr/lib/aow/start.py\", \"helper\", \"app-select\"]); print(\"app-select\", round(time.time() - b, 3))'; done; "
                            "cat /usr/bin/chromium; ls /etc/chromium.d; ls -lL /usr/lib/chromium/chromium", 60))
            vm.journal(5000)
        if i == 2:
            at_rest(vm)
        vm.off()
    check("start: measured", True)
    print(f"START best: {min(times):.1f} s")


def scenario_implement(a, out, ports):
    """A sprayer of eight sections on the ISOBUS, worked with on a field."""
    import implement_trial
    implement_trial.trial(sys.modules[__name__], a, out, ports)


def scenario_implementweak(a, out, ports):
    """The same on a cheap tablet: everything on the ISOBUS has to be answered in time there, too."""
    import implement_trial
    implement_trial.trial(sys.modules[__name__], a, out, ports, "implementweak", cards=False, weak=True)


def scenario_machines(a, out, ports):
    """What real implements said of themselves on the ISOBUS, each played by the imitation."""
    import implement_trial
    implement_trial.machines(sys.modules[__name__], a, out, ports)


def scenario_screen(a, out, ports):
    """The implement's own screen (virtual terminal), beside the task controller."""
    import screen_trial
    screen_trial.trial(sys.modules[__name__], a, out, ports)


def scenario_screenweak(a, out, ports):
    """The same on a cheap tablet."""
    import screen_trial
    screen_trial.trial(sys.modules[__name__], a, out, ports, "screenweak", cards=False, weak=True)


def scenario_pages(a, out, ports):
    """The pages of real machines on that screen."""
    import screen_trial
    screen_trial.pages(sys.modules[__name__], a, out, ports)


def scenario_terminal(a, out, ports):
    """A spreader's own terminal on a serial cable: found by itself, worked with on a field, pulled, and the program dies."""
    import terminal_trial
    terminal_trial.trial(sys.modules[__name__], a, out, ports)


PORTS = {"terminal": 34200, "ask": 33100, "deeds": 33900, "speak": 33600, "implement": 33200, "machines": 33300, "screen": 33400, "pages": 33500, "implementweak": 33700, "screenweak": 33800, "main": 21000, "update": 22000, "repair": 23000, "start": 24000, "remote": 25000, "together": 26000, "faults": 27000, "bios": 28000,
         "cuts": 29000, "cuts2": 29500, "links": 30000, "crash": 30500, "weak": 30700, "acres": 30800, "lost": 30900, "wifi": 30950, "air": 34000, "day": 31000, "evening": 32000, "older": 33000}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--scenario", choices=PORTS, required=True)
    p.add_argument("--image", required=True)
    p.add_argument("--app")
    p.add_argument("--key")
    p.add_argument("--older", help="the image of the newest release, for the scenario older")
    p.add_argument("--download", action="store_true", help="also update from the newest release; needs the release key")
    p.add_argument("--hours", type=float, default=8, help="of work, in the scenarios day and evening together")
    p.add_argument("--day", help="what the scenario day left, for evening")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    out = os.path.abspath(a.out)
    os.makedirs(out)
    base = PORTS[a.scenario]
    try:
        globals()["scenario_" + a.scenario](a, out, tuple(range(base, base + 5)))
    except Exception as e:      # noqa: BLE001  the results so far are worth printing
        check(f"{a.scenario} ran to its end", False, f"{type(e).__name__}: {e}")
        if VM.last and VM.last.proc.poll() is None:
            with contextlib.suppress(Exception):
                VM.last.shot("at-the-end")
            VM.last.journal(400)
    finally:
        subprocess.run(["pkill", "-f", f"{out}/(disk|second).img"])
    bad = [r for r in RESULTS if not r[1]]
    pathlib.Path(f"{out}/result.md").write_text(f"### {a.scenario}: {len(RESULTS) - len(bad)} of {len(RESULTS)} passed\n\n" + "".join(
        f"- {'✅' if ok else '❌'} {name}{'' if ok else ' — `' + detail.replace(chr(10), ' ') + '`'}\n" for name, ok, detail in RESULTS))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
