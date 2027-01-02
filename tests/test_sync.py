"""Several computers sharing one folder. The folder is an ordinary one here; a cloud app would carry it between them."""
import glob
import json
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import server as W
import store as ST
import sync as Y

PDF = b"%PDF-1.4 "


class Shared(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.cloud = os.path.join(self.dir, "cloud")
        os.makedirs(self.cloud)
        self.root = os.path.join(self.cloud, Y.NAME)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(Y, "find", lambda: [{"name": "Test Drive", "path": self.cloud}]).start()

    def pc(self, name, on=True):
        """A computer of this name, which keeps it in everything it does."""
        with mock.patch.object(platform, "node", lambda: name):
            app = W.App(os.path.join(self.dir, name), use_kicad=False)
        self.addCleanup(app.store.db.close)
        app.name = name
        for what in ("round", "turn_on", "choose", "tell", "turn_off"):
            real = getattr(app.sync, what)

            def under(*a, _real=real, **k):
                with mock.patch.object(platform, "node", lambda: name):
                    return _real(*a, **k)
            setattr(app.sync, what, under)
        if on:
            app.sync.turn_on(self.cloud)
        return app

    @staticmethod
    def look(*apps):
        for a in apps:
            a.sync.round(final=True)

    @staticmethod
    def names(app):
        return sorted(p["name"] for p in app.store.state()["parts"])

    def pair(self):
        """Two computers that already have the same inventory."""
        a = self.pc("HOME", on=False)
        a.store.save_settings(currency="EUR", ready="yes")
        a.first = a.store.add_part(name="NE555", qty=5)
        a.sync.turn_on(self.cloud)
        b = self.pc("LAPTOP")
        self.assertEqual(self.names(b), ["NE555"])
        return a, b

    def same(self, *apps):
        self.assertEqual(len({a.sync.digest() for a in apps}), 1)
        for a in apps:
            self.assertEqual(a.sync.tell()["state"], "ok")


class Everyday(Shared):
    def test_an_empty_computer_gets_everything(self):
        a, b = self.pair()
        self.assertEqual(b.store.settings()["currency"], "EUR")
        self.assertEqual(b.store.settings()["ready"], "yes")
        self.same(a, b)
        self.assertEqual(b.sync.tell()["cloud"], "Test Drive")

    def test_changes_go_both_ways(self):
        a, b = self.pair()
        b.store.stock(a.first, "take", 2)
        self.look(b, a)
        self.assertEqual(a.store.one("part", a.first, "part")["qty"], 3)
        a.store.add_part(name="LM358")
        a.store.add_place("Blue box")
        self.look(a, b)
        self.assertEqual(self.names(b), ["LM358", "NE555"])
        self.assertEqual([p["name"] for p in b.store.places()], ["Blue box"])
        self.assertEqual([m["why"] for m in a.store.history()], [m["why"] for m in b.store.history()])
        self.same(a, b)

    def test_undo_works_on_the_other_computer(self):
        a, b = self.pair()
        a.store.stock(a.first, "take", 2)
        self.look(a, b)
        b.store.undo(move_id=b.store.history()[0]["id"])
        self.look(b, a)
        self.assertEqual(a.store.one("part", a.first, "part")["qty"], 5)

    def test_nothing_is_written_when_nothing_changed(self):
        a, b = self.pair()
        self.look(a, b, a, b)
        before = {p: os.stat(p).st_mtime_ns for p in glob.glob(self.root + "/copies/*")}
        stamps = a.sync.stamp, b.sync.stamp
        self.look(a, b, a, b)
        self.assertEqual(before, {p: os.stat(p).st_mtime_ns for p in glob.glob(self.root + "/copies/*")})
        self.assertEqual(stamps, (a.sync.stamp, b.sync.stamp))

    def test_three_computers(self):
        a, b = self.pair()
        c = self.pc("WORK")
        for i, x in enumerate((a, b, c, b, a, c)):
            x.store.add_part(name=f"Part {i}")
            self.look(x, a, b, c)
        self.assertEqual(len(self.names(a)), 7)
        self.same(a, b, c)
        self.assertEqual({o["name"] for o in a.sync.tell()["others"]}, {"LAPTOP", "WORK"})

    def test_a_change_waits_until_the_person_pauses(self):
        a, b = self.pair()
        a.store.add_part(name="LM358")
        a.sync.round()
        self.assertTrue(a.sync.changed())
        a.sync.round()
        self.assertFalse(a.sync.changed())
        self.look(b)
        self.assertEqual(len(self.names(b)), 2)

    def test_survives_a_restart(self):
        a, b = self.pair()
        b.store.add_part(name="Made while off")
        b.store.db.close()
        a.store.db.close()
        a2, b2 = self.pc("HOME", on=False), self.pc("LAPTOP", on=False)
        self.assertTrue(b2.sync.on)
        self.look(b2, a2)
        self.assertEqual(self.names(a2), ["Made while off", "NE555"])
        self.same(a2, b2)

    def test_an_empty_computer_does_not_bother_a_full_one(self):
        b = self.pc("LAPTOP")
        self.look(b)
        self.assertEqual(glob.glob(self.root + "/copies/*.zip"), [])
        a = self.pc("HOME", on=False)
        a.store.add_part(name="NE555")
        a.sync.turn_on(self.cloud)
        self.look(b)
        self.same(a, b)

    def test_a_backup_for_each_day(self):
        a, _ = self.pair()
        mine = a.sync.state["me"]
        for d in range(1, 41):
            open(os.path.join(self.root, "backups", f"parts-2020-{1 + d // 29:02}-{1 + d % 28:02} {mine}.db"), "w").close()
        other = os.path.join(self.root, "backups", "parts-2020-01-01 SOMEONE-else.db")
        open(other, "w").close()
        a.store.add_part(name="LM358")
        self.look(a)
        kept = sorted(glob.glob(self.root + f"/backups/*{mine}.db"))
        self.assertEqual(len(kept), 30)
        self.assertTrue(os.path.exists(other))
        db = sqlite3.connect(kept[-1])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM part").fetchone()[0], 2)
        db.close()


class BothChanged(Shared):
    def split(self):
        a, b = self.pair()
        a.store.add_part(name="From home")
        b.store.add_part(name="From laptop")
        self.look(a, b)
        return a, b

    def test_the_person_is_asked_and_nothing_changes(self):
        a, b = self.split()
        self.assertEqual(b.sync.tell()["state"], "choose")
        self.assertEqual(self.names(b), ["From laptop", "NE555"])
        c = b.sync.tell()["choose"]
        self.assertEqual((c["name"], c["mine"]["parts"], c["theirs"]["parts"]), ("HOME", 2, 2))
        b.store.add_part(name="Still working")
        self.look(b, a, b)
        self.assertEqual(len(self.names(b)), 3)
        self.assertEqual(self.names(a), ["From home", "NE555"])

    def settle(self, keep):
        a, b = self.split()
        b.sync.choose(keep, b.sync.tell()["choose"]["key"])
        self.look(a, b, a, b)
        self.same(a, b)
        lost = glob.glob(os.path.join(b.backups, "not-chosen-*.db"))
        self.assertEqual(len(lost), 1)
        db = sqlite3.connect(lost[0])
        self.addCleanup(db.close)
        return self.names(a), {r[0] for r in db.execute("SELECT name FROM part")}

    def test_keep_mine(self):
        self.assertEqual(self.settle("mine"), (["From laptop", "NE555"], {"From home", "NE555"}))

    def test_keep_theirs(self):
        self.assertEqual(self.settle("theirs"), (["From home", "NE555"], {"From laptop", "NE555"}))

    def test_both_sent_before_they_saw_each_other(self):
        for keep in ("mine", "theirs"):
            with self.subTest(keep):
                shutil.rmtree(self.cloud)
                os.makedirs(self.cloud)
                for n in ("HOME", "LAPTOP"):
                    shutil.rmtree(os.path.join(self.dir, n), ignore_errors=True)
                a, b = self.pair()
                file = glob.glob(self.root + "/copies/HOME*.zip")[0]
                shutil.copy(file, self.dir + "/old.zip")
                a.store.add_part(name="From home")
                self.look(a)
                shutil.move(file, self.dir + "/late.zip")  # has not arrived at the laptop yet
                shutil.copy(self.dir + "/old.zip", file)
                b.store.add_part(name="From laptop")
                self.look(b)
                shutil.move(self.dir + "/late.zip", file)
                self.look(a, b)
                self.assertEqual([x.sync.tell()["state"] for x in (a, b)], ["choose", "choose"])
                b.sync.choose(keep, b.sync.tell()["choose"]["key"])
                self.look(a, b, a, b)
                self.same(a, b)
                self.assertIn("From laptop" if keep == "mine" else "From home", self.names(a))
                a.store.db.close()
                b.store.db.close()

    def test_the_same_change_on_both_is_no_question(self):
        a, b = self.pair()
        for x in (a, b):
            x.store.save_settings(currency="INR")
        self.look(a, b, a, b)
        self.same(a, b)

    def test_choosing_something_that_changed_since(self):
        a, b = self.split()
        key = b.sync.tell()["choose"]["key"]
        a.store.add_part(name="One more")
        self.look(a, b)
        with self.assertRaises(ST.Problem):
            b.sync.choose("theirs", key)
        self.assertEqual(self.names(b), ["From laptop", "NE555"])

    def test_two_full_inventories_are_never_mixed_in_silence(self):
        a = self.pc("HOME", on=False)
        a.store.add_part(name="Mine")
        a.sync.turn_on(self.cloud)
        b = self.pc("LAPTOP", on=False)
        b.store.add_part(name="Other")
        b.sync.turn_on(self.cloud)
        self.assertEqual(b.sync.tell()["state"], "choose")
        self.look(a)
        self.assertEqual((self.names(a), self.names(b)), (["Mine"], ["Other"]))


class Files(Shared):
    def read(self, app, name):
        with open(os.path.join(app.files, name), "rb") as f:
            return f.read()

    def test_datasheets_follow(self):
        a, b = self.pair()
        name = a.attach(a.first, "datasheet", PDF + b"one")
        self.look(a, b)
        self.assertEqual(self.read(b, name), PDF + b"one")
        b.attach(a.first, "datasheet", PDF + b"two")  # the same name, something else inside
        self.look(b, a)
        self.assertEqual(self.read(a, name), PDF + b"two")
        self.assertEqual(len(glob.glob(os.path.join(a.files, "*-before-*.pdf"))), 1)
        self.same(a, b)

    def test_a_file_that_arrives_late(self):
        a, b = self.pair()
        name = a.attach(a.first, "datasheet", PDF + b"one")
        self.look(a)
        there = glob.glob(self.root + "/files/*")[0]
        os.rename(there, self.dir + "/held")
        self.look(b)
        self.assertEqual(b.sync.tell()["waiting"], 1)
        b.store.add_part(name="LM358")
        self.look(b, a)
        self.assertEqual(a.sync.files(), b.sync.files())
        with open(there, "wb") as f:
            f.write(PDF)  # half of it
        self.look(b)
        self.assertEqual(b.sync.tell()["waiting"], 1)
        shutil.copy(self.dir + "/held", there)
        self.look(b)
        self.assertEqual(self.read(b, name), PDF + b"one")
        self.same(a, b)

    def test_names_cannot_leave_the_folder(self):
        a, b = self.pair()
        bad = ["../evil.pdf", "..\\evil.pdf", "C:\\evil.pdf", "evil.exe", "a/b.pdf", ".pdf"]
        copy = glob.glob(self.root + "/copies/HOME*.zip")[0]
        with zipfile.ZipFile(copy) as z:
            note, db = json.loads(z.read("about.json")), z.read("parts.db")
        note["files"] = dict.fromkeys(bad, "0" * 64)
        note["vector"][note["pc"]] += 1
        note["digest"] = "x"
        with zipfile.ZipFile(copy, "w") as z:
            z.writestr("about.json", json.dumps(note))
            z.writestr("parts.db", db)
        self.look(b)
        self.assertEqual(b.sync.state["pending"], {})


class Trouble(Shared):
    def test_own_settings_stay_home(self):
        a = self.pc("HOME", on=False)
        key = "very-secret-phone-key-123456"
        a.store.private("phone_key", key)
        a.store.private("phone_on", "yes")
        a.store.save_settings(kicad_projects="C:/only/here")
        a.store.add_part(name="NE555")
        a.sync.turn_on(self.cloud)
        for path in glob.glob(self.root + "/**/*", recursive=True):
            if path.endswith(".zip"):
                with zipfile.ZipFile(path) as z:
                    body = z.read("parts.db") + z.read("about.json")
            elif os.path.isfile(path):
                with open(path, "rb") as f:
                    body = f.read()
            else:
                continue
            self.assertNotIn(key.encode(), body)
            self.assertNotIn(b"only/here", body)
        b = self.pc("LAPTOP", on=False)
        b.store.private("phone_key", "laptop-key")
        b.sync.turn_on(self.cloud)
        self.assertEqual(self.names(b), ["NE555"])
        self.assertEqual(b.store.private("phone_key"), "laptop-key")
        self.assertEqual(b.store.private("phone_on"), "")
        self.assertEqual(b.store.settings()["kicad_projects"], "")

    def test_the_folder_goes_away_and_comes_back(self):
        a, b = self.pair()
        os.rename(self.cloud, self.cloud + "-off")
        b.store.add_part(name="Made offline")
        self.look(b)
        self.assertEqual(b.sync.tell()["state"], "missing")
        self.assertFalse(os.path.exists(self.cloud))
        os.rename(self.cloud + "-off", self.cloud)
        self.look(b, a)
        self.assertEqual(self.names(a), ["Made offline", "NE555"])

    def test_the_folder_was_deleted_and_is_set_up_again(self):
        a, b = self.pair()
        shutil.rmtree(self.root)
        self.look(a)
        self.assertEqual(a.sync.tell()["state"], "missing")
        a.sync.turn_on(self.cloud)
        self.assertEqual(len(glob.glob(self.root + "/copies/HOME*.zip")), 1)
        self.look(b)
        self.same(a, b)

    def test_half_written_and_foreign_files(self):
        a, b = self.pair()
        a.store.add_part(name="LM358")
        self.look(a)
        copy = glob.glob(self.root + "/copies/HOME*.zip")[0]
        with open(copy, "rb") as f:
            whole = f.read()
        for body in (b"", whole[:200], whole[:-300], b"not a zip"):
            with open(copy, "wb") as f:
                f.write(body)
            self.look(b)
            self.assertEqual(self.names(b), ["NE555"])
        with zipfile.ZipFile(os.path.join(self.root, "copies", "holiday.zip"), "w") as z:
            z.writestr("about.json", '{"program": "Parts Drawer", "vector": {"x": 99}}')
        with open(copy, "wb") as f:
            f.write(whole)
        self.look(b)
        self.assertEqual(self.names(b), ["LM358", "NE555"])

    def rewrite(self, copy, change=None, db=None, **note):
        with zipfile.ZipFile(copy) as z:
            old, body = json.loads(z.read("about.json")), z.read("parts.db")
        if change:
            path = os.path.join(self.dir, "edit.db")
            with open(path, "wb") as f:
                f.write(body)
            x = sqlite3.connect(path)
            x.executescript(change)
            x.close()
            with open(path, "rb") as f:
                body = f.read()
        body = db if db is not None else body
        old["vector"][old["pc"]] += 1
        import hashlib
        old.update(digest="other", sha256=hashlib.sha256(body).hexdigest(), **note)
        with zipfile.ZipFile(copy, "w") as z:
            z.writestr("about.json", json.dumps(old))
            z.writestr("parts.db", body)

    def test_damaged_or_odd_inventories_are_refused(self):
        a, b = self.pair()
        copy = glob.glob(self.root + "/copies/HOME*.zip")[0]
        shutil.copy(copy, self.dir + "/good.zip")
        for how in (dict(db=b"SQLite format 3\0" + b"\1" * 5000), dict(db=b"nonsense"), dict(change="DROP TABLE line; DROP TABLE spot; DROP TABLE move; DROP TABLE part;"),
                    dict(change="CREATE TRIGGER t AFTER INSERT ON part BEGIN DELETE FROM part; END;")):
            shutil.copy(self.dir + "/good.zip", copy)
            self.rewrite(copy, **how)
            self.look(b)
            self.assertEqual(b.sync.tell()["state"], "trouble")
            self.assertEqual(self.names(b), ["NE555"])
        b.store.stock(a.first, "add", 1)  # it goes on working
        self.look(b)
        with self.assertRaises(ST.Problem):  # and choosing the damaged one changes nothing
            b.sync.choose("theirs", b.sync.tell()["choose"]["key"])
        self.assertEqual(b.store.one("part", a.first, "part")["qty"], 6)

    def test_a_newer_program_on_the_other_computer(self):
        a, b = self.pair()
        self.rewrite(glob.glob(self.root + "/copies/HOME*.zip")[0], layout=ST.VERSION + 1)
        self.look(b)
        self.assertEqual((b.sync.tell()["state"], b.sync.tell()["text"]), ("update", "HOME"))
        self.assertEqual(self.names(b), ["NE555"])

    def test_an_older_program_on_the_other_computer(self):
        a, b = self.pair()
        copy = glob.glob(self.root + "/copies/HOME*.zip")[0]
        self.rewrite(copy, "ALTER TABLE place DROP COLUMN lights; ALTER TABLE kind DROP COLUMN colour; UPDATE part SET name='Old'; PRAGMA user_version=3;", layout=3)
        self.look(b)
        self.assertEqual(self.names(b), ["Old"])
        self.same(b)
        self.assertEqual(b.store.db.execute("PRAGMA user_version").fetchone()[0], ST.VERSION)

    def test_an_update_of_the_program_is_not_a_change(self):
        a, b = self.pair()
        b.sync.state.update(layout=ST.VERSION - 1, digest="by the older program")
        b.sync.save()
        b.store.db.close()
        a.store.add_part(name="LM358")
        self.look(a)
        b2 = self.pc("LAPTOP", on=False)
        self.look(b2)
        self.same(a, b2)

    def test_a_copied_data_folder_becomes_another_computer(self):
        a, b = self.pair()
        shutil.copytree(os.path.join(self.dir, "LAPTOP"), os.path.join(self.dir, "NEW"))
        c = self.pc("NEW", on=False)
        self.assertNotEqual(c.sync.state["me"], b.sync.state["me"])
        c.store.add_part(name="LM358")
        self.look(c, a, b)
        self.same(a, b, c)

    def test_an_old_data_folder_put_back_gets_the_newest(self):
        a, b = self.pair()
        b.store.db.close()
        shutil.copytree(os.path.join(self.dir, "LAPTOP"), os.path.join(self.dir, "kept"))
        b = self.pc("LAPTOP", on=False)
        b.store.add_part(name="LM358")
        self.look(b)
        b.store.db.close()
        shutil.rmtree(os.path.join(self.dir, "LAPTOP"))
        shutil.copytree(os.path.join(self.dir, "kept"), os.path.join(self.dir, "LAPTOP"))
        b = self.pc("LAPTOP", on=False)
        self.look(b)
        self.assertEqual(self.names(b), ["LM358", "NE555"])

    def test_suggestions_by_the_program_are_not_a_change(self):
        a, b = self.pair()

        def suggest():
            with b.store.tx():
                b.store.db.execute("UPDATE part SET footprint='R:R_0603', footprint_by='suggested'")
        b.sync.quietly(suggest)
        self.assertFalse(b.sync.changed())
        a.store.add_part(name="LM358")
        self.look(a, b)
        self.assertEqual(b.sync.tell()["state"], "ok")
        self.assertEqual(len(self.names(b)), 2)

    def test_folders_that_cannot_be_used(self):
        a = self.pc("HOME", on=False)
        for bad in ("", os.path.join(self.dir, "nowhere"), a.data, a.files, a.data + "/backups"):
            with self.assertRaises(ST.Problem, msg=bad):
                a.sync.turn_on(bad)
        self.assertFalse(a.sync.on)
        a.demo = True
        with self.assertRaises(ST.Problem):
            a.sync.turn_on(self.cloud)

    def test_going_back_to_an_older_day(self):
        """As the guide says: an old file from the cloud folder takes the place of parts.db."""
        a, b = self.pair()
        old = glob.glob(self.root + "/backups/*HOME*.db")[0]
        shutil.copy(old, self.dir + "/older.db")
        b.store.delete_part(a.first)
        self.look(b, a)
        self.assertEqual(self.names(a), [])
        a.store.db.close()
        os.replace(self.dir + "/older.db", os.path.join(self.dir, "HOME", "parts.db"))
        a = self.pc("HOME", on=False)
        self.look(a, b)
        self.assertEqual(self.names(b), ["NE555"])
        self.same(a, b)

    def test_off_and_on_again(self):
        a, b = self.pair()
        b.sync.turn_off()
        b.store.add_part(name="While off")
        self.look(b, a)
        self.assertEqual(self.names(a), ["NE555"])
        b.sync.turn_on(self.root)  # the folder itself works as well
        self.look(a)
        self.same(a, b)
        self.assertEqual(len(self.names(a)), 2)


class Finding(unittest.TestCase):
    def test_what_is_found_exists(self):
        for f in Y.find():
            self.assertTrue(f["name"] and os.path.isdir(f["path"]), f)

    @unittest.skipUnless(os.name == "nt", "drive letters")
    def test_only_fixed_disks_are_asked(self):
        kinds = {"C:\\": 3, "D:\\": 5, "G:\\": 3, "H:\\": 4}
        with mock.patch.object(Y.ctypes, "windll") as w, mock.patch.object(Y, "_volume", side_effect=lambda d: "Google Drive" if d == "G:\\" else "") as asked, \
                mock.patch.object(Y, "_drive_in", lambda d: os.path.dirname(os.path.abspath(__file__))):
            w.kernel32.GetDriveTypeW = lambda d: kinds.get(d, 1)
            self.assertIn("Google Drive", [f["name"] for f in Y.find()])
        self.assertEqual([c.args[0] for c in asked.call_args_list], ["C:\\", "G:\\"])


class Screens(Shared):
    def test_an_old_screen_cannot_change_the_new_inventory(self):
        a, b = self.pair()
        old = b.sync.stamp
        a.store.add_part(name="LM358")
        self.look(a, b)
        with self.assertRaises(Y.Stale):
            with b.sync.request(old):
                self.fail("must not get here")
        with b.sync.request(b.sync.stamp), b.sync.request(None):
            pass
        self.assertEqual(b.sync.busy, 0)

    def test_taking_over_waits_for_requests(self):
        a, b = self.pair()
        a.store.add_part(name="LM358")
        self.look(a)
        with b.sync.request():
            t = threading.Thread(target=self.look, args=(b,))
            t.start()
            time.sleep(0.3)
            self.assertEqual(self.names(b), ["NE555"])
        t.join(10)
        self.assertEqual(self.names(b), ["LM358", "NE555"])

    def test_two_computers_running(self):
        """The real thing: both look by themselves, and close while there is something left to send."""
        a, b = self.pair()
        for x in (a, b):
            x.sync.every = 0.05
            x.sync.begin()
        a.store.add_part(name="LM358")
        until = time.time() + 10
        while len(self.names(b)) < 2 and time.time() < until:
            time.sleep(0.05)
        self.assertEqual(len(self.names(b)), 2)
        b.store.add_part(name="Last one")
        b.sync.finish()
        while len(self.names(a)) < 3 and time.time() < until:
            time.sleep(0.05)
        self.assertEqual(len(self.names(a)), 3)
        a.sync.finish()


if __name__ == "__main__":
    unittest.main()
