"""Asks a browser over its debugger for the value of an expression in the program's page: PORT ADDRESS EXPRESSION(base64).

On the screen that page stands in a frame of the system's own page. Prints {"value": ..., "frame": [x, y], "wide": n}: where the
frame begins, and how wide the whole page is, so that a place in the program becomes one on the screen.
"""
import base64
import json
import os
import socket
import sys
import urllib.request


class Talk:
    """With one target of the browser (a WebSocket)."""

    def __init__(self, port, url):
        self.number = 0
        self.sock = socket.create_connection(("127.0.0.1", port), 10)
        self.sock.sendall(f"GET /devtools/{url.split('/devtools/')[1]} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                          f"Connection: Upgrade\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self.file = self.sock.makefile("rb")
        answer = self.file.readline()
        if b" 101 " not in answer:
            raise ConnectionError(answer + self.file.read(500))
        while self.file.readline().strip():
            pass

    def call(self, method, **params):
        self.number += 1
        text = json.dumps({"id": self.number, "method": method, "params": params}).encode()
        self.sock.sendall(b"\x81\xfe" + len(text).to_bytes(2, "big") + bytes(4) + text)
        while True:
            size = self.file.read(2)[1]
            if size > 125:
                size = int.from_bytes(self.file.read({126: 2, 127: 8}[size]), "big")
            got = json.loads(self.file.read(size))
            if got.get("id") == self.number:
                return got["result"]

    def value(self, expression, **where):
        return self.call("Runtime.evaluate", expression=expression, returnByValue=True, **where).get("result", {}).get("value")


def frames(tree):
    return [tree["frame"], *(f for child in tree.get("childFrames", []) for f in frames(child))]


def main():
    port, address, expression = int(sys.argv[1]), sys.argv[2], base64.b64decode(sys.argv[3]).decode()
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as r:
        targets = json.load(r)
    top = Talk(port, next(t for t in targets if t["type"] == "page")["webSocketDebuggerUrl"])
    x, y, wide = top.value("(() => { const f = [...document.querySelectorAll('iframe')].find(f => f.src.startsWith(" + json.dumps(address) + ")), "
                           "r = f ? f.getBoundingClientRect() : { x: 0, y: 0 }; return [r.x, r.y, innerWidth]; })()")
    inside = next((f for f in frames(top.call("Page.getFrameTree")["frameTree"]) if f["url"].startswith(address)), None)
    if inside:
        value = top.value(expression, contextId=top.call("Page.createIsolatedWorld", frameId=inside["id"])["executionContextId"])
    else:       # the browser gave the frame a process of its own
        value = Talk(port, next(t for t in targets if t["url"].startswith(address))["webSocketDebuggerUrl"]).value(expression)
    print(json.dumps({"value": value, "frame": [x, y], "wide": wide}))


if __name__ == "__main__":
    main()
