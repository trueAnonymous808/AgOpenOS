"""Fast checks without a virtual machine: python3 -m unittest discover -s tests"""
import base64
import contextlib
import hashlib
import http.client
import http.server
import importlib
import inspect
import io
import json
import os
import pathlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import types
import unittest
import zipfile
from unittest import mock

TOP = pathlib.Path(__file__).resolve().parent.parent
TMP = tempfile.mkdtemp(prefix="aow-test-")
for k, d in {"AOW_RUN": "run", "AOW_SYSRUN": "sysrun", "AOW_DATA": "data", "AOW_SHARE": "share"}.items():
    os.environ[k] = f"{TMP}/{d}"
    os.makedirs(f"{TMP}/{d}")
os.makedirs(f"{TMP}/data/system")
os.makedirs(f"{TMP}/data/apps")
shutil.copytree(TOP / "rootfs/usr/share/aow/ui", f"{TMP}/share/ui")
sys.path.insert(0, str(TOP / "rootfs/usr/lib/aow"))
import bios  # noqa: E402
import common  # noqa: E402
import light  # noqa: E402
import records  # noqa: E402
import report  # noqa: E402
import send  # noqa: E402
import server  # noqa: E402
import share  # noqa: E402
import watch  # noqa: E402

helper = importlib.import_module("helper") if os.name == "posix" else None
buttons = importlib.import_module("buttons") if helper else None
HAS_OPENSSL = shutil.which("openssl") is not None


class PassedOn(unittest.TestCase):
    """What the server asks another part of the machine: one line there, one line back."""
    def ask(self, req, answer=None):
        path = f"{TMP}/t.sock"
        with mock.patch.object(server, self.door, path):
            if answer is None:
                return self.call(req)
            with socket.socket(socket.AF_UNIX) as s:
                s.bind(path)
                s.listen()

                def once():
                    c = s.accept()[0]
                    self.heard = c.recv(9999)
                    c.sendall(answer)
                    c.close()
                t = threading.Thread(target=once)
                t.start()
                try:
                    return self.call(req)
                finally:
                    t.join()
                    os.unlink(path)


@unittest.skipUnless(hasattr(socket, "AF_UNIX"), "no such sockets here")
class Together(PassedOn):
    door, call = "TOGETHER", staticmethod(server.together)

    def test_passes_on(self):
        self.assertEqual(self.ask({"do": "status"}, b'{"on": true}\n'), {"on": True})
        self.assertEqual(self.heard, b'{"do": "status"}\n')

    def test_errors(self):
        for req, answer, code in (({"do": "status"}, b'{"error": "many"}\n', "together-many"), ({"do": "status"}, b"", "together-off"),
                                  ({"do": "status"}, None, "together-off"), ({"do": "steer"}, None, "bad-request"), ({}, None, "bad-request")):
            with self.assertRaises(common.BadRequest) as e:
                self.ask(req, answer)
            self.assertEqual(e.exception.args[0], code)

    def test_every_error_has_a_text(self):
        texts = (TOP / "rootfs/usr/share/aow/ui/i18n.js").read_text(encoding="utf-8")
        source = (TOP / "together/Service.cs").read_text(encoding="utf-8")
        for code in ("relay", "many", "code", "gone", "closed"):
            self.assertIn(f'"{code}"', source)
            self.assertIn(f"'err-together-{code}'", texts)


@unittest.skipUnless(hasattr(socket, "AF_UNIX"), "no such sockets here")
class Ask(PassedOn):
    """The "?" (AgOpenAI). Its panel has its own words for every failure."""
    door, call = "ASK", staticmethod(server.ask)

    def test_passes_on(self):
        for do in ("open", "find", "answer", "hear", "say", "tape"):
            self.assertEqual(self.ask({"do": do}, b'{"now": []}\n'), {"now": []})
            self.assertEqual(self.heard, b'{"do": "%s"}\n' % do.encode())

    def test_speaking_may_take_longer(self):
        waits = []
        with mock.patch.object(server, "passed_on", lambda path, req, most, wait: waits.append(wait) or {}):
            for do in ("open", "find", "answer", "hear", "say", "tape"):
                server.ask({"do": do})
        self.assertEqual(waits, [8, 8, 8, 30, 30, 8])

    def test_errors(self):
        for req, answer, code in (({"do": "find"}, b'{"error": "empty"}\n', "ask-empty"), ({"do": "find"}, b"", "ask-off"),
                                  ({"do": "open"}, None, "ask-off"), ({"do": "status"}, None, "bad-request"), ({}, None, "bad-request")):
            with self.assertRaises(common.BadRequest) as e:
                self.ask(req, answer)
            self.assertEqual(e.exception.args[0], code)


class Settings(unittest.TestCase):
    def test_bad_values_keep_the_old(self):
        old = {**common.DEFAULTS, "volume": 33}
        bad = {"volume": 101, "brightness": True, "rotate": 45, "scale": "9", "share": 1, "language": "../x",
               "timezone": "../../etc/passwd", "country": "hu", "unknown": 1}
        self.assertEqual(common.clean_settings(bad, old), old)

    def test_good_values(self):
        got = common.clean_settings({"volume": 5, "rotate": 90, "scale": "1.5", "country": "HU", "language": "pt-BR"})
        self.assertEqual((got["volume"], got["rotate"], got["scale"], got["country"], got["language"]),
                         (5, 90, "1.5", "HU", "pt-BR"))

    def test_brightness_never_black(self):
        self.assertEqual(common.clean_settings({"brightness": 0})["brightness"], 100)

    def test_mobile(self):
        ask = lambda **k: common.mobile_command({"on": True, "roaming": False, **k})
        self.assertEqual(ask()[5:], ("connection.autoconnect", "yes", "gsm.auto-config", "yes", "gsm.apn", "", "gsm.home-only", "yes"))
        self.assertEqual(ask(on=False, roaming=True, apn="internet.telekom")[5:],
                         ("connection.autoconnect", "no", "gsm.auto-config", "no", "gsm.apn", "internet.telekom", "gsm.home-only", "no"))
        for bad in ({"apn": "a b"}, {"apn": "-x"}, {"apn": 5}, {"apn": "a" * 64}, {"on": 1}, {"roaming": None}):
            with self.assertRaises(common.BadRequest):
                ask(**bad)

    def test_modem(self):
        def card(net=None, **generic):
            return common.mobile_card({"modem": {"3gpp": net or {"operator-name": "--"}, "generic": {
                "manufacturer": "Sierra", "model": "EM7455", "sim": "/SIM/0", "state": "registered", "state-failed-reason": "--",
                "unlock-required": "sim-pin2", "unlock-retries": ["sim-pin (3)", "sim-puk (10)", "sim-pin2 (3)"],
                "signal-quality": {"recent": "yes", "value": "67"}, **generic}}})
        self.assertEqual(card({"operator-name": "Telekom HU"}, state="connected"), {
            "name": "Sierra EM7455", "state": "connected", "tries": 3, "operator": "Telekom HU", "signal": 67, "sim": "/SIM/0"})
        self.assertEqual([card(**k)["state"] for k in (
            {}, {"state": "searching"}, {"state": "disabled"}, {"state": "locked", "unlock-required": "sim-pin"},
            {"state": "locked", "unlock-required": "sim-pin", "unlock-retries": ["sim-pin (1)"]},
            {"state": "locked", "unlock-required": "sim-puk"}, {"state": "failed", "state-failed-reason": "sim-missing", "unlock-required": "--"},
            {"state": "failed", "state-failed-reason": "unknown", "unlock-required": "none"})],
            ["ready", "search", "search", "pin", "last", "puk", "no-sim", "broken"])
        self.assertIsNone(common.mobile_card({"modem": {"generic": {"signal-quality": {"value": "--"}}}})["signal"])

    def test_wired(self):
        self.assertEqual(common.valid_wired({"mode": "static", "address": "192.168.5.10", "prefix": "24"}),
                         ("static", "192.168.5.10/24", ""))
        for bad in ({"address": "192.168.5.0"}, {"address": "192.168.5.255"}, {"address": "127.0.0.1"},
                    {"address": "x"}, {"address": "192.168.5.10", "gateway": "192.168.6.1"},
                    {"address": "192.168.5.10", "prefix": 31}, {"address": "192.168.5.10; reboot"}):
            with self.assertRaises(common.BadRequest, msg=str(bad)):
                common.valid_wired({"mode": "static", **bad})

    def test_parent_disk(self):
        tree = [{"path": "/dev/sda", "children": [{"path": "/dev/sda1"}]}, {"path": "/dev/nvme0n1"}]
        self.assertEqual(common.parent_disk("/dev/sda1", tree), "/dev/sda")
        self.assertIsNone(common.parent_disk("/dev/sdz", tree))


class Versions(unittest.TestCase):
    def test_order(self):
        order = ["26.8.1", "26.12.22-dev.3", "26.12.22", "v26.12.22.1", "26.12.23", "27.1.5"]
        keys = [common.version_key(v) for v in order]
        self.assertEqual(keys, sorted(keys))
        self.assertLess(keys[1], keys[2])
        for bad in ("", None, "app-2", "26.x"):
            self.assertIsNone(common.version_key(bad))

    def check(self, system, app, tag="v26.12.23"):
        def answer(url, *_, **__):
            r = mock.MagicMock()
            r.__enter__.return_value = r
            r.geturl.return_value = url.replace("/latest", f"/tag/{tag}" if tag else "")
            r.headers = {"Content-Range": "bytes 0-0/5"}
            return r
        common.write_json(f"{common.SHARE}/version.json", {"version": system, "program": "1", "repo": "x/y"})
        common.write_json(f"{TMP}/run/app.json", {"version": app, "program": "2"})
        with mock.patch.object(server.Download, "open", side_effect=answer):
            return sorted(server.Download().check({})["found"])

    def test_no_release_yet(self):
        with self.assertRaises(common.BadRequest):
            self.check("26.12.22", "26.12.22", tag="")

    def test_offers_only_what_is_newer(self):
        self.assertEqual(self.check("26.12.22", "26.12.22"), ["app", "system"])
        self.assertEqual(self.check("26.12.22", "26.12.23"), ["system"])
        self.assertEqual(self.check("26.12.23", "26.12.23"), [])
        self.assertEqual(self.check("26.12.24-dev.1", "26.12.24-dev.1"), [])


class Fetch(unittest.TestCase):
    """A server that breaks off, like mobile internet at the edge of a field."""
    DATA = bytes(range(256)) * 4000

    def setUp(self):
        test = self
        self.asked, self.give, self.ranges = [], 300_000, True

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                want = self.headers.get("Range") if test.ranges else None
                test.asked.append(want)
                begin = int(want[6:].split("-")[0]) if want else 0
                self.send_response(206 if want else 200)
                if want:
                    self.send_header("Content-Range", f"bytes {begin}-{len(test.DATA) - 1}/{len(test.DATA)}")
                self.send_header("Content-Length", str(len(test.DATA) - begin))
                self.end_headers()
                self.wfile.write(test.DATA[begin:begin + test.give])

            def log_message(self, *_):
                pass
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        os.makedirs(server.DOWNLOAD, exist_ok=True)
        for f in os.listdir(server.DOWNLOAD):
            os.unlink(f"{server.DOWNLOAD}/{f}")
        self.item = {"url": f"http://127.0.0.1:{self.httpd.server_address[1]}/a", "size": len(self.DATA)}
        self.dl = server.Download()
        for what in (mock.patch.object(server.time, "sleep"),
                     mock.patch.object(server, "storage", return_value=(10 ** 10, 10 ** 11))):
            what.start()
            self.addCleanup(what.stop)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def got(self):
        return pathlib.Path(f"{server.DOWNLOAD}/update.bin").read_bytes()

    def test_goes_on_where_it_stopped(self):
        self.dl.fetch(self.item)
        self.assertEqual(self.dl.state, {"state": "done"})
        self.assertEqual(self.got(), self.DATA)
        self.assertEqual(self.asked, [None, "bytes=300000-", "bytes=600000-", "bytes=900000-"])
        self.assertEqual(os.listdir(server.DOWNLOAD), ["update.bin"])

    def test_what_was_fetched_is_there_after_a_loss_of_power(self):
        """It went while the update was being installed: the file is whole, and nobody has to fetch it again. It is not in the way, either."""
        done = pathlib.Path(f"{server.DOWNLOAD}/update.bin")
        done.write_bytes(self.DATA)
        self.dl.fetch(self.item)
        self.assertEqual((self.dl.state, self.asked, self.got()), ({"state": "done"}, [], self.DATA))
        done.write_bytes(b"another one")
        room = lambda: (len(self.DATA) + 200_000_000 if not done.exists() else 0, 10 ** 11)     # noqa: E731
        with mock.patch.object(server, "storage", room):
            self.dl.fetch(self.item)
        self.assertEqual((self.dl.state, self.got()), ({"state": "done"}, self.DATA))
        self.assertEqual(os.listdir(server.DOWNLOAD), ["update.bin"])

    def test_gives_up_and_goes_on_at_the_next_try(self):
        real, self.give = self.give, 0
        pathlib.Path(f"{server.DOWNLOAD}/update.part").write_bytes(self.DATA[:1000])
        common.write_json(f"{server.DOWNLOAD}/part.json", self.item)
        self.dl.fetch(self.item)
        self.assertEqual(self.dl.state, {"state": "failed", "error": "no-internet"})
        self.give = real
        self.dl.fetch(self.item)
        self.assertEqual(self.got(), self.DATA)
        self.assertNotIn(None, self.asked)

    def test_the_rest_of_another_file_is_not_used(self):
        pathlib.Path(f"{server.DOWNLOAD}/update.part").write_bytes(b"old" * 100)
        common.write_json(f"{server.DOWNLOAD}/part.json", {"url": "http://x/old", "size": 5000})
        self.dl.fetch(self.item)
        self.assertEqual(self.got(), self.DATA)

    def test_a_server_that_can_not_go_on_starts_again(self):
        self.ranges = False
        pathlib.Path(f"{server.DOWNLOAD}/update.part").write_bytes(self.DATA[:1000])
        common.write_json(f"{server.DOWNLOAD}/part.json", self.item)
        self.give = len(self.DATA)
        self.dl.fetch(self.item)
        self.assertEqual(self.got(), self.DATA)

    def test_no_room(self):
        with mock.patch.object(server, "storage", return_value=(1000, 10 ** 11)):
            self.dl.fetch(self.item)
        self.assertEqual(self.dl.state["error"], "disk-full")
        self.assertEqual(self.asked, [])

    # What the helper speaks and hears with (server.Speech): two files of a voice, one for hearing.
    def speech(self, sums=None):
        url, size = self.item["url"], len(self.DATA)
        files = [{"name": n, "url": url, "size": size, "sha256": sums or hashlib.sha256(self.DATA).hexdigest()} for n in ("a.onnx", "a.onnx.json")]
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        os.makedirs(f"{server.SHARE}/aoa", exist_ok=True)
        common.write_json(f"{server.SHARE}/speech.json", {"program": "/x", "model": f"{self.folder.name}/model.bin", "voices": f"{self.folder.name}/voices",
                                                          "address": "", "hear": {**files[0], "credit": "c", "licence": "l"}})
        common.write_json(f"{server.SHARE}/aoa/speech.json", {"here": ["hu"], "far": []})
        common.write_json(f"{server.SHARE}/aoa/voices.json", {"languages": {"hu": {"voice": "berta"}, "sr": {"voice": "other"}},
                                                             "voices": {"berta": {"files": files, "credit": "Piper", "licence": "CC0"}, "other": {"files": files, "credit": "x", "licence": "y"}}})
        s = server.Speech()
        s.FOLDER = self.folder.name
        return s

    def in_language(self, code):
        return mock.patch.object(server, "load_settings", return_value={**common.DEFAULTS, "language": code})

    def finish(self, s):
        for _ in range(500):
            if s.state["state"] != "running":
                return s.state
            threading.Event().wait(0.02)
        self.fail("it never ended")

    def test_a_voice_is_fetched_checked_and_removed(self):
        s = self.speech()
        with self.in_language("hu"):
            self.assertEqual([s.look(None)[k]["there"] for k in ("voice", "hear")], [False, False])
            s.do({"do": "fetch", "what": "voice"})
            self.assertEqual(self.finish(s), {"state": "done", "what": "voice"})
            self.assertEqual([s.look(None)[k]["there"] for k in ("voice", "hear")], [True, False])
            self.assertEqual(sorted(os.listdir(self.folder.name)), ["voices"])
            for f in ("a.onnx", "a.onnx.json"):
                self.assertEqual(pathlib.Path(f"{self.folder.name}/voices/berta/{f}").read_bytes(), self.DATA)
            s.do({"do": "fetch", "what": "hear"})
            self.assertEqual(self.finish(s)["state"], "done")
            s.do({"do": "remove", "what": "voice"})
            self.assertEqual([s.look(None)[k]["there"] for k in ("voice", "hear")], [False, True])
            s.do({"do": "remove", "what": "hear"})
            s.do({"do": "remove", "what": "hear"})      # twice does no harm
            self.assertFalse(s.look(None)["hear"]["there"])

    def test_what_an_older_version_used_goes(self):
        s = self.speech()
        for old in ("voices/gone", "voices/other"):
            os.makedirs(f"{self.folder.name}/{old}")
            pathlib.Path(f"{self.folder.name}/{old}/x.onnx").write_text("x")
        pathlib.Path(f"{self.folder.name}/old-model.bin").write_text("x")
        with self.in_language("hu"):
            s.look(None)
            self.assertTrue(os.path.exists(f"{self.folder.name}/voices/gone"))       # looking changes nothing
            s.do({"do": "fetch", "what": "voice"})
            self.assertEqual(self.finish(s)["state"], "done")
            self.assertTrue(s.better())     # a voice is no hearing: the driver goes on being told of the better one
            s.do({"do": "fetch", "what": "hear"})
            self.assertEqual(self.finish(s)["state"], "done")
        self.assertEqual(sorted(os.listdir(self.folder.name)), ["model.bin", "voices"])
        self.assertEqual(sorted(os.listdir(f"{self.folder.name}/voices")), ["berta", "other"])      # another language's stays

    def test_what_it_heard_with_before_is_not_taken_for_the_new_one(self):
        """The new file has the size of the old one, to the byte: only its name tells them apart."""
        about = json.loads((TOP / "rootfs/usr/share/aow/speech.json").read_text("utf-8"))
        self.assertEqual(os.path.basename(about["model"]), os.path.basename(about["hear"]["url"]))
        s = self.speech()
        old = pathlib.Path(f"{self.folder.name}/old-model.bin")
        with self.in_language("hu"):
            self.assertFalse(s.better())        # nobody asked by voice before: nothing to tell
            old.write_bytes(self.DATA)
            self.assertEqual((s.better(), s.look(None)["hear"]["there"], s.look(None)["hear"]["better"]), (True, False, True))
            s.do({"do": "remove", "what": "hear"})      # who does not want the new one gets the room back
            self.assertEqual((old.exists(), s.better()), (False, False))
            old.write_bytes(self.DATA)
            s.do({"do": "fetch", "what": "hear"})
            self.assertEqual(self.finish(s)["state"], "done")
            self.assertEqual((old.exists(), s.better(), s.look(None)["hear"]["there"]), (False, False, True))
        old.write_bytes(self.DATA)
        with self.in_language("sr"):
            self.assertFalse(s.better())        # not heard in this language at all

    def test_what_came_wrongly_is_not_used(self):
        s = self.speech(sums="0" * 64)
        with self.in_language("hu"):
            s.do({"do": "fetch", "what": "hear"})
            self.assertEqual(self.finish(s), {"state": "failed", "what": "hear", "error": "internal"})
            self.assertFalse(s.look(None)["hear"]["there"])
            self.assertFalse(os.path.exists(f"{self.folder.name}/part"))

    def test_fetching_a_voice_is_stopped_and_goes_on_later(self):
        s, real = self.speech(), server.Speech.fetch_rest

        def halfway(*args):
            done = real(s, *args)
            s.do({"do": "stop"})
            return done
        with self.in_language("hu"), mock.patch.object(server.Speech, "fetch_rest", side_effect=halfway):
            s.do({"do": "fetch", "what": "hear"})
            self.assertEqual(self.finish(s), {"state": "idle"})
        self.assertEqual(os.path.getsize(f"{self.folder.name}/part"), self.give)
        with self.in_language("hu"):
            s.do({"do": "fetch", "what": "hear"})
            self.assertEqual(self.finish(s)["state"], "done")
        self.assertEqual(self.asked[:2], [None, f"bytes={self.give}-"])

    def test_stopping_is_noticed_while_it_waits_for_internet(self):
        s, self.give, slept = self.speech(), 0, []

        def sleep(seconds):
            slept.append(seconds)
            if len(self.asked) == 4:        # by now it waits 16 s between two tries
                s.do({"do": "stop"})
        server.time.sleep.side_effect = sleep
        with self.in_language("hu"):
            s.do({"do": "fetch", "what": "hear"})
            self.assertEqual(self.finish(s), {"state": "idle"})
        self.assertEqual(len(self.asked), 4)
        self.assertLessEqual(max(slept), 0.5)

    def test_only_what_there_is_for_the_language(self):
        s = self.speech()
        with self.in_language("sr"):
            self.assertIsNone(s.look(None)["hear"])
            self.assertEqual(s.look(None)["voice"]["credit"], "x")
            for bad in ({"do": "fetch", "what": "hear"}, {"do": "fetch", "what": "../x"}, {"do": "fetch"}, {"do": "x", "what": "voice"}, {}):
                with self.assertRaises(common.BadRequest):
                    s.do(bad)
        with self.in_language("hu"), mock.patch.object(server, "is_live", return_value=True):       # there it would lie in the memory
            self.assertEqual([s.look(None)[k] for k in ("voice", "hear")], [None, None])
        with self.in_language("hu"):
            s.state = {"state": "running", "what": "voice"}
            for do in ("fetch", "remove"):
                with self.assertRaises(common.BadRequest):
                    s.do({"do": do, "what": "voice"})

    def test_a_strong_processor(self):
        s = self.speech()
        for flags, strong in (("fpu avx avx2 bmi1", True), ("fpu avx sse4_2", False), ("", False)):
            with self.in_language("hu"), mock.patch.object(server, "read", return_value=f"processor : 0\nflags\t\t: {flags}\nbugs : x\n"):
                self.assertEqual(s.look(None)["strong"], strong, flags)


class Watch(unittest.TestCase):
    def test_a_wifi_that_was_given_up_is_tried_again(self):
        asked = []
        answers = {("nmcli", "-t", "-f", "DEVICE,STATE"): "wlan0:disconnected\neth0:connected\n",
                   ("nmcli", "-t", "-f", "UUID,TYPE,AUTOCONNECT,ACTIVE,DEVICE"): "u1:802-11-wireless:yes:no\nu2:802-11-wireless:yes:no\nu3:802-3-ethernet:yes:yes\nu4:802-11-wireless:no:no\n"}

        told, plain = [], []

        def out(*cmd):
            if "up" in cmd:
                asked.append(cmd)
            elif cmd[0] == "iw":
                told.append(cmd[-1])
            elif "modify" in cmd:
                plain.append(cmd[-3:])
            elif "802-11-wireless-security.key-mgmt" in cmd:
                return "wpa-psk\n"
            elif "SSID" in cmd:
                return "Neighbour\nTest: farm\n"
            elif "802-11-wireless.ssid" in cmd:
                return {"u1": "Test: farm\n", "u2": "Own\n"}[cmd[-1]]
            elif "802-11-wireless.mode" in cmd:
                return {"u1": "infrastructure\n", "u2": "ap\n"}[cmd[-1]]
            return answers.get(cmd[:4], "")
        with tempfile.TemporaryDirectory() as net, mock.patch.object(watch, "NET", net), mock.patch.object(watch, "out", out), \
                mock.patch.object(watch.time, "monotonic", lambda: self.now), mock.patch.object(watch, "own", lambda _: "192.168.0.22"):
            os.makedirs(f"{net}/wlan0/wireless")
            os.makedirs(f"{net}/eth0")
            state = pathlib.Path(f"{net}/wlan0/operstate")
            wifi = watch.Wifi()
            for self.now, up, tries in ((0, "up", 0), (100, "down", 0), (140, "down", 0), (146, "down", 1), (180, "down", 1), (192, "dormant", 2),
                                        (200, "up", 2), (300, "down", 2), (344, "down", 2), (345, "down", 3)):
                state.write_text(up + "\n")
                with contextlib.redirect_stdout(io.StringIO()):
                    watch.look_after_wifi(wifi, {})
                self.assertEqual(len(asked), tries, self.now)
            self.assertEqual(asked[0], ("nmcli", "--wait", "0", "connection", "up", "uuid", "u1", "ifname", "wlan0"))
            # The second try without what routers with WPA2 and WPA3 stumble over; after it worked, from the beginning.
            self.assertEqual(plain, [("u1", "802-11-wireless-security.pmf", "1")])
            self.assertEqual(len(told), 1)          # the country, once for each new card
            os.makedirs(f"{net}/wlan1/wireless")
            self.assertEqual([wifi.new_card(), wifi.new_card()], [True, False])
            shutil.rmtree(f"{net}/wlan1")
            answers["nmcli", "-t", "-f", "DEVICE,STATE"] = "wlan0:unavailable\n"      # switched off: it stays off
            self.now = 400
            watch.look_after_wifi(wifi, {})
            self.assertEqual(len(asked), 3)
            # NetworkManager keeps trying: its next try is a plain one, and it is not disturbed for three minutes.
            answers["nmcli", "-t", "-f", "DEVICE,STATE"] = "wlan0:connecting (configuring)\n"
            state.write_text("up\n")
            watch.look_after_wifi(wifi, {})
            state.write_text("down\n")
            plain.clear()
            for self.now, pmf, tries in ((1000, [], 3), (1045, ["1"], 3), (1090, ["1", "0"], 3), (1135, ["1", "0", "1"], 3), (1180, ["1", "0", "1", "0"], 4)):
                with contextlib.redirect_stdout(io.StringIO()):
                    watch.look_after_wifi(wifi, {})
                self.assertEqual(([p[-1] for p in plain], len(asked)), (pmf, tries), self.now)

    @contextlib.contextmanager
    def air(self, known, heard, state="disconnected"):
        """A card and the networks around it. known: {name: active}. .up: when which one was joined by us."""
        world = types.SimpleNamespace(up=[], heard=heard, state=state, own="", now=0.0, active={n: "wlan0" for n, a in known.items() if a})

        def out(*cmd):
            if "up" in cmd:
                world.up.append((world.now, cmd[-3]))
            if "DEVICE,STATE" in cmd:
                return f"wlan0:{world.state}\n"
            if "UUID,TYPE,AUTOCONNECT,ACTIVE,DEVICE" in cmd:
                return "".join(f"{n}:802-11-wireless:yes:{'yes' if n in world.active else 'no'}:{world.active.get(n, '')}\n" for n in known)
            return cmd[-1] + "\n" if "802-11-wireless.ssid" in cmd else "".join(n + "\n" for n in world.heard) if "SSID" in cmd else ""
        with tempfile.TemporaryDirectory() as net, mock.patch.object(watch, "NET", net), mock.patch.object(watch, "out", out), \
                mock.patch.object(watch.time, "monotonic", lambda: world.now), mock.patch.object(watch, "own", lambda _: world.own), \
                contextlib.redirect_stdout(io.StringIO()):
            os.makedirs(f"{net}/wlan0/wireless")
            operstate, wifi = pathlib.Path(f"{net}/wlan0/operstate"), watch.Wifi()

            def go(until, link="down"):
                operstate.write_text(link + "\n")
                while world.now < until:
                    watch.look_after_wifi(wifi, {})
                    world.now += 5
                return world.up
            world.go = go
            yield world

    def test_at_the_start_a_known_wifi_is_not_waited_for_long(self):
        with self.air({"farm": False}, ["farm"]) as a:
            self.assertEqual(a.go(100), [(10, "farm"), (55, "farm")])
        with self.air({"farm": True}, ["farm"], "connecting (configuring)") as a:      # NetworkManager is at it: left alone for a while
            self.assertEqual(a.go(150), [])

    def test_of_two_known_ones_the_other_has_its_turn(self):
        """The password of the strong one was changed; the weaker one would let us in."""
        with self.air({"yard": False, "phone": False}, ["yard", "phone"]) as a:
            self.assertEqual([n for _, n in a.go(200)], ["yard", "phone", "yard", "phone", "yard"])

    def test_each_known_one_is_ordered_also_while_the_network_service_tries(self):
        with self.air({"yard": False, "phone": False}, ["yard", "phone"], "connecting (configuring)") as a:
            self.assertEqual([n for _, n in a.go(800)][:4], ["yard", "phone", "yard", "phone"])

    def test_a_known_one_that_does_not_let_us_in_does_not_keep_us_from_the_other(self):
        """NetworkManager tries the one it used last for ever, such as a phone whose own WiFi is full."""
        for heard in ["yard", "phone"], ["phone", "yard"]:
            with self.air({"yard": False, "phone": True}, heard, "connecting (configuring)") as a:
                self.assertEqual(a.go(120), [(100, "yard")], heard)

    def test_what_another_card_is_joined_to_is_left_to_it(self):
        """A connection can be on one card only: ordered for a second one the first one loses it."""
        with self.air({"yard": True, "phone": True}, ["yard", "phone"], "connecting (configuring)") as a:
            a.active["yard"] = "wlan1"
            self.assertEqual({n for _, n in a.go(1000)}, {"phone"})

    def test_what_came_during_the_search_is_not_broken_off(self):
        """The search takes up to 20 s. An address can come meanwhile, or the whole connection."""
        for state, link in (("connecting (getting IP configuration)", "up"), ("disconnected", "down")):
            with self.air({"yard": link == "up", "phone": False}, ["yard", "phone"], state) as a:
                real = watch.out

                def out(*cmd):
                    if "--rescan" in cmd:
                        a.own, a.state = "192.168.0.22", "connected"       # noqa: B023
                    return real(*cmd)       # noqa: B023
                with mock.patch.object(watch, "out", out):
                    self.assertEqual(a.go(100, link), [], state)

    def test_a_second_card_that_is_joined_changes_nothing(self):
        """Such as the one that makes the machine's own WiFi."""
        with self.air({"yard": False, "phone": False}, ["yard", "phone"]) as a:
            os.makedirs(f"{watch.NET}/wlan1/wireless")
            pathlib.Path(f"{watch.NET}/wlan1/operstate").write_text("up\n")
            with mock.patch.object(watch, "own", lambda card: "10.42.0.1" if card == "wlan1" else ""):
                self.assertEqual([n for _, n in a.go(200)], ["yard", "phone", "yard", "phone", "yard"])

    def test_a_phone_that_was_slow_is_asked_again(self):
        """An LTE stick that starts together with the machine: it was taken for an adapter to the modules."""
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(watch, NET=f"{d}/net", DATA=d), mock.patch.object(watch.time, "monotonic", lambda: now):
            def card(name, driver, link=1, packets=0, index=1):
                top = pathlib.Path(f"{d}/net/{name}")
                os.makedirs(top / "device" / driver, exist_ok=True)
                os.makedirs(top / "statistics", exist_ok=True)
                (top / "carrier").write_text(f"{link}\n")
                (top / "statistics/rx_packets").write_text(f"{packets}\n")
                (top / "ifindex").write_text(f"{index}\n")
            drivers = lambda p: next((os.path.join(p, n) for n in os.listdir(p)), p) if os.path.isdir(p) else p        # noqa: E731
            os.makedirs(f"{d}/nm")
            pathlib.Path(f"{d}/nm/modules.nmconnection").write_text("[ipv4]\naddress1=192.168.5.10/24\n")
            has, done, now = {"enx1": "192.168.5.10"}, [], 0

            def out(*cmd):
                done.append((now, {watch.MODULES: "modules", watch.INTERNET: "internet"}[cmd[cmd.index("uuid") + 1]], cmd[-1]))
                return ""

            def go(until, speaks=0):
                nonlocal now
                done.clear()
                while now < until:
                    if speaks:
                        card("enx1", "cdc_ether", packets=int(now * speaks))
                    with contextlib.redirect_stdout(io.StringIO()):
                        watch.look_after_usb(usb, {})
                    now += 5
                return done
            with mock.patch.object(watch, "out", out), mock.patch.object(watch, "own", lambda c: has.get(c, "")), \
                    mock.patch.object(watch, "driver", lambda c: os.path.basename(drivers(f"{d}/net/{c}/device"))):
                usb = watch.Usb()
                card("enx1", "cdc_ether")
                self.assertEqual(go(900), [(t, "internet", "enx1") for t in (30, 90, 210, 510, 810)])       # nobody speaks there
                usb, now = watch.Usb(), 0
                self.assertEqual(go(900, speaks=1), [])         # a module does, once a second
                usb, now = watch.Usb(), 0
                card("enx1", "cdc_ether", packets=10000, index=3)
                go(5)
                self.assertEqual(go(200, speaks=1), [])         # it was out for a moment: Linux counts from the beginning again
                now = 900
                has["enx1"] = "192.168.8.100"       # the stick has given an address
                self.assertEqual(go(1500), [])
                # The card for the cable has its plug only now, and the modules' profile sits on the stick.
                has["enx1"], usb = "192.168.5.10", watch.Usb()
                card("eth0", "e1000e", link=0)
                self.assertEqual(go(1520), [])
                card("eth0", "e1000e")
                self.assertEqual(go(1535)[:2], [(1530, "modules", "eth0"), (1530, "internet", "enx1")])
                has.update(eth0="192.168.5.10", enx1="")
                self.assertEqual(go(1900), [])

    def test_what_the_network_service_begins_itself_is_no_try_of_ours(self):
        """Else the next one of ours would be a plain one, without a reason: that began the joining anew in the middle."""
        with self.air({"yard": False, "phone": False}, ["phone", "yard"]) as a:
            real, looks = watch.out, []

            def out(*cmd):
                if "DEVICE,STATE" in cmd:
                    looks.append(cmd)
                    if len(looks) == 2:         # the search has made it begin
                        return "wlan0:connecting (configuring)\n"
                if "modify" in cmd:
                    looks.append("changed")
                return "wpa-psk\n" if cmd[2:3] == ("802-11-wireless-security.key-mgmt",) else real(*cmd)
            with mock.patch.object(watch, "out", out):
                self.assertEqual(a.go(60), [(55, "phone")])
            self.assertNotIn("changed", looks)

    def test_a_router_without_addresses_is_left_for_another_one(self):
        def after(known, heard, own="", most=130):
            with self.air(known, heard, "connecting (getting IP configuration)") as a:
                a.own = own
                return a.go(most, "up")
        self.assertEqual(after({"yard": True, "phone": False}, ["yard", "phone"]), [(60, "phone"), (120, "phone")])
        self.assertEqual(after({"yard": True, "phone": False}, ["yard"]), [])                   # no other one is here
        self.assertEqual(after({"yard": True, "phone": False}, ["yard", "phone"], "192.168.0.22"), [])
        with self.air({"yard": True, "phone": False}, ["yard", "phone"], "connecting (getting IP configuration)") as a:
            a.go(30, "up")
            a.go(35, "down")        # NetworkManager has begun anew: that counts on
            self.assertEqual(a.go(70, "up"), [(60, "phone")])
            a.own = "192.168.43.7"
            self.assertEqual(len(a.go(200, "up")), 1)

    def test_the_wifi_is_looked_after_before_the_rest(self):
        """The first seconds belong to the map: only what brings the WiFi begins before that."""
        wifi, address_, screen = (watch.Turn(None, None, after, hurry) for after, hurry in ((0, False), (0, True), (watch.LATER, False)))
        ran = {t: [] for t in (wifi, address_, screen)}
        for age in range(0, 100):
            for t in ran:
                if t.due(age):
                    ran[t].append(age)
        self.assertEqual(ran[wifi][:3], [0, 5, 10])
        self.assertEqual(ran[address_][:3] + ran[address_][-2:], [0, 1, 2, 94, 99])
        self.assertEqual(ran[screen][:2], [watch.LATER, watch.LATER + 5])

    def test_a_storage_that_hangs_does_not_end_the_watch(self):
        """The log is written out once at the start. On a storage that does not answer that never ends."""
        now, ran = [0.0], []

        def sleep(seconds):
            now[0] += seconds
            if now[0] > 30:
                raise KeyboardInterrupt

        def run(cmd, **_):
            ran.append(cmd[0])
            raise subprocess.TimeoutExpired(cmd, 1)
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(watch, NET=d, POWER=f"{d}/power", HUNG=f"{d}/hung", in_no_hurry=lambda _: None), \
                mock.patch.object(watch.time, "monotonic", lambda: now[0]), mock.patch.object(watch.time, "sleep", sleep), \
                mock.patch.object(watch.subprocess, "run", run), mock.patch.object(watch.Trace, "step", lambda *_: ran.append("trace")), \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            watch.main()
        self.assertEqual(ran.count("journalctl"), 1)
        self.assertGreater(ran.count("trace"), 1)

    def test_the_country_is_told_again_after_each_joining(self):
        """A router that names a country Linux does not know makes it forget ours, 3 s after the joining."""
        told = []
        with tempfile.TemporaryDirectory() as net, mock.patch.object(watch, "NET", net), mock.patch.object(watch.time, "monotonic", lambda: now), \
                mock.patch.object(watch, "wifi_region", lambda _: "HU"), mock.patch.object(watch, "out", lambda *cmd: told.append((now, *cmd)) if cmd[0] == "iw" else ""):
            os.makedirs(f"{net}/wlan0/wireless")
            state = pathlib.Path(f"{net}/wlan0/operstate")
            wifi = watch.Wifi()
            for now, up in ((0, "down"), (5, "up"), (8, "up"), (10, "up"), (15, "up"), (20, "up"), (25, "down"), (30, "up"), (33, "down"), (35, "up"), (40, "up"), (45, "up")):
                state.write_text(up + "\n")
                watch.look_after_wifi(wifi, {})
        tell = ("iw", "reg", "set", "HU")
        self.assertEqual(told, [(0, *tell), (10, *tell), (40, *tell)])

    def test_a_wifi_that_is_just_being_joined_is_not_begun_again(self):
        """The search for networks makes NetworkManager join by itself; a second order would break that off."""
        asked, states = [], ["wlan0:disconnected\n", "wlan0:connecting (configuring)\n"]

        def out(*cmd):
            if "up" in cmd:
                asked.append(cmd)
            if "DEVICE,STATE" in cmd:
                return states.pop(0)
            if "UUID,TYPE,AUTOCONNECT,ACTIVE,DEVICE" in cmd:
                return "u1:802-11-wireless:yes:no:\n"
            return "farm\n" if "SSID" in cmd or "802-11-wireless.ssid" in cmd else ""
        with tempfile.TemporaryDirectory() as net, mock.patch.object(watch, "NET", net), mock.patch.object(watch, "out", out), \
                contextlib.redirect_stdout(io.StringIO()):
            os.makedirs(f"{net}/wlan0/wireless")
            pathlib.Path(f"{net}/wlan0/operstate").write_text("down\n")
            wifi = watch.Wifi()
            wifi.down["wlan0"] = float("-inf")
            watch.look_after_wifi(wifi, {})
        self.assertEqual((asked, states), ([], []))

    def test_frozen_page(self):
        s = watch.Screen()
        got = [s.step(t, "a", min(t, 40), True) for t in range(0, 100, 5)]
        self.assertEqual(got.index(True) * 5, 40 + watch.SILENT)

    def test_a_new_screen_gets_more_time(self):
        s = watch.Screen()
        got = [s.step(t, "a", 0, True) for t in range(0, 200, 5)]
        self.assertEqual(got.index(True) * 5, watch.NEVER)
        s = watch.Screen()
        s.step(0, "a", 1, True)
        s.step(5, "a", 2, True)
        self.assertFalse(any(s.step(t, "b", 2, True) for t in range(10, 10 + watch.NEVER, 5)))

    def test_nothing_while_the_screen_or_the_service_is_down(self):
        for start, reachable in (("", True), ("a", False)):
            s = watch.Screen()
            self.assertFalse(any(s.step(t, start, 0, reachable) for t in range(0, 1000, 5)))

    def test_power(self):
        p = watch.Power()
        self.assertIsNone(p.step(0, True, 5, False))
        self.assertEqual(p.step(10, False, 5, False), 300)
        self.assertEqual(p.step(110, False, 5, False), 200)
        self.assertIsNone(p.step(120, False, 5, True))      # "stay on"
        self.assertIsNone(p.step(130, False, 0, False))     # switched off
        self.assertEqual(p.step(999, False, 5, False), 0)
        self.assertIsNone(p.step(1000, True, 5, False))     # the power is back
        self.assertEqual(p.step(1010, False, 5, False), 300)

    def test_thrift(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(watch, "CPUS", d):
            files = [pathlib.Path(f"{d}/cpu{i}/cpufreq/energy_performance_preference") for i in range(2)]
            for f, was in zip(files, ("balance_performance", "power")):
                f.parent.mkdir(parents=True)
                f.write_text(was + "\n")
            state = {}
            got = []
            for on in (True, False, True):
                watch.look_after_thrift(on, state)
                got.append([f.read_text().strip() for f in files])
            # The other one was set on purpose.
            self.assertEqual(got, [["balance_performance", "power"], ["balance_power", "power"], ["balance_performance", "power"]])

    def test_started_on_battery(self):
        p = watch.Power()
        self.assertFalse(any(p.step(t, False, 2, False) is not None for t in range(0, 1000, 5)))

    def test_the_plug_is_pulled_before_the_first_look(self):
        """The power is looked after some seconds after the watch began. What was there then has to be known from its beginning."""
        def counts(power):
            now = [0.0]

            def sleep(seconds):
                now[0] += seconds
                if now[0] > watch.LATER + 20:
                    raise KeyboardInterrupt
            with tempfile.TemporaryDirectory() as d, mock.patch.multiple(watch, NET=d, DATA=d, POWER=f"{d}/power", HUNG=f"{d}/hung", STAY=f"{d}/stay", CPUS=d,
                                                                         in_no_hurry=lambda _: None, look_after_screen=lambda *_: None,
                                                                         out=lambda *_: "", load_settings=lambda: {"poweroff": 2},
                                                                         external_power=lambda: power(now[0])), \
                    mock.patch.object(watch.time, "monotonic", lambda: now[0]), mock.patch.object(watch.time, "sleep", sleep), \
                    mock.patch.object(watch.Trace, "step"), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(KeyboardInterrupt):
                    watch.main()
                return os.path.exists(f"{d}/power")
        self.assertTrue(counts(lambda now: (True, now < 5)))
        self.assertFalse(counts(lambda _: (True, False)))           # started on its battery
        self.assertFalse(counts(lambda now: (now > 5, now <= 5)))   # the battery was not there yet, and so nothing said "on battery"

    def test_what_the_machine_says(self):
        def machine(**kinds):
            d = tempfile.mkdtemp(dir=TMP)
            for name, values in kinds.items():
                os.makedirs(f"{d}/{name}")
                for k, v in values.items():
                    pathlib.Path(f"{d}/{name}/{k}").write_text(f"{v}\n")
            with mock.patch.object(common, "SUPPLIES", d):
                return common.external_power()
        full = {"type": "Battery", "status": "Full", "capacity": 100}
        flat = {**full, "status": "Discharging"}
        self.assertEqual(machine(), (False, True))
        self.assertEqual(machine(BAT0=full, AC={"type": "Mains", "online": 0}), (True, False))
        self.assertEqual(machine(BAT0=flat, AC={"type": "Mains", "online": 1}), (True, True))
        self.assertEqual(machine(BAT0=flat, AC={"type": "Mains", "online": 0}, C={"type": "USB", "online": 1}), (True, True))
        self.assertEqual(machine(BAT0=flat), (True, False))
        self.assertEqual(machine(BAT0=full), (True, True))
        self.assertEqual(machine(MOUSE={**flat, "scope": "Device"}), (False, True))
        for online in (0, 1):        # full and plugged in, some say "Unknown"
            machine(BAT0={**full, "status": "Unknown"}, AC={"type": "Mains", "online": online})
            with mock.patch.object(common, "SUPPLIES", max(pathlib.Path(TMP).glob("tmp*"), key=os.path.getctime)):
                self.assertEqual(server.battery(), {"percent": 100, "charging": bool(online)})

    def test_warnings(self):
        ok = {"percent": 80, "charging": False}
        self.assertEqual(server.warnings([99] * 10, 10 ** 10, ok), ["hot"])
        self.assertEqual(server.warnings([99] * 9 + [70], 10 ** 10, None), [])
        self.assertEqual(server.warnings([99], 10 ** 8, {"percent": 10, "charging": False}), ["full", "battery"])
        self.assertEqual(server.warnings([], 10 ** 10, {"percent": 10, "charging": True}), [])


class Stick(unittest.TestCase):
    def test_when(self):
        s, begun, job = server.Stick(), [], {"state": "running"}

        def start(name, _):
            begun.append(name)
        with mock.patch.object(server, "start_job", start), mock.patch.object(server, "job_state", lambda n: job):
            s.step(0, ["a"], False)
            s.step(20, ["a"], False)
            self.assertEqual(begun, [])                 # switched off
            s.step(30, [], True)
            s.step(33, ["a"], True)
            self.assertEqual(begun, [])                 # just plugged in
            s.step(42, ["a"], True)
            s.step(45, ["a"], True)
            self.assertEqual((len(begun), s.busy), (1, True))
            job.update(state="done", result={"time": 7})
            s.step(50, ["a"], True)
            self.assertEqual((len(begun), s.busy, s.last), (1, False, {"time": 7}))
            s.step(42 + s.EVERY, ["a"], True)
            self.assertEqual(len(begun), 2)
            job.update(state="failed", error="usb-full")
            s.step(60 + s.EVERY, ["a"], True)
            self.assertEqual(s.last, {"error": "usb-full"})
            s.step(70 + s.EVERY, [], True)
            self.assertEqual(s.last, {})

    def test_a_job_from_before_this_start(self):
        """The page's service was started anew while a job ran, or never started one."""
        with mock.patch.dict(server.JOB_IDS, clear=True), mock.patch.object(server, "cmd", return_value="inactive"):
            self.assertEqual(server.job_state("clock")["state"], "failed")
            os.makedirs(f"{TMP}/sysrun/req", exist_ok=True)
            os.makedirs(f"{TMP}/run/result", exist_ok=True)
            common.write_json(f"{TMP}/sysrun/req/clock.json", {"id": "x"})
            self.assertEqual(server.job_state("clock")["state"], "failed")      # died without a word
            common.write_json(f"{TMP}/run/result/clock.json", {"id": "x", "state": "done", "result": {}})
            self.assertEqual(server.job_state("clock")["state"], "done")

    def test_waits_for_another_job(self):
        s = server.Stick()
        with mock.patch.object(server, "start_job", side_effect=common.BadRequest("busy")) as start:
            for now in (0, 10, 13):
                s.step(now, ["a"], True)
        self.assertEqual((start.call_count, s.busy), (2, False))


class StartOfTheProgram(unittest.TestCase):
    """The page loads the program's page again when the id is another one, so it must never be an old one."""
    def test_id_is_fresh_and_asked_first(self):
        ids, asked = ["one", "two"], []
        with mock.patch.object(server.os, "readlink", lambda p: asked.append("id") or ids[0]), \
                mock.patch.object(server, "app_answers", lambda: asked.append("app") or True), \
                mock.patch.object(server, "SYSRUN", tempfile.mkdtemp()), \
                mock.patch.object(server, "running_program", lambda: {"program": "", "version": ""}), \
                mock.patch.object(server, "data_failed", lambda: False), mock.patch.object(server, "load_settings", dict):
            self.assertEqual(server.api_state({})["appId"], "one")
            ids.pop(0)
            self.assertEqual(server.api_state({})["appId"], "two")
        self.assertEqual(asked, ["id", "app"] * 2)

    def test_no_program(self):
        with mock.patch.object(server, "APP_ID", "/nowhere"):
            self.assertEqual(server.app_id(), "")
            self.assertEqual(server.app_age(), 0)

    def test_for_how_long_it_has_been_running(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "APP_ID", f"{d}/id"):
            open(f"{d}/id", "w").close()
            os.utime(f"{d}/id", (time.time() - 100,) * 2)
            self.assertAlmostEqual(server.app_age(), 100, delta=2)


class LostLinks(unittest.TestCase):
    def test_lost_and_back(self):
        x = server.Links()
        self.assertEqual(x.step(0, {"gps": False, "steer": False}), [])         # never worked: not lost
        self.assertEqual(x.step(1, {"gps": True, "steer": True, "root": False}) + x.step(9), [])
        self.assertEqual(x.step(10, {"gps": False, "steer": True}) + x.step(13), [])
        self.assertEqual(x.step(13.5, {"gps": True, "steer": True}) + x.step(30), [])       # a short gap is none
        self.assertEqual(x.step(40, {"gps": False, "steer": True}), [])
        self.assertEqual(x.step(46), ["link lost: gps"])
        self.assertEqual(x.step(49) + x.step(50, {"gps": False, "steer": True}), [])
        self.assertEqual(x.step(82, {"gps": True, "steer": True}), ["link back: gps after 42 s"])

    def test_nobody_knows_any_more(self):
        x = server.Links()
        x.step(0, {"gps": True})
        x.step(1, {"gps": False})
        self.assertEqual(x.step(7), ["link lost: gps"])
        self.assertEqual(x.step(11, {}), ["link back: gps after 10 s"])
        self.assertEqual(x.step(20, {"gps": False}) + x.step(60), [])


class Report(unittest.TestCase):
    """What the log says went wrong. The entries are as journalctl -o json gives them."""
    @staticmethod
    def entry(boot, second, **fields):
        return {"_BOOT_ID": boot, "__REALTIME_TIMESTAMP": str(second * 1000000), **fields}

    def found(self, *entries, now=5000):
        boots = [{"boot_id": b, "last_entry": last * 1000000} for b, last in (("a", 1000), ("b", 2000), ("c", 5000))]
        return report.events(entries, boots, now)

    def down(self, boot, second):
        return self.entry(boot, second, MESSAGE_ID=report.STOPPING, UNIT="aow-watch.service")

    def failed(self, boot, second, unit, result="exit-code"):
        return self.entry(boot, second, MESSAGE_ID=report.FAILED, UNIT=unit, UNIT_RESULT=result)

    def says(self, boot, second, unit, text):
        return self.entry(boot, second, _SYSTEMD_UNIT=unit, MESSAGE=text)

    def test_loss_of_power(self):
        clean = self.entry("b", 1990, MESSAGE_ID=report.SHUTDOWN)
        self.assertEqual([(e["what"], e["time"]) for e in self.found(clean)], [("cut", 1000)])
        self.assertEqual(self.found(self.down("a", 990), clean), [])
        self.assertEqual(self.found(now=5000 + 15 * 86400), [])         # too long ago

    def test_a_log_that_a_loss_of_power_damaged(self):
        """journalctl leaves a whole file out as soon as one of the things that it is asked for leads to a damaged place in it: what else was asked for with it is gone too."""
        log = [self.entry("b", 2100, MESSAGE_ID=report.FAILED, UNIT="agopenweb.service", UNIT_RESULT="watchdog", __MONOTONIC_TIMESTAMP="10"),
               {**self.down("b", 2000), "__MONOTONIC_TIMESTAMP": "90"}, self.entry("a", 990, MESSAGE_ID=report.SHUTDOWN, __MONOTONIC_TIMESTAMP="50")]
        asked = []

        def journal(*args):
            if "--list-boots" in args:
                return json.dumps([{"boot_id": b, "last_entry": last * 1000000} for b, last in (("a", 1000), ("b", 2000), ("c", 5000))])
            match = [a for a in args if not a.startswith("-")]
            asked.append(match)
            if any(a.startswith("PRIORITY=") for a in match):
                return ""
            return "\n".join(json.dumps(e) for e in log if all(any(e.get(k) == v for k, v in (m.split("=", 1) for m in match) if k == key) for key in {m.split("=", 1)[0] for m in match})) + "\n{cut o"
        with mock.patch.object(report, "journal", journal), mock.patch.object(report.time, "time", lambda: 5000):
            found = report.gather()
        self.assertEqual([(e["what"], e["time"]) for e in found], [("program", 2100)])      # before the end of its start, though the clock was set back in between
        self.assertTrue(any("_TRANSPORT=kernel" in m for m in asked) and any("_SYSTEMD_UNIT=aow-system.service" in m for m in asked), asked)
        self.assertEqual([m for m in asked if "+" in m], [])

    def test_parts(self):
        ends = self.down("a", 990), self.down("b", 1990)
        found = self.found(
            self.failed("a", 100, "agopenweb.service", "watchdog"),
            self.entry("a", 200, MESSAGE_ID=report.STOPPING, UNIT="agopenweb.service"), self.failed("a", 201, "agopenweb.service"),
            self.failed("a", 300, "aow-do@update.service"), self.says("a", 400, "aow-do@update.service", "job broke off: OSError"),
            self.failed("a", 500, "aow-do@install.service", "timeout"), self.failed("a", 600, "NetworkManager.service"),
            ends[0], self.failed("a", 995, "NetworkManager.service"),
            self.says("b", 1100, "aow-watch.service", "the page is silent for 31 s: starting the screen again (1)"),
            self.says("b", 1200, "aow-system.service", "warning: hot"), self.says("b", 1201, "aow-system.service", "state: warning: hot"),
            self.entry("b", 1300, _TRANSPORT="kernel", MESSAGE="Out of memory: Killed process 77 (chromium)"),
            self.entry("b", 1400, _TRANSPORT="kernel", MESSAGE="I/O error, dev sda, sector 5 op 0x0:(READ)"),
            self.entry("b", 1500, _TRANSPORT="kernel", MESSAGE=[1, 2]), ends[1])
        self.assertEqual([(e["time"], e["what"], e["name"]) for e in reversed(found)], [
            (100, "program", ""), (400, "part", "aow-do@update"), (500, "part", "aow-do@install"), (600, "part", "NetworkManager"),
            (1100, "screen", ""), (1200, "hot", ""), (1300, "memory", ""), (1400, "disk", "")])

    def test_links(self):
        s = "aow-system.service"
        found = self.found(
            self.says("a", 105, s, "link lost: gps"), self.says("a", 142, s, "link back: gps after 42 s"),
            self.says("a", 305, s, "link lost: gps"), self.says("a", 312, s, "link back: gps after 12 s"),
            self.says("a", 905, s, "link lost: steer"), self.down("a", 990),            # switched off with the tractor
            self.says("b", 1105, s, "link lost: imu"), self.says("b", 1990, s, "link back: imu after 9000 s"), self.down("b", 1995),
            self.says("c", 4905, s, "link lost: ntrip"))
        self.assertEqual([(e["time"], e["name"], e["seconds"]) for e in found],
                         [(4900, "ntrip", 100), (1100, "imu", 9000), (300, "gps", 12), (100, "gps", 42)])
        self.assertEqual([(r["name"], r["count"], r["time"], r["seconds"]) for r in report.summary(found)],
                         [("ntrip", 1, 4900, 100), ("gps", 2, 300, 42)])
        twice = self.found(*(self.says("a", n, s, "link lost: gps") for n in (105, 205)), self.says("a", 212, s, "link back: gps after 12 s"), self.down("a", 990), self.down("b", 1990))
        self.assertEqual([(r["time"], r["seconds"]) for r in report.summary(twice)], [(200, 12)])      # aow-system started anew between
        text = report.as_text(found)
        self.assertEqual(len(text.splitlines()), 5)
        self.assertIn("no signal: gps, 42 s", text)
        self.assertIn("nothing", report.as_text([]))


class Share(unittest.TestCase):
    """Fields from one machine to another, both here."""
    busy = 0

    def setUp(self):
        self.top = tempfile.mkdtemp(dir=TMP)
        self.files = []
        for name, data in (("Kis tábla/Boundary.txt", b"1" * 300_000), ("Kis tábla/" + "h" * 120 + "/x", b""), ("B/f", b"22")):
            path = f"{self.top}/from/{len(self.files)}"
            os.makedirs(os.path.dirname(path), exist_ok=True)
            pathlib.Path(path).write_bytes(data)
            self.files.append((name, path))

    def exchange(self, codes, files=None, room=10 ** 9, wait=10, sender=None):
        """Returns what the receiver ended with, and what each sender got."""
        listener = socket.create_server(("127.0.0.1", 0))
        port, end, got = listener.getsockname()[1], [], []

        def receiver():
            try:
                tls = share.receive("12345678", f"{self.top}/to", room, listener, lambda *_: None, wait)
                time.sleep(self.busy)
                share.finish(tls, {"added": 2, "kept": 0})
                end.append("done")
            except share.ShareError as e:
                end.append(str(e))
            finally:
                listener.close()
        t = threading.Thread(target=receiver)
        t.start()
        for code in codes:
            try:
                got.append((sender or share.send)(code, ["127.0.0.1"], files or self.files, lambda *_: None, port))
            except share.ShareError as e:
                got.append(str(e))
        t.join(30)
        return end, got

    def test_goes_over(self):
        self.assertEqual(self.exchange(["12345678"]), (["done"], [{"added": 2, "kept": 0}]))
        for name, path in self.files:
            self.assertEqual(pathlib.Path(f"{self.top}/to/Fields/{name}").read_bytes(), pathlib.Path(path).read_bytes())

    def test_a_slow_storage(self):
        """All of it is there, and the other machine puts it in its place and writes it out: on a cheap tablet that takes longer than a
        cable or a WiFi may be silent. The sending one said that it had failed."""
        self.busy = 2.5
        with mock.patch.object(share, "SILENT", 1):
            self.assertEqual(self.exchange(["12345678"]), (["done"], [{"added": 2, "kept": 0}]))

    def test_wrong_code(self):
        end, got = self.exchange(["87654321", "12345678"])
        self.assertEqual((end, got[0], got[1]), (["done"], "share-none", {"added": 2, "kept": 0}))

    def test_not_for_ever(self):
        end, got = self.exchange(["00000000"] * share.TRIES)
        self.assertEqual((end, set(got)), (["share-tries"], {"share-none"}))
        self.assertEqual(self.exchange([], wait=0.3)[0], ["share-time"])
        self.assertFalse(os.path.exists(f"{self.top}/to/Fields"))

    def test_no_room(self):
        self.assertEqual(self.exchange(["12345678"], room=100), (["disk-full"], ["share-full"]))

    def test_a_file_that_is_gone_meanwhile(self):
        def gone(code, hosts, files, report, port):
            return share.send(code, hosts, [*files, ("B/gone", f"{self.top}/none")], report, port)
        self.assertEqual(self.exchange(["12345678"], sender=gone), (["share-broken"], ["share-changed"]))

    def test_names_that_lead_elsewhere(self):
        for name in ("../../evil", "A/../../../evil", "/tmp/evil", "evil", ".hidden/f", "A//f", "A/..\\evil"):
            end, got = self.exchange(["12345678"], [(name, self.files[2][1])])
            self.assertEqual((end, got), (["share-broken"], ["share-broken"]), name)
        self.assertEqual([p for p in pathlib.Path(self.top).rglob("*evil*")], [])

    def test_links_and_half_a_transfer(self):
        def link(code, hosts, files, report, port):
            tls = share.connect(code, hosts, port)
            with tls.makefile("wb") as f:
                f.write(b'{"files": 1, "size": 0}\n')
                with tarfile.open(fileobj=f, mode="w|") as t:
                    m = tarfile.TarInfo("A/passwd")
                    m.type, m.linkname = tarfile.SYMTYPE, "/etc/passwd"
                    t.addfile(m)
            tls.close()

        def half(code, hosts, files, report, port):
            tls = share.connect(code, hosts, port)
            tls.sendall(b'{"files": 2, "size": 9000}\n' + b"x" * 700)
            tls.close()
        for bad in (link, half):
            self.assertEqual(self.exchange(["12345678"], sender=bad)[0], ["share-broken"])

    def test_around(self):
        hosts = share.around(["192.168.1.10", "192.168.1.11", "10.42.0.1"])
        self.assertEqual((len(hosts), hosts[0], "192.168.1.10" in hosts), (252 + 253, "192.168.1.1", False))


class LightTest(unittest.TestCase):
    """rootfs/usr/lib/aow/light.py"""
    def test_sun(self):
        # Budapest: noon at the two solstices, sunrise on 21 March 2026 at 5:45 local time
        for when, height in ((1782038700, 65.9), (1766313720, 19.1), (1774068300, -0.8)):
            self.assertAlmostEqual(light.sun(when, 47.5, 19.08), height, delta=0.7)
        self.assertAlmostEqual(light.sun(1782007200, -33.9, 151.2), 32.7, delta=0.7)       # winter noon in Sydney
        self.assertLess(light.sun(1782038700, -33.9, 151.2), -6)

    def test_place(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(light, "ZONES", d):
            pathlib.Path(f"{d}/zone.tab").write_text("# c\nHU\t+4730+01905\tEurope/Budapest\nUS\t+404251-0740023\tAmerica/New_York\tEastern\n")
            self.assertEqual([round(v, 2) for v in light.place("Europe/Budapest")], [47.5, 19.08])
            self.assertEqual([round(v, 2) for v in light.place("America/New_York")], [40.71, -74.01])
            self.assertIsNone(light.place("Etc/UTC"))

    def test_sensor_and_sun(self):
        with mock.patch.object(light, "place", lambda z: (47.5, 19.08) if z == "Europe/Budapest" else None):
            one = light.Light()
            noon, night = 1782038700, 1782038700 + 43200
            self.assertEqual(one.step(noon, "Europe/Budapest", 0), 1)       # a sensor that only ever says 0 is not believed
            self.assertEqual(one.step(noon, "Europe/Budapest", 5000), 1)
            self.assertEqual(one.step(noon, "Europe/Budapest", 0), 0)       # in the shed
            self.assertEqual(light.Light().step(night, "Europe/Budapest", None), 0)
            self.assertIsNone(light.Light().step(night, "Etc/UTC", None))
            steps = [one.step(noon, "Etc/UTC", v) for v in (30, 31, 32)]
            self.assertEqual(len(set(steps)), 1)            # does not follow every flicker

    def test_reads_the_sensor(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(light, "IIO", d):
            self.assertIsNone(light.lux())
            os.makedirs(f"{d}/iio:device0" if os.name == "posix" else f"{d}/x")
            if os.name == "posix":
                for k, v in (("raw", 400), ("offset", 0), ("scale", 0.5)):
                    pathlib.Path(f"{d}/iio:device0/in_illuminance_{k}").write_text(f"{v}\n")
                self.assertEqual(light.lux(), 200)

    def test_level(self):
        s = {**common.DEFAULTS, "brightness": 90, "dim": 30}
        try:
            common.write_json(common.LIGHT, {"f": 0.5})
            self.assertEqual(common.level_now(s), 90)
            self.assertEqual(common.level_now({**s, "auto": True}), 60)
        finally:
            os.unlink(common.LIGHT)
        self.assertEqual(common.level_now({**s, "auto": True}), 90)


class LockTest(unittest.TestCase):
    """The PIN of the owner."""
    def setUp(self):
        common.write_json(common.PIN, {"salt": "0a", "hash": common.pin_hash("2468", "0a")})
        self.addCleanup(lambda: os.path.exists(common.PIN) and os.unlink(common.PIN))
        self.lock = server.Lock()

    def refused(self, name, args=None):
        try:
            self.lock.job(name, args or {})
        except common.BadRequest as e:
            return str(e)

    def test_what_is_locked(self):
        for name, args in (("update", {}), ("pin", {"pin": ""}), ("fields-delete", {}), ("service-on", {}), ("settings", {"rotate": 90}), ("usb-import", {"what": "full"})):
            self.assertEqual(self.refused(name, args), "locked", name)
        for name, args in (("settings", {"volume": 10, "brightness": 30, "language": "hu", "auto": True}), ("settings", {"rotate": 0}),
                           ("usb-export", {}), ("usb-import", {"what": "fields"}), ("service-off", {}), ("remote-off", {}), ("cable", {})):
            self.assertIsNone(self.refused(name, args), name)

    def test_opens(self):
        self.lock.open({"pin": "2468"})
        self.assertIsNone(self.refused("update"))
        self.lock.until = float("-inf")
        self.assertEqual(self.refused("update"), "locked")
        os.unlink(common.PIN)
        self.assertIsNone(self.refused("update"))

    def test_guessing(self):
        got = []
        for pin in ("1", None, 2468, "0000", "1111", "2468"):
            with self.assertRaises(common.BadRequest) as e:
                self.lock.open({"pin": pin})
            got.append(str(e.exception))
        self.assertEqual(got, ["pin-wrong"] * 5 + ["pin-wait"])
        self.lock.later = 0
        self.assertEqual(self.lock.open({"pin": "2468"}), {})

    def test_no_kept_pin_fits_nothing(self):
        os.unlink(common.PIN)
        self.assertFalse(common.pin_fits(""))


class PlugsTest(unittest.TestCase):
    def test_short_losses(self):
        p = server.Plugs()
        self.assertEqual(p.step(0, {"e": (3, True)}), [])
        self.assertEqual(p.step(3, {"e": (4, True)}), ["cable lost: e for 0 s"])        # off and on between two looks
        self.assertEqual(p.step(6, {"e": (5, False)}), [])
        self.assertEqual(p.step(12, {"e": (5, True)}), ["cable lost: e for 6 s"])
        self.assertEqual(p.step(15, {}), [])
        self.assertEqual(p.step(18, {"e": (9, True)}), [])          # another adapter

    def test_what_is_no_cable(self):
        """A CAN adapter and a mobile modem are network cards as well. A short circuit on the implement's plug was told as a cable that
        lost contact, and with the modules' cable pulled out the modules were blamed, not the cable."""
        with tempfile.TemporaryDirectory() as net:
            for name, kind, more in (("eth0", 1, ""), ("can0", 280, ""), ("wwan0", 1, "DEVTYPE=wwan\n"), ("wwan1", 65534, ""), ("wlan0", 1, "DEVTYPE=wlan\n"), ("lo", 772, "")):
                os.makedirs(f"{net}/{name}/device" if name != "lo" else f"{net}/{name}")
                for file, text in (("type", f"{kind}\n"), ("uevent", more), ("carrier", "0\n"), ("carrier_down_count", "1\n")):
                    pathlib.Path(f"{net}/{name}/{file}").write_text(text)
            os.makedirs(f"{net}/wlan0/wireless")
            p, said = server.Plugs(), io.StringIO()
            with mock.patch.object(server, "NET", net, create=True), mock.patch.object(watch, "NET", net), contextlib.redirect_stderr(said):
                p.log()
                for name in os.listdir(net):
                    pathlib.Path(f"{net}/{name}/carrier").write_text("1\n")
                    pathlib.Path(f"{net}/{name}/carrier_down_count").write_text("2\n")
                p.log()
                self.assertEqual(said.getvalue(), "cable lost: eth0 for 0 s\n")
                self.assertEqual(watch.machine_now()[9:11], ["1", "2"])
            if helper:
                with mock.patch.object(helper, "NET", net), mock.patch.object(helper, "run", lambda *a: "[]"):
                    self.assertEqual([c["name"] for c in helper.cable_cards()], ["eth0"])

    def test_where_to_look(self):
        def lost(name, when, seconds=8):
            return {"time": when, "what": "lost", "name": name, "seconds": seconds}
        found = [lost("steer", 1000), lost("imu", 1002), lost("gps", 1003), lost("machine", 2000), lost("machine", 3000), lost("rtk", 3500),
                 {"time": 5000, "what": "cable", "name": "", "seconds": 4}, lost("steer", 5001), lost("machine", 5002), lost("steer", 9000, 4000)]
        self.assertEqual([(r["where"], r["count"], r["time"]) for r in report.contact(found)], [("machine", 2, 3000), ("cable", 1, 5000), ("all", 1, 1000)])


class Send(unittest.TestCase):
    """What leaves the machine when something went wrong, and only when the driver has agreed."""
    PRIVATE = ("Kis t\u00e1bla", "Fendt 724", "Our \"farm\", 5G", "kovacs", "geheim", "caster.example.net", "VRS_HU", "47.4979", "19.0402", "203.0.113.7", "2001:db8",
               "11:22:33:44:55:66", "Seller", "S3R1AL", "88.31", "101.77")
    LOG = """2026-12-27T10:00:01+0100 agopen agopenweb[9]: [Field] OpenFieldAsync: Kis t\u00e1bla at /data/agopenweb/AgOpenWeb/Fields/Kis t\u00e1bla
2026-12-27T10:00:02+0100 agopen agopenweb[9]: [Field] Set origin: 47.49791234, 19.04021234
2026-12-27T10:00:03+0100 agopen agopenweb[9]: origin latitude=47.4979 longitude: 19.0402
2026-12-27T10:00:04+0100 agopen agopenweb[9]: $GNGGA,100004.00,4729.8747,N,01902.4127,E,4,12,0.7,120.1,M,,M,,*5C
2026-12-27T10:00:05+0100 agopen agopenweb[9]: [NTRIP] connecting to caster.example.net:2101/VRS_HU as kovacs, http://kovacs:geheim@caster.example.net/
2026-12-27T10:00:06+0100 agopen NetworkManager[7]: <info> Config: added 'ssid' value 'Our "farm", 5G'
2026-12-27T10:00:07+0100 agopen NetworkManager[7]: <info> device (wlan0): Activation: connection 'Seller of eggs' has security
2026-12-27T10:00:08+0100 agopen wpa_supplicant[8]: wlan0: Trying to associate with 11:22:33:44:55:66 (SSID='Our "farm", 5G' freq=5180 MHz)
2026-12-27T10:00:09+0100 agopen NetworkManager[7]: <info> dhcp4 (wlan0): state changed, address=192.168.0.22, public 203.0.113.7, 2001:db8:1:2:3:4:5:6
2026-12-27T10:00:10+0100 agopen kernel: usb 1-1: SerialNumber: S3R1AL
2026-12-27T10:00:11+0100 agopen kernel: usb 1-1: idVendor=0403, idProduct=6001, bcdDevice= 6.00
2026-12-27T10:00:12+0100 agopen agopenweb[9]: [Pipeline] Cycle took 212 ms (3 fixes dropped), steer module 192.168.5.126 lost
2026-12-27T10:00:13+0100 agopen agopenweb[9]: [Guidance] track: (-88.31,-14.52)->(101.77,3.90) E[-88.31, 101.77]
"""

    def setUp(self):
        self.top = tempfile.mkdtemp(dir=TMP)
        self.app = f"{self.top}/agopenweb/AgOpenWeb"
        for d in ("Fields/Kis t\u00e1bla/jobs/2026-12-27_1", "Vehicles", "Tools", "../trace", "../../system/trace"):
            os.makedirs(f"{self.app}/{d}")
        common.write_json(f"{self.app}/appsettings.json", {"ntripCasterIp": "caster.example.net", "ntripMountPoint": "VRS_HU", "ntripUsername": "kovacs", "ntripPassword": "geheim",
                                                           "ntripCasterPort": 2101, "simulatorLatitude": 47.4979, "windowWidth": 1280, "lastUsedVehicleProfile": "Fendt 724"})
        common.write_json(f"{self.app}/Vehicles/Fendt 724.json", {"name": "Fendt 724", "wheelbase": 2.8, "antenna": {"height": 3.1}})
        self.now = time.time()
        day, at = time.strftime("%Y-%m-%d", time.localtime(self.now)), lambda s: time.strftime("%H:%M:%S", time.localtime(self.now - s)) + ".4"
        pathlib.Path(f"{self.app}/../trace/{day}.csv").write_text(
            "time;field;job;fix;east;north;ntripStatus\n" + "".join(f"{at(s)};Kis t\u00e1bla;2026-12-27_1;4;1234.5;-77.1;to caster.example.net {s}\n" for s in (9000, 60, 30)), encoding="utf-8")
        pathlib.Path(f"{self.top}/system/trace/{day}.csv").write_text(f"time;cpu;wifi\n{at(20)};12;-61\n", encoding="utf-8")
        self.sent = []
        self.settings = {**common.DEFAULTS, "reports": "yes"}
        self.fault = [{"time": self.now - 40, "what": "lost", "name": "gps", "seconds": 5}]

        def out(*cmd):
            if cmd[0] == "journalctl":
                return "" if "short-unix" in cmd else self.LOG
            return "802-11-wireless:Our \"farm\", 5G\n802-3-ethernet:Kabel\n" if cmd[0] == "nmcli" and "TYPE,NAME" in cmd else ""
        for p in (mock.patch.multiple(send, APP_DATA=self.app, DATA=self.top, SHARE=self.top, STATE=f"{self.top}/system/sent.json", out=out, seal=lambda data: data,
                                      post=lambda *a: self.sent.append(a), load_settings=lambda: self.settings),
                  mock.patch.object(records, "TRACE", f"{self.top}/agopenweb/trace"), mock.patch.object(report, "gather", lambda: self.fault),
                  contextlib.redirect_stdout(io.StringIO())):
            p.__enter__()
            self.addCleanup(p.__exit__, None, None, None)
        common.write_json(f"{self.top}/reports.json", {"address": "https://box.example"})

        self.known = {"machine": "0123456789abcdef", "until": self.now - 300}
        common.write_json(f"{self.top}/system/sent.json", self.known)

    def test_what_was_before_the_yes_is_not_sent(self):
        os.unlink(f"{self.top}/system/sent.json")
        send.main()
        self.assertEqual(self.sent, [])
        self.assertAlmostEqual(common.read_json(f"{self.top}/system/sent.json")["until"], time.time(), delta=20)
        send.main()
        self.assertEqual(self.sent, [])                 # its fault is older
        self.fault[0]["time"] = int(common.read_json(f"{self.top}/system/sent.json")["until"])       # in the same second: faults have whole ones
        send.main()
        self.assertEqual(len(self.sent), 1)
        self.settings["reports"] = "no"                 # and a yes after a no begins anew
        send.main()
        self.assertNotIn("until", common.read_json(f"{self.top}/system/sent.json"))

    def test_nothing_without_a_yes_a_fault_and_an_address(self):
        for answer in ("", "no"):
            self.settings["reports"] = answer
            send.main()
        self.settings["reports"] = "yes"
        common.write_json(f"{self.top}/reports.json", {"address": ""})
        send.main()
        self.assertEqual(self.sent, [])
        common.write_json(f"{self.top}/system/sent.json", self.known)
        common.write_json(f"{self.top}/reports.json", {"address": "https://box.example"})
        fault, self.fault = self.fault, []
        send.main()
        self.assertEqual(self.sent, [])
        self.fault = fault
        send.main()
        send.main()                                     # once a day
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(common.clean_settings({"reports": True})["reports"], "")

    def test_what_is_in_it_names_nobody_and_no_place(self):
        send.main()
        z = zipfile.ZipFile(io.BytesIO(self.sent[0][2]))
        everything = "\n".join([*z.namelist(), *(z.read(n).decode() for n in z.namelist())])
        for word in self.PRIVATE:
            self.assertNotIn(word, everything)
        for word in ("Cycle took 212 ms", "192.168.5.126", "192.168.0.22", "idVendor=0403", "freq=5180", '"wheelbase": 2.8', '"ntripCasterPort": 2101', "11:22:33-"):
            self.assertIn(word, everything)
        program = next(z.read(n).decode() for n in z.namelist() if n.startswith("program/"))
        self.assertEqual(program.splitlines()[0], "time;fix;ntripStatus")
        self.assertEqual(len(program.splitlines()), 3)      # not what was two hours before
        self.assertIn("system/", everything)

    def test_no_internet_and_a_full_box(self):
        def post(error):
            def f(*a):
                self.sent.append(a)
                raise error
            return mock.patch.object(send, "post", f)
        with post(OSError()):
            send.main()
            send.main()
        with post(send.urllib.error.HTTPError("", 503, "", {}, None)):
            send.main()
        self.assertEqual(len(self.sent), 3)             # tried again the next hour
        with post(send.urllib.error.HTTPError("", 429, "", {}, None)):
            send.main()
            send.main()
        self.assertEqual(len(self.sent), 4)             # refused: tomorrow
        self.assertNotIn("sent", common.read_json(f"{self.top}/system/sent.json"))

    def test_windows(self):
        w = send.windows([10000, 10100, 50000], 50010)
        self.assertEqual(w, [[49400, 50010], [9400, 10280]])
        many = send.windows(range(0, 1000000, 5000), 1000000)
        self.assertEqual(sum(b - a for a, b in many), send.TOGETHER)

    @unittest.skipUnless(HAS_OPENSSL and shutil.which("node"), "needs openssl and node")
    def test_the_way_to_the_reader(self):
        """Sealed, through the letter box, and opened again by whoever has the key: nobody else gets it."""
        top = tempfile.mkdtemp(dir=TMP)
        for d in ("keys", "reports", "tools", "tests", "rootfs/usr/share/aow"):
            os.makedirs(f"{top}/{d}")
        for f in ("reports/worker.js", "reports/read.py", "reports/wrangler.toml", "tools/make-report-key.sh", "tests/letterbox.mjs"):
            shutil.copy(TOP / f, f"{top}/{f}")
        subprocess.run(["sh", "tools/make-report-key.sh"], cwd=top, check=True, capture_output=True)
        owner = re.search('OWNER = "(.+)"', pathlib.Path(f"{top}/reports/wrangler.toml").read_text())[1]
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        common.write_json(f"{top}/reports/address.json", {"address": f"http://127.0.0.1:{port}"})
        box = subprocess.Popen(["node", f"{top}/tests/letterbox.mjs", str(port), owner], stdout=subprocess.PIPE, text=True)
        self.addCleanup(box.stdout.close)
        self.addCleanup(box.wait)
        self.addCleanup(box.kill)
        self.assertEqual(box.stdout.readline(), "open\n")
        real = importlib.util.module_from_spec(spec := importlib.util.spec_from_file_location("send_real", TOP / "rootfs/usr/lib/aow/send.py"))
        spec.loader.exec_module(real)
        real.SHARE, real.SPEED = f"{top}/rootfs/usr/share/aow", 10**9
        send.main()
        letter = real.seal(self.sent[0][2])
        self.assertNotIn(b"PK\x03\x04", letter)        # two letters alone come up by chance among so many
        for n in range(5):
            real.post(f"http://127.0.0.1:{port}", f"{n:016x}", letter)
        with self.assertRaises(send.urllib.error.HTTPError) as e:      # a second one on the same day
            real.post(f"http://127.0.0.1:{port}", f"{1:016x}", letter)
        self.assertEqual(e.exception.code, 429)
        for path in ("", "?name=r/2026-12-27/0000000000000001-0000000000000001"):
            with self.assertRaises(send.urllib.error.HTTPError) as e:
                send.urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/reports{path}")
            self.assertEqual(e.exception.code, 403)

        def read(*more):
            r = subprocess.run([sys.executable, f"{top}/reports/read.py", f"{top}/got", *more], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.splitlines()[-1]
        self.assertEqual(read(), "5 there, 5 new")
        got = os.listdir(f"{top}/got")
        self.assertEqual(len(got), 5)
        self.assertIn("Cycle took 212 ms", pathlib.Path(f"{top}/got/{got[0]}/journal/0.txt").read_text(encoding="utf-8"))
        self.assertEqual(read("--remove"), "5 there, 0 new")
        self.assertEqual(read(), "0 there, 0 new")


class Records(unittest.TestCase):
    def setUp(self):
        self.top = tempfile.mkdtemp(dir=TMP)
        app = f"{self.top}/AgOpenWeb"
        for name, value in (("APP_DATA", app), ("WORK", f"{app}/WorkLog"), ("TRACE", f"{self.top}/trace")):
            p = mock.patch.object(records, name, value)
            p.start()
            self.addCleanup(p.stop)

    def put(self, name, data):
        path = pathlib.Path(self.top, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    ROW = {"field": "Nagy & <tábla>", "job": "j", "kind": "", "sim": False, "vehicle": "Fendt", "tool": "", "from": "07:00", "to": "09:30", "moving": 5400, "working": 3600.5, "metres": 12340, "area": 25000}

    def test_work_days(self):
        self.assertEqual(records.work_days(), [])
        self.put("AgOpenWeb/WorkLog/2026-12-24.json", [self.ROW])
        self.put("AgOpenWeb/WorkLog/2026-12-25.json", [{**self.ROW, "sim": True, "area": -4}])
        for name, bad in (("2026-12-23.json", "[{"), ("2026-12-22.json", "[3]"), ("2026-12-21.json", {"a": 1}), ("2026-12-26.json.new", "[]"), ("2026-12-20.json", [{"area": "x"}])):
            self.put(f"AgOpenWeb/WorkLog/{name}", bad)
        days = records.work_days()
        self.assertEqual([d["day"] for d in days], ["2026-12-25", "2026-12-24"])
        self.assertEqual((days[0]["rows"][0]["sim"], days[0]["rows"][0]["area"]), (True, 0))

    def test_table(self):
        import xml.etree.ElementTree as ET
        f = io.BytesIO()
        records.write_table(f, records.table([{"day": "2026-12-25", "rows": [self.ROW]}, {"day": "2026-12-24", "rows": [self.ROW]}], [f"T{i}" for i in range(11)], "Work & log"))
        with zipfile.ZipFile(f) as z:
            for n in z.namelist():
                ET.fromstring(z.read(n))
            sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        rows = [["".join(c.itertext()) for c in r] for r in sheet.iter(f"{ns}row")]
        self.assertEqual(rows[0], [f"T{i}" for i in range(11)])
        self.assertEqual(rows[1], ["2026-12-24", "Nagy & <tábla>", "j", "Fendt", "", "07:00", "09:30", "1.5", "1.0", "2.5", "12.3"])
        self.assertEqual(rows[2][0], "2026-12-25")
        self.assertIn("6.18", records.table([{"day": "2026-12-25", "rows": [self.ROW]}], ["x"] * 11, "n", False)["xl/worksheets/sheet1.xml"])

    def test_what_is_saved_for_a_fault(self):
        self.put("AgOpenWeb/appsettings.json", {"ntripUsername": "me", "ntripPassword": "geheim", "agShareApiKey": "", "deep": [{"accessToken": "geheim"}], "isMetric": False})
        self.put("AgOpenWeb/other.json", "geheim")
        self.put("AgOpenWeb/Vehicles/Fendt.json", {"wheelbase": 2.8})
        self.put("trace/2026-12-25.csv", "now")
        self.put("AgOpenWeb/Recordings/2026-12-25_1.csv", "drive")
        os.utime(self.put("trace/2026-11-01.csv", "old"), (1000, 1000))
        self.put("AgOpenWeb/Fields/New/field.txt", "f")
        self.put("AgOpenWeb/Fields/New/jobs/j/job.json", "{}")
        self.put("AgOpenWeb/Fields/New/jobs/j/coverage.bin", "big")
        os.utime(self.put("AgOpenWeb/Fields/Old/field.txt", "f"), (1000, 1000))
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w") as z:
            records.add_program(z, 2000)
            self.assertEqual(sorted(z.namelist()), ["drive/2026-12-25_1.csv", "fields/New/field.txt", "fields/New/jobs/j/job.json", "program/2026-12-25.csv",
                                                    "settings/Vehicles/Fendt.json", "settings/appsettings.json"])
        with zipfile.ZipFile(f) as z:
            told = json.loads(z.read("settings/appsettings.json"))
            self.assertFalse(any(b"geheim" in z.read(n) for n in z.namelist()))
        self.assertEqual((told["ntripPassword"], told["agShareApiKey"], told["isMetric"]), ("(hidden)", "", False))
        self.assertFalse(records.metric())

    @unittest.skipUnless(os.name == "posix", "links")
    def test_no_links_are_followed(self):
        secret = self.put("secret", "geheim")
        os.makedirs(f"{self.top}/trace")
        os.symlink(secret, f"{self.top}/trace/2026-12-25.csv")
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w") as z:
            records.add_program(z, 0)
            records.put(z, "x", f"{self.top}/trace/2026-12-25.csv")
            self.assertEqual(z.namelist(), [])


class MachineTrace(unittest.TestCase):
    def test_lines(self):
        top = tempfile.mkdtemp(dir=TMP)
        trace = watch.Trace(top)
        for now in range(0, 200, 5):
            trace.step(1000 + now, lambda: [now, None, "x"])
        (name,), = [os.listdir(top)]
        lines = pathlib.Path(top, name).read_text().splitlines()
        self.assertEqual(lines[0], trace.HEADER)
        self.assertEqual([ln.split(";")[1] for ln in lines[1:]], [str(n) for n in range(0, 181, 10)])
        self.assertTrue(lines[1].endswith(";0;;x"))

    def test_oldest_go(self):
        top = tempfile.mkdtemp(dir=TMP)
        for i in range(70):
            pathlib.Path(top, f"2025-01-{i:02}.csv").touch()
        trace = watch.Trace(top)
        trace.step(100, lambda: [1])
        self.assertEqual(len(os.listdir(top)), trace.DAYS + 1)

    @unittest.skipUnless(os.path.exists("/proc/meminfo"), "Linux only")
    def test_values(self):
        with mock.patch.object(watch, "DATA", TMP):
            self.assertEqual(len(watch.machine_now()) + 1, len(watch.Trace.HEADER.split(";")))


class Terse(unittest.TestCase):
    def test_escapes(self):
        self.assertEqual(list(server.terse("*:My\\:Net\\\\x:70:WPA2\n")), [["*", "My:Net\\x", "70", "WPA2"]])

    def test_two_adapters(self):
        self.assertEqual(list(server.terse("a:1\n\nb:2\n")), [["a", "1"], ["b", "2"]])


class Browser(unittest.TestCase):
    """What Chromium is kept from (usr/lib/aow/browser)."""

    def refused(self, arch, call, *args):
        """Runs the filter as the kernel does: the error number a call gets, or 0."""
        code = list(struct.iter_unpack("<HBBI", (TOP / "rootfs/usr/share/aow/no-rtnetlink.bpf").read_bytes()))
        data = struct.pack("<IIQ6Q", call, arch, 0, *args, *[0] * (6 - len(args)))
        at = a = 0
        while True:
            op, yes, no, k = code[at]
            at += 1
            if op == 0x20:                                  # load a word
                a, = struct.unpack_from("<I", data, k)
            elif op == 0x15:                                # the same?
                at += yes if a == k else no
            else:
                self.assertEqual(op, 0x06)                  # done
                if k == 0x7FFF0000:                         # SECCOMP_RET_ALLOW
                    return 0
                self.assertEqual(k >> 16, 5)                # SECCOMP_RET_ERRNO
                return k & 0xFFFF

    def test_it_hears_of_no_address(self):
        pc, socket_, bind = 0xC000003E, 41, 49
        inet, netlink, raw, dgram, cloexec = 2, 16, 3, 2, 0o2000000
        for kind in (raw, raw | cloexec, dgram):
            self.assertEqual(self.refused(pc, socket_, netlink, kind, 0), 97)       # NETLINK_ROUTE: address family not supported
            self.assertEqual(self.refused(pc, socket_, netlink, kind, 15), 0)       # udev: a microphone, plugged in
        self.assertEqual(self.refused(pc, socket_, inet, 1, 0), 0)
        self.assertEqual(self.refused(pc, socket_, 1, 1, 0), 0)
        self.assertEqual(self.refused(pc, bind, netlink, raw, 0), 0)
        self.assertEqual(self.refused(0x40000003, socket_, netlink, raw, 0), 0)     # another numbering of the calls

    @unittest.skipUnless(shutil.which("sh") and shutil.which("awk"), "needs a shell")
    def test_a_monitor_that_comes_back_is_set_again(self):
        """Its plug was loose for a moment, or it was switched on later: it comes back as large as it is and not turned. A built-in screen never goes."""
        text = (TOP / "rootfs/usr/lib/aow/browser").read_text(encoding="utf-8")
        for name, sets in (("card0-HDMI-A-1", 2), ("card0-eDP-1", 1)):
            with tempfile.TemporaryDirectory() as top:
                top = top.replace("\\", "/")
                os.makedirs(f"{top}/drm/{name}")
                os.makedirs(f"{top}/bin")
                pathlib.Path(f"{top}/display.env").write_text("ROTATE=90\nSCALE=auto\n")
                pathlib.Path(f"{top}/drm/{name}/status").write_text("connected\n")
                script = text.replace("/sys/class/drm", f"{top}/drm").replace("/run/aow/display.env", f"{top}/display.env")
                # It ends by itself, with the part that looks for the monitor: what is only killed here leaves its children behind, for good.
                self.assertIn("while sleep 5", script)
                script = script[:script.index("until token=")].replace("while sleep 5", f'while "{top}/bin/sleep" 5') + "wait_for_test\nwait\n"
                for tool, does in (("wlr-randr", f'if [ $# = 0 ]; then printf "X-1 screen\\n    1920x1080 px, 60 Hz (preferred, current)\\n  Scale: %s\\n" "$(cat {top}/scale 2>/dev/null || echo 1)";'
                                                 f' else echo "$*" >>{top}/log; [ "$3" != --scale ] || echo "$4" >{top}/scale; fi'), ("sleep", f"[ ! -e {top}/end ] || exit 1; echo >{top}/looks; exec /bin/sleep 0.1"),
                                   ("wait_for_test", f"while [ -d {top} ] && [ ! -e {top}/end ]; do /bin/sleep 0.1; done")):
                    pathlib.Path(f"{top}/bin/{tool}").write_text(f"#!/bin/sh\n{does}\n", newline="\n")
                    os.chmod(f"{top}/bin/{tool}", 0o755)
                pathlib.Path(f"{top}/browser").write_text(script, newline="\n")
                run = subprocess.Popen(["sh", "-c", f'PATH="$(cd "{top}/bin" && pwd):$PATH"; exec sh "{top}/browser"'], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
                log = pathlib.Path(f"{top}/log")

                def said(n, seconds=5):
                    end = time.monotonic() + seconds
                    while time.monotonic() < end and (not log.exists() or log.read_text().count("--scale 1.25") < n):
                        time.sleep(0.05)
                    return log.read_text().count("--scale 1.25")
                try:
                    self.assertEqual(said(1), 1)
                    end = time.monotonic() + (20 if sets == 2 else 1)
                    while time.monotonic() < end and not os.path.exists(f"{top}/looks"):      # it has seen how it was set
                        time.sleep(0.05)
                    time.sleep(0.5)
                    self.assertEqual(said(1), 1)            # nothing has changed
                    os.unlink(f"{top}/scale")               # as the compositor makes it anew, too fast for a look at the plug
                    self.assertEqual(said(2, 20 if sets == 2 else 2), sets, name)
                    self.assertEqual(log.read_text().count("--transform 90"), sets)
                finally:
                    pathlib.Path(f"{top}/end").touch()
                    try:
                        run.wait(20)
                    finally:
                        run.kill()

    def test_the_filter_is_used(self):
        self.assertIn("\nexec setpriv --seccomp-filter=/usr/share/aow/no-rtnetlink.bpf /usr/bin/chromium ",
                      (TOP / "rootfs/usr/lib/aow/browser").read_text(encoding="utf-8"))

    def test_the_script_of_the_page_is_allowed(self):
        page = (TOP / "rootfs/usr/share/aow/ui/index.html").read_text(encoding="utf-8")
        own = re.findall(r"<script>(.*?)</script>", page, re.S)
        self.assertEqual(len(own), 1)
        self.assertEqual(server.SCRIPT, "sha256-" + base64.b64encode(hashlib.sha256(own[0].encode()).digest()).decode())
        self.assertLess(page.index("<script>"), page.index("<link"))      # before the first file that can be missing


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pathlib.Path(f"{TMP}/run/ui-token").write_text("secret-token")
        cls.httpd = server.Server(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        server.HOSTS.clear()
        server.HOSTS.add(f"localhost:{cls.port}")
        server.ORIGINS.clear()
        server.ORIGINS.add(f"http://localhost:{cls.port}")
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": f"localhost:{self.port}", **{k.replace("_", "-"): v for k, v in headers.items()}}
        c.request(method, path, body, {k: v for k, v in h.items() if v is not None})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_no_token_no_answer(self):
        for method, path in (("GET", "/api/state"), ("GET", "/"), ("GET", "/?k=wrong"), ("GET", "/api/job/update"),
                             ("POST", "/api/power")):
            self.assertEqual(self.ask(method, path, "{}" if method == "POST" else None)[0], 403, path)

    def test_foreign_host_and_origin(self):
        good = {"X_AOW_Token": "secret-token"}
        self.assertEqual(self.ask("GET", "/api/state", **good)[0], 200)
        self.assertEqual(self.ask("GET", "/api/state", **good, Host="evil.example")[0], 403)
        self.assertEqual(self.ask("GET", "/api/state", **good, Origin="http://localhost:5174")[0], 403)

    def test_page_and_files(self):
        self.assertEqual(self.ask("GET", "/?k=secret-token")[0], 200)
        self.assertEqual(self.ask("GET", "/ui/app.js")[0], 200)
        self.assertNotEqual(self.ask("GET", "/ui/../version.json")[0], 200)
        self.assertEqual(self.ask("GET", "/ui/mind.bin")[0], 404)       # an image without the helper

    def test_bad_requests(self):
        good = {"X_AOW_Token": "secret-token"}
        with mock.patch.object(server, "cmd", side_effect=AssertionError("nothing may run")):
            for path, body in (("/api/power", '{"what":"halt; rm"}'), ("/api/job/boot", "{}"), ("/api/job/install", "{}"),
                               ("/api/power", "[]"), ("/api/power", "not json")):
                self.assertEqual(self.ask("POST", path, body, **good)[0], 400, path + body)
        self.assertEqual(self.ask("POST", "/api/power", "x" * 70000, **good)[0], 403)
        # Only a question that was spoken is long: 16 seconds of sound.
        self.assertEqual(self.ask("POST", "/api/ask", json.dumps({"do": "x", "sound": "A" * 690000}), **good)[0], 400)
        self.assertEqual(self.ask("POST", "/api/ask", None, **good, Content_Length=str(700 * 1024 + 1))[0], 403)

    def test_usb_devices_with_their_numbers(self):
        with tempfile.TemporaryDirectory() as top:
            for name, files in (("1-1", {"bDeviceClass": "09", "idVendor": "1d6b", "idProduct": "0002", "product": "Hub"}),
                                ("1-2", {"bDeviceClass": "ff", "idVendor": "1a86", "idProduct": "7523", "product": "USB Serial"}),
                                ("1-3", {"bDeviceClass": "00", "idVendor": "04d8", "idProduct": "0053"})):
                os.makedirs(f"{top}/{name}")
                for k, v in files.items():
                    pathlib.Path(f"{top}/{name}/{k}").write_text(v + "\n")
            self.assertEqual(server.usb_devices(top), ["USB Serial (1a86:7523)", "04d8:0053"])

    def test_a_can_bus_where_nobody_answers(self):
        def told(rows):
            with mock.patch.object(server, "cmd", lambda *a, **k: rows if isinstance(rows, str) else json.dumps(rows)):
                return server.can_silent()
        self.assertTrue(told([{"kind": "fq_codel", "dev": "wlan0", "qlen": 0}, {"kind": "pfifo_fast", "dev": "can0", "qlen": 500}]))
        self.assertFalse(told([{"kind": "fq_codel", "dev": "wlan0", "qlen": 90}, {"kind": "pfifo_fast", "dev": "can0", "qlen": 1}]))
        self.assertFalse(told([{"kind": "noqueue", "dev": "can0"}]))
        self.assertFalse(told(""))

    def test_plain_wpa2_really_is(self):
        """NetworkManager offers WPA3 also for a network with pmf=1. And a router that refuses WPA3 is not waited for."""
        nets, done, chosen, state, code = {}, [], [], ["scanning"], {"AuthStatusCode": 0, "AssocStatusCode": 0}
        top = "/fi/w1/wpa_supplicant1"

        def out(*cmd):
            if cmd[1] == "call":
                chosen.append(cmd[-1])
                return ""
            if cmd[-1] == "State":
                return json.dumps({"type": "s", "data": state[0]})
            if cmd[-1] in code:
                return json.dumps({"type": "i", "data": code[cmd[-1]]})
            if cmd[1] == "set-property":
                done.append((cmd[3], *cmd[-3:]))
                nets[cmd[3]]["key_mgmt"] = cmd[-1]
                return ""
            path, name = cmd[4], cmd[-1]
            if name == "Properties" and path not in nets:
                return ""       # gone meanwhile
            data = {"Interfaces": [top + "/Interfaces/0"], "Networks": [*nets, "/gone"]}.get(name) or \
                {k: {"type": "s", "data": v} for k, v in nets[path].items()}
            return json.dumps({"type": "x", "data": data})
        with tempfile.TemporaryDirectory() as data, mock.patch.object(watch, "DATA", data), mock.patch.object(watch, "out", out), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            both = "WPA-PSK WPA-PSK-SHA256 FT-PSK SAE FT-SAE"
            nets |= {"/a": {"key_mgmt": both, "ieee80211w": "0", "psk": "topsecret1"}, "/b": {"key_mgmt": both, "ieee80211w": "1"},
                     "/c": {"key_mgmt": "SAE FT-SAE", "ieee80211w": "0"}}
            nets["/own"] = {"key_mgmt": both, "ieee80211w": "0", "mode": "2"}       # our own WiFi for other devices
            tries = {}
            state[0] = "4way_handshake"         # it is just being let in: not disturbed
            watch.without_wpa3(tries)
            self.assertEqual((done, chosen), ([], []))
            state[0] = "scanning"
            tries = watch.without_wpa3(tries)
            self.assertEqual((done, chosen), ([("/a", "key_mgmt", "s", "WPA-PSK")], ["/a"]))
            slow = tries
            for _ in range(2):          # it is still searching, or has just been asked: a router that did not refuse anything
                slow = watch.without_wpa3(slow)
                self.assertEqual(len(done), 1)
                state[0] = "authenticating"
            state[0] = "disconnected"
            tries = watch.without_wpa3(tries)       # still not in after 5 s: all but WPA3, and at once
            self.assertEqual((done[1:], chosen[1:]), ([("/b", "key_mgmt", "s", "WPA-PSK WPA-PSK-SHA256 FT-PSK")], ["/b"]))
            watch.without_wpa3(tries)
            self.assertEqual(len(done), 2)
            # The router has said no, and it is being searched for again: that is known at the first look.
            for which in code:
                nets["/b"]["key_mgmt"], state[0], code[which] = both, "associating", 1
                self.assertEqual(watch.without_wpa3({}), {"/b": 1})     # it is just being asked again
                state[0] = "scanning"
                watch.without_wpa3({})
                self.assertEqual((len(done), done[-1][0]), (3, "/b"))
                code[which] = 0
                del done[-1]
            # What a router said before is still there while the next one is searched for: that one is asked with WPA3 again.
            code["AuthStatusCode"], nets["/b"]["key_mgmt"] = 1, both
            tries = watch.without_wpa3({})
            self.assertEqual(done.pop()[0], "/b")
            nets["/d"] = {"key_mgmt": both, "ieee80211w": "1"}
            for _ in range(3):
                tries = watch.without_wpa3(tries)
                self.assertEqual(len(done), 2)
            watch.without_wpa3(tries)
            self.assertEqual(done.pop()[0], "/d")
        self.assertNotIn("topsecret1", said.getvalue())

    def test_a_router_that_wants_the_older_wifi(self):
        asked, now = [], [0.0]
        fake_dbus = mock.MagicMock()
        fake_dbus.DBusException = type("DBusException", (Exception,), {})
        fake_dbus.Dictionary = lambda d, signature: dict(d)
        fake_dbus.Int32 = int
        iface = fake_dbus.Interface.return_value

        def activate(con, *_):
            asked.append(dict(con["802-11-wireless-security"]))
            return "/p", "/a"
        iface.AddAndActivateConnection.side_effect = activate

        def connect(security, answer):
            asked.clear()
            iface.Delete.reset_mock()
            iface.Get.side_effect = lambda kind, _: answer("Active" in kind, asked[-1])
            fake = lambda *a, **_: {"connection": "", "device": "wlan0:wifi:disconnected:\n"}.get(a[-1], "")      # noqa: E731
            with mock.patch.object(server, "cmd", fake), mock.patch.dict(sys.modules, dbus=fake_dbus), \
                    mock.patch.object(server.time, "sleep", lambda s: now.__setitem__(0, now[0] + s)), \
                    mock.patch.object(server.time, "monotonic", lambda: now[0]):
                got = self.ask("POST", "/api/wifi/connect", json.dumps({"ssid": "farm", "password": "topsecret1", "security": security}),
                               X_AOW_Token="secret-token")
            return got[0], [a.get("pmf") for a in asked], iface.Delete.call_count
        self.assertEqual(connect("WPA2 WPA3", lambda link, a: (2 if a.get("pmf") == 1 else 4) if link else 50), (200, [None, 1], 1))
        self.assertEqual(connect("WPA2", lambda link, a: 2 if link else 50), (200, [None], 0))
        self.assertEqual(connect("WPA3", lambda link, a: 4 if link else 50), (400, [None], 1))
        self.assertEqual(connect("WPA2", lambda link, a: 1 if link else 50), (400, [None, 1], 2))       # says nothing at all
        begun = now[0]
        self.assertEqual(connect("WPA2 WPA3", lambda link, a: 1 if link else 70), (400, [None], 1))     # let in, but no address: no second way
        self.assertLess(now[0] - begun, 62)

    def test_a_known_router_that_is_slow_to_give_an_address(self):
        """Once it has let us in, it is not begun anew: that would only take longer."""
        now, asked = [0.0], []

        def sleep(t):
            now[0] += t

        def up(states):
            asked.clear()
            begun = now[0]

            def cmd(*a, **_):
                asked.append(a)
                at = next((v for t, v in reversed(states) if now[0] - begun >= t), 30)
                return f"GENERAL.STATE:{at} (x)\nGENERAL.CON-UUID:u1\n" if "show" in a else "wlan0:wifi:x:Farm\n" if a[-1] == "device" else ""
            with mock.patch.object(server, "cmd", cmd), mock.patch.object(server.time, "monotonic", lambda: now[0]), mock.patch.object(server.time, "sleep", sleep):
                try:
                    said = server.wifi_up("u1")
                except server.BadRequest as e:
                    said = str(e)
            return said, sum("up" in a for a in asked), round(now[0] - begun)
        self.assertEqual(up([(0, 30), (1, 50), (2, 70), (40, 100)]), (True, 1, 40))
        self.assertEqual(up([(0, 70), (40, 100)]), (True, 0, 40))           # it waits already: not disturbed
        self.assertEqual(up([(0, 30), (2, 70)]), ("wifi-no-address", 1, 60))
        with mock.patch.dict(sys.modules, address=mock.Mock(own=lambda _: here[0])), tempfile.TemporaryDirectory() as run, mock.patch.object(server, "RUN", run):
            here = ["192.168.0.22"]
            self.assertFalse(server.lent("wlan0"))
            common.write_json(f"{run}/lent-wlan0.json", {"address": "192.168.0.22/24"})
            self.assertTrue(server.lent("wlan0"))
            here[0] = ""        # another network by now, and that one gave nothing
            self.assertFalse(server.lent("wlan0"))
        with mock.patch.object(server, "lent", lambda card: card == "wlan0"):     # address.py found a way: that is as good
            self.assertEqual(up([(0, 30), (2, 70)]), (True, 1, 2))
            with mock.patch.object(server, "cmd", lambda *_, **__: "wlan0:wifi:connecting (getting IP configuration):Farm\nwlan1:wifi:connecting (x):B\n"):
                self.assertEqual([d["state"] for d in server.devices().values()], ["connected", "connecting"])
        self.assertEqual(up([(0, 50)]), (False, 1, 30))
        self.assertEqual(up([(0, 50), (5, 120)]), (False, 1, 5))

    def test_a_router_that_has_given_no_address_yet(self):
        """Let in is not connected: without an address there is no way out, and the page says so."""
        def look(state, ip, lent=False):
            def cmd(*a, **_):
                if "list" in a:         # it marks a network only when all is done, not while the address is still missing
                    return f"{'*' if state == 'connected' else ' '}:Farm:70:WPA2:5180 MHz:wlan0\n :Farm:40:WPA2:2437 MHz:wlan0\n :Other:90:WPA2:2412 MHz:wlan0\n"
                if a[-2:-1] == ("show",):
                    return f"IP4.ADDRESS[1]:{ip}\n" if ip else ""
                return f"wlan0:wifi:{state}:Farm\n" if a[-1] == "device" else "Farm:u1:802-11-wireless\n" if a[-1] == "connection" else "enabled\n"
            with mock.patch.object(server, "cmd", cmd), mock.patch.object(server, "lent", lambda _: lent), \
                    mock.patch.object(server, "battery", lambda: None), mock.patch.object(server, "warnings", lambda *_: []), \
                    mock.patch.object(server, "storage", lambda: (0, 0)):
                got, strip = server.wifi_list(), server.State()
                strip.refresh(0)
            return {n["ssid"]: (n["active"], n["waits"]) for n in got["networks"]}, got["page"], strip.value["wifi"]
        out, wait = {"Farm": (False, False), "Other": (False, False)}, {"Farm": (True, True), "Other": (False, False)}
        there, sign = {"Farm": (True, False), "Other": (False, False)}, {"ssid": "Farm", "signal": 70}
        self.assertEqual(look("disconnected", ""), (out, "", None))
        self.assertEqual(look("connecting (configuring)", ""), (out, "", None))         # not let in yet: the password can be wrong
        self.assertEqual(look("connecting (getting IP configuration)", ""), (wait, "", {**sign, "waits": True}))
        self.assertEqual(look("connected", ""), (wait, "", {**sign, "waits": True}))        # NetworkManager is content with IPv6
        page = "http://192.168.0.22:5174"
        self.assertEqual(look("connected", "192.168.0.22/24"), (there, page, {**sign, "waits": False}))
        self.assertEqual(look("connecting (getting IP configuration)", "192.168.0.22/24", True), (there, page, {**sign, "waits": False}))      # the one from last time

    @unittest.skipUnless(helper, "needs Linux")
    def test_what_is_heard_without_an_address(self):
        import address
        ip = lambda source, target: bytes([0x45]) + bytes(8) + bytes([17]) + bytes(10) + struct.pack("!HHHH", source, target, 8, 0)      # noqa: E731
        self.assertEqual(address.sort_out(4, 0x0800, ip(68, 67)), ["asked"])
        self.assertEqual(address.sort_out(1, 0x0800, ip(67, 68)), ["to all", "answered"])
        self.assertEqual(address.sort_out(0, 0x0800, ip(67, 68)), ["to us", "answered"])
        self.assertEqual(address.sort_out(2, 0x86dd, bytes(40)), ["to many"])
        self.assertEqual(address.sort_out(0, 0x0800, b""), ["to us"])
        self.assertEqual((address.sort_out(4, 0x0800, ip(53, 53)), address.sort_out(3, 0x0800, ip(67, 68))), ([], []))     # ours; for somebody else
        now, own, sent, open_ones = 0, "", [], []

        class Socket:
            def __init__(self):
                open_ones.append(self)

            def recvfrom(self, _):
                if not sent:
                    raise BlockingIOError
                return sent.pop(0)

            def getsockopt(self, *_):
                return struct.pack("II", 99, lost)

            def close(self):
                open_ones.remove(self)
        said, lost = io.StringIO(), 0
        with tempfile.TemporaryDirectory() as net, mock.patch.multiple(address, NET=net, RUN=net, own=lambda _: own, listen=lambda _: Socket()), contextlib.redirect_stdout(said):
            os.makedirs(f"{net}/wlan0/wireless")
            state = pathlib.Path(f"{net}/wlan0/operstate")
            state.write_text("up\n")
            ears = address.Ears()
            ears.step(0)
            sent += [(ip(68, 67), ("wlan0", 0x0800, 4, 1, b""))] * 3 + [(bytes(40), ("wlan0", 0x86dd, 0, 1, b""))] * 2
            own = "192.168.0.22"
            ears.step(5)                                    # quick enough: nothing to tell
            self.assertEqual((said.getvalue(), open_ones), ("", []))
            own = ""
            ears.step(10)
            sent += [(ip(68, 67), ("wlan0", 0x0800, 4, 1, b""))] * 3 + [(bytes(40), ("wlan0", 0x86dd, 0, 1, b""))] * 2
            ears.step(20)
            common.write_json(f"{net}/lent-wlan0.json", {})
            own = "192.168.0.22"                            # lent: the router has still not answered
            ears.step(30)
            self.assertEqual((said.getvalue(), len(open_ones)), ("", 1))
            sent += [(ip(67, 68), ("wlan0", 0x0800, 1, 1, b""))]
            os.unlink(f"{net}/lent-wlan0.json")
            ears.step(43)
            line = "an address after 33 s: asked 3 times, answered 1 times; heard 1 to all, 0 to many, 2 to us"
            self.assertEqual((said.getvalue().strip(), open_ones), (line, []))
            own, lost = "", 7
            for now in range(50, 200, 5):                   # never: told once, and it does not listen for ever
                ears.step(now)
            self.assertEqual((said.getvalue().strip().splitlines()[1:], open_ones), (["no address for 60 s: asked 0 times, answered 0 times; heard 0 to all, 0 to many, 0 to us; 7 not counted"], []))
            state.write_text("down\n")
            ears.step(200)
            state.write_text("up\n")
            ears.step(205)
            self.assertEqual(len(open_ones), 1)             # another joining, another look

    @unittest.skipUnless(helper, "needs Linux")
    def test_the_address_from_last_time(self):
        import address
        world = {"own": "", "arp": {"192.168.0.1": "aa", "192.168.0.22": ""}, "given": "", "con": "u1"}
        did = []

        def out(*cmd):
            if "show" in cmd:
                w = world
                return (f"GENERAL.CON-UUID:{w['con']}\nIP4.ADDRESS[1]:10.42.0.1/24\nIP4.ADDRESS[2]:192.168.0.22/24\nIP4.GATEWAY:192.168.0.1\nIP4.DNS[1]:192.168.0.1\n"
                        + (f"DHCP4.OPTION[1]:dhcp_lease_time = 5400\nDHCP4.OPTION[2]:ip_address = {w['given']}\n" if w["given"] else ""))
            did.append(cmd)
            return ""

        def run(cmd, **_):
            did.append(tuple(cmd))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with tempfile.TemporaryDirectory() as net, mock.patch.multiple(address, NET=net, KEEP=f"{net}/keep.json", RUN=net, out=out, own=lambda _: world["own"],
                                                                      who_has=lambda _, ip: world["arp"].get(ip, "")), \
                mock.patch.object(address.subprocess, "run", run), contextlib.redirect_stdout(io.StringIO()):
            os.makedirs(f"{net}/wlan0/wireless")
            state = pathlib.Path(f"{net}/wlan0/operstate")
            state.write_text("up\n")
            look = address.Address()
            look.step(0)
            look.step(10)
            self.assertEqual(did, [])                       # never seen before: nothing to lend
            world |= {"own": "192.168.0.22", "given": "192.168.0.22"}
            look.step(20)
            kept = common.read_json(f"{net}/keep.json")
            self.assertEqual({k: v for k, v in kept["u1"].items() if k != "at"},
                             {"address": "192.168.0.22/24", "gateway": "192.168.0.1", "dns": ["192.168.0.1"], "router": "aa"})
            world |= {"own": "", "given": ""}
            state.write_text("down\n")
            look.step(30)
            state.write_text("up\n")
            look.step(40)
            look.step(43)
            self.assertEqual(did, [])                       # the router has its time
            world["arp"]["192.168.0.22"] = "bb"             # somebody else has it now
            look.step(45)
            world["arp"] |= {"192.168.0.22": "", "192.168.0.1": "cc"}       # another router with the same address
            look.step(61)
            self.assertEqual(did, [])
            world["arp"]["192.168.0.1"] = "aa"
            look.step(77)
            self.assertEqual(did, [("nmcli", "device", "modify", "wlan0", "ipv4.addresses", "192.168.0.22/24", "ipv4.gateway", "192.168.0.1", "ipv4.dns", "192.168.0.1",
                                    "ipv4.dhcp-timeout", "infinity")])
            world["own"] = "192.168.0.22"
            look.step(110)
            self.assertEqual(len(did), 1)                   # still no word from the router
            world["given"] = "192.168.0.31"
            look.step(141)
            self.assertEqual(did[1], ("nmcli", "device", "modify", "wlan0", "ipv4.gateway", "", "ipv4.addresses", "", "ipv4.dns", ""))
            self.assertFalse(os.path.exists(f"{net}/lent-wlan0.json"))
            world |= {"own": "", "given": ""}
            look.step(200)
            look.step(210)                                  # lent again
            self.assertEqual(len(did), 3)
            look.step(241)                                  # gone without the card having been seen down: another network
            look.step(242)
            self.assertEqual(len(did), 4)
            os.unlink(f"{net}/lent-wlan0.json")
            kept["u1"]["at"] -= 15 * 86400                  # too long ago
            common.write_json(f"{net}/keep.json", kept)
            world |= {"own": "", "given": ""}
            address.Address().step(0)
            old = address.Address()
            old.step(0)
            old.step(10)
            self.assertEqual(len(did), 4)

    def test_an_address_is_noted_also_when_the_router_misses_the_question(self):
        import address
        asked, answers = [], ["", "aa", "aa"]

        def who(_, ip):
            asked.append(now)
            return answers.pop(0)
        with tempfile.TemporaryDirectory() as net, mock.patch.multiple(
                address, NET=net, KEEP=f"{net}/keep.json", RUN=net, own=lambda _: "192.168.0.22", who_has=who,
                out=lambda *_: "GENERAL.CON-UUID:u1\nIP4.ADDRESS[1]:192.168.0.22/24\nIP4.GATEWAY:192.168.0.1\n" + given):
            os.makedirs(f"{net}/wlan0/wireless")
            pathlib.Path(f"{net}/wlan0/operstate").write_text("up\n")
            given, look = "DHCP4.OPTION[1]:ip_address = 192.168.0.22\n", address.Address()
            for now in range(0, 600, 5):
                look.step(now)
            self.assertEqual((asked, list(common.read_json(f"{net}/keep.json", {}))), ([0, 15], ["u1"]))
            os.unlink(f"{net}/keep.json")
            given, look, told = "", address.Address(), []        # typed in: it is not asked about for ever
            with mock.patch.object(address, "about", side_effect=lambda _: told.append(now) or {"con": "u1", "given": False, "address": "", "gateway": "", "dns": []}):
                for now in range(0, 600, 5):
                    look.step(now)
            self.assertLess(len(told), 6)
            self.assertFalse(os.path.exists(f"{net}/keep.json"))

    def test_a_router_that_goes_while_its_old_address_is_in_use(self):
        """NetworkManager lets go of a WiFi that is gone only when the connection was all done. This one still asks for an
        address, and we have let it ask for ever: it would hold on to nothing, and join no other WiFi."""
        import address
        world, did = {"own": "", "con": "u1", "given": ""}, []

        def out(*cmd):
            if "show" in cmd:
                return f"GENERAL.CON-UUID:{world['con']}\n" + (f"DHCP4.OPTION[2]:ip_address = {world['given']}\n" if world["given"] else "")
            did.append(cmd)
            return ""

        def run(cmd, **_):
            world["own"] = "192.168.0.22"
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with tempfile.TemporaryDirectory() as net, mock.patch.multiple(address, NET=net, KEEP=f"{net}/keep.json", RUN=net, out=out, own=lambda _: world["own"],
                                                                      who_has=lambda _, ip: "aa" if ip.endswith(".1") else ""), \
                mock.patch.object(address.subprocess, "run", run), contextlib.redirect_stdout(io.StringIO()):
            os.makedirs(f"{net}/wlan0/wireless")
            state, lent = pathlib.Path(f"{net}/wlan0/operstate"), pathlib.Path(f"{net}/lent-wlan0.json")
            common.write_json(f"{net}/keep.json", {"u1": {"address": "192.168.0.22/24", "gateway": "192.168.0.1", "dns": [], "router": "aa", "at": int(time.time())}})
            look = address.Address()

            def at(now, up):
                state.write_text("up\n" if up else "dormant\n")
                look.step(now)

            def lend(now):
                world.update(own="", con="u1", given="")
                at(now, True)
                at(now + 5, True)
                self.assertTrue(lent.exists())
            lend(0)
            for now, up in (10, False), (20, False), (24, True), (30, False), (44, False):
                at(now, up)
            self.assertEqual((did, lent.exists()), ([], True))      # a short break: it goes on as before
            at(46, False)
            at(51, False)                   # it did not work: once more
            self.assertEqual(did, [("nmcli", "device", "modify", "wlan0", "ipv4.gateway", "", "ipv4.addresses", "", "ipv4.dns", "", "ipv4.dhcp-timeout", "1")] * 2)
            world.update(own="", con="")
            at(56, False)
            self.assertFalse(lent.exists())
            at(61, False)
            self.assertEqual(len(did), 2)
            lend(100)
            at(110, False)
            world["own"] = ""               # NetworkManager has let go by itself
            at(130, False)
            self.assertEqual((len(did), lent.exists()), (2, False))
            lend(200)
            at(210, False)
            world.update(own="10.0.0.5", con="u2", given="10.0.0.5")    # another WiFi, joined before that: its own settings stay
            at(214, True)                   # seen at once: a silent router can be there as well
            self.assertEqual((len(did), lent.exists()), (2, False))
            lend(300)
            for now, up in (310, False), (314, True), (344, True):
                at(now, up)
            self.assertEqual((len(did), lent.exists()), (2, True))      # the same one is back: it goes on
            world["con"] = ""               # no answer from NetworkManager: that tells nothing
            for now, up in (374, True), (380, False), (396, False):
                at(now, up)
            self.assertEqual((len(did), lent.exists()), (2, True))
            world["con"] = "u1"
            at(401, False)
            self.assertEqual(len(did), 3)

    def test_country_of_the_time_zone(self):
        table = "# x\nDE\t+5230+01322\tEurope/Berlin\tmost\nHU\t+4730+01905\tEurope/Budapest\n"
        for country, zone, expected in (("AT", "Europe/Budapest", "AT"), ("", "Europe/Budapest", "HU"), ("", "Europe/Berlin", "DE"), ("", "UTC", "00")):
            with mock.patch("builtins.open", mock.mock_open(read_data=table)):
                self.assertEqual(common.wifi_region({"country": country, "timezone": zone}), expected)

    def test_wifi_password_not_on_a_command_line(self):
        calls = []

        def fake(*a, **_):
            calls.append(a)
            return {"connection": "", "device": "wlan0:wifi:disconnected:\n"}.get(a[-1], "")
        fake_dbus = mock.MagicMock()
        fake_dbus.DBusException = type("DBusException", (Exception,), {})
        iface = fake_dbus.Interface.return_value
        iface.AddAndActivateConnection.return_value = ("/p", "/a")
        iface.Get.return_value = 2
        with mock.patch.object(server, "cmd", fake), mock.patch.dict(sys.modules, dbus=fake_dbus), \
                mock.patch.object(server.time, "sleep"):
            status, _ = self.ask("POST", "/api/wifi/connect", json.dumps(
                {"ssid": "farm", "password": "topsecret1", "security": "WPA2"}), X_AOW_Token="secret-token")
        self.assertEqual(status, 200)
        self.assertNotIn("topsecret1", str(calls))


@unittest.skipUnless(helper, "needs Linux")
class Helper(unittest.TestCase):
    def test_grubenv(self):
        p = f"{TMP}/grubenv"
        helper.grubenv_write(p, {"aow_slot": "B", "aow_trial": "1", "x": ""})
        self.assertEqual(os.path.getsize(p), 1024)
        self.assertEqual(helper.grubenv_read(p), {"aow_slot": "B", "aow_trial": "1"})

    def test_program_update_falls_back_after_three_tries(self):
        os.makedirs(f"{TMP}/data/apps/v2", exist_ok=True)
        exe = pathlib.Path(f"{TMP}/data/apps/v2/AgOpenWeb.Desktop")
        exe.write_text("")
        exe.chmod(0o755)
        common.write_json(f"{TMP}/data/apps/state.json", {"current": "v2", "trial": True, "tries": 0})
        seen = []
        for _ in range(5):
            helper.app_select()
            seen.append(pathlib.Path(f"{TMP}/run/app-dir").read_text())
        self.assertEqual(seen, [f"{TMP}/data/apps/v2"] * 3 + ["/opt/agopenweb"] * 2)

    def test_way_back_to_the_program_before(self):
        def chosen(slot="A"):
            with mock.patch.object(helper, "cmdline", return_value=slot):
                helper.app_select()
            return pathlib.Path(f"{TMP}/run/app-dir").read_text().rpartition("/")[2]
        for v in ("w1", "w2"):
            os.makedirs(f"{TMP}/data/apps/{v}", exist_ok=True)
            exe = pathlib.Path(f"{TMP}/data/apps/{v}/AgOpenWeb.Desktop")
            exe.write_text("")
            exe.chmod(0o755)
        path = f"{TMP}/data/apps/state.json"
        common.write_json(path, {"current": "w2", "previous": "w1", "trial": True, "tries": 0})
        self.assertEqual([chosen() for _ in range(5)], ["w2"] * 3 + ["w1"] * 2)
        # A new system in slot B is tried with its own program; back in A it is again the one of before.
        common.write_json(path, {**common.read_json(path), "slot": "A"})
        self.assertEqual([chosen("B"), chosen("B"), chosen("A")], ["agopenweb", "agopenweb", "w1"])

    def test_charge_limit(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(common, "SUPPLIES", d):
            self.assertFalse(helper.set_charge(True))           # no battery that can
            os.makedirs(f"{d}/BAT0")
            kept = {"charge_control_end_threshold": "90", "charge_control_start_threshold": "50", "charge_types": "Fast [Standard] Custom"}
            for k, v in kept.items():
                pathlib.Path(f"{d}/BAT0/{k}").write_text(v)

            def now():
                return [pathlib.Path(f"{d}/BAT0/{k}").read_text() for k in kept]
            helper.set_charge(True)
            helper.set_charge(True)         # the way back is still the first one
            self.assertEqual(now(), ["80", "75", "Custom"])
            helper.set_charge(False)
            self.assertEqual(now(), ["90", "50", "Standard"])

    def test_contact(self):
        c = helper.Contact()
        for t in range(5):
            c.heard(t, "steer")
            c.heard(t, "imu")
            got = c.step(t, True)
        self.assertEqual(got, {"cable": [0, True], "modules": [["imu", 0, True], ["steer", 0, True]]})
        for t in (5, 6, 7, 8):
            c.heard(t, "imu")
            got = c.step(t, True)
        self.assertEqual(got["modules"], [["imu", 0, True], ["steer", 1, False]])      # once
        c.heard(9, "steer")
        got = [c.step(t, False) for t in (10, 14, 18)][-1]
        self.assertEqual((got["cable"], got["modules"][0]), ([1, False], ["imu", 0, True]))         # not the module's fault
        self.assertEqual(c.step(19, True)["modules"], [["imu", 0, True], ["steer", 1, True]])

    def test_volume_is_told_again_when_it_did_not_change(self):
        said, told = ["Volume: 0.55", "Volume: 0.60"], []
        with mock.patch.object(helper, "in_session", lambda *c: told.append(c[3]) or True), \
                mock.patch.object(helper, "volume_now", lambda: said.pop(0)):
            self.assertTrue(helper.set_volume(60))
        self.assertEqual(told, ["0", "60%", "0", "61%", "60%"])       # the same level alone would change nothing

    def test_program_name_can_not_leave_its_directory(self):
        common.write_json(f"{TMP}/data/apps/state.json", {"current": "../../x"})
        helper.app_select()
        self.assertEqual(pathlib.Path(f"{TMP}/run/app-dir").read_text(), "/opt/agopenweb")

    def test_import_keeps_existing_and_skips_links(self):
        src, dst = f"{TMP}/stick/Fields", f"{common.APP_DATA}/Fields"
        for d in (f"{src}/A", f"{src}/B", f"{dst}/A"):
            os.makedirs(d)
        pathlib.Path(f"{src}/A/f").write_text("new")
        pathlib.Path(f"{dst}/A/f").write_text("old")
        pathlib.Path(f"{src}/B/f").write_text("b")
        os.symlink("/etc/passwd", f"{src}/B/link")
        helper.import_as_program(f"{TMP}/stick", False)
        self.assertEqual(pathlib.Path(f"{dst}/A/f").read_text(), "old")
        self.assertEqual(sorted(os.listdir(f"{dst}/B")), ["f"])

    def test_backup_brings_the_system_settings(self):
        top = f"{TMP}/backup"
        os.makedirs(top)
        wired = {"mode": "static", "address": "192.168.1.10", "prefix": "24", "gateway": ""}
        with mock.patch.object(helper, "apply_settings"), mock.patch.object(helper, "quiet") as quiet, \
                mock.patch.object(helper, "run", return_value="auto\n\n\n"), mock.patch("builtins.print"):
            common.write_json(common.SETTINGS, {"timezone": "Europe/Budapest", "volume": 20, "share": False, "brightness": 50})
            self.assertEqual(helper.carried_out()["wired"], {"mode": "auto"})
            self.assertFalse({"share", "brightness", "rotate", "scale"} & set(helper.carried_out()["settings"]))
            common.write_json(f"{top}/export.json", {"system": {"wired": wired, "settings": {
                "volume": 40, "timezone": "../../etc/passwd", "share": True, "brightness": 5}}})
            helper.carried_in(top, None)
            now = common.load_settings()
            self.assertEqual((now["volume"], now["timezone"], now["share"], now["brightness"]), (40, "Europe/Budapest", False, 50))
            self.assertIn("192.168.1.10/24", quiet.call_args_list[0].args)
            quiet.reset_mock()
            for bad in ({}, [], {"system": 1}, {"system": {"settings": [], "wired": {}}}, {"system": {"settings": {}, "wired": {"mode": "static", "address": "x"}}}):
                common.write_json(f"{top}/export.json", bad)
                helper.carried_in(top, None)
            quiet.assert_not_called()

    def test_vehicles_and_tools_on_a_stick(self):
        usb, here = f"{TMP}/usb2", common.APP_DATA
        ours, theirs = f"{usb}/AgOpenOS/fields_2026-12-24_10-00-00", f"{usb}/AgOpenWeb/export_2026-12-24_11-00-00"
        def put(path, text="{}"):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            pathlib.Path(path).write_text(text)
        def get(path):
            return pathlib.Path(path).read_text()
        for n in ("Blue.json", "Blue.AutoSteer.json", "Blue.Forward.csv", "Blue.json.bak", "Same.json", "Bad.json", ".x.json", "CON.json", "List.json"):
            put(f"{theirs}/Vehicles/{n}", {"Bad.json": "{", "List.json": "[]"}.get(n, '{"new": 1}'))
        put(f"{theirs}/Tools/Plough.json")
        os.symlink("/etc/passwd", f"{theirs}/Tools/Link.json")
        put(f"{ours}/export.json")
        put(f"{ours}/Fields/OnStick/f")
        put(f"{here}/Vehicles/blue.json", '{"old": 1}')
        put(f"{here}/Vehicles/Same.json", '{"new": 1}')
        left = [f"{here}/Vehicles/Blue (2).{e}" for e in ("RtkBridge.csv", "AutoSteer.json.bak", "json.bak")]
        for path in left:
            put(path, '{"of": "a deleted one"}')
        put(f"{here}/Tools/Drill.json")
        self.assertEqual(helper.find_exports(usb), [theirs, ours])
        self.assertEqual([(v["name"], v["same"]) for v in helper.describe_profiles(theirs, "vehicles")], [("Blue", False), ("Same", True)])
        self.assertEqual(helper.profile_names(theirs, "tools"), ["Plough"])
        self.assertEqual(helper.profile_names(theirs, "vehicles", ["../Tools/Plough", "Blue"]), ["Blue"])

        @contextlib.contextmanager
        def stick(write):
            yield usb

        def as_program(what, spec):
            with mock.patch("builtins.print") as said:
                helper.import_all_as_program(json.loads(json.dumps(spec)))
            return json.loads(said.call_args.args[0])
        with mock.patch.object(helper, "usb_mounted", stick), mock.patch.object(helper, "as_program", as_program), mock.patch.object(helper, "run"):
            report = lambda *_: None      # noqa: E731
            self.assertEqual(helper.job_usb_import({"what": "machines"}, report), {"added": 2, "kept": 1})
            self.assertEqual((get(f"{here}/Vehicles/blue.json"), get(f"{here}/Vehicles/Blue (2).json")), ('{"old": 1}', '{"new": 1}'))
            self.assertTrue(os.path.exists(f"{here}/Vehicles/Blue (2).Forward.csv"))
            self.assertEqual([p for p in left if os.path.exists(p)], [])
            self.assertEqual(helper.job_usb_import({"what": "machines"}, report), {"added": 0, "kept": 3})      # not a third one
            self.assertFalse(os.path.exists(f"{here}/Fields/OnStick"))
            self.assertEqual(helper.job_usb_import({"what": "fields"}, report)["added"], 1)        # the very newest holds none
            put(f"{usb}/AgOpenOS/fields_2026-12-25_10-00-00/export.json")
            put(f"{usb}/AgOpenOS/fields_2026-12-25_10-00-00/Fields/OnStick/f")
            self.assertEqual(helper.job_usb_import({"what": "machines"}, report), {"added": 0, "kept": 3})
            shutil.rmtree(f"{usb}/AgOpenOS/fields_2026-12-25_10-00-00")
            r = helper.job_usb_export({"what": "fields", "vehicles": ["Blue (2)", "../x"], "tools": []}, report)
            self.assertEqual((r["files"], sorted(os.listdir(f"{usb}/AgOpenOS/{r['folder']}/Vehicles"))), (3, ["Blue (2).AutoSteer.json", "Blue (2).Forward.csv", "Blue (2).json"]))
            with self.assertRaises(common.BadRequest):
                helper.job_usb_export({"what": "fields", "names": [], "vehicles": ["none"]}, report)
        self.assertIsNone(helper.profile_place(theirs, "vehicles", "Blue"))
        put(f"{here}/Vehicles/Blue (2).Forward.csv", "learnt since")
        self.assertIsNone(helper.profile_place(theirs, "vehicles", "Blue"))
        put(f"{theirs}/Vehicles/Blue.AutoSteer.json", '{"tuned": 1}')       # the same tractor, steering tuned on the other one
        self.assertEqual(helper.profile_place(theirs, "vehicles", "Blue"), "Blue (3)")
        put(f"{theirs}/Vehicles/{'x' * 64}.json", '{"new": 2}')
        put(f"{here}/Vehicles/{'x' * 64}.json")
        self.assertEqual(helper.profile_place(theirs, "vehicles", "x" * 64), "x" * 60 + " (2)")

    def test_fields_one_by_one(self):
        fields = f"{common.APP_DATA}/Fields"
        for n in ("One", "Two", ".hidden"):
            os.makedirs(f"{fields}/{n}")
            pathlib.Path(f"{fields}/{n}/f").write_text("12345")
        os.symlink("/etc", f"{fields}/Link")
        names = helper.field_names(common.APP_DATA)
        self.assertTrue({"One", "Two"} <= set(names) and not {".hidden", "Link"} & set(names))
        self.assertEqual(helper.field_names(common.APP_DATA, ["../Fields/One", "Link", "..", "", ".hidden", "Two"]), ["Two"])
        self.assertEqual(helper.describe(f"{fields}/One", "One")["size"], 5)
        with mock.patch("builtins.print") as said:
            helper.delete_as_program(["One", "../..", "Link", "gone"])
        self.assertEqual(json.loads(said.call_args.args[0]), {"deleted": 1})
        kept = helper.kept_copies()
        self.assertEqual(helper.field_names(f"{helper.KEPT}/{kept[0]}"), ["One"])
        with mock.patch.object(helper, "as_program", side_effect=lambda what, spec: spec):
            self.assertEqual(helper.job_fields_restore({"parts": [{"from": kept[0], "names": ["One"]}, {"from": "../x"}]}, None),
                             {"parts": [{"src": f"{helper.KEPT}/{kept[0]}", "names": ["One"]}]})
            with self.assertRaises(common.BadRequest):
                helper.job_fields_restore({"parts": [{"from": "../../etc", "names": ["x"]}]}, None)
        self.assertFalse(os.path.exists(f"{fields}/One"))
        self.assertTrue(os.path.exists(f"{fields}/Two/f") and os.path.exists("/etc/passwd"))

    def test_a_copy_of_the_fields_each_day(self):
        top = tempfile.mkdtemp(dir=TMP)
        field = pathlib.Path(f"{top}/AgOpenWeb/Fields/F")
        os.makedirs(field)
        (field / "a").write_text("1")
        (field / "b").write_text("same")
        day, real = [1], time.strftime
        with mock.patch.object(helper, "APP_DATA", f"{top}/AgOpenWeb"), mock.patch.object(helper, "KEPT", f"{top}/kept"), \
                mock.patch.object(helper, "ROOM", 0), \
                mock.patch.object(helper.time, "strftime", side_effect=lambda f: real(f, time.gmtime(1.8e9 + day[0] * 86400))):
            def keep():
                with helper.kept_locked():
                    helper.keep_as_program()
                return helper.kept_copies()
            self.assertEqual(len(keep()), 1)
            day[0] = 2
            self.assertEqual(len(keep()), 1)            # nothing has changed
            (field / "a").write_text("22")
            got = keep()
            self.assertEqual(len(got), 2)
            new, old = (f"{top}/kept/{n}/Fields/F" for n in got)
            self.assertTrue(os.path.samefile(f"{new}/b", f"{old}/b"))
            self.assertFalse(os.path.samefile(f"{new}/b", field / "b"))
            self.assertEqual((pathlib.Path(f"{new}/a").read_text(), pathlib.Path(f"{old}/a").read_text()), ("22", "1"))
            (field / "a").write_text("333")
            self.assertEqual(len(keep()), 2)            # one a day
            for day[0] in range(3, 12):
                (field / "a").write_text("x" * day[0] * 2)
                got = keep()
            self.assertEqual(len(got), 5)
            os.makedirs(f"{top}/kept/.part/Fields")     # left from a power cut
            with mock.patch.object(helper, "ROOM", 10 ** 18):
                self.assertEqual(keep(), [])            # the copies make room for work
            self.assertFalse(os.path.exists(f"{top}/kept/.part"))

    def test_copies_after_a_clock_that_ran_ahead(self):
        top = tempfile.mkdtemp(dir=TMP)
        field = pathlib.Path(f"{top}/AgOpenWeb/Fields/F")
        os.makedirs(field)
        day, real = [0], time.strftime
        with mock.patch.object(helper, "APP_DATA", f"{top}/AgOpenWeb"), mock.patch.object(helper, "KEPT", f"{top}/kept"), \
                mock.patch.object(helper, "ROOM", 0), mock.patch.object(helper, "FULL", 0), mock.patch("builtins.print"), \
                mock.patch.object(helper.time, "strftime", side_effect=lambda f: real(f, time.gmtime(1.8e9 + day[0] * 86400))):
            def keep(at):
                day[0] = at
                (field / "a").write_text("x" * (at + 1000 + len(os.listdir(f"{top}/kept")) if os.path.isdir(f"{top}/kept") else 1))
                with helper.kept_locked():
                    helper.keep_as_program()
                return helper.kept_copies()
            for at in range(365, 370):
                ahead = keep(at)
            self.assertEqual(len(ahead), 5)
            for at in range(1, 4):
                got = keep(at)
                self.assertIn(real("auto_%Y-%m-%d", time.gmtime(1.8e9 + at * 86400)), got[0])        # the new one is the newest, and stays
                self.assertEqual(keep(at), got)         # and one a day it is
            self.assertEqual((len(got), len(set(got) - set(ahead))), (5, 3))

    def test_a_deleted_field_is_kept_while_there_is_room_to_work(self):
        top = tempfile.mkdtemp(dir=TMP)
        for free, stays in ((1.4e9, ["deleted"]), (0.4e9, []), (9e9, ["auto", "deleted"])):
            shutil.rmtree(f"{top}/kept", ignore_errors=True)
            os.makedirs(f"{top}/kept/auto_2026-12-01_08-00-00/Fields/F")
            os.makedirs(f"{top}/AgOpenWeb/Fields/F")
            with self.subTest(free=free), mock.patch.object(helper, "APP_DATA", f"{top}/AgOpenWeb"), mock.patch.object(helper, "KEPT", f"{top}/kept"), \
                    mock.patch.object(helper.shutil, "disk_usage", lambda _: mock.Mock(free=free)), mock.patch("builtins.print"):       # noqa: B023
                helper.delete_as_program(["F"])
                self.assertEqual(sorted(n.split("_")[0] for n in helper.kept_copies()), stays)
                with helper.kept_locked():      # and at the next start, too
                    helper.keep_as_program()
                self.assertEqual(sorted(n.split("_")[0] for n in helper.kept_copies()), stays)

    def test_repair_waits_for_the_check_of_the_data(self):
        for code, good in ((0, True), (1, True), (2, True), (4, False), (8, False)):
            with self.subTest(code=code), mock.patch.object(helper.subprocess, "run", return_value=mock.Mock(returncode=code, stdout="", stderr="")) as ran, \
                    mock.patch("builtins.print"):
                self.assertEqual(helper.data_checked("/dev/x4"), good)
                self.assertEqual((ran.call_args.args[0], ran.call_args.kwargs.get("timeout")), (["e2fsck", "-fy", "/dev/x4"], None))

    def test_newest_export_first(self):
        usb = tempfile.mkdtemp(dir=TMP)
        for n in ("fields_2026-01-05_10-00-00", "backup_2026-03-01_10-00-00", "auto", "other"):
            os.makedirs(f"{usb}/AgOpenOS/{n}")
            pathlib.Path(f"{usb}/AgOpenOS/{n}/export.json").write_text("{}")
        for when, first in ((1.7685e9, "backup_2026-03-01_10-00-00"), (1.8e9, "auto")):
            os.utime(f"{usb}/AgOpenOS/auto/export.json", (when, when))
            got = [os.path.basename(p) for p in helper.find_exports(usb)]
            self.assertEqual((got[0], len(got)), (first, 3))

    def test_refresh_copy(self):
        top = tempfile.mkdtemp(dir=TMP)
        src, dst = pathlib.Path(f"{top}/a"), pathlib.Path(f"{top}/b")
        os.makedirs(src / "x")
        (src / "x/1").write_text("one")
        (src / "2").write_text("two")
        os.symlink("/etc/passwd", src / "link")
        self.assertEqual(helper.refresh_copy(str(src), str(dst)), 2)
        self.assertEqual(helper.refresh_copy(str(src), str(dst)), 0)
        (src / "2").write_text("three")
        os.unlink(src / "x/1")
        self.assertEqual(helper.refresh_copy(str(src), str(dst)), 1)
        self.assertEqual((sorted(os.listdir(dst)), (dst / "2").read_text(), (dst / "x/1").read_text()), (["2", "x"], "three", "one"))

    def test_files_that_go_meanwhile(self):
        """The program saves beside a file and renames: that is no error here, but it is one on a stick."""
        top = tempfile.mkdtemp(dir=TMP)
        src = pathlib.Path(f"{top}/F")
        os.makedirs(src)
        for n in "abc":
            (src / n).write_text(n)
        real = os.lstat

        def lstat(p, *a, **k):
            if str(p) == str(src / "b"):
                raise FileNotFoundError(2, "gone", p)
            return real(p, *a, **k)

        def listed(*_a, **_k):
            return iter(["a", "b", "c"])
        os.unlink(src / "b")
        with mock.patch.object(helper, "plain_files", listed):
            self.assertEqual(helper.copy_tree(str(src), f"{top}/1", moving=True), 2)
            self.assertEqual(helper.refresh_copy(str(src), f"{top}/2"), 2)
            self.assertEqual(helper.describe(str(src), "F")["size"], 2)
            self.assertRaises(FileNotFoundError, helper.copy_tree, str(src), f"{top}/3")
            self.assertRaises(FileNotFoundError, helper.bring_in, str(src), f"{top}/4")
        self.assertFalse(os.path.exists(f"{top}/4"))
        (src / "b").write_text("b")
        with mock.patch.object(helper.os, "lstat", lstat), mock.patch.object(helper.os.path, "lexists", lambda p: str(p) != str(src / "b")):
            self.assertEqual(list(helper.plain_files(str(src), True)), ["a", "c"])
        with self.assertRaises(OSError):
            list(helper.plain_files(f"{top}/not there"))        # a stick that was pulled out
        self.assertEqual(list(helper.plain_files(f"{top}/not there", True)), [])

    def test_the_same_program_version_again(self):
        """The way back still leads to the one before it."""
        apps = tempfile.mkdtemp(dir=TMP)
        payload = mock.Mock(manifest={"version": "v2"}, files=lambda: iter(()))
        for d in ("v1", "v2"):
            os.makedirs(f"{apps}/{d}")
        with mock.patch.object(helper, "proven"), mock.patch.object(helper, "APPS", apps), mock.patch.object(helper, "run"), mock.patch.object(helper.tarfile, "open") as t:
            t.return_value.__enter__.return_value.extractall.side_effect = \
                lambda d, filter: (os.makedirs(d), pathlib.Path(f"{d}/AgOpenWeb.Desktop").write_text(""))       # noqa: A002
            common.write_json(f"{apps}/state.json", {"current": "v1"})
            for _ in range(2):
                helper.update_app(payload, None)
                state = common.read_json(f"{apps}/state.json")
                self.assertEqual((state["current"], state["previous"]), ("v2", "v1"))
            t.return_value.__enter__.return_value.extractall.side_effect = OSError(28, "full")
            self.assertRaises(OSError, helper.update_app, payload, None)
            self.assertFalse(os.path.exists(f"{apps}/new"))

    @contextlib.contextmanager
    def slots(self, running="A", **env):
        """A machine with two systems on its disk. what is written where goes into .log, in order."""
        top = tempfile.mkdtemp(dir=TMP)
        for d in ("esp/agopenos/A", "esp/agopenos/B", "apps", "run"):
            os.makedirs(f"{top}/{d}")
        for slot in "AB":
            for n in ("vmlinuz", "initrd.img", "version.json"):
                pathlib.Path(f"{top}/esp/agopenos/{slot}/{n}").write_text(f"old {n}")
            pathlib.Path(f"{top}/slot{slot}").write_text("old system")
        grub = f"{top}/esp/agopenos/grubenv"
        helper.grubenv_write(grub, {"aow_slot": running, **env})
        at = mock.Mock(top=top, esp=f"{top}/esp/agopenos", state=f"{top}/apps/state.json", running=running, env=lambda: helper.grubenv_read(grub))
        with mock.patch.multiple(helper, ESP=f"{top}/esp", APPS=f"{top}/apps", RUN=f"{top}/run", SYSRUN=f"{top}/run", run=mock.DEFAULT,
                                 own_disk=lambda: ("/dev/x", {"AOW-ESP": "esp", "AOW-A": f"{top}/slotA", "AOW-B": f"{top}/slotB"}),
                                 mounted=lambda *_: contextlib.nullcontext(), cmdline=lambda _: at.running,
                                 is_live=lambda: False, set_volume=mock.DEFAULT, set_charge=mock.DEFAULT), \
                mock.patch.multiple(helper.os, create=True, posix_fadvise=mock.DEFAULT, POSIX_FADV_DONTNEED=4), mock.patch.object(helper.time, "sleep"), \
                mock.patch.object(helper.urlrequest, "urlopen"), mock.patch.object(helper.os.path, "getmtime", return_value=time.time()):
            yield at

    @staticmethod
    def system_update(version="v9", stops_at=None):
        """stops_at: the file at which the power goes."""
        def files():
            for name in ("vmlinuz", "initrd.img", "rootfs.squashfs"):
                data = f"new {name}".encode()
                src = io.BytesIO(data)
                if name == stops_at:
                    src = mock.Mock(read=mock.Mock(side_effect=[data[:3], KeyboardInterrupt]))
                yield name, len(data), hashlib.sha256(data).hexdigest(), src
        return mock.Mock(manifest={"version": version, "type": "system"}, files=files)

    @staticmethod
    def confirm(at, app="/opt/agopenweb"):
        pathlib.Path(f"{at.top}/run/app-dir").write_text(app)
        with contextlib.redirect_stdout(io.StringIO()):
            helper.health()

    def test_a_half_written_system_is_never_started(self):
        # The one that would be started next is written anew; the one on trial begins to overwrite the only good one.
        for running, env in (("A", {"aow_slot": "B", "aow_trial": "1"}), ("B", {"aow_failed": "1"}), ("A", {})):
            other = "A" if running == "B" else "B"
            for name in ("vmlinuz", "initrd.img", "rootfs.squashfs"):
                with self.subTest(running=running, env=env, name=name), self.slots(running, **env) as at:
                    pathlib.Path(f"{at.top}/run/good-start").touch()
                    self.assertRaises(KeyboardInterrupt, helper.update_system, self.system_update(stops_at=name), lambda *_: None)
                    self.assertEqual(at.env(), {"aow_slot": running})
                    # Nor by hand out of the menu: without a kernel it can not.
                    self.assertEqual(os.path.exists(f"{at.esp}/{other}/vmlinuz"), False)
                    self.assertEqual(os.path.exists(f"{at.esp}/{other}/version.json"), False)
                    helper.update_system(self.system_update(), lambda *_: None)
                    self.assertEqual(at.env(), {"aow_slot": other, "aow_trial": "1"})
                    self.assertEqual(sorted(os.listdir(f"{at.esp}/{other}")), ["initrd.img", "version.json", "vmlinuz"])
                    self.assertEqual(pathlib.Path(f"{at.esp}/{other}/vmlinuz").read_text(), "new vmlinuz")

    def test_the_only_good_system_is_not_overwritten(self):
        """The new one runs on trial, or by hand, and has not been confirmed: a restart leads back to the other one."""
        app = mock.Mock(manifest={"version": "v6"}, files=lambda: iter(()))
        for env in ({"aow_trial": "1", "aow_tried": "1"}, {"aow_slot": "A"}):
            with self.subTest(env=env), self.slots("B", **env) as at:
                common.write_json(at.state, {"current": "v5", "slot": "A"})
                was = at.env()
                for update, payload in ((helper.update_system, self.system_update()), (helper.update_app, app)):
                    with self.assertRaisesRegex(common.BadRequest, "not-proven"):
                        update(payload, lambda *_: None)
                self.assertEqual((at.env(), common.read_json(at.state)), (was, {"current": "v5", "slot": "A"}))
                self.assertEqual(pathlib.Path(f"{at.esp}/A/vmlinuz").read_text(), "old vmlinuz")
                self.confirm(at)
                helper.update_system(self.system_update(), lambda *_: None)
                self.assertEqual(at.env(), {"aow_slot": "A", "aow_trial": "1"})
        with self.slots("A") as at:     # the one that is always started may be repaired, also when its program is broken
            helper.update_system(self.system_update(), lambda *_: None)

    def test_a_new_version_that_was_switched_off_early_is_tried_once_more(self):
        """The map was there, and the driver switched off before the start was confirmed. That is no version that does not start."""
        def cut_short(at, looks):
            with mock.patch.object(helper.time, "sleep", side_effect=[None] * looks + [KeyboardInterrupt]), \
                    contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
                helper.health()
        with self.slots("B", aow_trial="1", aow_tried="1", aow_starts="1") as at:
            with mock.patch.object(helper.urlrequest, "urlopen", side_effect=OSError("nobody there")):
                cut_short(at, 9)        # its program does not even answer: back at the next start, as ever
            self.assertEqual(at.env()["aow_tried"], "1")
            cut_short(at, 2)
            self.assertNotIn("aow_tried", at.env())
            self.assertEqual(at.env()["aow_trial"], "1")
            helper.grubenv_write(f"{at.esp}/grubenv", {**at.env(), "aow_tried": "1"})       # GRUB, at the next start
            cut_short(at, 2)
            self.assertEqual(at.env()["aow_tried"], "1")        # once more, not for ever
            self.confirm(at)
            self.assertEqual(at.env(), {"aow_slot": "B"})
            pathlib.Path(f"{at.top}/run/good-start").touch()
            helper.update_system(self.system_update(), lambda *_: None)
            self.assertEqual(at.env(), {"aow_slot": "A", "aow_trial": "1"})
        with self.slots("A", aow_starts="3") as at:     # it does start: switched off early again it must not give way to the other one
            cut_short(at, 2)
            self.assertEqual(at.env(), {"aow_slot": "A", "aow_starts": "1"})
        # Without a monitor the page rests, and nobody can say whether there would be a map. The program answers, for a phone:
        # no reason to give way. A new version proves nothing by that, its graphics may be what is broken.
        for running, env, monitor, after in (("A", {"aow_starts": "3"}, False, "1"), ("A", {"aow_starts": "3"}, True, "3"),
                                             ("B", {"aow_trial": "1", "aow_tried": "1", "aow_starts": "1"}, False, "1")):
            with self.subTest(env=env, monitor=monitor), self.slots(running, **env) as at, mock.patch.object(helper, "monitor", return_value=monitor), \
                    mock.patch.object(helper.os.path, "getmtime", side_effect=OSError("no page")):
                cut_short(at, 9)
                self.assertEqual(at.env(), {"aow_slot": running, **env, "aow_starts": after})
        # What it writes to is busy for a moment: that is no reason to leave it at that.
        real, busy = helper.mounted, [OSError("already mounted or mount point busy"), None]
        with self.slots("A", aow_starts="3") as at, mock.patch.object(helper, "monitor", return_value=False), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(helper.os.path, "getmtime", side_effect=OSError("no page")), \
                mock.patch.object(helper, "mounted", side_effect=lambda *a: (_ for _ in ()).throw(busy.pop(0)) if busy and busy[0] else real(*a)):
            cut_short(at, 4)
            self.assertEqual(at.env(), {"aow_slot": "A", "aow_starts": "1"})
        with self.slots("A", aow_starts="1") as at:     # an ordinary start: nothing is written for it
            with mock.patch.object(helper, "grubenv_write") as write:
                cut_short(at, 3)
            write.assert_not_called()

    def test_after_the_way_back_an_update_is_possible(self):
        """GRUB leaves "aow_trial=0". When the program of this system is broken, too, its start is never confirmed."""
        with self.slots("A", aow_trial="0", aow_tried="0", aow_failed="1") as at:
            helper.update_system(self.system_update(), lambda *_: None)
            self.assertEqual(at.env(), {"aow_slot": "B", "aow_trial": "1"})

    def test_the_check_of_the_start_leaves_a_program_that_comes(self):
        with self.slots("A") as at, mock.patch.object(helper.tarfile, "open") as t:
            t.return_value.__enter__.return_value.extractall.side_effect = \
                lambda d, filter: (os.makedirs(d), pathlib.Path(f"{d}/AgOpenWeb.Desktop").write_text(""))       # noqa: A002
            real, ended = os.listdir, []

            def listed(p):      # the update ends just now, if it may
                if p == helper.APPS and not ended:
                    ended.append(threading.Thread(target=helper.update_app, args=(mock.Mock(manifest={"version": "v6"}, files=lambda: iter(())), None)))
                    ended[0].start()
                    ended[0].join(0.5)
                return real(p)
            with mock.patch.object(helper.os, "listdir", listed):
                self.confirm(at)
                ended[0].join(5)
            self.assertEqual((helper.app_state()["current"], os.path.isdir(f"{at.top}/apps/v6")), ("v6", True))

    def test_a_good_start_does_not_take_back_the_next_one(self):
        with self.slots("A", aow_starts="1") as at:
            common.write_json(at.state, {"current": "v5"})
            helper.update_system(self.system_update(), lambda *_: None)
            self.confirm(at)
            self.assertEqual(at.env(), {"aow_slot": "B", "aow_trial": "1"})
        with self.slots("B", aow_trial="1", aow_tried="1", aow_starts="1") as at:       # the way back, asked for early
            helper.job_rollback({}, None)
            self.confirm(at)
            self.assertEqual(at.env(), {"aow_slot": "A", "aow_trial": "1"})
        with self.slots("B", aow_slot="A", aow_starts="2") as at:       # chosen by hand in the menu: that is the one from now on
            self.confirm(at)
            self.assertEqual(at.env(), {"aow_slot": "B"})
            self.assertTrue(os.path.exists(f"{at.top}/run/good-start"))

    def test_the_system_before_runs_its_own_program(self):
        for state in ({"current": "v5"}, {"current": "v5", "slot": "B"}):       # taken by an older version, and by this one
            with self.subTest(state=state), self.slots("B") as at:
                common.write_json(at.state, state)
                pathlib.Path(f"{at.top}/run/good-start").touch()
                helper.job_rollback({}, None)
                self.assertEqual(helper.app_state()["current"], "v5")       # still here, should the other one not start
                at.running = "A"
                self.assertEqual(helper.app_state(), {})

    def test_the_way_back_needs_no_storage(self):
        """The kernel lets nobody write to the data any more: then the system before is wanted most."""
        def write(path, data, *a):
            if path == at.state:
                raise OSError(30, "Read-only file system")
            return common.write_json(path, data, *a)
        for state in ({"current": "v5"}, {"current": "v5", "slot": "A"}):
            with self.subTest(state=state), self.slots("A") as at:
                common.write_json(at.state, state)
                with mock.patch.object(helper, "write_json", write), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(helper.job_rollback({}, None), {"restart": True})
                self.assertEqual(at.env(), {"aow_slot": "B", "aow_trial": "1"})

    def test_what_did_not_start_is_told(self):
        with self.slots("A") as at, mock.patch.object(helper, "SHARE", at.top):
            common.write_json(at.state, {"current": "v6", "previous": "v5", "trial": True, "tries": 3, "slot": "A"})
            for fresh in (True, False):         # said by itself only once
                helper.app_select()
                self.assertEqual(server_fell(at), {"version": "v6", "fresh": fresh, "of": "app"})
            helper.grubenv_write(f"{at.esp}/grubenv", {"aow_slot": "A", "aow_failed": "1"})     # weeks later a system does not start either
            common.write_json(f"{at.esp}/B/version.json", {"version": "v8"})
            with mock.patch.object(helper, "DATA", at.top):
                os.makedirs(f"{at.top}/system")
                self.confirm(at)
                self.assertEqual(server_fell(at), {"version": "v8", "fresh": True, "of": "system"})
                helper.update_system(self.system_update("v8"), lambda *_: None)     # the same one once more, and it fails again
                helper.grubenv_write(f"{at.esp}/grubenv", {"aow_slot": "A", "aow_failed": "1"})
                os.unlink(f"{at.top}/run/next-start")
                self.confirm(at)
                self.assertEqual(server_fell(at), {"version": "v8", "fresh": True, "of": "system"})
        with self.slots("B", aow_failed="1") as at:         # GRUB went back
            common.write_json(f"{at.esp}/A/version.json", {"version": "v7"})
            for fresh in (True, False):
                self.confirm(at)
                self.assertEqual(server_fell(at), {"version": "v7", "fresh": fresh, "of": "system"})
            pathlib.Path(f"{at.top}/run/good-start").touch()
            helper.job_rollback({}, None)       # tried again: until then nothing is known of it
            self.assertNotIn("aow_failed", at.env())
        for starts in ({}, {"aow_starts": "2"}, {"aow_starts": "3"}):       # the menu comes at the third start, and leaves a 2 with an older GRUB file
            with self.slots("A", aow_slot="B", aow_failed="1", **starts) as at:     # the other one was chosen by hand, and it does start
                self.confirm(at)
                self.assertIsNone(server_fell(at))
                self.assertNotIn("aow_failed", at.env())
        with self.slots("A", aow_slot="B", aow_starts="1") as at:       # no menu yet: GRUB could not read the kernel of the other one
            common.write_json(f"{at.esp}/B/version.json", {"version": "v9"})
            for fresh in (True, False):
                self.confirm(at)
                self.assertEqual((server_fell(at), at.env()), ({"version": "v9", "fresh": fresh, "of": "system"}, {"aow_slot": "A", "aow_failed": "1"}))

    def test_the_program_of_the_system_before(self):
        with self.slots("A") as at:         # the storage is full: nothing is switched over
            common.write_json(at.state, {"current": "v5"})
            with mock.patch.object(helper, "write_json", side_effect=lambda p, d, *a: (_ for _ in ()).throw(OSError(28, "full"))
                                   if p == at.state else common.write_json(p, d, *a)):
                self.assertRaises(OSError, helper.update_system, self.system_update(), lambda *_: None)
            self.assertEqual(at.env(), {"aow_slot": "A"})
            helper.update_system(self.system_update(), lambda *_: None)
            self.assertEqual(helper.app_state()["current"], "v5")
            at.running = "B"
            self.assertEqual(helper.app_state(), {})
            os.makedirs(f"{at.top}/apps/v5")
            with mock.patch.object(helper, "grubenv_write", side_effect=KeyboardInterrupt):     # the power goes before the new one is confirmed
                os.unlink(f"{at.top}/run/next-start")
                self.assertRaises(KeyboardInterrupt, self.confirm, at)
            at.running = "A"
            self.assertEqual(helper.app_state()["current"], "v5")
            self.assertTrue(os.path.isdir(f"{at.top}/apps/v5"))
            at.running = "B"
            self.confirm(at)
            self.assertEqual((common.read_json(at.state), os.path.isdir(f"{at.top}/apps/v5"), at.env()), ({}, False, {"aow_slot": "B"}))

    def test_a_program_update_while_a_system_waits(self):
        """It belongs to the system that runs now, whatever happens to it until the next start."""
        with self.slots("A") as at, mock.patch.object(helper.tarfile, "open") as t:
            t.return_value.__enter__.return_value.extractall.side_effect = \
                lambda d, filter: (os.makedirs(d), pathlib.Path(f"{d}/AgOpenWeb.Desktop").write_text(""))       # noqa: A002
            self.confirm(at)
            helper.update_system(self.system_update(), lambda *_: None)
            helper.update_app(mock.Mock(manifest={"version": "v6"}, files=lambda: iter(())), None)

            def other():
                with mock.patch.object(helper, "cmdline", lambda _: "B"):
                    return helper.app_state()
            self.assertEqual((helper.app_state()["current"], other()), ("v6", {}))
            for _ in range(4):
                helper.app_select()         # it does not start: the one before it
                self.assertEqual(other(), {})

    def test_two_programs_on_trial(self):
        """The way back leads to the last one that was good, not to one that was never proved."""
        for before in ({"current": "v1"}, {}):
            apps = tempfile.mkdtemp(dir=TMP)
            with mock.patch.object(helper, "proven"), mock.patch.object(helper, "APPS", apps), mock.patch.object(helper, "run"), mock.patch.object(helper.tarfile, "open") as t:
                t.return_value.__enter__.return_value.extractall.side_effect = \
                    lambda d, filter: (os.makedirs(d), pathlib.Path(f"{d}/AgOpenWeb.Desktop").write_text(""))       # noqa: A002
                common.write_json(f"{apps}/state.json", before)
                for v in ("v2", "v3"):
                    helper.update_app(mock.Mock(manifest={"version": v}, files=lambda: iter(())), None)
                state = common.read_json(f"{apps}/state.json")
                self.assertEqual((state["current"], state["previous"]), ("v3", before.get("current")))

    def test_a_version_is_no_way_out_of_the_folder(self):
        with self.slots() as at:
            pathlib.Path(f"{at.top}/fields").write_text("x")
            for v in ("..", ".", ".x", "a/b", "", "state.json", "new"):
                with self.subTest(v):
                    self.assertRaises(common.BadRequest, helper.update_app, mock.Mock(manifest={"version": v}, files=lambda: iter(())), None)
            self.assertTrue(os.path.exists(f"{at.top}/fields"))

    @staticmethod
    def packet(ip, data, proto=17):
        return bytes([0x45, 0, 0, 0, 0, 0, 0, 0, 64, proto, 0, 0, *map(int, ip.split(".")), 255, 255, 255, 255]) + bytes(8) + data

    def test_cable_sender(self):
        def got(data, **k):
            return helper.sender(self.packet("192.168.1.126", data, **k))[1]
        self.assertEqual(got(bytes([128, 129, 126, 203, 7, 192, 168, 1, 126, 192, 168, 5, 23])), "steer")
        self.assertEqual(got(bytes([128, 129, 77, 203, 7, 192, 168, 1, 77, 192, 168, 5, 23])), "steer")
        self.assertEqual(got(bytes([128, 129, 123, 123, 5, 0, 0, 0, 0, 0, 71])), "machine")
        self.assertEqual(got(b"$PANDA,120000,4700.0,N"), "gps")
        for data in (b"", b"\x80", b"\x80\x81\x7e", b"hello"):
            self.assertEqual(got(data), "", data)
        self.assertEqual(got(b"$PANDA,1", proto=6), "")
        self.assertIsNone(helper.sender(self.packet("0.0.0.0", b"")))
        self.assertIsNone(helper.sender(b"\x60" + bytes(60)))

    def test_cable_report(self):
        card = [{"name": "e0", "link": True, "addresses": ["192.168.5.10/24"]}]

        def state(cards, heard):
            r = helper.cable_report(cards, heard)
            return r["state"], r["use"]
        self.assertEqual(state([], {}), ("no-card", ""))
        self.assertEqual(state([{**card[0], "link": False}], {}), ("no-cable", ""))
        self.assertEqual(state(card, {"192.168.5.1": set()}), ("silent", ""))
        self.assertEqual(state(card, {"192.168.5.126": {"steer"}, "10.0.0.1": set()}), ("ok", ""))
        self.assertEqual(state(card, {"192.168.1.126": {"steer"}, "192.168.1.10": set()}), ("range", "192.168.1.11"))
        self.assertEqual(state(card, {"192.168.1.126": {"steer"}, "192.168.2.123": {"machine"}}), ("range", ""))
        self.assertEqual(state(card, {"192.168.5.10": set(), "192.168.5.126": {"steer"}}), ("twice", "192.168.5.11"))
        self.assertEqual(state([{**card[0], "addresses": []}], {"192.168.5.126": {"steer"}}), ("range", "192.168.5.10"))

    def test_clock_by_hand(self):
        with mock.patch.object(helper.time, "clock_settime") as clock, mock.patch.object(helper, "load_settings", return_value={"timezone": "UTC"}):
            helper.job_clock({"time": "2026-12-24 07:30"}, None)
            self.assertEqual(clock.call_args.args[1], 1798097400)
            for bad in (None, "2026-13-01 00:00", "1999-01-01 00:00", "2026-12-24"):
                with self.assertRaises(common.BadRequest):
                    helper.job_clock({"time": bad}, None)

    def test_map_files_go_to_the_import_folder(self):
        usb = f"{TMP}/maps"
        for d in ("TASK", "sub", "AgOpenOS"):
            os.makedirs(f"{usb}/{d}")
        for f in ("a.KML", "TASK/taskdata.xml", "sub/b.kmz", "sub/c.txt", "AgOpenOS/d.kml"):
            pathlib.Path(f"{usb}/{f}").write_text("x")
        self.assertEqual(sorted(helper.map_files(usb)), ["TASK", "a.KML", "sub/b.kmz"])
        with mock.patch("builtins.print") as said:
            helper.import_all_as_program({"parts": [], "files": [f"{usb}/{f}" for f in ("TASK", "a.KML")]})
            helper.import_all_as_program({"parts": [], "files": [f"{usb}/a.KML"]})
        self.assertEqual([json.loads(c.args[0]) for c in said.call_args_list], [{"added": 2, "kept": 0}, {"added": 0, "kept": 1}])
        self.assertEqual(sorted(os.listdir(f"{common.APP_DATA}/Import")), ["TASK", "a.KML"])

    def test_remote_help(self):
        os.makedirs(f"{common.DATA}/rustdesk", exist_ok=True)
        os.makedirs(common.RUN, exist_ok=True)
        said = []

        def rustdesk(*args):
            said.append(args)
            return {"--password": "Done!", "--get-id": "log line\n1234567890", "--option": have.get(args[-1])}[args[0]]
        have = dict(helper.REMOTE)
        with mock.patch.object(helper, "run") as run, mock.patch.object(helper, "rustdesk", rustdesk), \
                mock.patch.object(helper.socket, "create_connection", side_effect=OSError), \
                mock.patch.object(helper.grp, "getgrnam"), mock.patch.object(helper.os, "chown"):
            r = helper.job_remote_on({}, None)
            self.assertEqual((r["id"], r["online"]), ("1234567890", False))
            self.assertEqual(said[0], ("--password", r["password"]))
            self.assertEqual(common.read_json(f"{common.RUN}/remote.json"), r)
            options = pathlib.Path(f"{common.DATA}/rustdesk/RustDesk2.toml").read_text()
            self.assertIn("enable-privacy-mode = 'N'\n", options)
            have["enable-privacy-mode"] = "Y"
            with self.assertRaises(common.BadRequest):
                helper.job_remote_on({}, None)
            self.assertFalse(os.path.exists(f"{common.RUN}/remote.json"))
            helper.job_remote_off({}, None)
            self.assertEqual(run.call_args.args, ("systemctl", "stop", "aow-remote.service"))
        self.assertFalse(os.path.exists(f"{common.RUN}/remote.json"))

    def make(self, content=b"x" * 5000, claimed=None):
        d = tempfile.mkdtemp(dir=TMP)
        key = f"{d}/key"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", key], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", f"{TMP}/share/update.pub"], check=True)
        p = f"{d}/p"
        os.makedirs(p)
        pathlib.Path(f"{p}/vmlinuz").write_bytes(content)
        man = {"type": "system", "version": "1", "files": [
            {"name": "vmlinuz", "size": 5000, "sha256": hashlib.sha256(claimed or content).hexdigest()}]}
        pathlib.Path(f"{p}/manifest.json").write_text(json.dumps(man))
        subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", f"{p}/manifest.json",
                        "-out", f"{p}/manifest.sig"], check=True)
        return p

    @unittest.skipUnless(HAS_OPENSSL, "needs openssl")
    def test_payload(self):
        p = self.make()
        tar = f"{p}.tar"
        with tarfile.open(tar, "w", format=tarfile.GNU_FORMAT) as t:
            for n in ("manifest.json", "manifest.sig", "vmlinuz"):
                t.add(f"{p}/{n}", n)
        for path in (p, tar):
            for _, size, sha, src in helper.Payload(path).files():
                helper.copy_checked(src, size, sha, [f"{TMP}/out"])
            self.assertEqual(pathlib.Path(f"{TMP}/out").read_bytes(), b"x" * 5000)
        with open(f"{p}/manifest.json", "a") as f:
            f.write(" ")
        with self.assertRaisesRegex(common.BadRequest, "bad-signature"):
            helper.Payload(p)

    @unittest.skipUnless(HAS_OPENSSL, "needs openssl")
    def test_payload_with_other_content(self):
        p = self.make(claimed=b"y" * 5000)
        with self.assertRaisesRegex(common.BadRequest, "bad-update"):
            for _, size, sha, src in helper.Payload(p).files():
                helper.copy_checked(src, size, sha, [f"{TMP}/out2"])


@unittest.skipUnless(helper, "needs Linux")
class Buttons(unittest.TestCase):
    """rootfs/usr/lib/aow/buttons.py: the machine's own buttons."""
    def saved(self):
        return {"volume": 70, "brightness": 10}

    def test_steps(self):
        b = buttons.Buttons()
        self.assertEqual([b.event(t, "a", 114, 1, self.saved) for t in (0, 1)], [("volume", 65), ("volume", 60)])
        self.assertIsNone(b.event(1.1, "a", 114, 0, self.saved))        # let go
        self.assertIsNone(b.event(1.2, "a", 116, 1, self.saved))        # another key
        self.assertEqual([b.event(t, "a", 224, 1, self.saved) for t in (2, 3)], [("brightness", 5), ("brightness", 5)])     # never dark
        self.assertEqual([b.event(4 + t, "a", 115, 1, self.saved)[1] for t in range(10)][-3:], [100, 100, 100])
        self.assertEqual(b.now, {"volume": 100, "brightness": 5})
        self.assertEqual(b.event(20, "a", 113, 1, self.saved), ("mute", None))

    def test_held(self):
        b = buttons.Buttons()
        got = [b.event(t / 100, "a", 114, 1 if not t else 2, self.saved) for t in range(0, 100, 3)]
        self.assertTrue(6 <= sum(g is not None for g in got) <= 9, got)
        self.assertIsNone(b.event(2, "a", 113, 2, self.saved))          # held: not on and off again
        self.assertIsNotNone(b.event(-500, "a", 114, 2, self.saved))    # the clock was set back

    def test_night(self):
        b = buttons.Buttons()
        b.night = True
        self.assertEqual(b.event(0, "a", 225, 1, lambda: {"dim": 40, "brightness": 90}), ("dim", 45))
        self.assertEqual(b.now, {"dim": 45})

    def test_screen_follows(self):
        s, f = buttons.Screen(), [1]
        base = {**common.DEFAULTS, "auto": True, "brightness": 100, "dim": 10}
        with mock.patch.object(buttons, "level_now", lambda v: round(v["dim"] + (v["brightness"] - v["dim"]) * f[0])):
            self.assertEqual([s.step(base, False), s.step(base, False)], [100, None])
            f[0] = 0
            way = [s.step(base, False) for _ in range(14)]          # slowly, and all the way
            self.assertEqual((way[0], way[-1]), (70, None))
            self.assertIn(10, way)
            self.assertEqual(s.step({**base, "dim": 50}, False), 50)        # chosen: at once
            self.assertEqual([s.step({**base, "dim": 50}, True), s.step({**base, "dim": 50}, False)], [15, 50])

    def test_told_twice(self):
        b = buttons.Buttons()
        got = [b.event(t, d, 115, 1, self.saved) for t, d in ((0, "a"), (0.01, "b"), (0.5, "a"), (0.51, "b"))]
        self.assertEqual(got, [("volume", 75), None, ("volume", 80), None])

    def test_rests_only_while_it_is_told(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(buttons, "REST", f"{d}/rest"), mock.patch.object(server, "SYSRUN", d):
            self.assertFalse(buttons.resting())
            server.rest({"on": True})
            self.assertTrue(buttons.resting())
            os.utime(f"{d}/rest", (1, 1))       # the page is gone
            self.assertFalse(buttons.resting())
            server.rest({"on": True})
            server.rest({"on": False})
            server.rest({})
            self.assertFalse(buttons.resting())

    def test_mute(self):
        """deaf: how many orders the sound service takes without doing them."""
        for muted, sound, deaf, want in ((False, True, 0, 0), (True, True, 0, 70), (False, True, 1, 0), (True, True, 3, 70), (False, False, 0, None)):
            now = {"muted": muted, "deaf": deaf}

            def order(*c):
                if now["deaf"]:
                    now["deaf"] -= 1
                else:
                    now["muted"] = c[3] == "1"
                return sound
            with tempfile.TemporaryDirectory() as d, mock.patch.object(buttons, "LEVEL", f"{d}/l"), mock.patch.object(helper, "in_session", order), \
                    mock.patch.object(helper, "volume_now", lambda: ("Volume: 0.70" + " [MUTED]" * now["muted"]) if sound else ""), \
                    mock.patch.object(buttons, "load_settings", lambda: {"volume": 70}):
                buttons.apply("mute", None)
                self.assertEqual((common.read_json(f"{d}/l") or {}).get("level"), want)
                self.assertEqual(now["muted"], muted != sound)

    def test_a_storage_nobody_can_write_to_is_told(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "RUN", d), mock.patch.object(server, "DOWNLOAD", d):
            self.assertFalse(server.data_failed())
            with mock.patch.object(server.os, "statvfs", return_value=mock.Mock(f_flag=os.ST_RDONLY)):
                self.assertTrue(server.data_failed())
            with mock.patch.object(server.os, "statvfs", side_effect=OSError(5, "Input/output error")):
                self.assertTrue(server.data_failed())

    def test_the_new_name_of_a_file_is_on_the_disk_too(self):
        done = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(common, "sync_folder", lambda p: done.append((p, os.listdir(p)))):
            common.write_file(f"{d}/x", "1")
            self.assertEqual(done, [(d, ["x"])])

    def test_which_devices(self):
        word = 8 * buttons.struct.calcsize("l")
        bits = lambda *codes: " ".join(f"{sum(1 << c % word for c in codes if c // word == w):x}" for w in range(255 // word, -1, -1))      # noqa: E731
        self.assertTrue(buttons.reports(bits(114, 115)) and buttons.reports(bits(1, 225)))
        self.assertFalse(buttons.reports(bits(1, 116, 172)) or buttons.reports("0"))


class Level(unittest.TestCase):
    def test_waits_for_news(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "RUN", d):
            first = server.level({})
            self.assertEqual(first, {"seen": "none"})
            threading.Timer(0.3, common.write_json, (f"{d}/level.json", {"what": "volume", "level": 45})).start()
            start = time.monotonic()
            r = server.level({"seen": ["none"]})
            self.assertGreater(time.monotonic() - start, 0.2)
            self.assertEqual((r["what"], r["level"]), ("volume", 45))
            self.assertNotEqual(r["seen"], "none")


@unittest.skipUnless(shutil.which("node"), "needs node")
class ProgramLanguage(unittest.TestCase):
    """build/agopenweb-aow-language.js: a wish is repeated until the program has taken it."""
    JS = """
const fs = require('fs'), sent = [], told = [], timers = []; let onMessage;
const parent = { postMessage: m => { if (m.language) told.push(m.language); if (m.alive) { signs.push(m.ready); drives.push(m.drive); } if ('set' in m) taken.push(m.set); if (m.open) opened.push(m.open); if (m.link) links.push(m.link); } };
let drawn = 0, renderSkia = () => { drawn++; }, lastTick = null;
const drives = [], taken = []; let look = null;
const signs = [], opened = [], links = [], location = { href: 'http://localhost:5174/' }, heard = {}, document = { addEventListener: (type, f, early) => { if (early) (heard[type] ||= []).push(f); } }; let alive, statusBar = null, connState = 'connecting';
let appInfo = { currentLanguage: 'en' }, now = 0;
let config = null, metric = true; const isMetric = () => metric;
let made = null, scene = null, pxPerM = 4, pitch = 0; const MAX_PITCH = 1.1, AgronikaDeeds = process.argv[2] === 'deeds' ? { make: o => { made = o; return { now: () => null, act: async () => ({}) }; } } : undefined;
let steering, iHoldControl = true, tick = { op: { autoSteer: true, autoSteerAvail: true, moduleNotSteering: true } }, hostText = m => `<${m}>`; const performance = { now: () => now, getEntriesByType: () => [{ responseStart: 0 }] }, shown = [];
const transport = { send: c => sent.push(c) }, window = {};
const setInterval = (f, ms) => { if (ms === 300) timers.push(f); else if (ms === 200) steering = f; else if (ms === 100) look = f; else if (ms === 50) polls.push(f); else alive = f; return f; }, polls = [], clearInterval = f => polls.splice(polls.indexOf(f), 1), addEventListener = (_, f) => { onMessage = f; };
eval(fs.readFileSync(process.argv[1], 'utf8'));
const run = n => { for (let i = 0; i < n; i++) timers[0](); };
const wish = l => onMessage({ origin: 'http://localhost:5180', source: parent, data: { language: l } });
const out = []; const note = () => { out.push([sent.length, told.join()]); };
run(3); wish('hu'); run(12); note();            // the program does not listen: asked again
appInfo.currentLanguage = 'hu'; run(20); note();    // taken: told once, no more asking
wish('de'); run(1); appInfo.currentLanguage = 'fr'; run(20); note();    // the person chose another one
wish('it'); run(2000); note();                  // it ends some time
alive(); connState = 'connected'; statusBar = { fixQuality: 4, fixText: 'RTK Fixed', sats: 19, autoSteerConf: true, autoSteerOk: false,
  machineConf: false, machineOk: false, imuConf: true, imuOk: true, ntripEnabled: true, ntripSession: { state: 3 } }; alive();
statusBar.ntripSession.state = 4; steering(); shown.push(hostText('AutoSteer off: no active track'), hostText('Line AB 1 is ready'), hostText('Delete the field North?')); steering(); now = 7000; alive(); connState = 'quiet'; alive(); connState = 'connected'; tick.op.autoSteer = false; steering(); alive(); tick.op.autoSteer = true; steering(); alive();
// A press on the program's button for the stick never reaches the program, any other one does.
let kept = 0; const press = stick => { for (const type of ['pointerdown', 'click']) for (const f of heard[type]) f({ type, target: { closest: s => stick && s === '.stk-open' }, preventDefault() {}, stopPropagation() { kept++; } }); };
press(false); press(true);
window.open('https://docs.example/a', '_blank'); window.open('/bugreports/b.zip');
const found = () => {     // after all the others: it changes what the page has
  const c = { autoTune: true, tuneHeld: 'held', tractorChecks: '2\\tAntenna to the side\\ta\\tb', tuneLog: '10:02\\tImplement: \\x1fname=North plough\\n' + Array.from({ length: 30 }, (_, i) => `09:${59 - i}\\tchange ${i}`).join('\\n') };
  config = { autosteer: c }; metric = false; alive(); const all = signs.at(-1);
  config = {}; alive(); return [all.tune, all.held, all.checks, all.inches, all.tuned.split('\\n').length, all.tuned.split('\\n')[0], all.tuned.includes('plough'), 'tune' in signs.at(-1)]; };
const drove = () => {
  tick = { pose: { e: 5, n: 6, speed: 2 }, crossTrackError: 0.03, chartSetSteer: 1, chartActualSteer: 2, chartPwm: 30, roll: 0.5, chartImuHeading: 90, chartGpsHeading: 91, fix: 4,
    op: { autoSteer: true, moduleNotSteering: false, executing: false, contour: false, passNumber: 3 } };
  config = null; for (let i = 0; i < 50; i++) look(); alive(); const none = drives.at(-1);
  config = { vehicle: { wheelbase: 2.8 }, autosteer: { proportionalGain: 20, minPwm: 25, maxPwm: 200, steerResponseHold: 3, integralGain: 0.1, learntOffset: 0, learntDeadTime: 0.2, learntTurnRate: 12, learntCentreCm: 1, steerMethod: 6 },
    tool: { offset: 0.04, overlap: -0.05, isReversible: true, look: 'North plough' } };
  for (let i = 0; i < 50; i++) look(); tick.op.executing = true; look(); alive(); const all = drives.at(-1); alive();
  return [none, all.looks.length, all.looks[0], all.looks.at(-1)[1], all.tuned, all.tool, drives.at(-1).looks.length]; };
const sets = () => { sent.length = 0;
  let clock = 1e6; Date.now = () => clock;
  const wish = (set, origin = 'http://localhost:5180', until = clock + 2000) => onMessage({ origin, source: parent, data: { set, until } });
  const pass = ms => { for (const end = clock + ms; clock < end; clock += 50) for (const f of [...polls]) f(); };
  config = { autosteer: { proportionalGain: 50, integralGain: 0 } };
  wish({ proportionalGain: 24, integralGain: 0.25 }); pass(300); taken.push('waits');
  config = { autosteer: { proportionalGain: 24, integralGain: 0 } }; pass(300); taken.push('half');
  config = { autosteer: { proportionalGain: 24, integralGain: Math.fround(0.25) } }; pass(300);
  wish({ proportionalGain: 30 }); pass(5000);                                 // the link swallowed it
  const sentThen = sent.length; wish({ proportionalGain: 31 }, undefined, clock - 1); wish({ proportionalGain: 31 }, undefined, null); taken.push(sent.length - sentThen);
  for (const bad of [{ proportionalGain: 24, wasOffset: 5 }, { minPwm: '30' }, { maxPwm: 256 }, { steerResponseHold: NaN }, { toString: 5 }, {}]) wish(bad);
  // The implement's offset: alone, within what the program takes, and never under the steering.
  const before = sent.length; tick.op.autoSteer = true; wish({ 'tool.offset': 0.04 }); tick.op.autoSteer = false;
  for (const bad of [{ 'tool.offset': 0.04, minPwm: 30 }, { 'tool.offset': 25.1 }, { 'tool.offset': '0.04' }, { 'tool.overlap': 0.1 }, { offset: 0.04 }]) wish(bad);
  taken.push(sent.length - before);
  wish({ 'tool.offset': -0.04 }); pass(300); taken.push('waits'); config = { autosteer: {}, tool: { offset: -0.04 } }; pass(300);
  wish({ minPwm: 30 }, 'http://evil.example'); iHoldControl = false; wish({ minPwm: 30 }); wish({ 'tool.offset': 0.1 });
  return [sent, taken, polls.length]; };
// What Agronika's hand in the program is given beside the program's state: the simulator, how the map lies, and whether the field has a boundary.
const deedsGet = () => {
  statusBar = null; const out = [made.sim()]; statusBar = { simEnabled: true, simSpeedKph: 7.5, sim10x: false }; out.push(made.sim()); statusBar = { simEnabled: false }; out.push(made.sim());
  out.push(made.view.get()); made.view.set({ scale: 8, tilt: 0.5 }); out.push([pxPerM, pitch]);
  out.push(made.bounded()); scene = { boundaries: [] }; out.push(made.bounded()); scene = { boundaries: [[0, 0]] }; out.push(made.bounded()); return out; };
// Whether an order can go out: [how the link is, when] one after the other.
const linkGet = () => [['connecting', 0], ['connected', 100], ['connected', 1000], ['quiet', 2000], ['connected', 2010], ['connected', 2390], ['connected', 2410], ['disconnected', 3000], ['connected', 9000]]
  .map(([state, at]) => { connState = state; now = at; return made.linked(); });
// What the control box says: a roll that was never anything but 0 comes from no tilt sensor, a sensor that says 0 is none.
const box = () => {
  const at = (roll, load) => { tick.roll = roll; tick.chartPwm = -40; statusBar = { ...statusBar, actualSteerAngle: -3.5, sensorPercent: load }; alive(); return signs.at(-1).box; };
  connState = 'connected'; return [at(0, 0), at(1.5, 20), at(0, 20), (tick = null, alive(), 'box' in signs.at(-1))]; };
if (process.argv[2] === 'deeds' || process.argv[2] === 'box') { console.log(JSON.stringify(process.argv[2] === 'box' ? box() : process.argv[3] ? linkGet() : deedsGet())); process.exit(); }
if (process.argv[2] === 'drove' || process.argv[2] === 'sets') { console.log(JSON.stringify(process.argv[2] === 'sets' ? sets() : drove())); process.exit(); }
for (const f of heard.click) f({ type: 'click', target: { closest: s => s === 'a[target=_blank][href]' && { href: 'https://c.example/' } }, preventDefault() {}, stopPropagation() {} });
console.log(JSON.stringify(process.argv[2] === 'found' ? found() : { ready: signs, said: shown, stick: [opened, kept], links, covered: (() => { const say = covered => { onMessage({ origin: 'http://localhost:5180', source: parent, data: { covered } }); renderSkia(); return drawn; }; renderSkia(); return [drawn, say(true), say(false)]; })() }[process.argv[2]] || out));
"""

    def test_ready(self):
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "ready"], capture_output=True, text=True)
        good = {"sim": False, "lost": False, "fix": 4, "text": "RTK Fixed", "sats": 19, "modules": {"steer": False, "imu": True}, "ntrip": True, "data": True,
                "operator": True, "steer": True, "idle": True, "line": True}
        last = {**good, "data": False, "said": "AutoSteer off: no active track", "ago": 7}
        self.assertEqual([s and {k: v for k, v in s.items() if k != "box"} for s in json.loads(r.stdout or "null")], [None, good, last, None, {**last, "steer": False, "idle": False}, {**good, "data": False}], r.stderr)

    def test_box(self):
        """For "What does the box say now?": the angle, the tilt where there is a sensor for it, the motor and the load."""
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "box"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [{"angle": -3.5, "roll": None, "pwm": -40, "load": None}, {"angle": -3.5, "roll": 1.5, "pwm": -40, "load": 20},
                                                          {"angle": -3.5, "roll": 0, "pwm": -40, "load": 20}, False], r.stderr)

    def test_deeds(self):
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "deeds"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [None, {"on": True, "speed": 7.5, "ten": False}, {"on": False, "speed": 0, "ten": False},
                                                          {"scale": 4, "tilt": 0, "steep": 1.1}, [8, 0.5], False, False, True], r.stderr)

    def test_link_after_a_silence(self):
        """The program was silent for a moment and is back: it may have taken the control from this screen meanwhile, and tells so only after its first word. An order in between was refused."""
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "deeds", "link"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [False, False, True, False, False, False, True, False, True], r.stderr)

    def test_said(self):
        """What the program says is shown as before; only the end of steering is remembered, until it is on again, and nothing else that is said."""
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "said"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), ["<AutoSteer off: no active track>", "<Line AB 1 is ready>", "<Delete the field North?>"], r.stderr)

    def test_found(self):
        """What the program found out about the tractor and changed by itself; the names of implements stay out."""
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "found"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [True, "held", "2\tAntenna to the side\ta\tb", True, 20, "09:59\tchange 0", False, False], r.stderr)

    def test_drove(self):
        """How it steers: the last three seconds at most, without a position, each look once, and not as AutoSteer's while a turn is driven."""
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "drove"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [None, 30, [7, 1, 3, 0.03, 1, 2, 30, 0.5, 90, 91, 7.2, 4], 0, {
            "gain": 20, "minPwm": 25, "maxPwm": 200, "hold": 3, "integral": 0.1, "wheelbase": 2.8, "offset": 0, "dead": 0.2, "rate": 12, "centre": 1, "method": 6},
            {"offset": 0.04, "overlap": -0.05, "turns": True}, 0], r.stderr)

    def test_sets(self):
        """Five settings, and the offset of the implement by itself; nothing else, all or none, from our page and with the control; then to the module and kept, as the program's own window
        does it. Set is what the program tells back; and what comes so late that the driver has been told "no" is not done any more."""
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "sets"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [["config.set|autosteer.proportionalGain:24", "config.set|autosteer.integralGain:0.25", "autosteer.sendSave",
                                                           "config.set|autosteer.proportionalGain:30", "autosteer.sendSave", "config.set|tool.offset:-0.04", "profile.save"],
                                                          ["waits", "half", True, False, False, False, 0, *[False] * 6, *[False] * 6, 0, "waits", True, False, False], 0], r.stderr)

    def test_stick(self):
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "stick"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [["usb"], 2], r.stderr)

    def test_links(self):
        """A second window can not be: the system is told what was to be opened."""
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "links"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), ["https://docs.example/a", "http://localhost:5174/bugreports/b.zip", "https://c.example/"], r.stderr)

    def test_covered(self):
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js"), "covered"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [1, 1, 2], r.stderr)

    def test_repeats(self):
        r = subprocess.run(["node", "-e", self.JS, str(TOP / "build/agopenweb-aow-language.js")], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout or "null"), [[3, "en"], [3, "en,hu"], [4, "en,hu,fr"], [44, "en,hu,fr"]], r.stderr)


@unittest.skipUnless(shutil.which("node"), "needs node")
class BeforeWork(unittest.TestCase):
    """rootfs/usr/share/aow/ui/ready.js: which line is green, and when everything is."""
    GOOD = {"sim": False, "lost": False, "fix": 4, "text": "RTK Fixed", "sats": 19, "modules": {"steer": True, "imu": True}, "ntrip": True, "data": True}
    STATE = {"app": True, "warn": [], "battery": {"percent": 80, "charging": True}}

    def rows(self, program, state=None, net="true"):
        js = str(TOP / "rootfs/usr/share/aow/ui/ready.js")
        r = subprocess.run(["node", "-e", "const [f, p, s, n] = process.argv.slice(1); console.log(JSON.stringify(require(f).readyRows(JSON.parse(p), JSON.parse(s), "
                            "{ true: true, false: false }[n])))", js, json.dumps(program), json.dumps({**self.STATE, **(state or {})}), net],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        return {x[0]: (x[1], x[2], x[4]) for x in out["rows"]}, out["ready"]

    def test_good(self):
        rows, ready = self.rows(self.GOOD)
        self.assertTrue(ready and all(r[0] == "good" for r in rows.values()), rows)

    def test_each_fault(self):
        for change, name, level, text in (({"sim": True}, "cc-gps", "bad", "rd-sim"), ({"lost": True}, "cc-gps", "bad", "rd-none"), ({"fix": 5}, "cc-gps", "warn", ""),
                                          ({"data": False}, "rd-ntrip", "bad", "rd-ntrip-none"), ({"modules": {"steer": False, "imu": True}}, "rd-modules", "bad", "rd-silent")):
            rows, ready = self.rows({**self.GOOD, **change})
            self.assertFalse(ready)
            self.assertEqual(rows[name][:2], (level, text))
        for state, name, level in (({"battery": {"percent": 50, "charging": False}}, "rd-power", "warn"), ({"battery": {"percent": 9, "charging": False}}, "rd-power", "bad"),
                                   ({"warn": ["full"]}, "ma-disk", "bad"), ({"warn": ["hot"]}, "ma-temp", "bad")):
            rows, ready = self.rows(self.GOOD, state)
            self.assertEqual((rows[name][0], ready), (level, False))

    def test_links_for_the_log(self):
        js = str(TOP / "rootfs/usr/share/aow/ui/ready.js")
        given = [None, self.GOOD, {**self.GOOD, "fix": 5, "ntrip": False}, {**self.GOOD, "lost": True, "data": False}, {**self.GOOD, "sim": True}]
        r = subprocess.run(["node", "-e", "console.log(JSON.stringify(JSON.parse(process.argv[2]).map(require(process.argv[1]).linksOf)))", js, json.dumps(given)],
                           capture_output=True, text=True)
        good = {"gps": True, "rtk": True, "ntrip": True, "steer": True, "imu": True}
        self.assertEqual(json.loads(r.stdout or "null"), [{}, good, {"gps": True, "rtk": False, "steer": True, "imu": True},
                                                          {"gps": False, "ntrip": False, "steer": True, "imu": True}, {}], r.stderr)

    def test_never_ready_without_knowing(self):
        self.assertFalse(self.rows(None)[1])                    # the program says nothing
        self.assertFalse(self.rows(self.GOOD, net="")[1])       # the internet is still being asked
        rows, ready = self.rows(self.GOOD, {"app": False})
        self.assertEqual((ready, "cc-gps" in rows, rows["tab-program"][0]), (False, False, "bad"))
        self.assertNotIn("rd-ntrip", self.rows({**self.GOOD, "ntrip": False})[0])


@unittest.skipUnless(shutil.which("node") and shutil.which("zbarimg"), "needs node and zbarimg")
class QrCode(unittest.TestCase):
    def test_read_back(self):
        js = str(TOP / "rootfs/usr/share/aow/ui/qr.js")
        for text in ("http://10.42.0.1:5174", "WIFI:T:WPA;S:AgOpenOS-4711;P:k3fw9ahm2x;;", "x" * 53, "a", "x" * 54, "x" * 106,
                     "https://github.com/AgOpenGPS-Official/AgOpenWeb/discussions"):
            out = subprocess.run(["node", "-e", "console.log(JSON.stringify(require(process.argv[1]).qrRows(process.argv[2])))", js, text],
                                 capture_output=True, text=True, check=True).stdout
            rows, big = json.loads(out), 8
            n = len(rows) + 8
            size = n * big
            wide = [[0] * n] * 4 + [[0] * 4 + r + [0] * 4 for r in rows] + [[0] * n] * 4
            pathlib.Path(f"{TMP}/qr.pgm").write_bytes(b"P5 %d %d 255\n" % (size, size) + b"".join(
                b"".join((b"\0" if v else b"\xff") * big for v in r) * big for r in wide))
            got = subprocess.run(["zbarimg", "-q", "--raw", f"{TMP}/qr.pgm"], capture_output=True, text=True)
            self.assertEqual(got.stdout.strip(), text, got.stderr)


class Languages(unittest.TestCase):
    """Every language has every text, with the same {places} in it."""
    UI = TOP / "rootfs/usr/share/aow/ui"
    source = (UI / "i18n.js").read_text(encoding="utf-8")
    english = {k: v.replace("\\'", "'") for k, v in
               re.findall(r"'([\w-]+)': '((?:[^'\\]|\\.)*)'", source[source.index("en: {\n"):])}

    def once(self, pairs):
        keys = [k for k, _ in pairs]
        self.assertEqual(sorted({k for k in keys if keys.count(k) > 1}), [], "two texts under one name")
        return dict(pairs)

    def test_texts(self):
        self.assertGreater(len(self.english), 150)
        self.once(re.findall(r"'([\w-]+)': '((?:[^'\\]|\\.)*)'", self.source[self.source.index("en: {\n"):]))
        codes = re.findall(r"[ {]'?([a-z]{2}(?:-[A-Za-z]+)?)'?: '", self.source[self.source.index("LANGS"):self.source.index("RTL")])
        files = {p.stem.removeprefix("lang-"): p for p in self.UI.glob("lang-*.json")}
        self.assertEqual({c.lower() for c in codes} - {"en"}, set(files))

        def places(text):
            return sorted(re.findall(r"\{\w+\}", text))
        for code, path in files.items():
            texts = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=self.once)
            self.assertEqual(texts.keys(), self.english.keys(), code)
            for key, text in texts.items():
                self.assertTrue(text.strip(), f"{code} {key}")
                self.assertEqual(places(text), places(self.english[key]), f"{code} {key}")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class CanSerial(unittest.TestCase):
    FRAMES = ((0x8CF00400 | 0x80000000, bytes(range(8))), (0x98EA2680, b"\xaa\x55\xaa"), (0x123, b"\x55"), (0x7FF, b""), (0x80000000 | 0x40000000 | 5, bytes(3)))

    def test_there_and_back(self):
        """Whole, in pieces of any size, and after half a frame."""
        import canserial
        frames = [(i & 0x9FFFFFFF if not i & 0x40000000 else i, d) for i, d in self.FRAMES]
        for kind, rubbish in ((canserial.Analyzer(), b"\x12\xaa\xe8\x01"), (canserial.Text(), b"T18EA\r\x07z\r")):
            line = b"".join(kind.write(*f) for f in frames)
            for step in (1, 3, 7, len(line)):
                buffer, got = bytearray(), []
                for at in range(0, len(line), step):
                    buffer += line[at:at + step]
                    got += kind.read(buffer)
                self.assertEqual(got, frames, (type(kind).__name__, step))
            buffer = bytearray(rubbish + line * 3)
            self.assertEqual(kind.read(buffer)[-len(frames):], frames, type(kind).__name__)

    def test_bytes_on_the_line(self):
        import canserial
        self.assertEqual(canserial.Text.write(0x98EA2680, b"\x01\xfe"), b"T18EA2680201FE\r")
        self.assertEqual(canserial.Analyzer.write(0x98EA2680, b"\x01\xfe").hex(), "aae28026ea1801fe55")
        self.assertEqual(canserial.Analyzer().start.hex(), "aa5512050200000000000000000001000000001a")

    def test_another_adapter_in_the_same_socket(self):
        """The cable to a spreader's terminal is a serial port as well: it is not to be fed with CAN because it got that socket."""
        socket_, top = "pci-0000:00:14.0-usb-0:2:1.0-port0", tempfile.mkdtemp(dir=TMP)
        for name, number in (("ttyUSB0", ("1a86", "7523", "0264")), ("ttyUSB1", ("0403", "6001", "0600")), ("ttyUSB2", ("1a86", "7523", "0254"))):
            os.makedirs(f"{top}/{name}/device")
            for k, v in zip(("idVendor", "idProduct", "bcdDevice"), number):
                with open(f"{top}/{name}/{k}", "w") as f:
                    f.write(v + "\n")
        can, cable, like_it = (common.serial_id(f"/dev/serial/by-path/{socket_}", n, top) for n in ("ttyUSB0", "ttyUSB1", "ttyUSB2"))
        self.assertEqual(can, socket_ + "+1a86:7523:0264")
        self.assertEqual(common.clean_settings({"can": can})["can"], can)
        self.assertTrue(common.same_serial(can, can))
        self.assertFalse(common.same_serial(can, cable))
        self.assertFalse(common.same_serial(can, like_it))
        self.assertFalse(common.same_serial(can, can.replace("0:2:", "0:3:")))
        self.assertFalse(common.same_serial("", can))
        self.assertTrue(common.same_serial(socket_, can), "chosen with an older version, which knew the socket only")

    def test_the_program_keeps_off_the_port(self):
        """The guidance program asks on every cable that it may open whether an implement's terminal is there, each time at another speed: not on this one, and what it has begun ends first."""
        import canserial
        mode, there, seen = [0o600], [{"77"}, {"77"}, set()], []       # (as a part that was killed left it)
        with mock.patch.object(canserial.os, "chmod", lambda p, m: mode.append(m)), \
                mock.patch.object(canserial, "holders", lambda p: seen.append(mode[-1]) or there.pop(0)), mock.patch.object(canserial.time, "sleep", lambda s: None):
            with canserial.only_ours("/dev/ttyUSB0"):
                self.assertEqual((mode, there, seen), ([0o600, 0o600], [], [0o600] * 3))
            self.assertEqual(mode[-1], 0o660)
            now = iter(range(0, 1000, 4))       # somebody set to this port by hand never lets go: then it is as before, and not never
            with mock.patch.object(canserial, "holders", lambda p: {"77"}), mock.patch.object(canserial.time, "monotonic", lambda: next(now)), contextlib.suppress(SystemExit):
                with canserial.only_ours("/dev/ttyUSB0"):
                    sys.exit()
            self.assertEqual(mode[-2:], [0o600, 0o660])

    def test_the_page_shows_which_one_is_chosen(self):
        for chosen, on in (("x-port0", True), ("x-port0+1a86:7523:0264", False), ("", False)):
            with mock.patch.object(server.glob, "glob", lambda p: ["/dev/serial/by-path/x-port0"]), mock.patch.object(server, "load_settings", lambda: {"can": chosen}):
                self.assertEqual([(p["id"], p["on"]) for p in server.can_ports()], [("x-port0", on)], chosen)

    def test_the_port_is_checked(self):
        self.assertEqual(common.clean_settings({"can": "pci-0000:00:14.0-usb-0:2:1.0-port0"})["can"], "pci-0000:00:14.0-usb-0:2:1.0-port0")
        self.assertEqual(common.clean_settings({"can": "a b/../c"})["can"], "")


class StartTests(unittest.TestCase):
    def test_every_unit_starts_a_part_that_is_there(self):
        used = set()
        for unit in (TOP / "rootfs/etc/systemd/system").glob("*.service"):
            text = unit.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"/usr/lib/aow/(helper|server|watch|buttons|canserial|send)\.py", unit.name)     # compiled anew each time
            used |= set(re.findall(r"/usr/lib/aow/start\.py (\S+)", text))
        self.assertEqual({"helper", "server", "watch", "buttons", "canserial", "send"}, {u.strip("'") for u in used})
        for name in used:
            source = (TOP / f"rootfs/usr/lib/aow/{name.strip(chr(39))}.py").read_text(encoding="utf-8")
            self.assertIn("\ndef main():", source, name)

    @unittest.skipUnless(helper, "needs Linux")
    def test_the_screen_is_let_go_also_when_the_settings_fail(self):
        with tempfile.TemporaryDirectory() as run, mock.patch.object(helper, "RUN", run), \
                mock.patch.object(helper, "prepare", side_effect=OSError):
            with self.assertRaises(OSError):
                helper.boot()
            self.assertTrue(os.path.exists(f"{run}/boot-done"))


@unittest.skipUnless(helper, "needs Linux")
class OwnWifiTests(unittest.TestCase):
    """What our own WiFi does at a start: a network we know goes first."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir, self.waits = d.name, f"{d.name}/waits"
        os.makedirs(f"{d.name}/nm")
        self.write_own(True)
        for name, value in {"DATA": d.name, "HOTSPOT": f"{d.name}/hotspot.json", "OWN_WAITS": self.waits}.items():
            p = mock.patch.object(helper, name, value)
            p.start()
            self.addCleanup(p.stop)

    def write_own(self, on):
        with open(f"{self.dir}/hotspot.json", "w") as f:
            json.dump({"on": on, "card": "wlan0", "ssid": "AgOpenOS-1", "password": "abcdefgh23"}, f)

    def profile(self):
        with open(f"{self.dir}/nm/own-wifi.nmconnection") as f:
            return f.read()

    def know(self):
        with open(f"{self.dir}/nm/home.nmconnection", "w") as f:
            f.write("[connection]\nid=home\ntype=wifi\n")

    def step(self, state, now=0.0):
        with mock.patch.object(helper, "run", return_value=f"wlan0:{state}\nlo:connected (externally)\n"), \
                mock.patch.object(helper, "quiet") as quiet, mock.patch.object(helper, "firewall"), \
                mock.patch.object(helper, "load_settings"), mock.patch.object(helper.time, "monotonic", return_value=now):
            helper.own_wifi()
        return [c.args[:3] for c in quiet.call_args_list]

    def test_alone_it_starts_at_once(self):
        with open(f"{self.dir}/nm/modules.nmconnection", "w") as f:
            f.write("[connection]\ntype=ethernet\n")
        helper.own_wifi_at_start()
        self.assertIn("autoconnect=true", self.profile())
        self.assertFalse(os.path.exists(self.waits))

    def test_it_stands_back_and_gives_way(self):
        self.know()
        helper.own_wifi_at_start()
        self.assertIn("autoconnect=false", self.profile())
        self.assertEqual([], self.step("unavailable"))
        self.step("connecting (getting IP configuration)", 100.0)
        self.step("connected", 105.0)
        self.assertFalse(os.path.exists(self.waits))
        with open(f"{self.dir}/hotspot.json") as f:
            self.assertFalse(json.load(f)["on"])

    def test_it_comes_when_no_known_one_does(self):
        self.know()
        helper.own_wifi_at_start()
        self.assertEqual([], self.step("disconnected", 100.0))
        self.assertEqual([], self.step("disconnected", 110.0))
        self.assertEqual([], self.step("connecting (configuring)", 125.0))
        self.assertTrue(self.step("disconnected", 130.0))
        self.assertFalse(os.path.exists(self.waits))

    def test_off_stays_off(self):
        self.write_own(False)
        self.know()
        helper.own_wifi_at_start()
        self.assertFalse(os.path.exists(self.waits) or os.path.exists(f"{self.dir}/nm/own-wifi.nmconnection"))


class Bios(unittest.TestCase):
    def test_in_front_of_the_partitions(self):
        with tempfile.TemporaryDirectory() as d:
            boot, core, disk = (pathlib.Path(f"{d}/{n}") for n in ("boot", "core", "disk"))
            boot.write_bytes(b"\xeb\x63" + b"b" * 508 + b"\x55\xaa")
            core.write_bytes(b"c" * 1300)
            table = b"SIGN\0\0" + bytes.fromhex("000002 00 ee ffffff 01000000 ffffffff") + bytes(48) + b"\x55\xaa"
            old = b"o" * 440 + table + b"EFI PART" + b"g" * (33 * 512 - 8) + b"x" * (1 << 20)
            disk.write_bytes(old)
            bios.write(disk, boot, core)
            bios.write(disk, boot, core)        # a repair does it again
            new = disk.read_bytes()
            self.assertEqual((new[:2], new[3:90], new[0x5C:0x68]), (b"\xeb\x63", b"o" * 87, b"\x22" + bytes(7) + b"bb\x90\x90"))
            self.assertEqual((new[440:462], new[462:466], new[478:512]), (table[:22], b"\x80\0\x02\0", bytes(32) + b"\x55\xaa"))
            self.assertEqual(new[512:34 * 512], old[512:34 * 512])
            self.assertEqual(new[34 * 512 + 500:34 * 512 + 508], b"\x23" + bytes(7))
            self.assertEqual(new[37 * 512:], old[37 * 512:])
            for bad in (b"c" * (2015 * 512), b""):
                core.write_bytes(bad)
                with self.assertRaises(ValueError):
                    bios.write(disk, boot, core)
            self.assertEqual(disk.read_bytes(), new)

    def test_memory_soldered_in_is_no_stick(self):
        """lsblk calls eMMC hotplug, like a card one can take out: the only disk of a cheap tablet was listed as "USB drive"."""
        def disk(path, tran=None):
            return {"path": path, "type": "disk", "ro": False, "size": 64 << 30, "serial": "", "model": "", "tran": tran, "hotplug": True, "children": []}
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(server, is_live=lambda: True, cmd=lambda *_: json.dumps(
                {"blockdevices": [disk("/dev/mmcblk0"), disk("/dev/mmcblk1"), disk("/dev/sda", "usb")]})), mock.patch.object(common, "SYS_BLOCK", d):
            for name, kind in (("mmcblk0", "MMC"), ("mmcblk1", "SD")):
                os.makedirs(f"{d}/{name}/device")
                pathlib.Path(f"{d}/{name}/device/type").write_text(f"{kind}\n")
            self.assertEqual([(x["disk"], x["usb"]) for x in server.disks({})["disks"]], [("/dev/mmcblk0", False), ("/dev/mmcblk1", True), ("/dev/sda", True)])

    @unittest.skipUnless(helper, "needs Linux")
    def test_the_loader_fits_the_firmware(self):
        """Old Atom tablets: a processor with 64 bits, and firmware that starts programs of 32 bits only."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(helper, "FIRMWARE", d):
            self.assertEqual(helper.loader(), "\\EFI\\agopenos\\shimx64.efi")
            for bits, want in (("64", "\\EFI\\agopenos\\shimx64.efi"), ("32", "\\EFI\\BOOT\\BOOTIA32.EFI")):
                pathlib.Path(f"{d}/fw_platform_size").write_text(bits + "\n")
                self.assertEqual(helper.loader(), want)

    @unittest.skipUnless(helper, "needs Linux")
    def test_written_when_no_partition_is_needed_any_more(self):
        """The system reads the table again after it, and the partitions are gone for a moment: a mount failed then."""
        steps = inspect.getsource(helper.job_install)
        self.assertGreater(steps.index("bios.write("), max(steps.rindex(s) for s in ("mounted(", '"efibootmgr"', "mkfs")))


@unittest.skipUnless(helper, "needs Linux")
class StartMenu(unittest.TestCase):
    """What GRUB does on an installed machine, up to its menu. Its language is bash but for a few words."""
    WORDS = '''set() { printf -v "${1%%=*}" %s "${1#*=}"; }
load_env() { while IFS== read -r k v; do printf -v "$k" %s "$v"; done <"$2"; }
save_env() { f=$2; shift 2; for k; do { grep -v "^$k=" "$f"; echo "$k=${!k}"; } >"$f.n"; mv "$f.n" "$f"; done; }
'''

    def starts(self, times, slots="AB", **env):
        """That many starts in a row, none of them a good one: the slot of each, with "m" when the menu is shown."""
        with tempfile.TemporaryDirectory(dir=TMP) as top:
            for slot in slots:
                os.makedirs(f"{top}/agopenos/{slot}")
                pathlib.Path(f"{top}/agopenos/{slot}/version.json").touch()
            pathlib.Path(f"{top}/agopenos/grubenv").write_text("".join(f"{k}={v}\n" for k, v in env.items()), newline="\n")
            menu = pathlib.Path(f"{TOP}/rootfs/usr/share/aow/grub-disk.cfg").read_text(encoding="utf-8").partition("function pick")[0]
            menu = menu.replace("($root)", pathlib.Path(top).as_posix()) + '''echo "$slot$(test $timeout_style = hidden || echo m) ${fallback-}"\n'''
            seen = [subprocess.run(["bash", "-c", self.WORDS + menu], check=True, capture_output=True, text=True).stdout.split() for _ in range(times)]
            self.env = dict(line.split("=", 1) for line in pathlib.Path(f"{top}/agopenos/grubenv").read_text().splitlines())
        self.fallback = {s[1] if len(s) > 1 else None for s in seen}
        return " ".join(s[0] for s in seen)

    def test_a_system_that_starts_no_more_gives_way(self):
        """Its place on the disk is damaged. The menu alone is no help on a tablet without a keyboard."""
        self.assertEqual(self.starts(4), "A A Am B")
        self.assertEqual((self.env["aow_slot"], self.env["aow_failed"]), ("B", "1"))
        self.assertEqual(self.starts(4, aow_slot="B"), "B B Bm A")
        self.assertEqual(self.starts(9), "A A Am B B Bm A A Am")       # and back, when that one is no better

    def test_nothing_to_give_way_to(self):
        self.assertEqual(self.starts(5, slots="A"), "A A Am Am Am")
        self.assertEqual(self.fallback, {None})

    def test_a_system_that_can_not_be_read(self):
        """GRUB itself does not get its kernel: then it takes the other one at once."""
        self.starts(1)
        entries = re.findall(r'^\s*menuentry "([^"]+)"', pathlib.Path(f"{TOP}/rootfs/usr/share/aow/grub-disk.cfg").read_text(encoding="utf-8"), re.M)
        self.assertEqual([entries[int(n)] for n in self.fallback], ["AgOpenOS - previous version"])

    def entry(self, platform, bad, slots="AB", **env):
        """What the first entry of the menu does, with the kernels of these slots damaged: GRUB reads them, and the firmware refuses them."""
        with tempfile.TemporaryDirectory(dir=TMP) as top:
            for slot in slots:
                os.makedirs(f"{top}/agopenos/{slot}")
                pathlib.Path(f"{top}/agopenos/{slot}/version.json").touch()
            pathlib.Path(f"{top}/agopenos/grubenv").write_text("".join(f"{k}={v}\n" for k, v in env.items()), newline="\n")
            menu = pathlib.Path(f"{TOP}/rootfs/usr/share/aow/grub-disk.cfg").read_text(encoding="utf-8").partition('menuentry "AgOpenOS - safe')[0]
            menu = menu.replace("($root)", pathlib.Path(top).as_posix()).replace('menuentry "AgOpenOS"', "entry()")
            words = self.WORDS + f'''grub_platform={platform}
linux() {{ for w; do case $w in aow.slot=*) seen=${{w#*=}};; esac; done; }}
initrd() {{ :; }}
boot() {{ case "{bad}" in *$seen*) echo "no-$seen"; return 1;; esac; echo "boot-$seen"; exit; }}
reboot() {{ echo reboot; exit; }}
'''
            seen = subprocess.run(["bash", "-c", words + menu + "entry\nboot\necho end\n"], check=True, capture_output=True, text=True).stdout.split()
            self.env = dict(line.split("=", 1) for line in pathlib.Path(f"{top}/agopenos/grubenv").read_text().splitlines())
        return " ".join(seen)

    def test_a_damaged_kernel_on_a_machine_with_uefi(self):
        """After one that it has refused some firmware breaks down with the next one: so the machine starts anew, with the other system."""
        self.assertEqual(self.entry("efi", ""), "boot-A")
        self.assertEqual(self.entry("efi", "B", aow_slot="B"), "no-B reboot")
        self.assertEqual({k: self.env.get(k) for k in ("aow_slot", "aow_failed", "aow_starts")}, {"aow_slot": "A", "aow_failed": "1", "aow_starts": "0"})
        self.assertEqual(self.entry("efi", "B", **self.env), "boot-A")
        self.assertEqual(self.entry("efi", "B", aow_slot="B", aow_trial="1"), "no-B reboot")        # a new version
        self.assertEqual((self.env["aow_slot"], self.env["aow_trial"], self.env["aow_tried"]), ("A", "0", "0"))
        # Round and round would be no better: with none to go to, or the other one known for not starting, it ends as an old BIOS does.
        self.assertEqual(self.entry("efi", "A", slots="A"), "no-A end")
        self.assertEqual(self.entry("efi", "AB", aow_slot="A", aow_failed="1"), "no-A end")
        self.assertEqual(self.entry("pc", "B", aow_slot="B"), "no-B end")       # (and GRUB takes the entry to fall back to)

    def test_a_new_version_on_trial(self):
        self.assertEqual(self.starts(2, aow_slot="B", aow_trial="1"), "B A")
        self.assertEqual((self.env["aow_slot"], self.env["aow_trial"], self.env["aow_failed"]), ("A", "0", "1"))
        # The one before gets all of its own tries.
        self.assertEqual(self.starts(4, aow_slot="B", aow_trial="1"), "B A A Am")


class DamagedOrFull(unittest.TestCase):
    """Whatever became of what was saved, and with no room to save anything: the machine has to come up."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        for name in ("apps/v1", "apps/v2", "nm", "run"):
            os.makedirs(f"{d.name}/{name}")
        for v in ("v1", "v2"):
            exe = pathlib.Path(f"{d.name}/apps/{v}/AgOpenWeb.Desktop")
            exe.write_text("")
            exe.chmod(0o755)
        self.state = f"{d.name}/apps/state.json"
        for name, value in {"DATA": d.name, "APPS": f"{d.name}/apps", "RUN": f"{d.name}/run", "HOTSPOT": f"{d.name}/hotspot.json",
                            "OWN_WAITS": f"{d.name}/waits"}.items():
            p = mock.patch.object(helper, name, value)
            p.start()
            self.addCleanup(p.stop)

    def chosen(self):
        helper.app_select()
        return pathlib.Path(f"{self.dir}/run/app-dir").read_text().rpartition("/")[2]

    def full(self):
        """No byte is free on /data; what is in memory (/run) can still be written."""
        real = os.fsync

        def fsync(fd):
            if self.filling:
                raise OSError(28, "No space left on device")
            real(fd)
        self.filling = True
        self.addCleanup(setattr, self, "filling", False)
        return mock.patch.object(common.os, "fsync", fsync)

    def test_a_damaged_note_of_the_programs(self):
        for text in ("[]", '"x"', "7", "null", "", "{", '{"current": 5, "trial": true, "tries": "x"}', '{"trial": 1}', "\0" * 40):
            pathlib.Path(self.state).write_text(text)
            self.assertEqual(self.chosen(), "agopenweb", text)

    def test_a_damaged_network_profile(self):
        """Without the cable's profile no module is within reach; the address may be one that was typed in."""
        os.makedirs(f"{self.dir}/state")
        path = pathlib.Path(f"{self.dir}/nm/modules.nmconnection")
        helper.seed_network()
        self.assertEqual(path.read_text(), helper.WIRED)
        mine = helper.WIRED.replace("192.168.5.10/24", "192.168.1.10/24")
        path.write_text(mine)
        helper.seed_network()       # a start with it
        for text in ("", "\0" * 400, mine[:60], "\udcff"):
            path.write_bytes(text.encode("utf-8", "surrogateescape"))
            helper.seed_network()
            self.assertEqual(path.read_text(), mine, repr(text[:20]))
        pathlib.Path(f"{self.dir}/state/modules.nmconnection").write_text("\0")
        path.write_text("\0")
        helper.seed_network()       # both are damaged: as it came
        self.assertEqual(path.read_text(), helper.WIRED)
        with self.full():
            path.write_text(mine)
            helper.seed_network()
        self.assertEqual(path.read_text(), mine)

    def test_no_room_to_count_the_tries(self):
        """A new program whose starts can not be counted could fail for ever: the one before it runs."""
        common.write_json(self.state, {"current": "v2", "previous": "v1", "trial": True, "tries": 1})
        real = common.write_json

        def write(path, *a, **kw):
            if path == self.state:
                raise OSError(28, "No space left on device")
            real(path, *a, **kw)
        with mock.patch.object(helper, "write_json", write):
            self.assertEqual(self.chosen(), "v1")
        self.assertEqual(self.chosen(), "v2")       # with room again its trial goes on

    def test_what_can_not_be_saved_leaves_the_old_and_no_scraps(self):
        path = f"{self.dir}/x.json"
        common.write_json(path, {"a": 1})
        with self.full(), self.assertRaises(OSError):
            common.write_json(path, {"a": 2})
        self.assertEqual(common.read_json(path), {"a": 1})
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])

    def test_a_value_of_another_kind_is_no_value(self):
        path = f"{self.dir}/x.json"
        for text in ("[1]", '"x"', "null", "7", "[" * 100000):
            pathlib.Path(path).write_text(text)
            self.assertEqual(common.read_json(path, {}), {}, text[:9])

    def test_modules_on_an_adapter_that_looks_like_a_phone(self):
        """No address comes there, ever: then the cable's own profile gets its turn. Machines that have the profile of before get the new one."""
        os.makedirs(f"{self.dir}/state")
        path = pathlib.Path(f"{self.dir}/nm/usb-internet.nmconnection")
        helper.seed_network()
        new = path.read_text()
        self.assertRegex(new, r"(?m)^autoconnect-retries=1$")
        path.write_text(new.replace("autoconnect-retries=1\n", "").replace("dhcp-timeout=15\n", ""))
        helper.seed_network()
        self.assertEqual((path.read_text(), pathlib.Path(f"{self.dir}/state/usb-internet.nmconnection").read_text()), (new, new))
        with tempfile.TemporaryDirectory() as net:
            for name, driver in (("enx1", "cdc_ncm"), ("enx2", "cdc_ether"), ("eth0", "e1000e")):
                os.makedirs(f"{net}/{name}/device/driver")
                pathlib.Path(f"{net}/{name}/carrier").write_text("1\n")
            says = {"enx1": "192.168.5.10", "enx2": "192.168.42.7", "eth0": "192.168.5.10"}
            drivers = {f"{net}/{n}/device/driver": f"/x/{d}" for n, d in (("enx1", "cdc_ncm"), ("enx2", "cdc_ether"), ("eth0", "e1000e"))}
            with mock.patch.object(helper, "NET", net), mock.patch.object(helper.os.path, "realpath", lambda p: drivers.get(p, p)), \
                    mock.patch.object(helper, "run", lambda *a: json.dumps([{"addr_info": [{"local": says[a[-1]], "prefixlen": 24}]}])):
                self.assertEqual([c["name"] for c in helper.cable_cards()], ["enx1", "eth0"])

    def test_fields_are_awaited_while_the_own_wifi_is_switched_on(self):
        """The two machines have no network in common: who sees that switches the machine's own WiFi on, with the code already on the screen.
        That wrote the firewall anew, without the door for the fields."""
        rules = []
        with mock.patch.object(helper, "quiet"), mock.patch.object(helper.subprocess, "run", lambda *a, **k: rules.append(k["input"])), \
                mock.patch.object(helper, "in_steps", lambda *a: helper.firewall({"share": False})):
            helper.job_fields_receive({"code": "12345678"}, None)
            helper.firewall({"share": False})
        self.assertEqual([f"dport {helper.share.PORT} accept" in r for r in rules], [True, True, False, False])

    def test_a_damaged_own_wifi(self):
        for text in ('"x"', "[]", '{"on": true}', '{"on": true, "card": 5, "ssid": "a", "password": "b"}'):
            pathlib.Path(f"{self.dir}/hotspot.json").write_text(text)
            helper.own_wifi_at_start()
            with mock.patch.object(helper, "quiet"), mock.patch.object(helper.subprocess, "run") as nft:
                helper.firewall({"share": False})
            self.assertIn("policy drop", nft.call_args.kwargs["input"])

    def test_no_room_does_not_cost_the_own_wifi(self):
        common.write_json(f"{self.dir}/hotspot.json", {"on": True, "card": "wlan0", "ssid": "AgOpenOS-1", "password": "abcdefgh23"})
        helper.own_wifi_at_start()
        path = pathlib.Path(f"{self.dir}/nm/own-wifi.nmconnection")
        before = path.read_text()
        pathlib.Path(f"{self.dir}/nm/home.nmconnection").write_text("[connection]\ntype=wifi\n")      # so it has to be written anew
        with self.full():
            helper.own_wifi_at_start()
        self.assertEqual(path.read_text(), before)
        self.assertEqual(sorted(os.listdir(f"{self.dir}/nm")), ["home.nmconnection", "own-wifi.nmconnection"])

    def test_one_part_that_fails_keeps_none_of_the_others(self):
        parts = ("new_token", "data_folders", "finish_restore", "seed_program", "seed_network", "own_wifi_at_start", "apply_settings", "seed_clock")
        for bad in parts:
            with contextlib.ExitStack() as stack:
                ran = {n: stack.enter_context(mock.patch.object(helper, n)) for n in parts}
                ran[bad].side_effect = OSError(30, "Read-only file system")
                with self.assertRaises(SystemExit):
                    helper.prepare()
                self.assertTrue(all(m.called for m in ran.values()), bad)


def server_fell(at):
    with mock.patch.object(server, "RUN", f"{at.top}/run"):
        return server.fell_back()


@unittest.skipUnless(helper, "needs Linux")
class Sticks(unittest.TestCase):
    """More than one stick in the machine, and one stick in more than one machine."""
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.top, self.usb = d.name, f"{d.name}/usb"
        os.makedirs(self.usb)

        @contextlib.contextmanager
        def stick(write):
            yield self.usb

        def as_program(what, spec):
            if what == "settings-as-program":
                return helper.settings_in()
            with mock.patch("builtins.print") as said:
                helper.import_all_as_program(json.loads(json.dumps(spec)))
            return json.loads(said.call_args.args[0])
        for name, value in {"usb_mounted": stick, "as_program": as_program, "run": mock.Mock(return_value=""), "carried_in": mock.Mock(),
                            "carried_out": mock.Mock(return_value={}), "SYS_BLOCK": f"{d.name}/block",
                            "usb_partitions": lambda: [{"path": "/dev/sdb1", "label": "X", "size": 1, "fstype": "vfat"}]}.items():
            p = mock.patch.object(helper, name, value)
            self.partitions = p.get_original()[0] if name == "usb_partitions" else None
            p.start()
            self.addCleanup(p.stop)

    @contextlib.contextmanager
    def machine(self, name):
        os.makedirs(f"{self.top}/{name}/AgOpenWeb/Fields", exist_ok=True)
        with mock.patch.object(helper, "APP_DATA", f"{self.top}/{name}/AgOpenWeb"), mock.patch.object(helper, "machine_id", lambda: name * 8), \
                mock.patch.object(helper, "own_name", lambda: f"Tractor {name}"):
            yield

    def put(self, path, text):
        os.makedirs(os.path.dirname(f"{self.top}/{path}"), exist_ok=True)
        pathlib.Path(f"{self.top}/{path}").write_text(text)

    def get(self, path):
        return pathlib.Path(f"{self.top}/{path}").read_text()

    @staticmethod
    def disk(path, size, label="", tran="usb", parts=1):
        blank = {"mountpoints": [None], "partuuid": None, "tran": None, "rm": False, "hotplug": True}
        return {**blank, "path": path, "tran": tran, "fstype": None, "label": None, "size": size, "type": "disk", "children": [
            {**blank, "path": f"{path}{n + 1}", "fstype": "vfat", "label": label, "size": size // (n + 1), "type": "part"} for n in range(parts)]}

    def test_a_restore_that_was_cut_off(self):
        """The power goes at every single step of it: the settings are all of one machine, and after the next start nothing is left over."""
        names = [f"Vehicles/{n}.json" for n in ("Case", "Claas", "Fendt")] + ["appsettings.json"]
        for n in names:
            self.put(f"a/AgOpenWeb/{n}", "a's")
        with self.machine("a"):
            helper.job_usb_export({"what": "full"}, lambda *_: None)

        class Cut(BaseException):
            """As if the power went: nothing that comes after it is done."""
        seen, real = set(), {n: getattr(os, n) for n in ("replace", "rename")}
        for at in range(12):
            shutil.rmtree(f"{self.top}/b", ignore_errors=True)
            for n in names:
                self.put(f"b/AgOpenWeb/{n}", "own")
            steps = []

            def step(what):
                def do(*args):
                    if len(steps) >= at:        # noqa: B023
                        raise Cut
                    steps.append(what)      # noqa: B023
                    return real[what](*args)
                return do
            with self.machine("b"):
                with mock.patch.multiple(helper.os, **{n: step(n) for n in real}), mock.patch.object(helper.shutil, "rmtree"):
                    try:
                        helper.job_usb_import({"what": "full"}, lambda *_: None)
                    except Cut:
                        pass
                helper.finish_restore()     # the next start
                got = {self.get(f"b/AgOpenWeb/{n}") for n in names}
                self.assertEqual(len(got), 1, (at, steps))
                seen |= got
                self.assertEqual(os.listdir(f"{self.top}/b"), ["AgOpenWeb"], (at, steps))
                self.assertEqual(sorted(os.listdir(f"{self.top}/b/AgOpenWeb")), ["Fields", "Vehicles", "appsettings.json"], (at, steps))
        self.assertEqual(seen, {"own", "a's"})

    def test_nothing_of_our_vehicle_stays_beside_the_one_of_the_backup(self):
        """The other machine has not learnt how it drives forward yet; ours has, under the same name. The power goes at every step of it."""
        self.put("a/AgOpenWeb/Vehicles/Fendt.json", '{"of": "a"}')
        self.put("a/AgOpenWeb/Vehicles/Fendt.AutoSteer.json", '{"of": "a"}')
        with self.machine("a"):
            helper.job_usb_export({"what": "full"}, lambda *_: None)

        class Cut(BaseException):
            pass
        real, seen = {n: getattr(os, n) for n in ("replace", "rename", "unlink")}, set()
        for at in range(9):
            shutil.rmtree(f"{self.top}/b", ignore_errors=True)
            for n in ("Fendt.json", "Fendt.AutoSteer.json", "Fendt.AutoSteer.json.bak", "Fendt.Forward.csv", "Other.Forward.csv"):
                self.put(f"b/AgOpenWeb/Vehicles/{n}", '{"of": "b"}')
            steps = []

            def step(what):
                def do(*args, **kw):
                    if len(steps) >= at:        # noqa: B023
                        raise Cut
                    steps.append(what)      # noqa: B023
                    return real[what](*args, **kw)
                return do
            with self.machine("b"):
                with mock.patch.multiple(helper.os, **{n: step(n) for n in real}), mock.patch.object(helper.shutil, "rmtree"):
                    with contextlib.suppress(Cut):
                        helper.job_usb_import({"what": "full"}, lambda *_: None)
                helper.finish_restore()     # the next start
                got = tuple(self.get(f"b/AgOpenWeb/Vehicles/{n}") if os.path.exists(f"{self.top}/b/AgOpenWeb/Vehicles/{n}") else ""
                            for n in ("Fendt.json", "Fendt.AutoSteer.json", "Fendt.AutoSteer.json.bak", "Fendt.Forward.csv", "Other.Forward.csv"))
                self.assertIn(got, [('{"of": "b"}',) * 5, ('{"of": "a"}', '{"of": "a"}', "", "", '{"of": "b"}')], (at, steps))
                seen.add(got)
        self.assertEqual(len(seen), 2)

    def test_no_room_for_a_restore_changes_nothing(self):
        """The storage is full just when a folder is made for what is brought back: else a part of it would be here, and the rest would
        come at the next start, over what was set meanwhile."""
        self.put("a/AgOpenWeb/appsettings.json", "a's")
        self.put("a/AgOpenWeb/Tools/Plough.json", "a's")
        with self.machine("a"):
            helper.job_usb_export({"what": "full"}, lambda *_: None)
        self.put("b/AgOpenWeb/appsettings.json", "own")
        real = os.makedirs

        def makedirs(path, *args, **kw):
            if path.replace(os.sep, "/") == f"{self.top}/b/AgOpenWeb/Tools".replace(os.sep, "/"):
                raise OSError(28, "No space left on device")
            return real(path, *args, **kw)
        with self.machine("b"):
            with mock.patch.object(helper.os, "makedirs", makedirs), self.assertRaises((OSError, common.BadRequest)):
                helper.job_usb_import({"what": "full"}, lambda *_: None)
            self.assertEqual(self.get("b/AgOpenWeb/appsettings.json"), "own")
            self.assertFalse(os.path.exists(helper.restoring()))

    def test_a_second_restore_does_not_lose_the_rest_of_the_first(self):
        """The first one was broken off half way. The stick of the second is pulled: then all the settings are those of the first."""
        self.put("a/AgOpenWeb/appsettings.json", "second")
        self.put("a/AgOpenWeb/Vehicles/Fendt.json", "second")
        with self.machine("a"):
            helper.job_usb_export({"what": "full"}, lambda *_: None)
        self.put("b/AgOpenWeb/appsettings.json", "first")
        self.put("b/AgOpenWeb/Vehicles/Fendt.json", "own")
        self.put("b/restore/Vehicles/Fendt.json", "first")
        with self.machine("b"):
            with mock.patch.object(helper.shutil, "copyfile", side_effect=OSError(5, "Input/output error")), \
                    self.assertRaises((OSError, common.BadRequest)):
                helper.job_usb_import({"what": "full"}, lambda *_: None)
            helper.finish_restore()
            self.assertEqual({self.get(f"b/AgOpenWeb/{n}") for n in ("appsettings.json", "Vehicles/Fendt.json")}, {"first"})
            helper.job_usb_import({"what": "full"}, lambda *_: None)
            self.assertEqual({self.get(f"b/AgOpenWeb/{n}") for n in ("appsettings.json", "Vehicles/Fendt.json")}, {"second"})

    def test_which_one(self):
        big, small = self.disk("/dev/sdb", 64 << 30), self.disk("/dev/sdc", 4 << 30, parts=2)
        installer, card = self.disk("/dev/sdd", 128 << 30, helper.STICK_LABEL), self.disk("/dev/mmcblk1p", 256 << 30, tran=None)
        inside = self.disk("/dev/mmcblk0p", 512 << 30, tran=None)       # eMMC, with Windows on it: lsblk calls all of these hotplug
        for name, kind in (("mmcblk1p", "SD"), ("mmcblk0p", "MMC")):
            self.put(f"block/{name}/device/type", f"{kind}\n")
        with mock.patch.object(helper, "usb_partitions", self.partitions), mock.patch.object(helper, "cmdline", lambda _: None):
            for there, want in (([small], "/dev/sdc1"), ([installer, small], "/dev/sdc1"), ([installer], "/dev/sdd1"), ([inside, card, small], "/dev/sdc1"),
                                ([inside, card], "/dev/mmcblk1p1"), ([inside], "no-usb"), ([], "no-usb"), ([big, small], "two-sticks"),
                                ([installer, big, small, card], "two-sticks")):
                with self.subTest(want=want, there=[d["path"] for d in there]), mock.patch.object(helper, "lsblk", lambda: there):      # noqa: B023
                    try:
                        got = helper.the_stick()["path"]
                    except common.BadRequest as e:
                        got = str(e)
                    self.assertEqual(got, want)

    def test_two_tractors_do_not_mix(self):
        self.put("a/AgOpenWeb/Fields/Home/Coverage.bin", "worked by a")
        self.put("a/AgOpenWeb/Fields/Home/Flags.txt", "a stone")
        self.put("a/AgOpenWeb/Fields/Only a/f", "a")
        self.put("a/AgOpenWeb/Vehicles/Fendt.json", '{"wheelbase": 2.5}')
        self.put("b/AgOpenWeb/Fields/Home/Coverage.bin", "worked by b")
        self.put("b/AgOpenWeb/Vehicles/Fendt.json", '{"wheelbase": 3.4}')
        for name in "ab":
            with self.machine(name):
                helper.job_usb_keep({}, lambda *_: None)
        auto = "usb/AgOpenOS/auto_aaaaaaaa"
        self.assertEqual((self.get(f"{auto}/Fields/Home/Coverage.bin"), self.get(f"{auto}/Vehicles/Fendt.json")), ("worked by a", '{"wheelbase": 2.5}'))
        self.assertEqual(os.listdir(f"{self.usb}/AgOpenOS/auto_bbbbbbbb/Fields/Home"), ["Coverage.bin"])
        with self.machine("b"):         # its own copy is the newest one, but nobody asks for that one
            self.assertEqual(helper.job_usb_import({"what": "fields"}, lambda *_: None), {"added": 1, "kept": 1})
            self.assertEqual(self.get("b/AgOpenWeb/Fields/Only a/f"), "a")
            there = helper.job_fields_list({"usb": True}, None)["stick"]
            self.assertEqual({(os.path.basename(s["from"]), s["of"]) for s in there}, {("auto_aaaaaaaa", "Tractor a"), ("auto_bbbbbbbb", "")})
        self.put("c/AgOpenWeb/Vehicles/x", "")
        with self.machine("c"):         # what both of them have, as when there was one folder for all
            self.assertEqual(helper.job_usb_import({"what": "fields"}, lambda *_: None)["added"], 2)

    def test_the_folder_of_before(self):
        self.put("a/AgOpenWeb/Fields/Home/f", "1")
        self.put("a/AgOpenWeb/Vehicles/Fendt.json", "{}")
        for other in ("Fields/Only there/f", "Vehicles/Claas.json", "Vehicles/Fendt.AutoSteer.json", "Fields/Home/Flags.txt"):     # another tractor's, perhaps: it is left as it is
            self.put("usb/AgOpenOS/auto/export.json", '{"type": "fields"}')
            self.put("usb/AgOpenOS/auto/Fields/Home/f", "theirs")
            self.put(f"usb/AgOpenOS/auto/{other}", "{}")
            with self.machine("a"):
                helper.job_usb_keep({}, lambda *_: None)
            self.assertEqual(sorted(os.listdir(f"{self.usb}/AgOpenOS")), ["auto", "auto_aaaaaaaa"])
            self.assertEqual(self.get("usb/AgOpenOS/auto/Fields/Home/f"), "theirs")
            shutil.rmtree(f"{self.usb}/AgOpenOS")
        # The program itself deletes files of a field. So this is our own old copy, and nobody knows: ours of today counts, too.
        self.put("usb/AgOpenOS/auto/export.json", '{"type": "fields"}')
        self.put("usb/AgOpenOS/auto/Fields/Home/cleared", "")
        self.put("a/AgOpenWeb/Fields/New/f", "1")
        with self.machine("a"):
            helper.job_usb_keep({}, lambda *_: None)
            shutil.rmtree(f"{self.top}/a/AgOpenWeb/Fields/New")
            self.assertEqual(helper.job_usb_import({"what": "fields"}, lambda *_: None)["added"], 1)
            self.assertEqual(self.get("a/AgOpenWeb/Fields/New/f"), "1")
        shutil.rmtree(f"{self.top}/a/AgOpenWeb/Fields/New")
        shutil.rmtree(f"{self.usb}/AgOpenOS")
        self.put("usb/AgOpenOS/auto/export.json", '{"type": "fields"}')
        self.put("usb/AgOpenOS/auto/Fields/Home/f", "1")
        self.put("usb/AgOpenOS/auto/Vehicles/Fendt.json", "{}")
        with self.machine("a"):
            helper.job_usb_keep({}, lambda *_: None)
            self.assertEqual(os.listdir(f"{self.usb}/AgOpenOS"), ["auto_aaaaaaaa"])
        self.put("usb/AgOpenOS/auto/export.json", '{"type": "fields"}')         # written by an older version in between
        with self.machine("a"):
            helper.job_usb_keep({}, lambda *_: None)
            self.assertEqual(sorted(os.listdir(f"{self.usb}/AgOpenOS")), ["auto", "auto_aaaaaaaa"])

    def test_two_updates_on_one_stick(self):
        """The whole system and the program alone: first the system, then what is still newer than here."""
        taken, here = [], {"system": "26.12.28", "app": "26.12.28"}
        for i, n in enumerate(("agopenos-26.12.29.aowup", "agopenos-26.12.9.aowup", "agopenos-program-26.12.30.aowapp", "agopenos-program-26.12.29.aowapp",
                               "._agopenos-26.12.31.aowup")):
            self.put(f"usb/{n}", "")
            os.utime(f"{self.usb}/{n}", (1.7e9 + i, 1.7e9 + i))
        with self.machine("a"), mock.patch.object(helper, "apply_update", lambda p, _: taken.append(os.path.basename(p))), \
                mock.patch.object(helper, "read_json", lambda p, d: {"version": here["system"]} if p.endswith("version.json") else common.read_json(p, d)), \
                mock.patch.object(helper, "running_program", lambda: {"version": here["app"]}, create=True):
            helper.job_update({}, lambda *_: None)
            here.update(system="26.12.29", app="26.12.29")
            helper.job_update({}, lambda *_: None)
            here["app"] = "26.12.30"
            helper.job_update({}, lambda *_: None)      # nothing is newer: as the person wants it, the one that was copied last
        self.assertEqual(taken, ["agopenos-26.12.29.aowup", "agopenos-program-26.12.30.aowapp", "agopenos-program-26.12.29.aowapp"])

    def test_a_full_backup_is_taken_whole_or_not(self):
        self.put("a/AgOpenWeb/appsettings.json", "a's")
        self.put("a/AgOpenWeb/Vehicles/Fendt.json", "a's")
        self.put("a/AgOpenWeb/Fields/Home/f", "a's")
        with self.machine("a"):
            older = helper.job_usb_export({"what": "full"}, lambda *_: None)["folder"]
        os.rename(f"{self.usb}/AgOpenOS/{older}", f"{self.usb}/AgOpenOS/backup_2026-12-20_18-00-00")
        self.put("usb/AgOpenOS/backup_2027-12-01_08-00-00/export.json", '{"type": "backup"}')      # by a clock that ran ahead, of an older version
        self.put("usb/AgOpenOS/backup_2027-12-01_08-00-00/appsettings.json", "from the future")
        self.put("b/AgOpenWeb/appsettings.json", "own")
        self.put("b/AgOpenWeb/Vehicles/Fendt.json", "own")
        chosen = "AgOpenOS/backup_2026-12-20_18-00-00"
        settings = lambda: (self.get("b/AgOpenWeb/appsettings.json"), self.get("b/AgOpenWeb/Vehicles/Fendt.json"))        # noqa: E731
        with self.machine("b"):
            self.assertEqual(helper.job_fields_list({"backups": True}, None),
                             {"backups": [{"from": "AgOpenOS/backup_2027-12-01_08-00-00", "of": ""}, {"from": chosen, "of": "Tractor a"}]})
            real, done = shutil.copyfile, []

            def copyfile(one, to, **kw):        # the stick is pulled after the first of the settings
                if "/Fields/" not in one.replace(os.sep, "/"):
                    done.append(one)
                    if len(done) > 1:
                        raise OSError(5, "Input/output error")
                return real(one, to, **kw)
            with mock.patch.object(helper.shutil, "copyfile", copyfile), self.assertRaises(OSError):
                helper.job_usb_import({"what": "full", "from": chosen}, lambda *_: None)
            self.assertEqual(settings(), ("own", "own"))
            self.assertEqual(helper.job_usb_import({"what": "full", "from": chosen}, lambda *_: None)["added"], 1)
            self.assertEqual(settings(), ("a's", "a's"))
            self.assertEqual([n for _, _, names in os.walk(f"{self.top}/b") for n in names if n.endswith("aow-part")] +
                             [n for n in os.listdir(f"{self.top}/b") if n != "AgOpenWeb"], [])
            with self.assertRaisesRegex(common.BadRequest, "nothing-to-import"):
                helper.job_usb_import({"what": "full", "from": "AgOpenOS/backup_2020-01-01_00-00-00"}, lambda *_: None)


@unittest.skipUnless(helper, "needs Linux")
class StickPulled(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.device, self.usb = f"{d.name}/sdb1", f"{d.name}/usb"
        os.makedirs(self.usb)
        os.makedirs(f"{d.name}/data/Fields/A")
        pathlib.Path(f"{d.name}/data/Fields/A/f").write_text("a")
        pathlib.Path(self.device).write_text("")
        for name, value in {"USB": self.usb, "APP_DATA": f"{d.name}/data", "mounted": lambda *a: contextlib.nullcontext(),
                            "usb_partitions": lambda: [{"path": self.device, "label": "X", "size": 1, "fstype": "vfat"}]}.items():
            p = mock.patch.object(helper, name, value)
            p.start()
            self.addCleanup(p.stop)

    def told(self, write, error):
        with self.assertRaises(common.BadRequest) as e, helper.usb_mounted(write):
            if error:
                raise error
        return str(e.exception)

    def test_is_told_as_such(self):
        self.assertEqual(self.told(True, common.BadRequest("bad-update")), "bad-update")
        os.unlink(self.device)
        for error in (OSError(5, "I/O error"), common.BadRequest("bad-update"), subprocess.CalledProcessError(1, "sync")):
            self.assertEqual(self.told(False, error), "usb-error")
        self.assertEqual(self.told(True, None), "usb-error")        # the kernel took the data, the stick did not
        with helper.usb_mounted(False):
            pass        # all was read before

    def test_half_a_copy_does_not_stay(self):
        def copy(*a, **kw):
            raise OSError(28, "No space left on device")
        with mock.patch.object(helper, "copy_tree", copy), self.assertRaises(common.BadRequest) as e:
            helper.job_usb_export({"what": "fields"}, lambda *a: None)
        self.assertEqual(str(e.exception), "usb-full")
        self.assertEqual(os.listdir(f"{self.usb}/AgOpenOS"), [])

    def test_a_field_is_on_the_disk_before_it_has_its_name(self):
        seen = []

        def run(*cmd, **kw):
            seen.append((cmd, os.path.exists(f"{self.usb}/to")))
        with mock.patch.object(helper, "run", run):
            helper.bring_in(f"{helper.APP_DATA}/Fields/A", f"{self.usb}/to")
        self.assertEqual([(c[0], there) for c, there in seen], [("sync", False)])
        self.assertTrue(os.path.exists(f"{self.usb}/to/f"))


if __name__ == "__main__":
    unittest.main()
