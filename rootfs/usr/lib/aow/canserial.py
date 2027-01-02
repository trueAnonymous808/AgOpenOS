"""A CAN adapter that is only a serial port, as a CAN card (aow-canserial@.service).

Such a port looks like that of a GPS receiver or a module, so the person says which one it is (setting "can"). Two kinds are
known: the text protocol "slcan", which answers when asked for its version, and the binary one of the USB-CAN analyzers with
a CH340 (Seeed, Waveshare USB-CAN-A and their copies), which never answers. The bus runs at the ISOBUS' 250 kbit/s.
"""
import contextlib
import fcntl
import glob
import os
import select
import signal
import socket
import struct
import subprocess
import sys
import termios
import time

from common import load_settings, same_serial, serial_id

EXTENDED, REMOTE, FAULT = 0x80000000, 0x40000000, 0x20000000
FRAME = struct.Struct("=IB3x8s")
LIMIT = 4096        # bytes that wait for a slow port; what is older than that nobody wants any more


class Analyzer:
    """AA, C0 + 20 (long id) + 10 (remote) + length, the id from its low end, the data, 55."""
    def __init__(self):
        words = bytes([0x12, 5, 2] + [0] * 8 + [0, 1, 0, 0, 0, 0])     # 250 kbit/s, long ids, no filter, normal
        self.start = b"\xaa\x55" + words + bytes([sum(words) & 255])

    @staticmethod
    def write(can_id, data):
        long = can_id & EXTENDED
        kind = 0xC0 | (0x20 if long else 0) | (0x10 if can_id & REMOTE else 0) | len(data)
        body = b"" if can_id & REMOTE else data
        return bytes([0xAA, kind]) + (can_id & 0x1FFFFFFF).to_bytes(4, "little")[:4 if long else 2] + body + b"\x55"

    @staticmethod
    def read(buffer):
        """Takes the whole frames out of the buffer."""
        frames = []
        while True:
            at = buffer.find(b"\xaa")
            del buffer[:at if at >= 0 else len(buffer)]
            if len(buffer) < 2:
                return frames
            kind = buffer[1]
            size, ids = kind & 15, 4 if kind & 0x20 else 2
            body = 0 if kind & 0x10 else size
            end = 2 + ids + body
            if kind >> 6 != 3 or size > 8 or len(buffer) > end and buffer[end] != 0x55:
                del buffer[0]       # not the beginning of a frame
                continue
            if len(buffer) <= end:
                return frames
            can_id = int.from_bytes(buffer[2:2 + ids], "little") & 0x1FFFFFFF
            frames.append((can_id | (EXTENDED if ids == 4 else 0) | (REMOTE if kind & 0x10 else 0), bytes(buffer[2 + ids:end]) or bytes(size)))
            del buffer[:end + 1]


class Text:
    start = b"\r\rC\rS5\rO\r"

    @staticmethod
    def write(can_id, data):
        long, remote = can_id & EXTENDED, can_id & REMOTE
        kind = ("R" if long else "r") if remote else ("T" if long else "t")
        return f"{kind}{can_id & 0x1FFFFFFF:0{8 if long else 3}X}{len(data)}{'' if remote else data.hex().upper()}\r".encode()

    @staticmethod
    def read(buffer):
        frames = []
        while (at := buffer.find(b"\r")) >= 0:
            line = bytes(buffer[:at]).lstrip(b"\x07\n").decode("ascii", "replace")
            del buffer[:at + 1]
            with contextlib.suppress(ValueError, IndexError):
                if line[:1] not in ("t", "T", "r", "R"):
                    continue
                ids, remote = 8 if line[0] in "TR" else 3, line[0] in "rR"
                size, can_id = int(line[1 + ids]), int(line[1:1 + ids], 16)
                data = bytes(size) if remote else bytes.fromhex(line[2 + ids:2 + ids + 2 * size])
                if size <= 8 and len(data) == size:
                    frames.append((can_id | (EXTENDED if ids == 8 else 0) | (REMOTE if remote else 0), data))
        if len(buffer) > LIMIT:
            buffer.clear()
        return frames


def speed(port, baud):
    raw = [0, 0, termios.CS8 | termios.CREAD | termios.CLOCAL, 0, baud, baud, [b"\0"] * 32]
    raw[6][termios.VMIN], raw[6][termios.VTIME] = 1, 0
    termios.tcsetattr(port, termios.TCSANOW, raw)
    termios.tcflush(port, termios.TCIOFLUSH)


def find_kind(port):
    for baud in (termios.B115200, termios.B1000000):
        speed(port, baud)
        os.write(port, b"\r\rC\rV\r")
        until, heard = time.monotonic() + 0.7, b""
        while (left := until - time.monotonic()) > 0 and select.select([port], [], [], left)[0]:
            heard += os.read(port, 256)
        if any(len(x) >= 3 and x[:1] == b"V" and x[1:].isalnum() for x in heard.replace(b"\x07", b"\r").split(b"\r")):
            return Text()
    speed(port, termios.B2000000)
    return Analyzer()


def carry(port, kind, bus):
    """From one to the other until the adapter is pulled."""
    came, waits = bytearray(), bytearray(kind.start)
    while True:
        ready, free, _ = select.select([port, bus], [port] if waits else [], [])
        if port in ready:
            got = os.read(port, 4096)
            if not got:
                return
            came += got
            for can_id, data in kind.read(came):
                with contextlib.suppress(OSError):      # nobody listens, or the queue is full
                    bus.send(FRAME.pack(can_id, len(data), data.ljust(8, b"\0")))
        if bus in ready:
            can_id, size, data = FRAME.unpack(bus.recv(16))
            if not can_id & FAULT and len(waits) < LIMIT:
                waits += kind.write(can_id, data[:size])
        if port in free and waits:
            with contextlib.suppress(BlockingIOError):
                del waits[:os.write(port, waits)]


def port_id(name):
    for link in sorted(glob.glob("/dev/serial/by-path/*")):
        if os.path.basename(os.path.realpath(link)) == name:
            return serial_id(link, name)
    return ""


def holders(path):
    """The processes that have it open."""
    found = set()
    for link in glob.glob("/proc/[0-9]*/fd/*"):
        with contextlib.suppress(OSError):
            if os.readlink(link) == path:
                found.add(link.split("/")[2])
    return found - {str(os.getpid())}


@contextlib.contextmanager
def only_ours(path):
    """The guidance program looks for an implement's terminal on every cable that it may open: it asks there in one protocol after the other, each at a
    speed of its own, and that would go out on the bus and set the adapter to a wrong speed. It may not open this one any more, and what it has begun
    ends within seconds. One that was set to this very port by hand never lets go of it: that is not waited for longer."""
    mode = os.stat(path).st_mode & 0o777
    os.chmod(path, 0o600)
    try:
        until = time.monotonic() + 10
        while holders(path) and time.monotonic() < until:
            time.sleep(0.2)
        yield
    finally:
        with contextlib.suppress(OSError):      # pulled
            os.chmod(path, mode)


def main():
    name, card = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
    if not card:
        if not same_serial(load_settings()["can"], port_id(name)):
            return
        card = next(f"can{n}" for n in range(100) if not os.path.exists(f"/sys/class/net/can{n}"))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())        # so that the card goes too
    path = name if name.startswith("/") else f"/dev/{name}"
    with only_ours(path):
        serve(name, path, card)


def serve(name, path, card):
    port = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    fcntl.ioctl(port, termios.TIOCEXCL)
    kind = find_kind(port)
    subprocess.run(["ip", "link", "add", "dev", card, "type", "vcan"], check=True)      # aow-can@.service switches it on
    try:
        subprocess.run(["ip", "link", "set", card, "up"], check=True)
        with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
            bus.bind((card,))
            print(f"{name} is {card}, protocol: {type(kind).__name__}", flush=True)
            with contextlib.suppress(OSError):          # pulled
                carry(port, kind, bus)
    finally:
        subprocess.run(["ip", "link", "delete", card], check=False)
