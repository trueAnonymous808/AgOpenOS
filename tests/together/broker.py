#!/usr/bin/env python3
"""A little MQTT 5 broker for the tests: as much of it as together/Broker.cs uses. GET /mute makes it
take everything and pass nothing on, as a public broker may do."""
import asyncio
import base64
import hashlib
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "relay"))
import relay  # noqa: E402

relay.MAX_FRAME, relay.PER_SECOND = 70 * 1024, 1024 * 1024
there, mute = {}, False


def number(data, at):
    value = shift = 0
    while True:
        value |= (data[at] & 127) << shift
        shift, at = shift + 7, at + 1
        if data[at - 1] < 128:
            return value, at


def packet(kind, body):
    size, head = len(body), bytes([kind])
    while True:
        size, low = size >> 7, size & 127
        head += bytes([low | (128 if size else 0)])
        if not size:
            return head + body


async def serve(reader, writer):
    global mute
    peer = relay.Peer(reader, writer)
    try:
        head = (await reader.readuntil(b"\r\n\r\n")).decode()
        if head.startswith("GET /mute"):
            mute = True
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        assert re.search(r"(?i)sec-websocket-protocol: mqtt\r", head)
        key = re.search(r"(?i)sec-websocket-key: (\S+)", head)[1]
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        writer.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     b"Sec-WebSocket-Protocol: mqtt\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n")
        while got := await peer.message():
            data = got[1]
            size, at = number(data, 1)
            kind, body = data[0], data[at:]
            assert size == len(body)
            if kind == 0x10:
                assert body[:7] == b"\0\4MQTT\5"
                peer.send(2, packet(0x20, bytes([0, 0, 0])))
                there[peer] = set()
            elif kind in (0x82, 0xA2):
                n = body[3] * 256 + body[4]
                topic = body[5:5 + n]
                if kind == 0x82:
                    assert body[5 + n:] == b"\4"
                    there[peer].add(topic)
                else:
                    there[peer].discard(topic)
                peer.send(2, packet(0x90 if kind == 0x82 else 0xB0, body[:2] + b"\0\0"))
            elif kind == 0x30:
                topic = body[2:2 + body[0] * 256 + body[1]]
                whole = packet(0x30, body)
                for other, topics in list(there.items()):
                    if other is not peer and topic in topics and not mute:
                        # In two parts, as a packet need not come in one message.
                        other.send(2, whole[:9])
                        other.send(2, whole[9:])
            elif kind == 0xC0:
                peer.send(2, packet(0xD0, b""))
    except (asyncio.IncompleteReadError, OSError):
        pass
    finally:
        there.pop(peer, None)
        writer.close()


async def main():
    server = await asyncio.start_server(serve, "127.0.0.1", 0, limit=16 * 1024)
    print("broker on", server.sockets[0].getsockname()[1], flush=True)
    async with server:
        await server.serve_forever()


asyncio.run(main())
