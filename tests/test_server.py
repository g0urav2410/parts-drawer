"""Who may reach the program, tried over real connections on this computer only."""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import server as W


def free_pair():
    """Two free ports next to each other."""
    import socket
    for port in range(28137, 28337, 2):
        with socket.socket() as a, socket.socket() as b:
            try:
                a.bind(("127.0.0.1", port))
                b.bind(("127.0.0.1", port + 1))
                return port
            except OSError:
                continue
    raise unittest.SkipTest("no free ports")


class Doors(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.port = free_pair()
        self.app = W.App(self.dir.name, self.port, use_kicad=False)
        self.app.phone_bind, self.app.phone_poll = "127.0.0.1", 0.02
        self.main = W.Server(("127.0.0.1", self.port), W.handler(self.app))
        threading.Thread(target=self.main.serve_forever, args=(0.02,), daemon=True).start()
        self.part = self.app.store.add_part(name="NE555", qty=5)

    def tearDown(self):
        self.app.close_phone_door()
        self.main.shutdown()
        self.main.server_close()
        self.app.store.db.close()
        self.dir.cleanup()

    def ask(self, door, method, path, body=None, header=True, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port + door, timeout=5)
        try:
            c.request(method, path, None if body is None else json.dumps(body), {**({"X-Parts-Drawer": "1"} if header else {}), **headers})
            r = c.getresponse()
            data = r.read()
            return r.status, json.loads(data) if "json" in r.headers["Content-Type"] else data, r.headers
        finally:
            c.close()

    def pair(self):
        key = self.app.do_phone(on=True)["key"]
        code, _, heads = self.ask(1, "POST", "/pair", {"key": key})
        self.assertEqual(code, 200)
        self.assertIn("HttpOnly", heads["Set-Cookie"])
        self.assertIn("SameSite=Strict", heads["Set-Cookie"])
        return {"Cookie": heads["Set-Cookie"].split(";")[0]}

    def test_a_screen_from_before_another_computer_took_over(self):
        self.app.sync.state["stamp"] = "new"
        body = {"id": self.part, "mode": "take", "qty": 1}
        code, got, _ = self.ask(0, "POST", "/api/stock", body, **{"X-Inventory": "old"})
        self.assertEqual(code, 409)
        self.assertIn("another computer", got["error"])
        self.assertEqual(self.app.store.one("part", self.part, "part")["qty"], 5)
        code, got, _ = self.ask(0, "POST", "/api/state", {}, **{"X-Inventory": "old"})
        self.assertEqual((code, got["ok"]["stamp"]), (200, "new"))
        self.assertEqual(self.ask(0, "POST", "/api/stock", body, **{"X-Inventory": "new"})[0], 200)

    def test_sharing_is_set_up_at_the_computer_only(self):
        cookie = self.pair()
        for name in ("sync_state", "sync_find", "sync_on", "sync_off", "sync_now", "sync_choose"):
            self.assertEqual(self.ask(1, "POST", "/api/" + name, {}, **cookie)[0], 403, name)
        self.assertEqual(self.ask(0, "POST", "/api/sync_state", {})[1]["ok"]["on"], False)

    def test_computer_door_refuses_others(self):
        self.assertEqual(self.ask(0, "GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(self.ask(0, "POST", "/api/state", {}, header=False)[0], 403)
        self.assertEqual(self.ask(0, "POST", "/api/state", {})[0], 200)

    def door_open(self):
        """Nobody else can listen on a port that is in use. Quicker than waiting for a refused connection."""
        import socket
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", self.port + 1))
                return False
            except OSError:
                return True

    def test_phone_door_is_closed_until_switched_on(self):
        self.assertFalse(self.door_open())
        self.app.do_phone()  # only looking does not open it
        self.assertFalse(self.door_open())
        self.pair()
        self.assertTrue(self.door_open())
        self.app.close_phone_door()
        self.app.open_phone_door()  # still on after a restart
        self.assertTrue(self.door_open())
        self.app.do_phone(on=False)
        self.app.open_phone_door()
        self.assertFalse(self.door_open())

    def test_nothing_without_the_key(self):
        self.app.do_phone(on=True)
        self.assertEqual(self.ask(1, "GET", "/")[0], 200)  # the empty screen
        for method, path in (("POST", "/api/state"), ("POST", "/api/stock"), ("POST", "/attach?id=1&kind=photo"), ("GET", "/files/1-NE555-photo.jpg")):
            for cookie in ({}, {"Cookie": "parts_drawer="}, {"Cookie": "parts_drawer=guess"}):
                self.assertEqual(self.ask(1, method, path, {}, **cookie)[0], 401, path)
        for key in ("", "guess", None, 5):
            self.assertEqual(self.ask(1, "POST", "/pair", {"key": key})[0], 401)

    def test_paired_phone_counts_but_cannot_do_everything(self):
        c = self.pair()
        code, got, _ = self.ask(1, "POST", "/api/state", {}, **c)
        self.assertEqual((code, got["ok"]["phone"], got["ok"]["data_folder"], got["ok"]["kicad"]["file"]), (200, True, "", ""))
        self.assertNotIn(self.app.store.private("phone_key"), json.dumps(got))
        self.assertNotIn("kicad_projects", got["ok"]["settings"])
        self.assertEqual(self.ask(1, "POST", "/api/stock", {"id": self.part, "mode": "take", "qty": 2}, **c)[0], 200)
        self.assertEqual(self.app.store.one("part", self.part, "part")["qty"], 3)
        self.assertEqual(self.ask(1, "POST", "/api/state", {}, header=False, **c)[0], 403)  # another website cannot use the phone's cookie
        for name in ("phone", "save_settings", "save_kind", "delete_part", "delete_place", "delete_project", "merge", "backup", "import_list", "read_list"):
            self.assertEqual(self.ask(1, "POST", "/api/" + name, {}, **c)[0], 403, name)
        for path in ("/export/parts.csv", "/kicad/v1/categories.json", "/files/..%2fparts.db"):
            self.assertEqual(self.ask(1, "GET", path, Authorization="Token parts-drawer", **c)[0], 404, path)

    def test_new_key_disconnects_phones(self):
        c = self.pair()
        self.app.do_phone(new_key=True)
        self.assertEqual(self.ask(1, "POST", "/api/state", {}, **c)[0], 401)

    def test_internet_addresses_are_refused(self):
        self.app.do_phone(on=True)
        with mock.patch.object(W.ipaddress, "ip_address", return_value=mock.Mock(is_private=False)):
            self.assertEqual(self.ask(1, "GET", "/")[0], 403)

    def test_every_phone_action_exists(self):
        for name in W.PHONE_MAY:
            self.assertTrue(hasattr(self.app, "do_" + name), name)


if __name__ == "__main__":
    unittest.main()
