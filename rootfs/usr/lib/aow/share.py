"""Fields from one terminal to another over the same network. Runs as the program's own user.

The receiving machine shows a code of eight digits and listens for some minutes. The sending one is given
the code, looks for listeners around its own addresses and connects: TLS with a key made of the code (PSK
with fresh keys each time), so only who has seen the code can send, and nobody else can read. The salt is
new for each connection and the key slow to compute: a recorded or tricked connection does not give the
code away in the minutes it is worth something. After a few wrong tries the listener gives up.
"""
import contextlib
import hashlib
import io
import json
import os
import secrets
import selectors
import socket
import ssl
import tarfile
import time

PORT = 5181
WAIT = 300              # seconds the code is good for
TRIES = 5
SILENT = 20             # seconds without a byte: the other one is gone
WRITES = 300            # but when it has all of it, it may be busy with its storage; whether it is still there the system asks by itself
MOST_FILES = 200_000


class ShareError(Exception):
    """The text is the key of what the page says."""


def key(code, salt):
    return hashlib.scrypt(code.encode(), salt=salt.encode(), n=1 << 14, r=8, p=1, dklen=32)


def context(side):
    c = ssl.SSLContext(side)
    c.check_hostname, c.verify_mode = False, ssl.CERT_NONE     # who the other one is, the code tells
    # A key with a hint from the server is a thing of TLS 1.2.
    c.minimum_version = c.maximum_version = ssl.TLSVersion.TLSv1_2
    c.set_ciphers("ECDHE-PSK-CHACHA20-POLY1305")
    return c


# ---------------------------------------------------------------- receiving

def receive(code, into, room, listener, report, wait=WAIT):
    """Waits for the one who knows the code and puts its fields under into/Fields.
    Returns the connection, for finish()."""
    end, wrong = time.monotonic() + wait, 0
    while wrong < TRIES:
        listener.settimeout(max(0.01, end - time.monotonic()))
        try:
            raw, _ = listener.accept()
        except TimeoutError:
            raise ShareError("share-time") from None
        asked = []
        salt = secrets.token_hex(16)

        def psk(_, code=code, salt=salt, asked=asked):
            asked.append(1)
            return key(code, salt)
        raw.settimeout(SILENT / 2)
        try:
            c = context(ssl.PROTOCOL_TLS_SERVER)
            c.set_psk_server_callback(psk, salt)
            tls = c.wrap_socket(raw, server_side=True)
        except OSError:                 # ssl.SSLError is one too
            raw.close()
            wrong += len(asked)         # somebody who only knocks has not tried a code
            continue
        tls.settimeout(SILENT)
        try:
            unpack(tls, into, room, report)
        except ShareError as e:
            finish(tls, {"error": str(e)})
            raise
        except (OSError, tarfile.TarError, ValueError, KeyError, TypeError) as e:
            tls.close()
            if getattr(e, "errno", None) == 28:
                raise ShareError("disk-full") from None
            raise ShareError("share-broken") from e
        return tls
    raise ShareError("share-tries")


def unpack(tls, into, room, report):
    with tls.makefile("rb") as f:
        head = json.loads(f.readline(4096))
        files, size = int(head["files"]), int(head["size"])
        if not 0 <= files <= MOST_FILES or size < 0:
            raise ValueError("a strange head")
        if size > room:
            raise ShareError("disk-full")
        tls.sendall(b"{}\n")        # come on
        got = count = 0
        with tarfile.open(fileobj=f, mode="r|") as t:
            for m in t:
                parts = m.name.split("/")
                # Only plain files, and only inside of a field. A name can not lead anywhere else.
                if not m.isreg() or len(parts) < 2 or any(p in ("", ".", "..") or "\\" in p for p in parts) \
                        or parts[0].startswith("."):
                    raise ValueError("a strange name")
                got, count = got + m.size, count + 1
                if got > size or count > files:
                    raise ValueError("more than was said")
                to = os.path.join(into, "Fields", *parts)
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with open(to, "xb") as o:
                    src = t.extractfile(m)
                    while block := src.read(1 << 18):
                        o.write(block)
                with contextlib.suppress(OSError, OverflowError, ValueError):
                    os.utime(to, (m.mtime, m.mtime))
                report("copy", got / max(size, 1))
        if (got, count) != (size, files):
            raise ValueError("less than was said")


def finish(tls, answer):
    with contextlib.suppress(OSError):
        tls.sendall(json.dumps(answer).encode() + b"\n")
        tls.settimeout(2)
        tls.recv(1)             # until the other one has read it and closes
    tls.close()


# ---------------------------------------------------------------- sending

def around(addresses):
    """The 254 numbers around each of this machine's addresses."""
    out = []
    for a in addresses:
        net = a.rsplit(".", 1)[0]
        out += [h for n in range(1, 255) if (h := f"{net}.{n}") not in addresses and h not in out]
    return out


def listeners(hosts, port, seconds=2):
    """Which of them take a connection."""
    out = []
    with selectors.DefaultSelector() as sel:
        for h in hosts:
            s = socket.socket()
            s.setblocking(False)
            s.connect_ex((h, port))
            with contextlib.suppress(OSError, ValueError):
                sel.register(s, selectors.EVENT_WRITE, h)
                continue
            s.close()
        end = time.monotonic() + seconds
        while sel.get_map() and (left := end - time.monotonic()) > 0:
            for k, _ in sel.select(left):
                if not k.fileobj.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
                    out.append(k.data)
                sel.unregister(k.fileobj)
                k.fileobj.close()
        for k in list(sel.get_map().values()):
            k.fileobj.close()
    return out


def connect(code, hosts, port):
    c = context(ssl.PROTOCOL_TLS_CLIENT)
    c.set_psk_client_callback(lambda hint: ("aow", key(code, hint or "")))
    for _ in range(2):          # a sleeping WiFi chip can miss the first question
        found = listeners(hosts, port)
        for host in found:
            with contextlib.suppress(OSError):
                raw = socket.create_connection((host, port), timeout=SILENT / 2)
                try:
                    tls = c.wrap_socket(raw)
                    tls.settimeout(SILENT)
                    return tls
                except OSError:
                    raw.close()
                    raise
        if found:
            break               # they were asked: the code is not theirs
    raise ShareError("share-none")


def send(code, hosts, files, report, port=PORT):
    """files: [(name in the transfer, path)]. Returns what the other machine says at the end."""
    tls = connect(code, hosts, port)
    try:
        files = [(name, path, os.stat(path).st_size) for name, path in files]
        size, done = sum(f[2] for f in files), 0
        with tls.makefile("wb") as f:
            f.write(json.dumps({"files": len(files), "size": size}).encode() + b"\n")
            f.flush()
            heard(tls)
            with tarfile.open(fileobj=f, mode="w|", format=tarfile.PAX_FORMAT) as t:
                for name, path, n in files:
                    with open(path, "rb") as src:
                        data = src.read(n + 1)
                    if len(data) != n:
                        raise ShareError("share-changed")       # the program has just written into it
                    m = tarfile.TarInfo(name)
                    m.size, m.mtime = n, int(os.stat(path).st_mtime)
                    t.addfile(m, io.BytesIO(data))
                    done += n
                    report("copy", done / max(size, 1))
        tls.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for name, value in (("TCP_KEEPIDLE", 5), ("TCP_KEEPINTVL", 5), ("TCP_KEEPCNT", 4)):
            if hasattr(socket, name):
                tls.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), value)
        tls.settimeout(WRITES)
        answer = heard(tls)
        return {"added": int(answer["added"]), "kept": int(answer["kept"])}
    except FileNotFoundError as e:      # the program has just replaced it
        raise ShareError("share-changed") from e
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ShareError("share-broken") from e
    finally:
        tls.close()


def heard(tls):
    """One line of the receiving machine."""
    line = b""
    while not line.endswith(b"\n") and len(line) < 4096:
        if not (c := tls.recv(1)):
            break
        line += c
    answer = json.loads(line)
    if "error" in answer:
        raise ShareError("share-full" if answer["error"] == "disk-full" else "share-broken")
    return answer
