"""The address the router gave last, for when it does not answer.

Some routers let a machine into the WiFi at once and then take from half a minute up to many minutes to hand out an
address. A phone is not held up by that: it goes on with the address it had there. So does this machine. Before that it
asks around (ARP): the very same router has to answer, and nobody else may have the address. The router is
asked all the while, and what it gives in the end takes the place of what was lent.

At the start this runs by itself for a minute (aow-address.service), later as a part of watch.py.
"""
import fcntl
import glob
import os
import re
import socket
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, RUN, read_json, write_json

NET = "/sys/class/net"
KEEP = f"{DATA}/system/addresses.json"
MOST, DAYS = 20, 14
WAIT, AGAIN, LOOK = 4, 15, 30       # seconds: for the router; to the next try; between looks whether it answered


def out(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout


def own(card):
    """The IPv4 address of a card, or nothing. Asks the kernel and starts no program."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            return socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", card.encode()[:15]))[20:24])
        except OSError:
            return ""


def who_has(card, ip, tries=3, wait=0.5):
    """The hardware address that answers for ip. Asked without an address of our own, so that nobody notes a wrong one."""
    with open(f"{NET}/{card}/address", encoding="ascii") as f:
        mine = bytes.fromhex(f.read().strip().replace(":", ""))
    want = socket.inet_aton(ip)
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0806)) as s:
        s.bind((card, 0x0806))
        for _ in range(tries):
            s.send(b"\xff" * 6 + mine + b"\x08\x06" + struct.pack("!HHBBH", 1, 0x0800, 6, 4, 1) + mine + bytes(4) + bytes(6) + want)
            end = time.monotonic() + wait
            while (left := end - time.monotonic()) > 0:
                s.settimeout(left)
                try:
                    p = s.recv(128)
                except TimeoutError:
                    break
                if len(p) >= 42 and p[20:22] in (b"\x00\x01", b"\x00\x02") and p[28:32] == want and p[22:28] != mine:
                    return p[22:28].hex(":")
    return ""


def about(card):
    """What NetworkManager knows: {"con", "address", "gateway", "dns", "given"}. given: it came from the router."""
    got = {"con": "", "address": "", "gateway": "", "dns": [], "given": False}
    for ln in out("nmcli", "-t", "-e", "no", "-f", "GENERAL.CON-UUID,IP4,DHCP4", "device", "show", card).splitlines():
        key, _, value = ln.partition(":")
        if key == "GENERAL.CON-UUID":
            got["con"] = value
        elif key == "IP4.GATEWAY":
            got["gateway"] = value
        elif key.startswith("IP4.DNS"):
            got["dns"].append(value)
        elif m := re.fullmatch(r"ip_address = (\S+)", value) if key.startswith("DHCP4.OPTION") else None:
            got["given"] = m[1]
        elif key.startswith("IP4.ADDRESS"):
            got.setdefault("all", []).append(value)
    mine = [a for a in got.pop("all", []) if not got["given"] or a.startswith(got["given"] + "/")]
    got["address"] = mine[0] if mine else ""
    return got


class Address:
    def __init__(self, notes=True):
        self.notes = notes
        self.since, self.next, self.noted = {}, {}, {}

    def step(self, now):
        for card in (os.path.basename(os.path.dirname(p)) for p in glob.glob(f"{NET}/*/wireless")):
            try:
                with open(f"{NET}/{card}/operstate", encoding="ascii") as f:
                    up = f.read().strip() == "up"
            except OSError:
                up = False
            lent = f"{RUN}/lent-{card}.json"
            if not up:          # what was lent went with the connection
                for d in (self.since, self.next, self.noted):
                    d.pop(card, None)
                if os.path.exists(lent):
                    os.unlink(lent)
                continue
            waits = now - self.since.setdefault(card, now)
            if os.path.exists(lent):
                if now >= self.next.setdefault(card, now + LOOK):
                    self.next[card] = now + LOOK
                    if own(card):
                        self.give_back(card, lent)
                    else:       # another network was joined, faster than we look
                        os.unlink(lent)
                        self.next[card] = now
            elif have := own(card):
                if self.notes and self.noted.get(card) != have:
                    self.noted[card] = have
                    self.note(card)
            elif waits >= WAIT and now >= self.next.get(card, now):
                self.next[card] = now + AGAIN
                if self.lend(card, lent):
                    self.next[card] = now + LOOK

    def note(self, card):
        new = about(card)
        if not (new["con"] and new["given"] and new["address"] and new["gateway"]):
            return      # our own WiFi, or an address typed in
        router = who_has(card, new["gateway"])
        if not router:
            return
        kept = read_json(KEEP, {})
        con, old = new["con"], kept.get(new["con"])
        new = {"address": new["address"], "gateway": new["gateway"], "dns": new["dns"][:3], "router": router, "at": int(time.time())}
        if isinstance(old, dict) and {**old, "at": 0} == {**new, "at": 0} and 0 <= new["at"] - old.get("at", 0) < 43200:
            return      # nothing new: the disk is left alone
        kept[con] = new
        newest = sorted(((k, v) for k, v in kept.items() if isinstance(v, dict)), key=lambda e: e[1].get("at", 0))[-MOST:]
        write_json(KEEP, dict(newest), 0o600)

    def lend(self, card, lent):
        con = about(card)["con"]
        last = read_json(KEEP, {}).get(con)
        if not con or not isinstance(last, dict) or time.time() - last.get("at", 0) > DAYS * 86400:
            return False
        ip = last["address"].partition("/")[0]
        if who_has(card, last["gateway"]) != last["router"]:
            print("the router gives no address, and it is not the one we know: waiting", flush=True)
            return False
        if who_has(card, ip):
            print("the router gives no address, and somebody else has the one from last time: waiting", flush=True)
            return False
        if own(card):           # it came meanwhile
            return False
        write_json(lent, last)
        r = subprocess.run(["nmcli", "device", "modify", card, "ipv4.addresses", last["address"], "ipv4.gateway", last["gateway"],
                            "ipv4.dns", ",".join(last["dns"]),
                            # Else NetworkManager ends the whole connection after 45 s without an answer, and what was lent with it.
                            "ipv4.dhcp-timeout", "infinity"], capture_output=True, text=True, timeout=20)
        if r.returncode:
            os.unlink(lent)
            print("the address from last time was not taken:", r.stderr.strip(), flush=True)
            return False
        print("the router gives no address: going on with the one from last time", flush=True)
        return True

    def give_back(self, card, lent):
        if about(card)["given"]:
            out("nmcli", "device", "modify", card, "ipv4.gateway", "", "ipv4.addresses", "", "ipv4.dns", "")
            os.unlink(lent)
            print("the router gave an address after all", flush=True)


def main():
    """At the start, until a WiFi has its address; watch.py begins later, not to be in the way of the map."""
    look, end = Address(notes=False), time.monotonic() + 60
    while time.monotonic() < end:
        try:
            look.step(time.monotonic())
        except Exception as e:
            print(f"address: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        if any(own(os.path.basename(os.path.dirname(p))) for p in glob.glob(f"{NET}/*/wireless")):
            break
        time.sleep(1)


if __name__ == "__main__":
    main()
