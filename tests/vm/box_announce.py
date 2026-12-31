"""The firmware of the implement box on a network cable, looked at from the other end of it: does it tell its name and address, so that the
program for the tablet finds it, and does it move with the other boards when AgOpenGPS gives them all another network?

    python3 box_announce.py <whole.bin> <a folder for what it leaves>        qemu-system-xtensa has to be in the PATH
"""
import contextlib
import pathlib
import socket
import struct
import subprocess
import sys
import threading
import time

from box_link import record, records

QUESTION = b"\x08_aowlink\x04_tcp\x05local\0"
HERE, THERE, SERIAL = 34600, 34601, 34602


def told(to, port, data, came_from=5353):
    """An Ethernet frame with this from 192.168.5.10."""
    udp = struct.pack("!4H", came_from, port, 8 + len(data), 0) + data
    head = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 255, 17, 0, socket.inet_aton("192.168.5.10"), socket.inet_aton(to))
    s = sum(struct.unpack("!10H", head))
    s = (s & 0xFFFF) + (s >> 16)
    head = head[:10] + struct.pack("!H", ~(s + (s >> 16)) & 0xFFFF) + head[12:]
    group = b"\x01\x00\x5e" + bytes([socket.inet_aton(to)[1] & 127]) + socket.inet_aton(to)[2:] if to.startswith("224.") else b"\xff" * 6
    return group + b"\x02\0\0\0\0\x01" + b"\x08\0" + head + udp


def name(data, at):
    """@returns the name there, and where it ends."""
    words, end = [], None
    while data[at]:
        if data[at] >= 0xC0:
            end = end or at + 2
            at = (data[at] & 63) << 8 | data[at + 1]
        else:
            words.append(data[at + 1:at + 1 + data[at]].decode())
            at += 1 + data[at]
    return ".".join(words), end or at + 1


def answers(frame):
    """What a frame with an answer of DNS-SD says: {(kind, name): value}."""
    if frame[12:14] != b"\x08\0" or frame[23] != 17:
        return {}
    data = frame[14 + (frame[14] & 15) * 4:]
    if data[2:4] != struct.pack("!H", 5353):
        return {}
    data = data[8:]
    _, flags, asked, *many = struct.unpack("!6H", data[:12])
    at, out = 12, {}
    if not flags & 0x8000:
        return {}
    for _ in range(asked):
        at = name(data, at)[1] + 4
    for _ in range(sum(many)):
        who, at = name(data, at)
        kind, _, _, size = struct.unpack("!HHIH", data[at:at + 10])
        at += 10
        value = data[at:at + size]
        out[kind, who] = (name(data, at)[0] if kind == 12 else (struct.unpack("!H", value[4:6])[0], name(data, at + 6)[0]) if kind == 33
                          else socket.inet_ntoa(value) if kind == 1 else value)
        at += size
    return out


class Box:
    def __init__(self, flash, out):
        self.wire = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.wire.bind(("127.0.0.1", HERE))
        self.wire.settimeout(0.5)
        with (out / "announce.qemu.log").open("ab") as said:
            self.it = subprocess.Popen(
                ["qemu-system-xtensa", "-machine", "esp32s3", "-display", "none", "-monitor", "none", "-drive", f"file={flash},if=mtd,format=raw",
                 "-chardev", f"file,id=said,path={out / 'announce.log'},append=on", "-serial", "chardev:said", "-serial", f"tcp:127.0.0.1:{SERIAL},server=on,wait=on",
                 "-nic", f"socket,model=open_eth,udp=127.0.0.1:{HERE},localaddr=127.0.0.1:{THERE}"], stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT)
        for _ in range(50):
            with contextlib.suppress(OSError):
                self.serial = socket.create_connection(("127.0.0.1", SERIAL))
                break
            time.sleep(0.2)
        threading.Thread(target=self.board, daemon=True).start()

    def board(self):
        """It is the first board, and has 8 outputs. The rest of what comes from it does not matter here."""
        buffer = bytearray()
        with contextlib.suppress(OSError):
            while got := self.serial.recv(65536):
                buffer += got
                if any(what == "n" for what, *_ in records(buffer)):
                    self.serial.sendall(record("n", 1))

    def ask(self, seconds, wanted=None):
        """Asks who is there until somebody answers, or until his address is the wanted one."""
        found, end = {}, time.monotonic() + seconds
        while time.monotonic() < end:
            self.wire.sendto(told("224.0.0.251", 5353, struct.pack("!6H", 0, 0, 1, 0, 0, 0) + QUESTION + struct.pack("!2H", 12, 1)), ("127.0.0.1", THERE))
            until = time.monotonic() + 1
            while time.monotonic() < until:
                with contextlib.suppress(TimeoutError):
                    found.update(answers(self.wire.recv(65536)))
            here = [v for (kind, _), v in found.items() if kind == 1]
            if here and (wanted is None or wanted in here) and any(kind == 33 for kind, _ in found):
                break
        return found

    def ended(self):
        self.it.kill()
        self.it.wait()
        self.serial.close()
        self.wire.close()


def main(image, out):
    out, wrong = pathlib.Path(out), []
    flash = out / "announce.bin"
    flash.write_bytes(pathlib.Path(image).read_bytes().ljust(16 << 20, b"\xff"))

    def check(what, right, seen):
        print("ok  " if right else "BAD ", what, "" if right else seen, flush=True)
        wrong.extend([] if right else [what])

    box = Box(flash, out)
    found = box.ask(40)
    service = "Implement box._aowlink._tcp.local"
    check("it says that it is there", service in [v for (kind, _), v in found.items() if kind == 12], found)
    check("and behind which door its screen is", found.get((33, service)) == (2323, "implement-box.local"), found)
    check("and which version of the link it speaks", found.get((16, service)) == b"\x03v=1", found)
    check("its address is the one that stands on the board", found.get((1, "implement-box.local")) == "192.168.5.140", found)
    # As AgIO does it: to all, and with the sum that it never works out anew
    box.wire.sendto(told("255.255.255.255", 8888, bytes([0x80, 0x81, 0x7F, 0xC9, 5, 0xC9, 0xC9, 192, 168, 7, 0x47])), ("127.0.0.1", THERE))
    found = box.ask(20, "192.168.7.140")
    check("told so by AgIO, it moves to another network", found.get((1, "implement-box.local")) == "192.168.7.140", found)
    box.ended()
    box = Box(flash, out)
    found = box.ask(40)
    check("and is still there after its power was cut", found.get((1, "implement-box.local")) == "192.168.7.140", found)
    box.ended()
    print((out / "announce.log").read_text("utf-8", "replace")[-3000:] if wrong else "all right")
    return len(wrong)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
