"""The same inventory on several computers, through a folder that a cloud app such as Google Drive keeps in step.

The live database never goes into that folder, because a cloud app can copy it half written. Each computer writes
only its own file there: a complete, packed copy. So two computers never write the same file.

Who has seen what is kept as a "vector": for each computer, the number of its last copy that is already included.
A copy with nothing new is ignored, one that only adds to ours is taken over, and when both sides changed, the
person is asked. Nothing is merged and nothing is thrown away in silence.
"""
import contextlib
import ctypes
import datetime as dt
import glob
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import sqlite3
import string
import tempfile
import threading
import time
import zipfile

from store import VERSION as LAYOUT, Problem, Store

if os.name == "nt":
    import winreg  # here and not in find(): while the app's window is being made, an import inside a request waits for it

FORMAT = 1
NAME = "Parts Drawer sync"  # the folder made inside the cloud folder
OWN = ("kicad_share", "kicad_projects", "phone_on", "phone_key")  # settings that belong to one computer and never leave it
TABLES = {"place": "id", "part": "id", "spot": "id", "kind": "name", "setting": "key", "project": "id", "line": "id", "build": "id", "move": "id"}
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*\.(pdf|jpg|png|webp)")
TOO_BIG = 2 * 1024 ** 3
README = """This folder keeps your Parts Drawer inventory the same on all your computers.

copies    the newest inventory of each computer
files     your datasheets and photos
backups   one older copy for each day, the last 30 from each computer

Please do not rename or move anything in here. To stop, open Settings in Parts Drawer.

To go back to an older day: close Parts Drawer, copy a file from "backups" into the folder that Settings shows
under "Your data", and name it parts.db. Keep the parts.db that is there now under another name.
"""


class Later(Exception):
    """Not possible right now. The next round tries again."""


# ---- comparing -------------------------------------------------------------
def within(a, b):
    """True when everything in a is already included in b."""
    return all(n <= b.get(pc, 0) for pc, n in a.items())


def join(a, b):
    return {pc: max(a.get(pc, 0), b.get(pc, 0)) for pc in {**a, **b}}


def digest(db, files):
    """The same number for the same inventory, on any computer. Settings of one computer do not count."""
    h = hashlib.sha256(json.dumps(files, sort_keys=True).encode())
    for table, key in TABLES.items():
        cols = sorted(r[1] for r in db.execute(f"PRAGMA table_info({table})"))
        h.update(f"{table}:{cols}".encode())
        skip = f"WHERE key NOT IN ({','.join('?' * len(OWN))})" if table == "setting" else ""
        for r in db.execute(f"SELECT {','.join(cols)} FROM {table} {skip} ORDER BY {key}", OWN if skip else ()):
            h.update(json.dumps(tuple(r)).encode())
    return h.hexdigest()


def about(db):
    """A few facts that help a person tell two inventories apart."""
    def n(sql):
        return db.execute(sql).fetchone()[0]
    last = db.execute("SELECT m.at, m.why, m.delta, p.name FROM move m JOIN part p ON p.id=m.part_id ORDER BY m.id DESC LIMIT 3")
    return {"parts": n("SELECT COUNT(*) FROM part"), "pieces": n("SELECT COALESCE(SUM(qty),0) FROM part"), "places": n("SELECT COUNT(*) FROM place"),
            "projects": n("SELECT COUNT(*) FROM project"), "last": [{"at": r[0], "why": r[1], "delta": r[2], "part": r[3]} for r in last]}


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# ---- files in the cloud folder ----------------------------------------------
def place_file(path, write):
    """Write beside it first, then swap, so that nobody ever reads half a file."""
    temp = f"{path}.{secrets.token_hex(3)}.tmp"
    try:
        write(temp)
        for left in range(4, -1, -1):
            try:
                return os.replace(temp, path)
            except PermissionError:  # the cloud app is reading the old one
                if not left:
                    raise
                time.sleep(0.25)
    finally:
        with contextlib.suppress(OSError):
            os.remove(temp)


def place_text(path, text):
    def write(temp):
        with open(temp, "w", encoding="utf-8") as f:
            f.write(text)
    place_file(path, write)


def _volume(root):
    name = ctypes.create_unicode_buffer(100)
    ctypes.windll.kernel32.SetErrorMode(1)  # an empty card reader must not open a message
    return name.value if ctypes.windll.kernel32.GetVolumeInformationW(root, name, 100, None, None, None, None, 0) else ""


MY_DRIVE = ("My Drive", "Meine Ablage", "Mon Drive", "Mon disque", "Mi unidad", "Il mio Drive", "Meu Drive", "O meu disco", "Mijn Drive", "Mój dysk",
            "Min enhet", "Mit drev", "Min disk", "Oma Drive", "Můj disk", "Saját meghajtó", "Drive'ım", "Мой диск", "Мій диск", "マイドライブ", "내 드라이브", "我的云端硬盘", "我的雲端硬碟", "मेरी ड्राइव")


def _drive_in(root):
    return next((p for p in (os.path.join(root, n) for n in MY_DRIVE) if os.path.isdir(p)), None)


def find():
    """Cloud folders on this computer: [{"name": "Google Drive", "path": ...}]"""
    home, got = os.path.expanduser("~"), []
    if os.name == "nt":
        for d in string.ascii_uppercase:
            # Only fixed disks, as Google Drive shows itself. A network drive that is away can take half a minute to answer.
            if ctypes.windll.kernel32.GetDriveTypeW(f"{d}:\\") == 3 and _volume(f"{d}:\\") == "Google Drive":
                got.append(("Google Drive", _drive_in(f"{d}:\\")))
        with contextlib.suppress(OSError):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\OneDrive\Accounts") as accounts:
                for i in range(winreg.QueryInfoKey(accounts)[0]):
                    with contextlib.suppress(OSError), winreg.OpenKey(accounts, winreg.EnumKey(accounts, i)) as one:
                        got.append(("OneDrive", winreg.QueryValueEx(one, "UserFolder")[0]))
        infos = [os.path.join(os.environ.get(v, home), "Dropbox", "info.json") for v in ("LOCALAPPDATA", "APPDATA")]
        got.append(("iCloud Drive", os.path.join(home, "iCloudDrive")))
    else:
        for p in sorted(glob.glob(os.path.join(home, "Library", "CloudStorage", "*"))):
            kind = os.path.basename(p).split("-")[0]
            got.append(("Google Drive", _drive_in(p)) if kind == "GoogleDrive" else ({"OneDrive": "OneDrive", "Dropbox": "Dropbox"}.get(kind, kind), p))
        infos = [os.path.join(home, ".dropbox", "info.json")]
        got.append(("iCloud Drive", os.path.join(home, "Library", "Mobile Documents", "com~apple~CloudDocs")))
    for info in infos:
        with contextlib.suppress(OSError, ValueError, AttributeError):
            with open(info, encoding="utf-8") as f:
                got += [("Dropbox", a.get("path")) for a in json.load(f).values()]
    got += [("Google Drive", os.path.join(home, n)) for n in ("My Drive", "Google Drive")]
    got += [("Dropbox", os.path.join(home, "Dropbox")), ("Nextcloud", os.path.join(home, "Nextcloud"))]
    seen, out = set(), []
    for name, path in got:
        key = os.path.normcase(os.path.realpath(path)) if path else ""
        if path and key not in seen and os.path.isdir(path):
            seen.add(key)
            out.append({"name": name, "path": os.path.normpath(path)})
    return out


def inside(path, folder):
    try:
        return os.path.commonpath([os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))]) == os.path.normcase(os.path.realpath(folder))
    except ValueError:  # on different drives
        return False


class Sync:
    every = 3  # seconds between two looks at the folder

    def __init__(self, app):
        self.app, self.store = app, app.store
        self.path = os.path.join(app.data, "sync.json")
        self.turn = threading.Lock()  # one round at a time
        self.calm = threading.Condition()  # held while the inventory is exchanged, so that no request sees half of it
        self.busy = 0
        self.stop, self.worker = threading.Event(), None
        self.read, self.hashes = {}, {}  # what was read before, by name, size and time
        self.choice, self.others = None, []
        self.now = ("first", "")
        self.looked, self.dirty = None, False  # the last answer of changed(), and when it was true
        self.last, self.since = None, None
        try:
            with open(self.path, encoding="utf-8") as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            self.state = {}
        here = [platform.node(), os.path.normcase(os.path.abspath(app.data))]
        if self.state.get("me") and self.state.get("here") != here:  # this data folder was copied here from another computer
            self.state["me"] = self.new_name()
        self.state["here"] = here
        if self.state.get("digest") and self.state.get("layout") != LAYOUT and not self.state.get("dirty"):
            self.state["digest"] = self.digest()  # a newer program reordered it; the person changed nothing
        self.state["layout"] = LAYOUT

    # ---- small things ----------------------------------------------------
    @property
    def on(self):
        return bool(self.state.get("on"))

    @property
    def stamp(self):
        """Changes whenever the inventory was exchanged for another computer's."""
        return self.state.get("stamp", "")

    @staticmethod
    def new_name():
        """What this computer's own file is called: the computer's name, and something nobody else has."""
        return f"{re.sub(r'[^A-Za-z0-9-]+', '-', platform.node()).strip('-')[:30] or 'PC'}-{secrets.token_hex(3)}"

    def _in(self, *names):
        return os.path.join(self.state["folder"], *names)

    def save(self):
        place_text(self.path, json.dumps(self.state, indent=1))

    @contextlib.contextmanager
    def request(self, stamp=None):
        """Around everything a screen asks for. An old screen must not change the new inventory."""
        with self.calm:
            if stamp is not None and stamp != self.stamp:
                raise Stale()
            self.busy += 1
        try:
            yield
        finally:
            with self.calm:
                self.busy -= 1
                self.calm.notify_all()

    # ---- has anything changed here? --------------------------------------
    def _sha(self, path):
        s = os.stat(path)
        key = (path, s.st_size, s.st_mtime_ns)
        if key not in self.hashes:
            with open(path, "rb") as f:
                self.hashes[key] = hashlib.file_digest(f, "sha256").hexdigest()
        return self.hashes[key]

    def files(self):
        """Datasheets and photos in use, with what is in them: {name: sha256}"""
        names = {n for r in self.store.rows("SELECT datasheet_file, photo FROM part") for n in r.values() if n}
        pending, out = self.state.get("pending", {}), {}
        for n in sorted(names):
            path = os.path.join(self.app.files, n)
            if n in pending:
                out[n] = pending[n]
            elif FILE.fullmatch(n) and os.path.isfile(path):
                out[n] = self._sha(path)
        return out

    def digest(self):
        return digest(self.store.db, self.files())

    def changed(self):
        with self.store.lock:
            count = self.store.db.total_changes
            if count != self.looked:
                before = self.state.get("digest")
                if before is None:  # never shared: an inventory with nothing in it has nothing to lose
                    self.dirty = any(self.store.rows(f"SELECT 1 FROM {t} LIMIT 1") for t in ("part", "place", "project"))
                else:
                    self.dirty = self.digest() != before
                self.looked = count
                if self.dirty != bool(self.state.get("dirty")) and self.on:
                    self.state["dirty"] = self.dirty
                    self.save()
            return self.dirty

    def _settled(self, mark):
        """Call with the store locked, after making the inventory equal to what the digest says."""
        self.state.update(digest=mark, dirty=False)
        self.looked, self.dirty, self.since = self.store.db.total_changes, False, None

    def quietly(self, do):
        """A change the program makes by itself, such as a suggested footprint. It alone is no reason to ask or to send."""
        with self.store.lock:
            was = not self.on or self.state.get("digest") is None or self.changed()
            got = do()
            if not was:
                self._settled(self.digest())
                self.save()
            return got

    def attached(self, name):
        """The person gave this file again, so the one that was on its way is not wanted any more."""
        self.state.get("pending", {}).pop(name, None)

    # ---- reading what the others wrote -----------------------------------
    def _copies(self):
        out, known = [], {}
        for e in os.scandir(self._in("copies")):
            if not e.name.endswith(".zip"):
                continue
            s = e.stat()
            key = (e.name, s.st_size, s.st_mtime_ns)
            got = self.read.get(key)
            if not got:
                try:
                    with zipfile.ZipFile(e.path) as z:
                        got = json.loads(z.read("about.json"))
                    if got["program"] != "Parts Drawer" or not all(isinstance(n, int) for n in got["vector"].values()) or \
                            not all(isinstance(got[k], str) for k in ("pc", "name", "changed", "digest", "sha256")) or \
                            not isinstance(got["layout"], int) or not isinstance(got["files"], dict) or not isinstance(got["about"], dict):
                        continue
                except (OSError, ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile):
                    continue  # still arriving; the next round looks again
                got["path"] = e.path
            known[key] = got
            out.append(got)
        self.read = known
        newest = {}
        for c in out:
            if c["pc"] != self.state.get("me") and c["name"] != platform.node() and c["changed"] > newest.get(c["name"], ""):
                newest[c["name"]] = c["changed"]
        self.others = [{"name": n, "at": at} for n, at in sorted(newest.items(), key=lambda x: x[1], reverse=True)]
        return out

    def _newer(self, copies):
        """Copies with something we do not have, leaving out those that another one already includes."""
        new = [c for c in copies if not within(c["vector"], self.state["vector"])]
        new = [c for c in new if not any(c["vector"] != d["vector"] and within(c["vector"], d["vector"]) for d in new)]
        return sorted(new, key=lambda c: c["changed"], reverse=True)

    # ---- one round ---------------------------------------------------------
    def round(self, final=False, wait=60):
        """Look at the folder once: take over, ask, or send."""
        if not self.turn.acquire(timeout=wait):
            return
        try:
            if not self.on:
                return
            if not os.path.isdir(self._in("copies")):
                self.now = ("missing", "")
                return
            while self._step(final):
                pass
        except Later:
            pass
        except (OSError, sqlite3.Error, zipfile.BadZipFile) as e:
            print("Sync:", repr(e))
            self.now = ("trouble", "The cloud folder is full." if getattr(e, "errno", 0) == 28 else str(getattr(e, "strerror", None) or e))
        finally:
            self.turn.release()

    def _step(self, final):
        """True when something was settled and it is worth looking again."""
        copies = self._copies()
        new = self._newer(copies)
        dirty = self.changed()
        if new:
            c = new[0]
            if c.get("format", 0) > FORMAT or c["layout"] > LAYOUT:
                self.choice, self.now = None, ("update", c["name"])
                return False
            with self.store.lock:
                same = c["layout"] == LAYOUT and c["digest"] == self.digest()  # both did the same
                if same or (c["layout"] == LAYOUT and c["digest"] == self.state.get("digest")):  # or they have what we started from
                    self.state["vector"] = join(self.state["vector"], c["vector"])
                    if same:
                        self._settled(c["digest"])
                    self.save()
                    return True
            if not dirty and within(self.state["vector"], c["vector"]):
                return self._take(c)
            self.choice, self.now = c, ("choose", c["name"])
            return False
        self.choice = None
        empty = self.state.get("digest") is None and not dirty  # nothing to show the others yet
        if dirty or not (empty or any(c["pc"] == self.state["me"] for c in copies)):
            moved, self.last = self.last != self.store.db.total_changes, self.store.db.total_changes
            self.since = self.since or time.monotonic()
            if final or not moved or time.monotonic() - self.since > 30:  # wait until the person pauses
                self._send(copies, final)
        self._fetch()
        self.now = ("ok", "")
        return False

    # ---- sending -----------------------------------------------------------
    def _send(self, copies, final=False):
        me = self.state["me"]
        with tempfile.TemporaryDirectory(prefix="parts-drawer-", ignore_cleanup_errors=True) as tmp:
            path = os.path.join(tmp, "parts.db")
            db = sqlite3.connect(path)
            try:
                with self.store.lock:
                    seen = self.store.db.total_changes
                    files = self.files()
                    self.store.db.backup(db)
                db.execute(f"DELETE FROM setting WHERE key IN ({','.join('?' * len(OWN))})", OWN)
                db.commit()
                db.execute("VACUUM")  # or the deleted settings could still be read in the file
                mark, facts = digest(db, files), about(db)
            finally:
                db.close()
            for name, sha in files.items():
                there, here = self._in("files", f"{sha[:16]}-{name}"), os.path.join(self.app.files, name)
                if not os.path.exists(there) and name not in self.state.get("pending", {}):
                    place_file(there, lambda p: shutil.copyfile(here, p))
            vector = self.state["vector"]
            if mark != self.state.get("digest"):  # a copy with nothing new in it gets no new number, or the others would take it for a change
                # The number is used up before the file is written, so that it can never stand for two different copies.
                n = max([self.state.get("count", 0), vector.get(me, 0), *(c["vector"].get(me, 0) for c in copies)]) + 1
                self.state["count"] = n
                self.save()
                vector = {**vector, me: n}
            with open(path, "rb") as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
            note = {"program": "Parts Drawer", "format": FORMAT, "layout": LAYOUT, "pc": me, "name": platform.node() or "Computer", "changed": utc(),
                    "vector": vector, "digest": mark, "sha256": sha, "files": files, "about": facts}

            def write(p):
                with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
                    z.writestr("about.json", json.dumps(note, indent=1))
                    z.write(path, "parts.db")
            place_file(self._in("copies", me + ".zip"), write)
            with self.store.lock:
                self.state.update(vector=vector, synced=utc())
                self._settled(mark)
                self.looked = seen if seen == self.store.db.total_changes else None  # something may have changed meanwhile
                self.save()
            day = self._in("backups", f"parts-{dt.date.today()} {me}.db")
            if final or not os.path.exists(day):
                os.makedirs(self._in("backups"), exist_ok=True)
                place_file(day, lambda p: shutil.copyfile(path, p))
                for old in sorted(glob.glob(glob.escape(self._in("backups")) + f"/parts-????-??-?? {glob.escape(me)}.db"))[:-30]:
                    os.remove(old)

    # ---- taking over ---------------------------------------------------------
    @contextlib.contextmanager
    def _open(self, c):
        """The other computer's inventory as a Store of its own, checked and brought to our layout."""
        with tempfile.TemporaryDirectory(prefix="parts-drawer-", ignore_cleanup_errors=True) as tmp:
            path = os.path.join(tmp, "parts.db")
            with zipfile.ZipFile(c["path"]) as z:
                if z.getinfo("parts.db").file_size > TOO_BIG:
                    raise OSError("The copy in the cloud folder is too large.")
                with z.open("parts.db") as src, open(path, "wb") as out:
                    shutil.copyfileobj(src, out)
            with open(path, "rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != c["sha256"]:
                    raise Later()  # it is being replaced right now
            db = sqlite3.connect(path)
            try:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                odd = db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone()
                if odd or "part" not in tables or db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise OSError(f"The copy from {c['name']} is damaged.")
            finally:
                db.close()
            s = Store(path)
            try:
                yield s
            finally:
                s.db.close()

    def _keep(self, name, db):
        """A copy in the local backups before something is replaced."""
        os.makedirs(self.app.backups, exist_ok=True)
        path = os.path.join(self.app.backups, f"{name}-{dt.datetime.now():%Y-%m-%d_%H-%M-%S}-{secrets.token_hex(2)}.db")
        out = sqlite3.connect(path)
        try:
            db.backup(out)
        finally:
            out.close()

    def _take(self, c, chosen=False):
        with self._open(c) as theirs, self.calm:
            if not self.calm.wait_for(lambda: self.busy == 0, 15):
                raise Later()
            with self.store.lock:
                if not chosen and self.changed():  # the person did something while we were reading
                    return True
                db = self.store.db
                if self.store.rows("SELECT 1 FROM part LIMIT 1") or self.store.rows("SELECT 1 FROM place LIMIT 1"):
                    self._keep("not-chosen" if chosen else "before-sync", db)
                own = [tuple(r.values()) for r in self.store.rows(f"SELECT key, value FROM setting WHERE key IN ({','.join('?' * len(OWN))})", *OWN)]
                with theirs.db:
                    theirs.db.execute(f"DELETE FROM setting WHERE key IN ({','.join('?' * len(OWN))})", OWN)
                    theirs.db.executemany("INSERT INTO setting VALUES(?,?)", own)
                theirs.db.backup(db)
                self.store._load_kinds()
                self.state["pending"] = {}
                for name, sha in c["files"].items():
                    path = os.path.join(self.app.files, name)
                    if FILE.fullmatch(name) and re.fullmatch(r"[0-9a-f]{64}", str(sha)) and not (os.path.isfile(path) and self._sha(path) == sha):
                        self.state["pending"][name] = sha
                self.state.update(vector=join(self.state["vector"], c["vector"]), stamp=secrets.token_hex(4), source=c["name"], synced=utc())
                self._settled(self.digest())
                if chosen:  # written again as ours, so that the others see that it was decided
                    self.state.update(digest="", dirty=True)
                    self.looked = None
                self.save()
        for old in sorted(glob.glob(os.path.join(glob.escape(self.app.backups), "before-sync-*.db")))[:-10]:
            os.remove(old)
        self.app.inventory_changed()
        return True

    def _fetch(self):
        """Datasheets and photos may arrive later than the inventory that names them."""
        for name, sha in list(self.state.get("pending", {}).items()):
            there, here = self._in("files", f"{sha[:16]}-{name}"), os.path.join(self.app.files, name)
            if not os.path.isfile(there):
                continue
            temp = here + ".tmp"
            shutil.copyfile(there, temp)
            with open(temp, "rb") as f:
                good = hashlib.file_digest(f, "sha256").hexdigest() == sha
            with self.store.lock:
                if not good or self.state["pending"].get(name) != sha:
                    os.remove(temp)
                    continue
                if os.path.isfile(here):  # an older one of the same name is kept
                    stem, ext = os.path.splitext(here)
                    os.replace(here, f"{stem}-before-{self._sha(here)[:8]}{ext}")
                os.replace(temp, here)
                self.state["pending"].pop(name)
                self.save()

    # ---- what the person can do -----------------------------------------------
    def begin(self):
        if not self.worker:
            self.stop.clear()
            self.worker = threading.Thread(target=self._work, daemon=True)
            self.worker.start()

    def _work(self):
        while True:
            try:
                self.round()
            except Exception as e:  # the inventory must keep working without its cloud folder
                print("Sync:", repr(e))
                self.now = ("trouble", "Something went wrong inside the program.")
            if self.stop.wait(self.every):
                return

    def finish(self):
        """The last changes still go out when the program closes, unless the cloud folder does not answer."""
        self.stop.set()
        if self.on:
            last = threading.Thread(target=self.round, kwargs={"final": True}, daemon=True)
            last.start()
            last.join(8)
        if self.worker:
            self.worker.join(2)

    def turn_on(self, folder):
        if self.app.demo:
            raise Problem("The demo keeps nothing, so there is nothing to share.")
        folder = str(folder or "").strip().strip('"')
        if not folder:
            raise Problem("Type or pick a folder first.")
        folder = os.path.abspath(os.path.expanduser(folder))
        if not os.path.isdir(folder):
            raise Problem(f"This folder was not found: {folder}")
        root = folder if os.path.isdir(os.path.join(folder, "copies")) or os.path.basename(folder) == NAME else os.path.join(folder, NAME)
        if inside(root, self.app.data) or inside(self.app.data, root):
            raise Problem("Pick a folder outside the one that holds your inventory.")
        with self.turn:
            try:
                for name in ("copies", "files", "backups"):
                    os.makedirs(os.path.join(root, name), exist_ok=True)
                place_text(os.path.join(root, "READ ME.txt"), README)
            except OSError as e:
                raise Problem(f"Nothing can be saved in that folder ({e.strerror or e}). Pick one inside your cloud folder.")
            same = self.state.get("folder") and os.path.normcase(self.state["folder"]) == os.path.normcase(root) and self.state.get("vector")
            if not same:
                self.state.update(vector={}, digest=None, pending={}, source="", synced="")
            self.state.setdefault("me", self.new_name())
            cloud = next((f["name"] for f in find() if inside(root, f["path"])), "")
            self.state.update(on=True, folder=root, cloud=cloud)
            self.looked, self.now = None, ("first", "")
            self.save()
        self.round(final=True)
        if self.app.live:
            self.begin()

    def turn_off(self):
        with self.turn:
            self.state["on"], self.choice, self.others = False, None, []
            self.save()

    def choose(self, keep, key):
        """After both sides changed. The one not chosen stays in the local backups."""
        with self.turn:
            c = self.choice
            if not c or self._key(c) != key:
                raise Problem("This changed in the meantime. Look at the two again.")
            try:
                if keep == "theirs":
                    self._take(c, chosen=True)
                else:
                    with self._open(c) as theirs:
                        self._keep("not-chosen", theirs.db)
                    with self.store.lock:
                        self.state.update(vector=join(self.state["vector"], c["vector"]), digest="", dirty=True)
                        self.looked = None
                        self.save()
            except Later:
                raise Problem("The other copy is still arriving. Try again in a moment.")
            except (OSError, sqlite3.Error, zipfile.BadZipFile, KeyError) as e:
                raise Problem(f"The other copy could not be read, so nothing was changed. {e}")
            self.choice = None
        self.round(final=True)

    @staticmethod
    def _key(c):
        return f"{c['pc']}:{c['vector'].get(c['pc'], 0)}"

    def tell(self):
        """What the screen shows about it."""
        if not self.on:
            return {"on": False, "stamp": self.stamp}
        folder = self.state["folder"]
        out = {"on": True, "stamp": self.stamp, "state": self.now[0], "text": self.now[1], "folder": folder, "cloud": self.state.get("cloud", ""), "source": self.state.get("source", ""),
               "synced": self.state.get("synced", ""), "waiting": len(self.state.get("pending", {})), "others": self.others, "unsent": self.dirty}
        c = self.choice
        if c and self.now[0] == "choose":
            with self.store.lock:
                mine = about(self.store.db)
            out["choose"] = {"key": self._key(c), "name": c["name"], "same_pc": c["name"] == platform.node(), "at": c["changed"], "mine": mine, "theirs": c["about"]}
        return out


class Stale(Exception):
    """The screen shows an inventory that was exchanged since."""
