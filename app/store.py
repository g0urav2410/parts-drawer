"""All stock rules. Every change to a quantity goes through _move(), which writes history."""
import csv
import datetime as dt
import glob
import io
import json
import math
import os
import re
import sqlite3
import threading

import colours
import kinds as K
import values as V

VERSION = 4  # of the database layout

SCHEMA = """
CREATE TABLE IF NOT EXISTS place(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, kind TEXT NOT NULL DEFAULT 'box',
  rows INTEGER NOT NULL DEFAULT 0, cols INTEGER NOT NULL DEFAULT 0, lights TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS part(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'Other', value TEXT NOT NULL DEFAULT '',
  kind TEXT, num REAL, volts REAL, package TEXT NOT NULL DEFAULT '', mpn TEXT NOT NULL DEFAULT '', brand TEXT NOT NULL DEFAULT '',
  lcsc TEXT NOT NULL DEFAULT '', supplier TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
  datasheet TEXT NOT NULL DEFAULT '', datasheet_file TEXT NOT NULL DEFAULT '', photo TEXT NOT NULL DEFAULT '',
  footprint TEXT NOT NULL DEFAULT '', footprint_by TEXT NOT NULL DEFAULT '',
  symbol TEXT NOT NULL DEFAULT '', symbol_by TEXT NOT NULL DEFAULT '',
  price REAL, price_taxed INTEGER, qty INTEGER NOT NULL DEFAULT 0 CHECK(qty >= 0), counted INTEGER NOT NULL DEFAULT 0,
  min_qty INTEGER NOT NULL DEFAULT 0, extra INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '',
  place_id INTEGER REFERENCES place(id), slot TEXT NOT NULL DEFAULT '', created TEXT NOT NULL,
  sku TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '', specs TEXT NOT NULL DEFAULT '{}',
  level TEXT NOT NULL DEFAULT '');
-- part.qty is everything there is. A spot holds some of it in a second place; the rest is in part.place_id.
CREATE TABLE IF NOT EXISTS spot(
  id INTEGER PRIMARY KEY, part_id INTEGER NOT NULL REFERENCES part(id) ON DELETE CASCADE,
  place_id INTEGER NOT NULL REFERENCES place(id), slot TEXT NOT NULL DEFAULT '', qty INTEGER NOT NULL DEFAULT 0 CHECK(qty >= 0),
  UNIQUE(part_id, place_id, slot));
CREATE TABLE IF NOT EXISTS kind(
  name TEXT PRIMARY KEY COLLATE NOCASE, grp TEXT NOT NULL, base TEXT NOT NULL, ref TEXT NOT NULL DEFAULT '',
  specs TEXT NOT NULL DEFAULT '[]', words TEXT NOT NULL DEFAULT '', sort INTEGER NOT NULL, colour TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS setting(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS project(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, version TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'current',
  boards INTEGER NOT NULL DEFAULT 1, plan INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS line(
  id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
  part_id INTEGER NOT NULL REFERENCES part(id), refs TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, qty REAL NOT NULL,
  note TEXT NOT NULL DEFAULT '', skip INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS build(
  id INTEGER PRIMARY KEY, project_id INTEGER, title TEXT NOT NULL, boards INTEGER NOT NULL, at TEXT NOT NULL,
  undone INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS move(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, part_id INTEGER REFERENCES part(id) ON DELETE CASCADE, delta INTEGER NOT NULL,
  after INTEGER NOT NULL, why TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', build_id INTEGER, undone INTEGER NOT NULL DEFAULT 0,
  undo_of INTEGER, was_counted INTEGER NOT NULL DEFAULT 1, was_level TEXT NOT NULL DEFAULT '', spots TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS line_project ON line(project_id);
CREATE INDEX IF NOT EXISTS line_part ON line(part_id);
CREATE INDEX IF NOT EXISTS move_part ON move(part_id);
"""

PART_FIELDS = {"name", "category", "value", "package", "mpn", "brand", "lcsc", "supplier", "url", "datasheet", "footprint",
               "symbol", "price", "price_taxed", "min_qty", "notes", "place_id", "slot", "sku", "tags", "specs"}
SETTINGS = {"currency": "", "tax_name": "", "tax_percent": "0", "kicad_share": "", "kicad_projects": "", "ready": "",
            "light_seconds": "20", "light_open": "yes"}
PRIVATE = {"phone_on": "", "phone_key": ""}  # kept with the settings but never sent to a screen


class Problem(Exception):
    """A message meant for the person using the program."""


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def whole(x, what="The amount", least=0):
    try:
        n = int(str(x).strip())
    except (TypeError, ValueError):
        raise Problem(f"{what} must be a whole number.")
    if n < least:
        raise Problem(f"{what} must be {least} or more.")
    if n > 10_000_000:
        raise Problem(f"{what} is too large.")
    return n


def _same_word(a, b):
    """True for 'switch' and 'Switches', 'battery' and 'Batteries'."""
    def forms(w):
        w = str(w or "").strip().lower()
        return {w, w + "s", w + "es", w[:-1] + "ies"} if w else set()
    return bool(a and b) and (str(a).strip().lower() in forms(b) or str(b).strip().lower() in forms(a))


def _tags(text):
    """'smd, SMD ,sale' -> 'smd, sale'"""
    seen = {}
    for t in str(text or "").split(","):
        t = " ".join(t.split())
        if t:
            seen.setdefault(t.lower(), t)
    return ", ".join(seen.values())


def web_link(text):
    text = str(text or "").strip()
    if text and not re.match(r"https?://", text, re.I):
        raise Problem("Links must start with http:// or https://")
    return text


class Store:
    def __init__(self, path, kicad=None):
        self.path = path
        self.kicad = kicad
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        try:
            self.upgraded_from = self._upgrade()
        except BaseException:
            self.db.rollback()
            self.db.close()
            raise
        self.db.executescript(SCHEMA)
        self.db.execute(f"PRAGMA user_version={VERSION}")
        self._load_kinds()
        if self.upgraded_from == 1:
            for r in self.rows("SELECT DISTINCT category FROM part"):  # nothing may be left without a kind
                if r["category"] not in self.kinds:
                    self.db.execute("INSERT INTO kind(name,grp,base,sort) VALUES(?,'Workshop','Other',999)", (r["category"],))
            self._load_kinds()
            for q in self.rows("SELECT * FROM part"):
                self.db.execute("UPDATE part SET specs=? WHERE id=?", (json.dumps(self._details(q)), q["id"]))
        for r in self.rows("SELECT category FROM part GROUP BY category ORDER BY COUNT(*) DESC, category"):
            self._give_colour(r["category"])  # the fullest kinds choose first
        self.db.commit()

    def _upgrade(self):
        """Bring an older database up to date, after keeping a copy of it."""
        found = self.db.execute("PRAGMA user_version").fetchone()[0]
        if found > VERSION:
            raise Problem("This inventory was made by a newer Parts Drawer. Update the program, then open it again.")
        if found == VERSION or not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='part'").fetchone():
            return 0
        found = found or 1  # version 1 did not write its number
        if self.path != ":memory:":
            folder = os.path.join(os.path.dirname(self.path), "backups")
            os.makedirs(folder, exist_ok=True)
            out = sqlite3.connect(os.path.join(folder, f"before-upgrade-{dt.datetime.now():%Y-%m-%d_%H-%M-%S}.db"))
            self.db.backup(out)
            out.close()
        self.db.execute("BEGIN")
        if found < 2:
            self.db.execute("ALTER TABLE part RENAME COLUMN price_gst TO price_taxed")
            for col, start in (("sku", "''"), ("tags", "''"), ("specs", "'{}'")):
                self.db.execute(f"ALTER TABLE part ADD COLUMN {col} TEXT NOT NULL DEFAULT {start}")
            self.db.execute("CREATE TABLE setting(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            # Version 1 had these two fixed in the program.
            self.db.executemany("INSERT INTO setting VALUES(?,?)", [("currency", "INR"), ("tax_name", "GST"), ("tax_percent", "18"), ("ready", "yes")])
        if found < 3:
            self.db.execute("ALTER TABLE part ADD COLUMN level TEXT NOT NULL DEFAULT ''")
            self.db.execute("ALTER TABLE move ADD COLUMN was_level TEXT NOT NULL DEFAULT ''")
            self.db.execute("ALTER TABLE move ADD COLUMN spots TEXT NOT NULL DEFAULT '{}'")
        if found < 4:
            self.db.execute("ALTER TABLE place ADD COLUMN lights TEXT NOT NULL DEFAULT ''")
            if found > 1:  # version 1 had no table of kinds
                self.db.execute("ALTER TABLE kind ADD COLUMN colour TEXT NOT NULL DEFAULT ''")
        self.db.commit()
        return found

    # ---- settings and kinds --------------------------------------------
    def settings(self):
        return {**SETTINGS, **{r["key"]: r["value"] for r in self.rows("SELECT * FROM setting") if r["key"] in SETTINGS}}

    def private(self, key, value=None):
        with self.tx():
            if value is not None:
                self.db.execute("INSERT INTO setting VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
            got = self.db.execute("SELECT value FROM setting WHERE key=?", (key,)).fetchone()
            return got[0] if got else PRIVATE[key]

    def save_settings(self, **f):
        if set(f) - set(SETTINGS):
            raise Problem("Unknown setting.")
        f = {k: str(v or "").strip() for k, v in f.items()}
        if f.get("currency") and not re.fullmatch(r"[A-Z]{3}", f["currency"]):
            raise Problem("Pick a currency from the list.")
        if "tax_percent" in f:
            try:
                if not 0 <= float(f["tax_percent"] or 0) <= 100:
                    raise ValueError
            except ValueError:
                raise Problem("The tax must be a number from 0 to 100.")
        if "light_seconds" in f and not 5 <= whole(f["light_seconds"], "The time") <= 600:
            raise Problem("The lights can stay on from 5 to 600 seconds.")
        with self.tx():
            self.db.executemany("INSERT INTO setting VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", list(f.items()))

    def _load_kinds(self):
        if not self.db.execute("SELECT 1 FROM kind").fetchone():
            self.db.executemany("INSERT INTO kind(name,grp,base,ref,specs,sort) VALUES(?,?,?,?,?,?)",
                                [(n, g, n, r, json.dumps(d), i * 10) for i, (n, g, r, d) in enumerate(K.DEFAULTS)])
        self.kinds = {r["name"]: {**r, "specs": json.loads(r["specs"])} for r in self.rows("SELECT * FROM kind ORDER BY sort, name")}

    def base(self, kind):
        return self.kinds[kind]["base"] if kind in self.kinds else "Other"

    def kind_for(self, text, guess="", given=""):
        """The person's own kind for a part: the one named in the file, then their own words, then the best guess."""
        for name in self.kinds:
            if _same_word(given, name):
                return name
        low = f" {text} ".lower()
        for name, k in self.kinds.items():
            if any(w.strip() and re.search(rf"(?<!\w){re.escape(w.strip().lower())}(?!\w)", low) for w in k["words"].split(",")):
                return name
        guess = guess or V.guess_category(text)
        if guess in self.kinds and self.base(guess) == guess:
            return guess
        return next((n for n, k in self.kinds.items() if k["base"] == guess), None) or \
            next((n for n, k in self.kinds.items() if k["base"] == "Other"), next(iter(self.kinds)))

    def free_colours(self):
        return colours.suggest([k["colour"] for k in self.kinds.values()])

    def _give_colour(self, kind, colour=""):
        """A kind gets its colour with its first part, and keeps it."""
        if kind not in self.kinds or (self.kinds[kind]["colour"] and not colour):
            return
        free = self.free_colours()
        if colour and colour not in (*free, self.kinds[kind]["colour"]):
            raise Problem("Another kind already has that colour. Pick a free one.")
        if not colour:  # more kinds than colours: share the ones used least
            worn = [k["colour"] for k in self.kinds.values()]
            colour = free[0] if free else min(colours.PALETTE, key=worn.count)
        self.db.execute("UPDATE kind SET colour=? WHERE name=?", (colour, kind))
        self.kinds[kind]["colour"] = colour

    def save_kind(self, name, old=None, grp="", base="Other", ref="", specs=(), words="", colour=""):
        name, grp = " ".join(str(name or "").split()), " ".join(str(grp or "").split()) or "My kinds"
        if not name:
            raise Problem("Give the kind a name, for example Vacuum tubes.")
        if base not in K.BASES:
            raise Problem("Pick what it should look and work like.")
        if not re.fullmatch(r"[A-Za-z]{0,4}", ref or ""):
            raise Problem("The board letter is up to four letters, such as R or SW.")
        specs = json.dumps(list(dict.fromkeys(s for s in (" ".join(str(x).split()) for x in specs) if s))[:12])
        with self.tx():
            if name.lower() != str(old or "").lower() and name.lower() in {k.lower() for k in self.kinds}:
                raise Problem(f"There is already a kind called {name}.")
            if old:
                if old not in self.kinds:
                    raise Problem("That kind no longer exists. Refresh the page.")
                self.db.execute("UPDATE kind SET name=?,grp=?,base=?,ref=?,specs=?,words=? WHERE name=?", (name, grp, base, ref.upper(), specs, words, old))
                self.db.execute("UPDATE part SET category=? WHERE category=?", (name, old))
            else:
                last = [k["sort"] for k in self.kinds.values() if k["grp"].lower() == grp.lower()]
                sort = max(last) + 1 if last else max(k["sort"] for k in self.kinds.values()) + 10
                self.db.execute("INSERT INTO kind(name,grp,base,ref,specs,words,sort) VALUES(?,?,?,?,?,?,?)", (name, grp, base, ref.upper(), specs, words, sort))
            self._load_kinds()
            if colour:
                self._give_colour(name, colour)

    def delete_kind(self, name):
        with self.tx():
            n = self.db.execute("SELECT COUNT(*) FROM part WHERE category=?", (name,)).fetchone()[0]
            if n:
                raise Problem(f"{n} part{'s are' if n != 1 else ' is'} still in {name}. Give {'them' if n != 1 else 'it'} another kind first.")
            if len(self.kinds) < 2:
                raise Problem("Keep at least one kind.")
            self.db.execute("DELETE FROM kind WHERE name=?", (name,))
            self._load_kinds()

    def _details(self, f):
        """Details already known, plus any plainly written in the name, value or notes."""
        have = f.get("specs") or {}
        have = json.loads(have) if isinstance(have, str) else dict(have)
        wanted = self.kinds.get(f.get("category"), {}).get("specs", [])
        found = V.read_details(self.base(f.get("category")), f"{f.get('value') or ''} {f.get('name') or ''}")
        return {**{k: v for k, v in found.items() if k in wanted}, **have}

    # ---- small helpers -------------------------------------------------
    def rows(self, sql, *args):
        return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, table, id_, what):
        r = self.db.execute(f"SELECT * FROM {table} WHERE id=?", (id_,)).fetchone()
        if not r:
            raise Problem(f"That {what} no longer exists. Refresh the page.")
        return dict(r)

    def tx(self):
        return _Tx(self)

    # ---- places --------------------------------------------------------
    def add_place(self, name, kind="box", rows=0, cols=0):
        name = " ".join(str(name or "").split())
        if not name:
            raise Problem("Give the place a name, for example Cabinet 1.")
        rows, cols = (whole(rows, "Rows", 1), whole(cols, "Columns", 1)) if kind == "cabinet" else (0, 0)
        if rows > 26 or cols > 40:
            raise Problem("A cabinet can have up to 26 rows and 40 columns.")
        with self.tx():
            if self.rows("SELECT 1 FROM place WHERE name=?", name):
                raise Problem(f"There is already a place called {name}.")
            return self.db.execute("INSERT INTO place(name,kind,rows,cols) VALUES(?,?,?,?)", (name, kind, rows, cols)).lastrowid

    def edit_place(self, id, name=None, rows=None, cols=None):
        with self.tx():
            p = self.one("place", id, "place")
            name = " ".join(str(name if name is not None else p["name"]).split())
            if not name:
                raise Problem("Give the place a name.")
            if self.rows("SELECT 1 FROM place WHERE name=? AND id<>?", name, id):
                raise Problem(f"There is already a place called {name}.")
            rows = whole(rows, "Rows", 1) if rows is not None and p["kind"] == "cabinet" else p["rows"]
            cols = whole(cols, "Columns", 1) if cols is not None and p["kind"] == "cabinet" else p["cols"]
            if rows > 26 or cols > 40:
                raise Problem("A cabinet can have up to 26 rows and 40 columns.")
            if p["kind"] == "cabinet":
                for part in self.rows("SELECT name,slot FROM part WHERE place_id=? AND slot<>'' UNION ALL SELECT p.name,s.slot FROM spot s "
                                      "JOIN part p ON p.id=s.part_id WHERE s.place_id=? AND s.slot<>''", id, id):
                    if not self._slot_ok(part["slot"], rows, cols):
                        raise Problem(f"Drawer {part['slot']} still holds {part['name']}. Move it first.")
            self.db.execute("UPDATE place SET name=?,rows=?,cols=? WHERE id=?", (name, rows, cols, id))

    def places(self):
        """Every place, with its light settings or None."""
        return [{**p, "lights": json.loads(p["lights"]) if p["lights"] else None}
                for p in self.rows("SELECT * FROM place ORDER BY kind DESC, name COLLATE NOCASE")]

    def set_lights(self, id, config):
        with self.tx():
            self.one("place", id, "place")
            self.db.execute("UPDATE place SET lights=? WHERE id=?", (json.dumps(config) if config else "", id))

    def delete_place(self, id):
        with self.tx():
            p = self.one("place", id, "place")
            n = self.db.execute("SELECT COUNT(*) FROM (SELECT id FROM part WHERE place_id=? UNION SELECT part_id FROM spot WHERE place_id=?)", (id, id)).fetchone()[0]
            if n:
                raise Problem(f"{p['name']} still holds {n} part{'s' if n != 1 else ''}. Move them first.")
            self.db.execute("DELETE FROM place WHERE id=?", (id,))

    @staticmethod
    def _slot_ok(slot, rows, cols):
        m = re.fullmatch(r"([A-Z])(\d{1,2})", slot)
        return bool(m and ord(m[1]) - 65 < rows and 1 <= int(m[2]) <= cols)

    def find_place(self, text):
        """'A3', 'Cabinet 1 A3' or 'Blue box' -> (place id, slot, label). Unknown names give (None, '', text)."""
        text = " ".join(str(text or "").split())
        if not text:
            return None, "", ""
        places = self.rows("SELECT * FROM place ORDER BY id")
        for p in places:
            if p["name"].lower() == text.lower():
                return p["id"], "", p["name"]
        m = re.fullmatch(r"(?:(.*?)[\s/,]+)?([A-Za-z])\s?-?(\d{1,2})", text)
        if m:
            slot = f"{m[2].upper()}{int(m[3])}"
            for p in places:
                if p["kind"] == "cabinet" and (not m[1] or p["name"].lower() == m[1].strip().lower()) \
                        and self._slot_ok(slot, p["rows"], p["cols"]):
                    return p["id"], slot, f"{p['name']} {slot}"
        return None, "", text

    # ---- parts ---------------------------------------------------------
    def _derived(self, f):
        """Work out the value, rating and category from the words."""
        text = " ".join(str(f.get(k) or "") for k in ("value", "name"))
        v = V.parse_value(f.get("value")) or V.parse_value(f.get("name"))
        if v and not f.get("value") and " / " in str(f.get("name")):
            v = None  # "10 / 22 uF" names a choice, not one value
        if re.search(r"\bntc\b|\bptc\b|thermistor|varistor", text, re.I):
            v = None  # 10k at one temperature only, never the same as a 10k resistor
        if v and self.base(f.get("category")) not in ("Resistors", "Capacitors", "Inductors", "Other"):
            v = None  # "5.1V zener 10k reel" style noise: only passives have a value of their own
        f["kind"], f["num"] = v if v else (None, None)
        f["volts"] = V.parse_volts(text) if v else None
        return f

    def _insert_part(self, f):
        f = {k: v for k, v in f.items() if k in PART_FIELDS | {"counted", "footprint_by", "symbol_by"}}
        f["name"] = " ".join(str(f.get("name") or "").split())
        if not f["name"]:
            raise Problem("Give the part a name.")
        f["category"] = self.kind_for(f["name"], given=f.get("category") or "")
        self._give_colour(f["category"])
        f["specs"] = json.dumps(self._details(f))
        for k in ("url", "datasheet"):
            f[k] = web_link(f.get(k))
        self._derived(f)
        self._suggest(f)
        f["created"] = now()
        f = {k: v for k, v in f.items() if v is not None}
        cols = ",".join(f)
        return self.db.execute(f"INSERT INTO part({cols}) VALUES({','.join('?' * len(f))})", tuple(f.values())).lastrowid

    def _suggest(self, f):
        if not self.kicad:
            return
        for what in ("footprint", "symbol"):
            if not f.get(what):
                got = getattr(self.kicad, f"suggest_{what}")({**f, "category": self.base(f["category"])})
                if got:
                    f[what], f[what + "_by"] = got, "suggested"

    def suggest_missing(self):
        """Fill empty footprints and symbols once the KiCad library list is ready."""
        if not self.kicad:
            return 0
        n = 0
        with self.tx():
            for p in self.rows("SELECT * FROM part WHERE (footprint='' AND footprint_by='') OR (symbol='' AND symbol_by='')"):
                before = (p["footprint"], p["symbol"])
                for what in ("footprint", "symbol"):
                    if not p[what] and not p[what + "_by"]:
                        got = getattr(self.kicad, f"suggest_{what}")({**p, "category": self.base(p["category"])})
                        if got:
                            p[what], p[what + "_by"] = got, "suggested"
                if (p["footprint"], p["symbol"]) != before:
                    n += 1
                    self.db.execute("UPDATE part SET footprint=?,footprint_by=?,symbol=?,symbol_by=? WHERE id=?",
                                    (p["footprint"], p["footprint_by"], p["symbol"], p["symbol_by"], p["id"]))
        return n

    def add_part(self, qty=None, place=None, **f):
        """New part. qty None leaves it 'not counted'."""
        with self.tx():
            if place:
                f["place_id"], f["slot"] = self._place_typed(place)
            self._check_place(f)
            id_ = self._insert_part(f)
            if qty is not None:
                self._move(id_, whole(qty, "Quantity"), "Added", counted=True)
            return id_

    def _place_typed(self, text):
        """The place someone typed. A new name becomes a new box."""
        pid, slot, label = self.find_place(text)
        if pid is None:
            if re.fullmatch(r"[A-Za-z]\s?-?\d{1,2}", label):
                raise Problem(f"There is no drawer {label.upper()} yet. Add the cabinet in Storage first.")
            pid = self.add_place(label)
        return pid, slot

    def count_up(self, id, mode, qty=0, place=""):
        """One card of the counting screen: how many, and where if that was typed too."""
        with self.tx():
            move = self.stock(id, mode, qty)
            if str(place or "").strip():
                pid, slot = self._place_typed(place)
                self.edit_part(id, place_id=pid, slot=slot)
            return move

    def _check_place(self, f):
        if f.get("place_id"):
            p = self.one("place", f["place_id"], "place")
            f["slot"] = str(f.get("slot") or "").strip().upper()
            if p["kind"] != "cabinet":
                f["slot"] = ""
            elif f["slot"] and not self._slot_ok(f["slot"], p["rows"], p["cols"]):
                raise Problem(f"{p['name']} has no drawer {f['slot']}.")
        elif "place_id" in f:
            f["place_id"], f["slot"] = None, ""

    def edit_part(self, id, **f):
        bad = set(f) - PART_FIELDS
        if bad:
            raise Problem(f"Unknown field: {', '.join(sorted(bad))}")
        with self.tx():
            old = self.one("part", id, "part")
            for k, v in list(f.items()):
                if k == "min_qty":
                    f[k] = whole(v or 0, "Keep at least")
                elif k == "price":
                    try:
                        f[k] = float(v) if str(v if v is not None else "").strip() else None
                    except ValueError:
                        raise Problem("The price must be a number.")
                    if f[k] is not None and not 0 <= f[k] < 1e9:
                        raise Problem("The price must be 0 or more.")
                elif k in ("url", "datasheet"):
                    f[k] = web_link(v)
                elif k == "category":
                    if v not in self.kinds:
                        raise Problem("Pick a category from the list.")
                    self._give_colour(v)
                elif k == "specs":
                    f[k] = json.dumps({str(a).strip(): str(b).strip() for a, b in {**json.loads(old["specs"]), **v}.items() if str(b).strip()})
                elif k == "tags":
                    f[k] = _tags(v)
                elif k not in ("place_id", "price_taxed"):
                    f[k] = str(v or "").strip()
            if "name" in f and not f["name"]:
                raise Problem("Give the part a name.")
            if "slot" in f and "place_id" not in f:
                f["place_id"] = old["place_id"]
            if "place_id" in f:
                self._check_place(f)
            for what in ("footprint", "symbol"):
                if what in f and f[what] != old[what]:
                    f[what + "_by"] = "you"
            if {"name", "value", "category"} & set(f):
                merged = self._derived({**old, **f})
                f.update({k: merged[k] for k in ("kind", "num", "volts")})
            if f:
                self.db.execute(f"UPDATE part SET {','.join(k + '=?' for k in f)} WHERE id=?", (*f.values(), id))
            if f.get("place_id"):  # moved onto one of its own second places: the two become one
                self.db.execute("DELETE FROM spot WHERE part_id=? AND place_id=? AND slot=?", (id, f["place_id"], f["slot"]))

    def _spots(self, part_id):
        return {r["id"]: r for r in self.rows("SELECT * FROM spot WHERE part_id=? ORDER BY qty DESC, id", part_id)}

    def _move(self, part_id, delta, why, note="", build_id=None, undo_of=None, counted=None, level=None, spots=None):
        """spots says how much of the change happens in second places. Left out, parts are taken from
        the main place first and then from the fullest second place."""
        p, have = self.one("part", part_id, "part"), self._spots(part_id)
        after = p["qty"] + delta
        if after < 0:
            raise Problem(f"Only {p['qty']} of {p['name']} on the shelf.")
        if spots is None:
            spots, left = {}, max(0, -delta - (p["qty"] - sum(s["qty"] for s in have.values())))
            for i, s in have.items():
                if left and s["qty"]:
                    spots[i] = -min(left, s["qty"])
                    left += spots[i]
        for i, d in spots.items():
            if i not in have:
                raise Problem("That place is no longer set for this part. Refresh the page.")
            have[i]["qty"] += d
            if have[i]["qty"] < 0:
                raise Problem(f"There are only {have[i]['qty'] - d} of {p['name']} in that place.")
            self.db.execute("UPDATE spot SET qty=? WHERE id=?", (have[i]["qty"], i))
        if after < sum(s["qty"] for s in have.values()):
            raise Problem(f"There are not that many of {p['name']} in that place.")
        c = p["counted"] if counted is None else int(counted)
        lv = "" if c else p["level"] if level is None else level
        self.db.execute("UPDATE part SET qty=?, counted=?, level=? WHERE id=?", (after, c, lv, part_id))
        return self.db.execute(
            "INSERT INTO move(at,part_id,delta,after,why,note,build_id,undo_of,was_counted,was_level,spots) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (now(), part_id, delta, after, why, note, build_id, undo_of, p["counted"], p["level"], json.dumps(spots))).lastrowid

    def _put(self, id, qty, why, note="", spots=None):
        """Parts come in. A part marked Plenty stays that way: a number would claim more than is known."""
        if self.one("part", id, "part")["level"] == "plenty":
            return self._move(id, 0, why, ", ".join(x for x in (f"{qty} more", note) if x), spots={})
        return self._move(id, qty, why, note, counted=True, spots=spots)

    def stock(self, id, mode, qty=0, note="", spot=None):
        """mode: add, take, count (this many are really there), none, or a rough plenty or few.
        spot: 0 is the main place, a number is a second place, None lets the program choose."""
        qty = whole(qty, "The amount", 1 if mode in ("add", "take") else 0)
        with self.tx():
            p, have = self.one("part", id, "part"), self._spots(id)
            if spot and spot not in have:
                raise Problem("That place is no longer set for this part. Refresh the page.")
            if mode == "add":
                return self._put(id, qty, "Added", note, {spot: qty} if spot else {})
            if mode == "take":
                if p["level"]:
                    return self._move(id, 0, "Taken", ", ".join(x for x in (f"{qty}, not counted", note) if x), spots={})
                return self._move(id, -qty, "Taken", note, spots=None if spot is None else {spot: -qty} if spot else {})
            if mode == "count":
                here = have[spot]["qty"] if spot else p["qty"] - sum(s["qty"] for s in have.values())
                return self._move(id, qty - here, "Counted", note, counted=True, spots={spot: qty - here} if spot else {})
            if mode == "none":
                return self._move(id, -p["qty"], "Counted", note or "None left", counted=True)
            if mode in ("plenty", "few"):
                return self._move(id, -p["qty"], f"Marked {mode}", note, counted=False, level=mode)
            raise Problem("Unknown stock change.")

    def split(self, id, place_id=None, slot="", place=None, qty=0):
        """Keep some of a part in another place too. Moves qty there from the main place."""
        qty = whole(qty or 0, "The amount")
        with self.tx():
            p = self.one("part", id, "part")
            if not p["place_id"]:
                raise Problem("Set where the part is first. Then add the second place.")
            if place:
                place_id, slot, label = self.find_place(place)
                if not place_id:
                    raise Problem(f"There is no place called {label}. Add it in Storage first.")
            f = {"place_id": place_id, "slot": slot}
            self._check_place(f)
            if not f["place_id"]:
                raise Problem("Pick the other place.")
            if (f["place_id"], f["slot"]) == (p["place_id"], p["slot"]):
                raise Problem(f"{p['name']} is already there.")
            had = self.rows("SELECT id FROM spot WHERE part_id=? AND place_id=? AND slot=?", id, f["place_id"], f["slot"])
            spot = had[0]["id"] if had else self.db.execute("INSERT INTO spot(part_id,place_id,slot) VALUES(?,?,?)", (id, f["place_id"], f["slot"])).lastrowid
            return {"spot": spot, "move_id": self._shift(id, spot, qty) if qty else None}

    def _shift(self, id, spot, qty):
        name = self.db.execute("SELECT p.name || CASE WHEN s.slot<>'' THEN ' ' || s.slot ELSE '' END FROM spot s JOIN place p ON p.id=s.place_id WHERE s.id=?", (spot,)).fetchone()[0]
        return self._move(id, 0, "Moved", f"{abs(qty)} {'to' if qty > 0 else 'out of'} {name}", spots={spot: qty})

    def drop_spot(self, id):
        """The part is no longer in this second place. Any pieces go back to the main place."""
        with self.tx():
            s = self.one("spot", id, "place")
            move = self._shift(s["part_id"], id, -s["qty"]) if s["qty"] else None
            self.db.execute("DELETE FROM spot WHERE id=?", (id,))
            return move

    def undo(self, move_id=None, build_id=None):
        with self.tx():
            if build_id:
                b = self.one("build", build_id, "build")
                if b["undone"]:
                    raise Problem("That build was already undone.")
                moves = self.rows("SELECT * FROM move WHERE build_id=? AND undone=0 AND undo_of IS NULL", build_id)
                self.db.execute("UPDATE build SET undone=1 WHERE id=?", (build_id,))
            else:
                m = self.one("move", move_id, "change")
                if m["build_id"]:
                    raise Problem("This was part of a build. Undo the whole build instead.")
                moves = [m]
            for m in moves:
                if m["undone"] or m["undo_of"]:
                    raise Problem("That change was already undone.")
                later = self.db.execute("SELECT COUNT(*) FROM move WHERE part_id=? AND id>? AND undone=0 AND undo_of IS NULL",
                                        (m["part_id"], m["id"])).fetchone()[0]
                p = self.one("part", m["part_id"], "part")
                if p["qty"] - m["delta"] < 0:
                    raise Problem(f"Cannot undo: some of {p['name']} has been used since. Set the count by hand.")
                have, back = self._spots(m["part_id"]), {int(i): -d for i, d in json.loads(m["spots"]).items()}
                left = p["qty"] - m["delta"] - sum(s["qty"] + back.get(i, 0) for i, s in have.items())
                if left < 0 or any(i not in have or have[i]["qty"] + d < 0 for i, d in back.items()):
                    if not m["delta"]:
                        raise Problem(f"Cannot undo: {p['name']} has changed places since.")
                    back = None if m["delta"] > 0 else {}  # the total is still right; only the place cannot be
                self._move(m["part_id"], -m["delta"], "Undone", m["why"], undo_of=m["id"], spots=back,
                           counted=p["counted"] if later else m["was_counted"], level=p["level"] if later else m["was_level"])
                self.db.execute("UPDATE move SET undone=1 WHERE id=?", (m["id"],))

    def delete_part(self, id):
        with self.tx():
            p = self.one("part", id, "part")
            n = self.db.execute("SELECT COUNT(DISTINCT project_id) FROM line WHERE part_id=?", (id,)).fetchone()[0]
            if n:
                raise Problem(f"{p['name']} is used in {n} parts list{'s' if n != 1 else ''}, so it stays. "
                              "If it is a double entry, use Join instead.")
            self.db.execute("DELETE FROM part WHERE id=?", (id,))

    def merge(self, id, into):
        """Two entries for the same thing become one: stock adds up, lists and history follow."""
        if id == into:
            raise Problem("Pick a different part to join with.")
        with self.tx():
            a, b = self.one("part", id, "part"), self.one("part", into, "part")
            self.db.execute("UPDATE line SET part_id=? WHERE part_id=?", (into, id))
            self.db.execute("UPDATE move SET undone=1 WHERE part_id=? AND undo_of IS NULL", (id,))
            self.db.execute("UPDATE move SET part_id=? WHERE part_id=?", (into, id))
            fill = {k: a[k] for k in ("mpn", "brand", "lcsc", "supplier", "url", "datasheet", "datasheet_file", "photo", "price",
                                      "price_taxed", "package", "footprint", "footprint_by", "symbol", "symbol_by", "value", "sku")
                    if a[k] not in ("", None) and b[k] in ("", None)}
            if not b["place_id"] and a["place_id"]:
                fill.update(place_id=a["place_id"], slot=a["slot"])
            home, held = (fill.get("place_id", b["place_id"]), fill.get("slot", b["slot"])), {}
            theirs = list(self._spots(id).values())
            for place_id, slot, n in [(a["place_id"], a["slot"], a["qty"] - sum(s["qty"] for s in theirs))] + [(s["place_id"], s["slot"], s["qty"]) for s in theirs]:
                if place_id and (place_id, slot) != home:  # each pile stays where it is
                    self.db.execute("INSERT OR IGNORE INTO spot(part_id,place_id,slot) VALUES(?,?,?)", (into, place_id, slot))
                    held[self.rows("SELECT id FROM spot WHERE part_id=? AND place_id=? AND slot=?", into, place_id, slot)[0]["id"]] = n
            notes = "\n".join(x for x in (b["notes"], a["notes"]) if x)
            fill.update(tags=_tags(f"{b['tags']},{a['tags']}"), specs=json.dumps({**json.loads(a["specs"]), **json.loads(b["specs"])}))
            fill.update(notes=notes, min_qty=max(a["min_qty"], b["min_qty"]), extra=a["extra"] + b["extra"])
            self.db.execute(f"UPDATE part SET {','.join(k + '=?' for k in fill)} WHERE id=?", (*fill.values(), into))
            if a["qty"] or a["counted"]:
                self._put(into, a["qty"], "Joined", a["name"], held)
            elif a["level"] and not b["counted"] and not b["level"]:
                self._move(into, 0, "Joined", a["name"], level=a["level"], spots={})
            self.db.execute("DELETE FROM part WHERE id=?", (id,))

    def quick_preview(self, text):
        q = V.parse_quick(text)
        pid, slot, label = self.find_place(q["place"])
        q.update(place_id=pid, slot=slot, place_label=label)
        q["value"] = V.format_value(q["kind"], q["num"]) if q["kind"] else ""
        q["category"] = self.kind_for(q["name"], q["category"])
        q["base"] = self.base(q["category"])
        q["details"] = self._details(q)
        found = self.likely(q)
        q["matches"], q["sure"] = [i for i, _ in found], bool(found and found[0][1] >= 2)
        return q

    def quick_add(self, text, into=None, colour=""):
        """Save a quick-add line: onto a part already known (into), or as a new part.
        colour is the one picked for a kind that had no parts until now."""
        with self.tx():
            q = self.quick_preview(text)
            if not into:
                if colour and q["category"] in self.kinds and not self.kinds[q["category"]]["colour"]:
                    self._give_colour(q["category"], colour)
                id_ = self.add_part(name=q["name"], category=q["category"], package=q["package"], value=q["value"],
                                    mpn=V.mpn_in(q["name"]), qty=q["qty"], place=q["place"])
                if q["level"]:
                    self.stock(id_, q["level"])
            else:
                id_ = into
                if q["qty"]:
                    self._put(into, q["qty"], "Added", spots={})
                elif q["level"]:
                    self.stock(into, q["level"])
                if q["place"]:
                    pid, slot = self._place_typed(q["place"])
                    self.edit_part(into, place_id=pid, slot=slot)
            last = self.db.execute("SELECT MAX(id) FROM move WHERE part_id=?", (id_,)).fetchone()[0]
            return {"id": id_, "move_id": last if q["qty"] or q["level"] else None}

    def likely(self, q, limit=6):
        """Parts already known that this could be, exact ones first."""
        key = V.norm_mpn(re.sub(r"\([^)]*\)", "", q["name"]))
        out = []
        for p in self.rows("SELECT * FROM part"):
            score = 0
            mine = V.norm_mpn(p["mpn"])
            if len(key) >= 4 and (key == mine or key == V.norm_mpn(p["name"])):
                score = 3
            elif len(key) >= 6 and mine and (mine.startswith(key) or (len(mine) >= 6 and key.startswith(mine))):
                score = 2
            elif q.get("kind") and p["category"] == q["category"] and p["kind"] == q["kind"] and p["num"] == q["num"] and (
                    not q["package"] or not p["package"] or p["package"] == q["package"]):
                score = 2 if q["package"] and p["package"] == q["package"] else 1
            if score:
                out.append((-score, -p["qty"], p["id"]))
        return [(i, -s) for s, _, i in sorted(out)[:limit]]

    # ---- parts lists ---------------------------------------------------
    def _match(self, l):
        key = V.norm_mpn(l.get("mpn"))
        if key:
            for p in self.rows("SELECT * FROM part WHERE mpn<>''"):
                if V.norm_mpn(p["mpn"]) == key:
                    return p
            for p in self.rows("SELECT * FROM part WHERE mpn=''"):  # typed in by hand, starting with this number
                if len(key) >= 4 and V.norm_mpn(p["name"].split(" ")[0]) == key:
                    return p
        if l.get("lcsc"):
            got = self.rows("SELECT * FROM part WHERE lcsc=?", l["lcsc"])
            if got:
                return got[0]
        if not key:
            v = V.parse_value(l.get("value")) or V.parse_value(l.get("name"))
            text = f"{l.get('value', '')} {l.get('name', '')}"
            volts, tol = V.parse_volts(text), re.findall(r"[\d.]+\s?%", text)
            for p in self.rows("SELECT * FROM part WHERE mpn=''"):
                if V.norm_mpn(p["name"]) == V.norm_mpn(l["name"]) and p["package"] == l.get("package", ""):
                    return p
            # The list only asks for a value and a size, so any such part will do, as long as
            # every voltage or tolerance the list does name is the same. Fullest drawer first.
            if v and l.get("package"):
                for p in self.rows("SELECT * FROM part WHERE category=? AND kind=? AND num=? AND package=? ORDER BY level='plenty' DESC, qty DESC, id",
                                   l.get("category"), *v, l["package"]):
                    if volts in (None, p["volts"]) and all(t in p["name"] + p["value"] for t in tol):
                        return p
        return None

    def _part_for(self, l):
        name = l["name"]
        if l.get("value") and V.parse_value(l["value"]) and l["value"] not in name:
            name = l["value"] if V.norm_mpn(name) == V.norm_mpn(l.get("mpn")) else f"{l['value']} {name}"
        mpn = V.norm_mpn(l.get("mpn"))
        if mpn and not l.get("described", True) and not V.parse_value(name) and V.norm_mpn(name)[:5] != mpn[:5]:
            name = l["mpn"]  # KiCad values such as "WALL BUTTON" say what it does on that board, not what it is
        l["category"] = self.kind_for(name, l.get("category", ""), l.get("given_category", ""))
        extra = l.get("given_category", "")
        if extra and not _same_word(extra, l["category"]):
            l["tags"] = f"{l.get('tags', '')},{extra}"  # their word for it is kept as a tag
        l["tags"] = _tags(l.get("tags"))
        p = self._match(l)
        footprint = self.kicad.resolve_footprint(l.get("footprint_name", "")) if self.kicad else ""
        if p:
            fill = {k: l[k] for k in ("mpn", "lcsc", "brand", "supplier", "url", "price", "package", "value", "sku", "datasheet", "symbol", "tags")
                    if l.get(k) not in ("", None) and p[k] in ("", None)}
            if "price" in fill:
                fill["price_taxed"] = l.get("price_taxed")  # the tax mark belongs to the price it came with
            if l.get("min_qty") and not p["min_qty"]:
                fill["min_qty"] = l["min_qty"]
            details = json.dumps({**(l.get("specs") or {}), **json.loads(p["specs"])})
            if details != p["specs"]:
                fill["specs"] = details
            if footprint and p["footprint_by"] in ("", "suggested"):
                fill.update(footprint=footprint, footprint_by="list")
            # A real description beats a bare part number as the name.
            if V.norm_mpn(p["name"]) == V.norm_mpn(p["mpn"]) and p["mpn"] and V.norm_mpn(name) != V.norm_mpn(p["mpn"]):
                fill["name"] = name
                fill["category"] = l["category"] if self.base(p["category"]) == "Other" else p["category"]
                self._give_colour(fill["category"])
            if fill:
                merged = self._derived({**p, **fill})
                fill.update({k: merged[k] for k in ("kind", "num", "volts")})
                self.db.execute(f"UPDATE part SET {','.join(k + '=?' for k in fill)} WHERE id=?", (*fill.values(), p["id"]))
            return p["id"], False
        f = {k: l.get(k) for k in PART_FIELDS if l.get(k) not in (None, "")}
        f["name"] = name
        if footprint:
            f["footprint"], f["footprint_by"] = footprint, "list"
        return self._insert_part(f), True

    def import_project(self, name, lines, version="", boards=1, status="current", source=""):
        name = " ".join(str(name or "").split())
        if not name:
            raise Problem("Give the project a name.")
        if not lines:
            raise Problem("No part lines were found in this file. Check which column is which.")
        boards = whole(boards, "Boards", 1)
        with self.tx():
            if self.rows("SELECT 1 FROM project WHERE name=? COLLATE NOCASE AND version=? COLLATE NOCASE", name, version):
                raise Problem(f"{name} {version} is already here. Use another version name, or delete the old one first.".replace("  ", " "))
            pid = self.db.execute("INSERT INTO project(name,version,status,boards,source,created) VALUES(?,?,?,?,?,?)",
                                  (name, version, status, boards, source, now())).lastrowid
            fresh = 0
            for l in lines:
                part_id, new = self._part_for(l)
                fresh += new
                self.db.execute("INSERT INTO line(project_id,part_id,refs,name,qty,note,skip) VALUES(?,?,?,?,?,?,?)",
                                (pid, part_id, l.get("refs", ""), l["name"], l["qty"], l.get("note", ""), int(bool(l.get("skip")))))
            return {"project_id": pid, "lines": len(lines), "new_parts": fresh}

    def import_stock(self, lines, source=""):
        if not lines:
            raise Problem("No part lines were found in this file. Check which column is which.")
        with self.tx():
            fresh = 0
            for l in lines:
                part_id, new = self._part_for(l)
                fresh += new
                if l.get("counted", True):
                    self._put(part_id, int(l["qty"]), "Added", f"From {source}" if source else "", {})
                elif l.get("level") and not self.one("part", part_id, "part")["counted"]:
                    self.stock(part_id, l["level"], note=f"From {source}" if source else "")
                if l.get("note"):
                    self.db.execute("UPDATE part SET notes=? WHERE id=? AND notes=''", (l["note"], part_id))
                if l.get("place") and not self.one("part", part_id, "part")["place_id"]:
                    pid, slot = self._place_from_list(l["place"], l.get("drawer", ""), lines)
                    self.db.execute("UPDATE part SET place_id=?,slot=? WHERE id=?", (pid, slot, part_id))
            return {"lines": len(lines), "new_parts": fresh}

    def _place_from_list(self, name, drawer, lines):
        """Find or make the place a stock sheet names. Drawers such as B3 make a cabinet big enough for all of them."""
        drawer = drawer.strip().upper()
        pid, slot, label = self.find_place(f"{name} {drawer}".strip())
        if pid:
            return pid, slot
        grid = [m for m in (re.fullmatch(r"([A-Z])(\d{1,2})", l.get("drawer", "").strip().upper()) for l in lines
                            if l.get("place", "").lower() == name.lower()) if m and 1 <= int(m[2]) <= 40]
        known = self.rows("SELECT * FROM place WHERE name=?", name)
        if re.fullmatch(r"[A-Z]\d{1,2}", drawer) and grid:
            rows, cols = max(ord(m[1]) - 64 for m in grid), max(int(m[2]) for m in grid)
            if not known:
                self.add_place(name, "cabinet", rows, cols)
            elif known[0]["kind"] == "cabinet":
                self.edit_place(known[0]["id"], rows=max(rows, known[0]["rows"]), cols=max(cols, known[0]["cols"]))
            pid, slot, label = self.find_place(f"{name} {drawer}")
            if pid:
                return pid, slot
        return self.add_place(label), ""

    def edit_project(self, id, **f):
        with self.tx():
            self.one("project", id, "project")
            ok = {k: str(v or "").strip() for k, v in f.items() if k in ("name", "version", "notes", "status")}
            if ok.get("name") == "":
                raise Problem("Give the project a name.")
            if ok.get("status") not in (None, "current", "old"):
                raise Problem("Unknown status.")
            if ok:
                self.db.execute(f"UPDATE project SET {','.join(k + '=?' for k in ok)} WHERE id=?", (*ok.values(), id))

    def delete_project(self, id):
        with self.tx():
            self.one("project", id, "project")
            self.db.execute("DELETE FROM project WHERE id=?", (id,))

    def edit_line(self, id, part_id=None, skip=None):
        with self.tx():
            self.one("line", id, "line")
            if part_id is not None:
                self.one("part", part_id, "part")
                self.db.execute("UPDATE line SET part_id=? WHERE id=?", (part_id, id))
            if skip is not None:
                self.db.execute("UPDATE line SET skip=? WHERE id=?", (int(bool(skip)), id))

    def needs(self, project_id, boards):
        """{part id: pieces} for this many boards. Lines sharing a part add up."""
        p = self.one("project", project_id, "project")
        total = {}
        for l in self.rows("SELECT part_id, SUM(qty) q FROM line WHERE project_id=? AND skip=0 GROUP BY part_id", project_id):
            total[l["part_id"]] = math.ceil(round(l["q"] * boards / p["boards"], 6))
        return total

    def can_build(self, project_id):
        """How many boards the shelf is enough for. None means every part is marked Plenty."""
        p = self.one("project", project_id, "project")
        best, plenty = None, False
        for l in self.rows("SELECT l.part_id, SUM(l.qty) q, p.qty have, p.level FROM line l JOIN part p ON p.id=l.part_id "
                           "WHERE project_id=? AND skip=0 GROUP BY l.part_id", project_id):
            if l["level"] == "plenty":
                plenty = True
            elif l["q"] > 0:
                n = math.floor(round(l["have"] * p["boards"] / l["q"], 6))
                best = n if best is None else min(best, n)
        return None if best is None and plenty else best or 0

    def plan(self, id, boards):
        with self.tx():
            self.one("project", id, "project")
            self.db.execute("UPDATE project SET plan=? WHERE id=?", (whole(boards, "Boards"), id))

    def build(self, id, boards, short_ok=False):
        """Take the parts for this many boards off the shelf."""
        boards = whole(boards, "Boards", 1)
        with self.tx():
            p = self.one("project", id, "project")
            need = self.needs(id, boards)
            parts = {q["id"]: q for q in self.rows("SELECT * FROM part")}
            plenty = {i for i in need if parts[i]["level"] == "plenty"}
            short = [parts[i] for i, n in need.items() if parts[i]["qty"] < n and i not in plenty]
            if short and not short_ok:
                names = ", ".join(s["name"] for s in short[:3]) + (f" and {len(short) - 3} more" if len(short) > 3 else "")
                raise Problem(f"Not enough of {names}.")
            take = {i: min(n, parts[i]["qty"]) for i, n in need.items()}
            if not any(take.values()) and not plenty:
                raise Problem("None of these parts are on the shelf.")
            title = f"{p['name']} {p['version']}".strip()
            b = self.db.execute("INSERT INTO build(project_id,title,boards,at) VALUES(?,?,?,?)", (id, title, boards, now())).lastrowid
            for i, n in take.items():
                if n:
                    self._move(i, -n, "Built", f"{boards} x {title}", build_id=b)
                elif i in plenty:
                    self._move(i, 0, "Built", f"{boards} x {title}", build_id=b, spots={})
            self.db.execute("UPDATE project SET plan=MAX(0, plan-?) WHERE id=?", (boards, id))
            return b

    # ---- buying --------------------------------------------------------
    def buy_list(self):
        need, why = {}, {}
        for p in self.rows("SELECT * FROM project WHERE plan>0"):
            for i, n in self.needs(p["id"], p["plan"]).items():
                need[i] = need.get(i, 0) + n
                why.setdefault(i, []).append(f"{p['plan']} x {p['name']} {p['version']}".strip())
        out = []
        for p in self.rows("SELECT id,qty,counted,level,min_qty,extra FROM part"):
            short = 0 if p["level"] == "plenty" else max(p["level"] == "few", need.get(p["id"], 0) + p["min_qty"] - p["qty"])
            if short or p["extra"]:
                reasons = list(why.get(p["id"], [])) if short else []
                if p["level"] == "few":
                    reasons.append("only a few left")
                if short and p["min_qty"]:
                    reasons.append(f"keep at least {p['min_qty']}")
                if p["extra"]:
                    reasons.append(f"{p['extra']} added by hand")
                out.append({"part_id": p["id"], "qty": short + p["extra"], "short": short, "extra": p["extra"], "why": reasons,
                            "uncounted": not p["counted"] and not p["level"]})
        return out

    def set_extra(self, id, qty):
        with self.tx():
            self.one("part", id, "part")
            self.db.execute("UPDATE part SET extra=? WHERE id=?", (whole(qty, "The amount"), id))

    def receive(self, id, qty):
        """Bought parts arrived: onto the shelf and off the buy list."""
        qty = whole(qty, "The amount", 1)
        with self.tx():
            line = next((b for b in self.buy_list() if b["part_id"] == id), {"short": 0, "extra": 0})
            left = max(0, line["extra"] - max(0, qty - line["short"]))
            m = self._put(id, qty, "Bought", spots={})
            self.db.execute("UPDATE part SET extra=? WHERE id=?", (left, id))
            return m

    # ---- reading -------------------------------------------------------
    def state(self):
        with self.lock:
            parts = self.rows("SELECT * FROM part ORDER BY category, kind IS NULL, num, name COLLATE NOCASE")
            uses = {}
            for r in self.rows("SELECT DISTINCT part_id, project_id FROM line"):
                uses.setdefault(r["part_id"], []).append(r["project_id"])
            spots = {}
            for r in self.rows("SELECT * FROM spot ORDER BY id"):
                spots.setdefault(r.pop("part_id"), []).append(r)
            for p in parts:
                p["spots"] = spots.get(p["id"], [])
                p["uses"] = uses.get(p["id"], [])
                p["specs"], p["base"] = json.loads(p["specs"]), self.base(p["category"])
                p["label"] = V.format_value(p["kind"], p["num"]) if p["kind"] else ""
                p["code"] = V.code3(p["kind"], p["num"]) if p["kind"] else ""
                p["words"] = " ".join(V.value_words(p["kind"], p["num"])) if p["kind"] else ""
            lines = {}
            for l in self.rows("SELECT * FROM line ORDER BY id"):
                lines.setdefault(l["project_id"], []).append(l)
            projects = self.rows("SELECT * FROM project ORDER BY name COLLATE NOCASE, status, id")
            for p in projects:
                p["lines"] = lines.get(p["id"], [])
                p["can_build"] = self.can_build(p["id"])
            return {"parts": parts, "places": self.places(),
                    "projects": projects, "buy": self.buy_list(), "kinds": list(self.kinds.values()), "free_colours": self.free_colours(), "bases": K.BASES, "settings": self.settings()}

    def history(self, part_id=None, limit=300):
        with self.lock:
            where = "WHERE m.part_id=?" if part_id else ""
            args = [part_id] if part_id else []
            return self.rows(f"SELECT m.*, p.name part, b.title build, b.boards, b.undone build_undone FROM move m "
                             f"JOIN part p ON p.id=m.part_id LEFT JOIN build b ON b.id=m.build_id {where} "
                             f"ORDER BY m.id DESC LIMIT {int(limit)}", *args)

    def csv_parts(self):
        with self.lock:
            places = {p["id"]: p["name"] for p in self.rows("SELECT * FROM place")}
            more = {}
            for r in self.rows("SELECT * FROM spot ORDER BY id"):
                more.setdefault(r["part_id"], []).append(f"{places[r['place_id']]} {r['slot']}".strip() + f": {r['qty']}")
            head = ["Name", "Category", "Value", "Package", "Part number", "Brand", "LCSC", "Qty", "Counted", "Place", "Drawer", "Other places",
                    "Keep at least", "Price each", "Price includes tax", "Supplier", "Shop part number", "Link", "Datasheet", "Footprint", "Symbol",
                    "Tags", "Details", "Notes"]
            rows = [[p["name"], p["category"], V.format_value(p["kind"], p["num"]) if p["kind"] else p["value"], p["package"], p["mpn"],
                     p["brand"], p["lcsc"], p["qty"], p["level"] or ("yes" if p["counted"] else "no"), places.get(p["place_id"], ""), p["slot"], "; ".join(more.get(p["id"], [])),
                     p["min_qty"], p["price"], {1: "yes", 0: "no"}.get(p["price_taxed"], ""), p["supplier"], p["sku"], p["url"], p["datasheet"],
                     p["footprint"], p["symbol"], p["tags"], "; ".join(f"{k}: {v}" for k, v in json.loads(p["specs"]).items()), p["notes"]]
                    for p in self.rows("SELECT * FROM part ORDER BY category, name")]
            return _csv(head, rows)

    def csv_buy(self):
        with self.lock:
            parts = {p["id"]: p for p in self.rows("SELECT * FROM part")}
            rows = []
            for b in self.buy_list():
                p = parts[b["part_id"]]
                rows.append([p["supplier"], p["name"], p["mpn"], p["sku"], p["lcsc"], p["package"], b["qty"], p["price"], p["url"], "; ".join(b["why"])])
            return _csv(["Supplier", "Part", "Part number", "Shop part number", "LCSC", "Package", "Qty", "Price each", "Link", "For"], sorted(rows, key=lambda r: (r[0], r[1])))

    def backup(self, folder, keep=30, always=False):
        """One copy a day. Returns the file made, or None if today's is already there."""
        os.makedirs(folder, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S" if always else "%Y-%m-%d")
        path = os.path.join(folder, f"parts-{stamp}.db")
        if os.path.exists(path):
            return None
        with self.lock:
            out = sqlite3.connect(path)
            self.db.backup(out)
            out.close()
        for old in sorted(glob.glob(os.path.join(folder, "parts-????-??-??.db")))[:-keep]:
            os.remove(old)
        return path


def _csv(head, rows):
    def safe(c):  # a cell starting with = would run as a formula in Excel
        s = "" if c is None else str(c)
        return "'" + s if s[:1] in ("=", "+", "@", "\t") or (s[:1] == "-" and not re.fullmatch(r"-?[\d.]+", s)) else s

    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(head)
    w.writerows([[safe(c) for c in r] for r in rows])
    return "\ufeff" + f.getvalue()


class _Tx:
    """Lock plus one transaction; nested use joins the outer one."""

    def __init__(self, store):
        self.s = store

    def __enter__(self):
        self.s.lock.acquire()
        self.outer = not self.s.db.in_transaction
        if self.outer:
            self.s.db.execute("BEGIN")

    def __exit__(self, kind, *_):
        try:
            if self.outer:
                if kind:
                    self.s.db.rollback()
                    self.s._load_kinds()  # names and colours may have changed before it went wrong
                else:
                    self.s.db.commit()
        finally:
            self.s.lock.release()
