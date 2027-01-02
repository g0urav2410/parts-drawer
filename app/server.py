"""Parts Drawer: serves the screen and the KiCad library to this computer, and to paired phones when switched on."""
import argparse
import base64
import contextlib
import hmac
import http.cookies
import ipaddress
import json
import os
import re
import secrets
import socket
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import kicad
import lights
import lists
import sync
from store import Problem, Store

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
PORT = 8137
VERSION = "1.4.0"
KICAD_TOKEN = "parts-drawer"
# What a paired phone may do. Settings, files on this computer, deleting and joining stay at the computer.
PHONE_MAY = {"state", "history", "stock", "count_up", "split", "drop_spot", "undo", "quick_preview", "quick_add", "edit_part", "add_place", "receive",
             "set_extra", "plan", "build", "edit_line", "footprint", "search_library", "light", "light_drawer", "lights_off"}
MAX_BODY = 40 * 1024 * 1024
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml", ".pdf": "application/pdf",
         ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".csv": "text/csv", ".kicad_httplib": "application/json"}


def home_address():
    """This computer's address on the home network, or '' when there is none. Nothing is sent to find it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.168.255.255", 9))
            found = s.getsockname()[0]
        except OSError:
            return ""
    return found if ipaddress.ip_address(found).is_private and not found.startswith("127.") else ""


class App:
    phone_bind = "0.0.0.0"
    phone_server = None
    window = None  # set when it runs as an app with a window of its own
    phone_poll = 0.5
    live = False  # True while it is answering; tests look at the cloud folder step by step instead

    def __init__(self, data, port=PORT, use_kicad=True, demo=False):
        self.data, self.port, self.use_kicad, self.demo = data, port, use_kicad, demo
        self.lights = lights.Lights()
        self.files = os.path.join(data, "files")
        self.backups = os.path.join(data, "backups")
        os.makedirs(self.files, exist_ok=True)
        self.store = Store(os.path.join(data, "parts.db"))
        if self.store.upgraded_from == 1:  # version 1 always looked beside its own folder
            self.store.save_settings(kicad_projects=os.path.dirname(os.path.dirname(HERE)))
        self.connect_kicad()
        self.sync = sync.Sync(self)
        self.store.backup(self.backups)

    def connect_kicad(self):
        """(Re)read the KiCad folders named in Settings, or the ones found on this computer."""
        s = self.store.settings()
        share = kicad.find_share(s["kicad_share"]) if self.use_kicad else None
        self.kicad = kicad.KiCad(share, s["kicad_projects"] or None, os.path.join(self.data, "kicad-symbols.json"))
        self.store.kicad = self.kicad

    def start_kicad(self):
        self.kicad.load_in_background(lambda: self.sync.quietly(self.store.suggest_missing))

    def inventory_changed(self):
        """Another computer's inventory was taken over."""
        if self.kicad.ready:
            self.sync.quietly(self.store.suggest_missing)

    # ---- actions the screen can call: POST /api/<name> -----------------
    def do_state(self):
        s = self.store.state()
        s["kicad"] = {"found": bool(self.kicad.share), "ready": self.kicad.ready, "footprints": len(self.kicad.footprints),
                      "file": os.path.join(self.data, "Parts Drawer.kicad_httplib")}
        s["stamp"] = self.sync.stamp
        s["data_folder"], s["demo"], s["version"], s["phone"], s["window"] = self.data, self.demo, VERSION, False, bool(self.window)
        return s

    def phone_state(self):
        """The same, without anything about the computer itself."""
        s = self.do_state()
        s["phone"], s["window"], s["data_folder"], s["kicad"]["file"] = True, False, "", ""
        s["settings"] = {k: v for k, v in s["settings"].items() if not k.startswith("kicad_")}
        for p in s["places"]:
            p["lights"] = bool(p["lights"])
        return s

    # ---- phones ----------------------------------------------------------
    # The computer's own door (127.0.0.1) never changes. Phones get a second door on the next port,
    # open only while switched on, and only to a phone that holds the key.
    def open_phone_door(self):
        if self.phone_server or self.store.private("phone_on") != "yes":
            return
        try:
            self.phone_server = Server((self.phone_bind, self.port + 1), handler(self, phone=True))
        except OSError:
            raise Problem(f"Phone access needs port {self.port + 1}, and another program is using it.")
        threading.Thread(target=self.phone_server.serve_forever, args=(self.phone_poll,), daemon=True).start()

    def close_phone_door(self):
        if self.phone_server:
            self.phone_server.shutdown()
            self.phone_server.server_close()
            self.phone_server = None

    def do_phone(self, on=None, new_key=False):
        """Read, or change, whether phones on the home network may connect."""
        if on is not None:
            self.store.private("phone_on", "yes" if on else "no")
        if new_key or (on and not self.store.private("phone_key")):
            self.store.private("phone_key", secrets.token_urlsafe(24))
        if on is False:
            self.close_phone_door()
        elif on:
            try:
                self.open_phone_door()
            except Problem:
                self.store.private("phone_on", "no")
                raise
        where = home_address()
        if not self.phone_server:
            return {"on": False}
        return {"on": True, "address": f"http://{where}:{self.port + 1}" if where else "", "key": self.store.private("phone_key")}

    # ---- the same inventory on several computers ---------------------------
    # These exchange the inventory, so they must not count as a request that is using it. See handler().
    def do_sync_state(self):
        return self.sync.tell()

    def do_sync_find(self):
        """Cloud folders on this computer, and whether the live inventory is inside one, where it can be damaged."""
        found = sync.find()
        return {"found": found, "pick": bool(self.window), "inside": next((f["name"] for f in found if sync.inside(self.data, f["path"])), "")}

    def do_sync_on(self, folder="", pick=False):
        if pick:
            if not self.window:
                raise Problem("Type the folder instead.")
            folder = self.window.pick_folder(os.path.expanduser("~"))
            if not folder:
                return None
        self.sync.turn_on(folder)
        return self.sync.tell()

    def do_sync_off(self):
        self.sync.turn_off()

    def do_sync_now(self):
        self.sync.round(final=True, wait=10)
        return self.sync.tell()

    def do_sync_choose(self, keep, key):
        if keep not in ("mine", "theirs"):
            raise Problem("Choose one of the two.")
        self.sync.choose(keep, key)
        return self.sync.tell()

    # ---- lights in the drawers -------------------------------------------
    def do_light(self, ids, stay=False):
        """Light the drawers of these parts, each in its own colour. stay: until told otherwise, for working through a list."""
        s = self.store.state()
        wanted, shown, later, dark = lights.plan({p["id"]: p for p in s["parts"]}, {p["id"]: p for p in s["places"]}, ids)
        if wanted:
            self.lights.show(wanted, 900 if stay else int(s["settings"]["light_seconds"]))
        return {"shown": shown, "later": later, "dark": dark}

    def _place(self, id):
        place = next((p for p in self.store.places() if p["id"] == id), None)
        if not place:
            raise Problem("That place no longer exists. Refresh the page.")
        return place

    def do_light_drawer(self, id, slot=""):
        place = self._place(id)
        leds = lights.numbers(place["lights"], place, slot) if place["lights"] else []
        if not leds:
            raise Problem("This place has no light yet.")
        self.lights.show({place["lights"]["host"]: dict.fromkeys(leds, lights.COLOURS[0][1])}, int(self.store.settings()["light_seconds"]))

    def do_lights_off(self):
        self.lights.off()

    def do_find_lights(self):
        return lights.find()

    def _lights_for(self, place, config):
        """Fill in what can be worked out from the controller, and check that the strip is long enough."""
        config = lights.clean(config, place)
        found = self.lights.before.get(config["host"]) or lights.look(config["host"])
        if config["row"] is None:
            rows, cols = (place["rows"], place["cols"]) if place["kind"] == "cabinet" else (1, 1)
            alone = not any(p["lights"] and p["lights"]["host"] == config["host"] for p in self.store.places() if p["id"] != place["id"])
            fits, rest = divmod(found["count"], rows)
            whole_strip = place["kind"] == "cabinet" and alone and config["first"] == 1 and not config["between"]
            config["row"] = fits if whole_strip and not rest and fits >= cols else cols
        if lights.used(config, place) > found["count"]:
            raise Problem(f"{place['name']} needs {lights.used(config, place)} lights, but {found['name']} has {found['count']}. "
                          "Set the strip's length in WLED, or change the numbers under More.")
        return config, found

    def do_try_lights(self, id, config, slot=""):
        """Light one drawer with settings that are not saved yet."""
        place = self._place(id)
        config, found = self._lights_for(place, config)
        self.lights.show({config["host"]: dict.fromkeys(lights.numbers(config, place, slot), lights.COLOURS[0][1])}, 15)
        return {"name": found["name"], "count": found["count"], "row": config["row"]}

    def do_save_lights(self, id, config=None):
        self.lights.off()
        self.store.set_lights(id, self._lights_for(self._place(id), config)[0] if config else None)

    # ---- only when it runs as an app -------------------------------------
    def do_show_window(self):
        """A second start brings the first window forward instead of opening another."""
        if self.window:
            self.window.show()
        return bool(self.window)

    def do_open_folder(self):
        if not self.window:
            raise Problem("Open the folder yourself: " + self.data)
        self.window.open_folder(self.data)

    def do_change_folder(self):
        """Pick another inventory folder. The app then starts again with it. True when one was picked."""
        if not self.window or self.demo:
            raise Problem("Start the program with --data and the folder you want.")
        return self.window.change_folder(self.data)

    def do_save_settings(self, **f):
        for k, what in (("kicad_share", "footprints"), ("kicad_projects", "")):
            if k not in f:
                continue
            f[k] = os.path.expanduser(str(f[k] or "").strip().strip('"'))
            if f[k] and not os.path.isdir(f[k]):
                raise Problem(f"This folder was not found: {f[k]}")
            if f[k] and what and not kicad.find_share(f[k]):
                raise Problem("That folder has no KiCad libraries. Pick the one that holds 'footprints' and 'symbols'.")
        before = self.store.settings()
        self.store.save_settings(**f)
        if any(before[k] != self.store.settings()[k] for k in ("kicad_share", "kicad_projects")):
            self.connect_kicad()
            self.start_kicad()

    def do_save_kind(self, **f):
        return self.store.save_kind(**f)

    def do_delete_kind(self, name):
        return self.store.delete_kind(name)

    def do_history(self, part_id=None):
        return self.store.history(part_id)

    def do_quick_preview(self, text):
        return self.store.quick_preview(text)

    def do_quick_add(self, text, into=None, colour=""):
        return self.store.quick_add(text, into, colour)

    def do_add_part(self, **f):
        return self.store.add_part(**f)

    def do_edit_part(self, id, fields):
        return self.store.edit_part(id, **fields)

    def do_stock(self, id, mode, qty=0, note="", spot=None):
        return self.store.stock(id, mode, qty, note, spot)

    def do_count_up(self, **f):
        return self.store.count_up(**f)

    def do_split(self, **f):
        return self.store.split(**f)

    def do_drop_spot(self, id):
        return self.store.drop_spot(id)

    def do_undo(self, move_id=None, build_id=None):
        return self.store.undo(move_id, build_id)

    def do_delete_part(self, id):
        return self.store.delete_part(id)

    def do_merge(self, id, into):
        return self.store.merge(id, into)

    def do_add_place(self, **f):
        return self.store.add_place(**f)

    def do_edit_place(self, id, **f):
        return self.store.edit_place(id, **f)

    def do_delete_place(self, id):
        return self.store.delete_place(id)

    def do_edit_project(self, id, fields):
        return self.store.edit_project(id, **fields)

    def do_delete_project(self, id):
        return self.store.delete_project(id)

    def do_edit_line(self, id, **f):
        return self.store.edit_line(id, **f)

    def do_plan(self, id, boards):
        return self.store.plan(id, boards)

    def do_build(self, id, boards, short_ok=False):
        return self.store.build(id, boards, short_ok)

    def do_set_extra(self, id, qty):
        return self.store.set_extra(id, qty)

    def do_receive(self, id, qty):
        return self.store.receive(id, qty)

    def do_backup(self):
        return self.store.backup(self.backups, always=True)

    def do_search_library(self, what, text):
        if what not in ("footprint", "symbol"):
            raise Problem("Search footprints or symbols.")
        return {"ready": self.kicad.ready, "found": self.kicad.search(what, text)}

    def do_footprint(self, key):
        return self.kicad.drawing(key)

    def do_read_list(self, name, data, sheet=0, header=None, columns=None, boards=None):
        """Look inside a file without saving anything."""
        try:
            sheets = lists.read_file(name, base64.b64decode(data))
        except ValueError as e:
            raise Problem(str(e))
        if not 0 <= sheet < len(sheets):
            raise Problem("That sheet is not in the file.")
        rows = sheets[sheet][1]
        if not any(any(r) for r in rows):
            raise Problem("This sheet is empty.")
        g = lists.guess(rows)
        header = g["header"] if header is None else max(0, min(int(header), len(rows) - 1))
        columns = g["columns"] if columns is None else {k: int(v) for k, v in columns.items() if k in lists.FIELDS and v is not None}
        lines, skipped = lists.to_lines(rows, header, columns)
        money, mine = lists.price_currency(rows, header, columns), self.store.settings()["currency"]
        other = money if mine and not lists.same_currency(money, mine) else ""
        for line in lines:
            line["category"] = self.store.kind_for(f"{line['name']} {line['value']}", line["category"], line["given_category"])
            line["base"] = self.store.base(line["category"])
            if other:  # a price in another currency would be wrong without saying so
                line["price"] = line["price_taxed"] = None
        return {"shop": lists.shop_of(rows, header), "other_currency": other, "sheets": [s[0] for s in sheets], "sheet": sheet, "header": header, "columns": columns, "heads": rows[header],
                "boards": boards or lists.guess_boards(name, rows, columns, header), "lines": lines, "skipped": skipped}

    def do_import_list(self, target, name, data, sheet=0, header=None, columns=None, boards=1, project="", version=""):
        got = self.do_read_list(name, data, sheet, header, columns)
        if target == "stock":
            return self.store.import_stock(got["lines"], name)
        return self.store.import_project(project, got["lines"], version.strip(), boards, "current", name)

    def attach(self, part_id, kind, body):
        """Keep a datasheet PDF or a photo beside the database."""
        part = self.store.one("part", part_id, "part")
        if kind == "datasheet":
            if not body[:1024].lstrip().startswith(b"%PDF"):
                raise Problem("A datasheet must be a PDF file.")
            ext, col = ".pdf", "datasheet_file"
        else:
            ext = (".jpg" if body[:3] == b"\xff\xd8\xff" else ".png" if body[:8] == b"\x89PNG\r\n\x1a\n"
                   else ".webp" if body[:4] == b"RIFF" and body[8:12] == b"WEBP" else None)
            if not ext:
                raise Problem("A photo must be a JPG, PNG or WebP picture.")
            col = "photo"
        stem = re.sub(r"[^A-Za-z0-9.-]+", "-", part["mpn"] or part["name"]).strip("-.")[:50] or "part"
        name = f"{part_id}-{stem}-{kind}{ext}"
        with open(os.path.join(self.files, name), "wb") as f:
            f.write(body)
        with self.store.tx():
            self.store.db.execute(f"UPDATE part SET {col}=? WHERE id=?", (name, part_id))
            self.sync.attached(name)
        return name

    def do_detach(self, id, kind):
        """The part lets go of the file; the file itself stays in the data folder."""
        col = {"datasheet": "datasheet_file", "photo": "photo"}.get(kind)
        if not col:
            raise Problem("Unknown file.")
        with self.store.tx():
            self.store.db.execute(f"UPDATE part SET {col}='' WHERE id=?", (id,))

    # ---- KiCad library: GET /kicad/v1/... ------------------------------
    def write_httplib(self):
        path = os.path.join(self.data, "Parts Drawer.kicad_httplib")
        body = {"meta": {"version": 1.0}, "name": "Parts Drawer", "description": "Parts on my shelf",
                "source": {"type": "REST_API", "api_version": "v1", "root_url": f"http://127.0.0.1:{self.port}/kicad",
                           "token": KICAD_TOKEN, "timeout_parts_seconds": 10, "timeout_categories_seconds": 60}}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(body, f, indent=2)

    def kicad_get(self, path):
        parts = [p for p in self.store.state()["parts"] if p["symbol"]]
        if path in ("", "/"):
            return {"categories": "", "parts": ""}
        if path == "/categories.json":
            used = {p["category"] for p in parts}
            return [{"id": c, "name": c} for c in self.store.kinds if c in used]
        m = re.fullmatch(r"/parts/category/(.+)\.json", path)
        if m:
            return [self._kicad_part(p) for p in parts if p["category"] == m[1]]
        m = re.fullmatch(r"/parts/(\d+)\.json", path)
        if m:
            return next((self._kicad_part(p) for p in parts if p["id"] == int(m[1])), None)
        return None

    def _kicad_part(self, p):
        ref = self.store.kinds[p["category"]]["ref"] or "U"
        sheet = f"http://localhost:{self.port}/files/{urllib.parse.quote(p['datasheet_file'])}" if p["datasheet_file"] else p["datasheet"]
        stock = f"{p['qty']} on the shelf" if p["counted"] else {"plenty": "plenty on the shelf", "few": "only a few left"}.get(p["level"], "not counted")
        about = ", ".join(x for x in (p["name"], p["package"], p["mpn"], stock) if x)

        def hidden(v):
            return {"value": str(v), "visible": "False"}
        fields = {"footprint": hidden(p["footprint"]), "datasheet": hidden(sheet),
                  "value": {"value": p["label"] or p["mpn"] or p["name"], "visible": "True"},
                  "reference": {"value": ref, "visible": "True"}, "description": hidden(about), "keywords": hidden(p["words"])}
        for label, key in (("MPN", "mpn"), ("LCSC", "lcsc"), ("Manufacturer", "brand"), ("Supplier", "supplier"), ("Supplier part", "sku")):
            if p[key]:
                fields[label] = hidden(p[key])
        for label, text in p["specs"].items():
            fields.setdefault(label, hidden(text))
        return {"id": str(p["id"]), "name": f"{p['name']} {p['package']}".strip() if p["package"] not in p["name"] else p["name"],
                "description": about, "keywords": p["words"], "symbolIdStr": p["symbol"],
                "exclude_from_bom": "False", "exclude_from_board": "False", "exclude_from_sim": "False", "fields": fields}


def handler(app, phone=False):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60 if phone else None
        server_version = "PartsDrawer"

        def log_message(self, *a):
            pass

        def send(self, code, body, kind="application/json", extra=None):
            if not isinstance(body, bytes):
                body = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text/") or "json" in kind else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-cache")
            if kind == "text/html":
                self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            """Other websites open in the browser must not be able to reach this program."""
            if phone:
                return self.near()
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host in ("localhost", "127.0.0.1"):
                return True
            self.close_connection = True
            self.send(403, {"error": "Open this at http://localhost:%d" % app.port})
            return False

        def near(self):
            """The phone door answers only to addresses inside a home network, never to the internet."""
            if ipaddress.ip_address(self.client_address[0]).is_private:
                return True
            self.close_connection = True
            self.send(403, {"error": "Not allowed"})
            return False

        def paired(self):
            try:
                sent = http.cookies.SimpleCookie(self.headers.get("Cookie") or "")
                key = sent["parts_drawer"].value if "parts_drawer" in sent else ""
            except http.cookies.CookieError:
                key = ""
            return self.right_key(key)

        @staticmethod
        def right_key(key):
            mine = app.store.private("phone_key")
            return bool(mine) and hmac.compare_digest(str(key).encode(), mine.encode())

        def do_GET(self):
            if not self.local():
                return
            path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            try:
                with app.sync.request():
                    self.answer(path)
            except Exception as e:
                self.oops(e)

        def answer(self, path):
            if phone:  # the empty screen for anyone near, the inventory only for a paired phone
                if path.startswith("/files/"):
                    return self.file(app.files, path[7:]) if self.paired() else self.send(401, {"error": "Not paired"})
                if path.startswith(("/kicad", "/export")):
                    return self.send(404, {"error": "Not found"})
            if path.startswith("/kicad/v1"):
                if self.headers.get("Authorization") != f"Token {KICAD_TOKEN}":
                    return self.send(401, {"error": "Wrong token"})
                got = app.kicad_get(path[len("/kicad/v1"):])
                return self.send(200, got) if got is not None else self.send(404, {"error": "Not found"})
            if path == "/ping":
                return self.send(200, {"program": "Parts Drawer", "window": bool(app.window)})
            if path == "/export/parts.csv":
                return self.send(200, app.store.csv_parts(), "text/csv", {"Content-Disposition": "attachment; filename=parts.csv"})
            if path == "/export/buy-list.csv":
                return self.send(200, app.store.csv_buy(), "text/csv", {"Content-Disposition": "attachment; filename=buy-list.csv"})
            if path.startswith("/files/"):
                return self.file(app.files, path[7:])
            return self.file(WEB, "index.html" if path == "/" else path[1:])

        def file(self, folder, name):
            full = os.path.join(folder, name)
            kind = TYPES.get(os.path.splitext(name)[1].lower())
            if name != os.path.basename(name) or not kind or not os.path.isfile(full):
                return self.send(404, {"error": "Not found"})
            with open(full, "rb") as f:
                self.send(200, f.read(), kind)

        def do_POST(self):
            if not self.local():
                return
            size = int(self.headers.get("Content-Length") or 0)
            if phone and urllib.parse.urlsplit(self.path).path != "/pair" and not self.paired():
                self.close_connection = True
                return self.send(401, {"error": "This phone is not connected. On the computer, open Settings and scan the code again."})
            if phone and self.path == "/pair" and size > 1000:
                size = MAX_BODY + 1
            # The custom header cannot be sent by another website without permission.
            if self.headers.get("X-Parts-Drawer") != "1" or size > MAX_BODY:
                self.close_connection = True
                return self.send(413 if size > MAX_BODY else 403, {"error": "That file is over 40 MB." if size > MAX_BODY else "Not allowed"})
            body = self.rfile.read(size)
            url = urllib.parse.urlsplit(self.path)
            try:
                if phone and url.path == "/pair":
                    if not self.right_key(json.loads(body)["key"]):
                        return self.send(401, {"error": "This code is no longer valid. On the computer, open Settings and scan the new one."})
                    year = 365 * 24 * 3600
                    return self.send(200, {"ok": True}, extra={"Set-Cookie": f"parts_drawer={app.store.private('phone_key')}; HttpOnly; SameSite=Strict; Path=/; Max-Age={year}"})
                if phone and url.path != "/attach":
                    name = url.path[5:]
                    if not url.path.startswith("/api/") or name not in PHONE_MAY:
                        return self.send(403, {"error": "Do this on the computer. It cannot be done from a phone."})
                    if name == "state":
                        with app.sync.request():
                            return self.send(200, {"ok": app.phone_state()})
                stamp = self.headers.get("X-Inventory")
                if url.path == "/attach":
                    q = dict(urllib.parse.parse_qsl(url.query))
                    with app.sync.request(stamp):
                        return self.send(200, {"ok": app.attach(int(q["id"]), q["kind"], body)})
                action = getattr(app, "do_" + url.path[5:], None) if re.fullmatch(r"/api/[a-z_]+", url.path) else None
                if not action:
                    return self.send(404, {"error": "Not found"})
                given = json.loads(body) if body else {}
                apart = url.path.startswith("/api/sync_")
                with contextlib.nullcontext() if apart else app.sync.request(None if url.path == "/api/state" else stamp):
                    got = action(**given)
                self.send(200, {"ok": got})
            except sync.Stale:
                self.send(409, {"error": "Your inventory was just updated from another computer. Look again, then repeat what you did."})
            except Problem as e:
                self.send(400, {"error": str(e)})
            except (TypeError, KeyError, ValueError) as e:
                print("Bad request:", url.path, repr(e))
                self.send(400, {"error": "The program did not understand that. Refresh the page and try again."})
            except Exception as e:
                self.oops(e)

        def oops(self, e):
            if isinstance(e, (ConnectionError, TimeoutError)):
                return
            import traceback
            traceback.print_exc()
            self.send(500, {"error": "Something went wrong inside the program. Nothing was saved. Try again, and if it stays, tell us on GitHub."})
    return H


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows, reuse would let two copies share one port


def main():
    root = os.path.dirname(HERE)
    ap = argparse.ArgumentParser(description="Parts Drawer")
    ap.add_argument("--data", default=os.path.join(root, "data"))
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    ap.add_argument("--demo", action="store_true", help="try it with made-up parts; nothing is kept")
    a = ap.parse_args()
    if a.demo:
        with tempfile.TemporaryDirectory(prefix="parts-drawer-demo-", ignore_cleanup_errors=True) as folder:
            return serve(a, folder)
    return serve(a, os.path.abspath(a.data))


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=3) as r:
            return json.load(r).get("program") == "Parts Drawer"
    except (OSError, ValueError):
        return False


class Busy(Exception):
    """The port is taken. .ours is True when it is Parts Drawer itself."""

    def __init__(self, port):
        self.ours = already_running(port)
        super().__init__("Parts Drawer is already running." if self.ours else
                         f"Another program is using port {port}. Start with a different one: --port {port + 1}")


def start(data, port, demo=False):
    """Open the inventory and get ready to answer. Returns (server, app); the caller runs and stops it."""
    try:
        server = Server(("127.0.0.1", port), BaseHTTPRequestHandler)
    except OSError:
        raise Busy(port)
    try:
        os.makedirs(data, exist_ok=True)
        app = App(data, port, demo=demo)
        if demo:
            import demo as made_up
            made_up.fill(app)
        app.write_httplib()
    except BaseException:
        server.server_close()
        raise
    app.live = True
    if app.sync.on:
        app.sync.begin()
    app.start_kicad()
    server.RequestHandlerClass = handler(app)
    try:
        app.open_phone_door()
    except Problem as e:
        print(e)
    return server, app


def stop(server, app):
    app.close_phone_door()
    app.sync.finish()  # before the port is free, so that a quick new start cannot send at the same time
    server.server_close()
    app.lights.off()
    with app.store.lock:
        app.store.db.close()


def serve(a, data):
    address = f"http://localhost:{a.port}"
    try:
        server, app = start(data, a.port, a.demo)
    except Busy as e:
        print(e)
        if e.ours and not a.no_browser:
            webbrowser.open(address)
        return 0 if e.ours else 1
    except Problem as e:
        print(e)
        return 1
    print(f"Parts Drawer is open at {address}\nKeep this window open while you use it. Close it to stop.")
    if not a.no_browser:
        threading.Timer(0.4, webbrowser.open, (address,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop(server, app)
    return 0


if __name__ == "__main__":
    sys.exit(main())
