"""In the guest: joins the box in its imitated processor (implement-box/firmware/main/imitated.cpp says how) to the CAN card.

It writes down what the relays do, and takes orders, in the same files as the program for Linux.

    python3 box_link.py <host> <port> <CAN card> <dir> [<which board of a box it is> [<its outputs>]]
"""
import contextlib
import json
import os
import pathlib
import select
import socket
import struct
import sys
import time

EXTENDED = 0x80000000
WIRES = {"fine": 0, "loose": 1, "short": 2, "stuck": 3}


def record(what, number, data=b""):
    r = b"\xa5" + what.encode() + struct.pack("<IB", number, len(data)) + data.ljust(8, b"\0")
    return r + bytes([sum(r) & 255])


def records(buffer):
    """Takes the whole ones out of the buffer."""
    while len(buffer) >= 16:
        if buffer[0] != 0xA5 or sum(buffer[:15]) & 255 != buffer[15] or buffer[6] > 8:
            del buffer[0]           # a piece was lost while the box began anew
            continue
        number, size = struct.unpack_from("<IB", buffer, 2)
        got = chr(buffer[1]), number, bytes(buffer[7:7 + size])
        del buffer[:16]
        yield got


class Card:
    """It comes back after it was down."""

    def __init__(self, name):
        self.name, self.s = name, None

    def up(self):
        if not self.s:
            with contextlib.suppress(OSError):
                if int(pathlib.Path(f"/sys/class/net/{self.name}/flags").read_text(), 16) & 1:
                    s = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
                    s.bind((self.name,))
                    s.setblocking(False)
                    self.s = s
        return self.s is not None

    def lost(self):
        self.s.close()
        self.s = None


def main(host, port, card, place, number=1, outputs=8):
    number, outputs, place = int(number), int(outputs), pathlib.Path(place)
    with contextlib.suppress(FileExistsError):
        os.mkfifo(place / "orders")
    orders = os.open(place / "orders", os.O_RDWR | os.O_NONBLOCK)
    log = (place / "log").open("a")

    def write(what, **more):
        log.write(json.dumps({"t": round(time.monotonic(), 3), "what": what, **more}) + "\n")
        log.flush()

    box = socket.create_connection((host, int(port)))
    box.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    card, buffer, new, was = Card(card), bytearray(), None, None
    while True:
        up = card.up()
        if up != was:
            box.sendall(record("b", up))
            was = up
        ready = select.select([box, orders, *([card.s] if up else [])], [], [], 0.2)[0]
        if box in ready:
            got = box.recv(65536)
            if not got:
                return
            buffer += got
            for what, value, data in records(buffer):
                if what == "c" and card.s:
                    try:
                        card.s.send(struct.pack("=IB3x8s", value | EXTENDED, len(data), data))
                    except BlockingIOError:
                        print("a frame was lost", flush=True)
                    except OSError:
                        card.lost()
                elif what == "r":
                    write("relays", on="".join("01"[value >> i & 1] for i in range(outputs)))
                elif what == "n":
                    box.sendall(record("n", number | (256 if outputs == 16 else 0)))
                    if number > 1:
                        write("power on", board=number)
                elif what == "p":
                    new = {"ready": bool(value), "places": []}, data[0]
                    box.sendall(record("b", up))        # it has forgotten that
                elif what == "s" and new:
                    new[0]["places"].append([struct.unpack("<i", struct.pack("<I", value))[0], struct.unpack("<i", data)[0]])
                if new and len(new[0]["places"]) == new[1]:
                    write("power on", **new[0])
                    new = None
        if orders in ready:
            for line in os.read(orders, 4096).decode().splitlines():
                what, value = line.split()
                if what in WIRES:
                    box.sendall(record("f", int(value) - 1 | WIRES[what] << 8))
                else:
                    box.sendall(record({"contact": "o", "broken": "x"}[what], int(value)))
        if card.s and card.s in ready:
            try:
                while True:
                    frame, size, data = struct.unpack("=IB3x8s", card.s.recv(16))
                    if frame & EXTENDED:
                        box.sendall(record("c", frame & 0x1FFFFFFF, data[:size]))
            except BlockingIOError:
                pass
            except OSError:
                card.lost()


if __name__ == "__main__":
    main(*sys.argv[1:])
