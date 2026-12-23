"""Fast checks without a virtual machine: python3 -m unittest discover -s tests"""
import hashlib
import http.client
import importlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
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
import common  # noqa: E402
import server  # noqa: E402

helper = importlib.import_module("helper") if os.name == "posix" else None
HAS_OPENSSL = shutil.which("openssl") is not None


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
        def answer(url, *_):
            r = mock.MagicMock()
            r.__enter__.return_value = r
            r.geturl.return_value = url.replace("/latest", f"/tag/{tag}" if tag else "")
            r.headers = {"Content-Length": "5"}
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


class Terse(unittest.TestCase):
    def test_escapes(self):
        self.assertEqual(list(server.terse("*:My\\:Net\\\\x:70:WPA2\n")), [["*", "My:Net\\x", "70", "WPA2"]])

    def test_two_adapters(self):
        self.assertEqual(list(server.terse("a:1\n\nb:2\n")), [["a", "1"], ["b", "2"]])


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

    def test_bad_requests(self):
        good = {"X_AOW_Token": "secret-token"}
        with mock.patch.object(server, "cmd", side_effect=AssertionError("nothing may run")):
            for path, body in (("/api/power", '{"what":"halt; rm"}'), ("/api/job/boot", "{}"), ("/api/job/install", "{}"),
                               ("/api/power", "[]"), ("/api/power", "not json")):
                self.assertEqual(self.ask("POST", path, body, **good)[0], 400, path + body)
        self.assertEqual(self.ask("POST", "/api/power", "x" * 70000, **good)[0], 403)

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
        self.assertFalse(os.path.exists(f"{fields}/One"))
        self.assertTrue(os.path.exists(f"{fields}/Two/f") and os.path.exists("/etc/passwd"))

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


class Languages(unittest.TestCase):
    """Every language has every text, with the same {places} in it."""
    UI = TOP / "rootfs/usr/share/aow/ui"
    source = (UI / "i18n.js").read_text(encoding="utf-8")
    english = {k: v.replace("\\'", "'") for k, v in
               re.findall(r"'([\w-]+)': '((?:[^'\\]|\\.)*)'", source[source.index("en: {\n"):])}

    def test_texts(self):
        self.assertGreater(len(self.english), 150)
        codes = re.findall(r"[ {]'?([a-z]{2}(?:-[A-Za-z]+)?)'?: '", self.source[self.source.index("LANGS"):self.source.index("RTL")])
        files = {p.stem.removeprefix("lang-"): p for p in self.UI.glob("lang-*.json")}
        self.assertEqual({c.lower() for c in codes} - {"en"}, set(files))

        def places(text):
            return sorted(re.findall(r"\{\w+\}", text))
        for code, path in files.items():
            texts = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(texts.keys(), self.english.keys(), code)
            for key, text in texts.items():
                self.assertTrue(text.strip(), f"{code} {key}")
                self.assertEqual(places(text), places(self.english[key]), f"{code} {key}")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
