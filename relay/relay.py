#!/usr/bin/env python3
"""The relay for machines that work together (docs/TOGETHER.md), for a server of your own.

Passes binary WebSocket messages on to the others in the same room. It keeps nothing, writes no
addresses into a log and can not read what it passes on. Python 3.11 or newer, nothing else.

  relay.py [--host 127.0.0.1] [--port 5190]

The terminals reach it at ws://host:port, or better at wss:// behind a web server with a certificate.
"""
import argparse
import asyncio
import base64
import hashlib
import re
import struct
import time

MAX_FRAME = 64 * 1024
IN_ROOM = 4                     # a pair, and what is left of a link that broke
ROOMS = 20_000
PER_SECOND, BURST = 128 * 1024, 4 * 1024 * 1024         # bytes of each connection
COUNT_PER_SECOND, COUNT_BURST = 20, 400                 # messages
SILENT = 90                     # seconds; the terminals say "ping" every 25
rooms = {}


class Peer:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.bytes, self.count, self.at = BURST, COUNT_BURST, time.monotonic()

    def send(self, kind, data):
        if self.writer.transport.get_write_buffer_size() > 1024 * 1024:     # does not take what it is sent
            self.writer.transport.abort()
            return
        head = bytes([0x80 | kind]) + (bytes([len(data)]) if len(data) < 126 else b"\x7e" + struct.pack(">H", len(data))
                                       if len(data) < 65536 else b"\x7f" + struct.pack(">Q", len(data)))
        self.writer.write(head + data)

    def allowed(self, size):
        now = time.monotonic()
        self.bytes = min(BURST, self.bytes + (now - self.at) * PER_SECOND) - size
        self.count = min(COUNT_BURST, self.count + (now - self.at) * COUNT_PER_SECOND) - 1
        self.at = now
        return self.bytes >= 0 and self.count >= 0

    async def message(self):
        """(1 text or 2 binary, data), or None when it is over."""
        whole, kind = b"", 0
        while True:
            a, b = await self.reader.readexactly(2)
            op, size = a & 15, b & 127
            if not b & 128 or a & 0x70:
                return None
            if size == 126:
                size = struct.unpack(">H", await self.reader.readexactly(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", await self.reader.readexactly(8))[0]
            if len(whole) + size > MAX_FRAME or op > 7 and size > 125:
                return None
            mask = await self.reader.readexactly(4)
            data = await self.reader.readexactly(size)
            data = (int.from_bytes(data, "little") ^ int.from_bytes((mask * (size // 4 + 1))[:size], "little")).to_bytes(size, "little")
            if op == 8:
                return None
            if op == 9:
                self.send(10, data)
            if op > 7:
                if not self.allowed(0):
                    return None
                continue
            kind = op or kind
            whole += data
            if not self.allowed(size):
                return None
            if a & 128:
                return kind, whole


def tell(room):
    for p in room:
        p.send(1, b"peers %d" % len(room))


async def serve(reader, writer):
    peer = Peer(reader, writer)
    room = name = None
    try:
        head = (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)).decode("latin-1")
        fields = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in head.split("\r\n")[1:])}
        m = re.match(r"GET /v1/([0-9a-f]{32}) HTTP/1\.1\r\n", head)
        key = fields.get("sec-websocket-key", "")
        if not m or fields.get("upgrade", "").lower() != "websocket" or len(key) != 24:
            writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        name = m[1]
        if len(rooms.get(name, ())) >= IN_ROOM or name not in rooms and len(rooms) >= ROOMS:
            writer.write(b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        writer.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n")
        room = rooms.setdefault(name, set())
        room.add(peer)
        tell(room)
        while got := await asyncio.wait_for(peer.message(), SILENT):
            kind, data = got
            if kind == 2:
                for other in list(room):
                    if other is not peer:
                        other.send(2, data)
            elif data == b"ping":
                peer.send(1, b"pong")
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, OSError):
        pass
    finally:
        if room is not None:
            room.discard(peer)
            tell(room)
            if not room and rooms.get(name) is room:
                del rooms[name]
        writer.close()


async def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=5190)
    a = a.parse_args()
    server = await asyncio.start_server(serve, a.host, a.port, limit=16 * 1024)
    print("relay on", *server.sockets[0].getsockname()[:2], flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
