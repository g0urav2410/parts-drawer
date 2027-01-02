"""Footprints and symbols from the KiCad already installed on this PC, plus your own project footprints."""
import glob
import json
import os
import re
import sys
import threading

import values as V

_METRIC = {"0201": "0603", "0402": "1005", "0603": "1608", "0805": "2012", "1206": "3216", "1210": "3225",
           "1812": "4532", "2010": "5025", "2512": "6332"}
_CHIP_LIB = {"Resistors": ("Resistor_SMD", "R"), "Capacitors": ("Capacitor_SMD", "C"), "Inductors": ("Inductor_SMD", "L"),
             "LEDs": ("LED_SMD", "LED"), "Diodes": ("Diode_SMD", "D"), "Fuses": ("Fuse", "Fuse")}
_SKIP_DIRS = {"node_modules", ".git", ".svn", "build", ".pio", ".venv", "venv", "__pycache__", "old", "older", "older-versions", "backup", "backups",
              "trash"}
_MAX_DEPTH = 8


def find_share(chosen=""):
    """The folder holding KiCad's 'footprints' and 'symbols'. A folder set by hand wins."""
    def good(d):
        return os.path.isdir(os.path.join(d, "footprints"))
    if chosen:
        return next((d for d in (chosen, os.path.join(chosen, "share", "kicad")) if good(d)), None)
    if sys.platform == "win32":
        roots = [os.path.join(os.environ.get(v, ""), *more, "KiCad") for v, more in
                 (("ProgramFiles", ()), ("LOCALAPPDATA", ("Programs",)))]
        found = [d for r in roots for d in glob.glob(os.path.join(r, "*", "share", "kicad"))]
    elif sys.platform == "darwin":
        found = ["/Applications/KiCad/KiCad.app/Contents/SharedSupport", os.path.expanduser("~/Applications/KiCad/KiCad.app/Contents/SharedSupport")]
    else:
        found = ["/usr/share/kicad", "/usr/local/share/kicad", "/var/lib/flatpak/app/org.kicad.KiCad/current/active/files/share/kicad",
                 os.path.expanduser("~/.local/share/flatpak/app/org.kicad.KiCad/current/active/files/share/kicad")]
    found = [d for d in found if good(d)]

    def ver(path):
        m = re.search(r"KiCad[\\/](\d+)\.(\d+)", path)
        return (int(m[1]), int(m[2])) if m else (0, 0)
    return max(found, key=ver, default=None)


class KiCad:
    def __init__(self, share=None, project_root=None, cache=None):
        self.share, self.project_root, self.cache = share, project_root, cache
        self.footprints = {}  # "Lib:Name" -> file
        self.own = set()      # those from your own projects
        self.by_name = {}     # "Name" -> ["Lib:Name"]
        self.symbols = []     # "Lib:Name"
        self._sym_keys = []
        self._fp_keys = []
        self.ready = False

    def load_in_background(self, then=None):
        def work():
            try:
                self.load()
                if then:
                    then()
            except Exception as e:  # the inventory must keep working without KiCad
                print("KiCad libraries were not read:", e)
        threading.Thread(target=work, daemon=True).start()

    def load(self):
        fps, own = {}, set()
        if self.share:
            for lib in os.scandir(os.path.join(self.share, "footprints")):
                if lib.name.endswith(".pretty"):
                    nick = lib.name[:-7]
                    for f in os.scandir(lib.path):
                        if f.name.endswith(".kicad_mod"):
                            fps[f"{nick}:{f.name[:-10]}"] = f.path
        if self.project_root and os.path.isdir(self.project_root):
            newest = {}
            for folder, dirs, files in os.walk(self.project_root):
                deep = os.path.relpath(folder, self.project_root).count(os.sep) >= _MAX_DEPTH
                dirs[:] = [] if deep else [d for d in dirs if d.lower() not in _SKIP_DIRS]
                if folder.endswith(".pretty"):
                    nick = os.path.basename(folder)[:-7]
                    for f in files:
                        if f.endswith(".kicad_mod"):
                            path = os.path.join(folder, f)
                            t = os.path.getmtime(path)
                            key = f"{nick}:{f[:-10]}"
                            if key not in newest or t > newest[key][0]:
                                newest[key] = (t, path)
            for key, (_, path) in newest.items():
                fps[key] = path
                own.add(key)
        self.symbols = self._load_symbols()
        self._sym_keys = sorted(((V.norm_mpn(s.split(":", 1)[1]), s) for s in self.symbols), key=lambda x: -len(x[0]))
        self.footprints, self.own = fps, own
        by_name = {}
        for key in sorted(fps, key=lambda k: (k in own, k)):
            by_name.setdefault(key.split(":", 1)[1].lower(), []).append(key)
        self.by_name = by_name
        self._fp_keys = sorted(((k, v[0]) for k, v in ((V.norm_mpn(n), v) for n, v in by_name.items()) if len(k) >= 8),
                               key=lambda x: -len(x[0]))
        self.ready = True

    def _load_symbols(self):
        if not self.share:
            return []
        files = sorted(glob.glob(os.path.join(self.share, "symbols", "*.kicad_sym")))
        stamp = f"{self.share}|{len(files)}|{sum(int(os.path.getmtime(f)) for f in files)}"
        if self.cache and os.path.exists(self.cache):
            try:
                with open(self.cache, encoding="utf-8") as f:
                    old = json.load(f)
                if old["stamp"] == stamp:
                    return old["symbols"]
            except (ValueError, KeyError):
                pass
        out = []
        for path in files:
            nick = os.path.basename(path)[:-10]
            with open(path, encoding="utf-8") as f:
                while lines := f.readlines(1 << 18):  # in small bites: a whole library at once would stop every screen for a second
                    out += [f"{nick}:{n}" for n in re.findall(r'^(?:\t|  )\(symbol "([^"]+)"', "".join(lines), re.M)]
        if self.cache:
            with open(self.cache, "w", encoding="utf-8") as f:
                json.dump({"stamp": stamp, "symbols": out}, f)
        return out

    # ---- choosing ------------------------------------------------------
    def resolve_footprint(self, name):
        """'C_0603_1608Metric' or 'Lib:Name' -> the full library name, if it really exists."""
        name = str(name or "").strip()
        if name in self.footprints:
            return name
        got = self.by_name.get(name.split(":")[-1].lower())
        return got[0] if got else ""

    def suggest_footprint(self, p):
        """Only when the size settles it. Chips, modules and connectors with several versions are left for you."""
        pkg, cat = p.get("package") or "", p.get("category")
        if pkg in _METRIC and cat in _CHIP_LIB:
            lib, pre = _CHIP_LIB[cat]
            return self._have(f"{lib}:{pre}_{pkg}_{_METRIC[pkg]}Metric")
        if cat == "Diodes" and re.match(r"SOD-|SM[ABC]$", pkg):
            return self._have(f"Diode_SMD:D_{pkg}")
        if re.match(r"(SOT|TO|SC)-", pkg):
            return self._have(f"Package_TO_SOT_SMD:{pkg}")
        if cat in ("Modules", "Dev boards", "Sensors", "Displays", "Connectors", "Switches", "Relays"):  # drawn for this very part: its name starts the part number
            key = V.norm_mpn(p.get("mpn") or p.get("name"))
            for name, full in self._fp_keys:
                if key.startswith(name):
                    return full
        return ""

    def _have(self, key):
        return key if key in self.footprints else ""

    def suggest_symbol(self, p):
        cat, text = p.get("category"), f"{p.get('name', '')} {p.get('value', '')}".lower()
        fixed = {"Resistors": "Device:R", "Inductors": "Device:L", "LEDs": "Device:LED", "Fuses": "Device:Fuse",
                 "Potentiometers": "Device:R_Potentiometer", "Batteries": "Device:Battery", "Motors": "Motor:Motor_DC",
                 "Speakers and buzzers": "Device:Buzzer" if "buzz" in text else "Device:Speaker"}.get(cat)
        if cat == "Resistors" and re.search(r"\bntc\b|thermistor", text):
            fixed = "Device:Thermistor_NTC"
        if cat == "Inductors" and (p.get("kind") == "R" or re.search(r"ferrite|bead", text)):
            fixed = "Device:FerriteBead"
        if cat == "Capacitors":
            polar = (p.get("package") or "").startswith("Can") or "electrolytic" in text or "tantalum" in text
            fixed = "Device:C_Polarized" if polar else "Device:C"
        if cat == "LEDs" and re.search(r"ws281|sk681|rgb", text):
            fixed = None
        if cat == "Diodes":
            part = f"{text} {p.get('mpn', '')}".lower()
            fixed = next((s for rx, s in ((r"schottky|b5819|1n581|\bss\d\d|bat54", "Device:D_Schottky"), (r"zener|bzt|bzx", "Device:D_Zener"),
                                          (r"tvs|esd|sm[abf]j?\d|usblc", None)) if re.search(rx, part)), "Device:D")
        if cat == "Crystals":
            fixed = "Device:Crystal"
        if fixed and cat != "Diodes":
            return fixed if fixed in self.symbols else ""
        if cat in ("Chips", "Modules", "Dev boards", "Sensors", "Displays", "Transistors", "Diodes", "LEDs"):
            name = p.get("name") or ""
            key = V.norm_mpn(p.get("mpn") or ("" if " / " in name else name.split(" ")[0]))
            for k in (key, key[2:] if key.startswith("SN74") else ""):
                if len(k) >= 5:
                    for sym, full in self._sym_keys:  # longest first
                        # A module must not get the symbol of the bare chip inside it.
                        if len(sym) >= 5 and k.startswith(sym) and (cat not in ("Modules", "Dev boards") or "Module" in full.split(":")[0]):
                            return full
        return fixed if fixed and fixed in self.symbols else ""

    def search(self, what, text, limit=40):
        words = [w for w in re.split(r"[\s:_\-]+", str(text or "").lower()) if w]
        pool = self.symbols if what == "symbol" else self.footprints
        hits = []
        for key in pool:
            low = key.lower()
            if all(w in low for w in words):
                hits.append((key not in self.own, len(key), key))
        return [k for _, _, k in sorted(hits)[:limit]]

    # ---- drawing -------------------------------------------------------
    def drawing(self, key):
        """Pads and outline of a footprint in millimetres, for the screen to draw."""
        path = self.footprints.get(key)
        if not path:
            return None
        with open(path, encoding="utf-8") as f:
            return read_footprint(f.read())


_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)')


def _sexpr(text):
    stack, cur = [], []
    for m in _TOKEN.finditer(text):
        if m[2] == "(":
            stack.append(cur)
            cur = []
        elif m[2] == ")":
            done = cur
            cur = stack.pop()
            cur.append(done)
        else:
            cur.append(m[1] if m[1] is not None else m[3])
    return cur[0]


def _get(node, name):
    return next((n for n in node if isinstance(n, list) and n and n[0] == name), None)


def _nums(node, n=2):
    return [float(x) for x in node[1:1 + n]] if node else [0.0] * n


def read_footprint(text):
    root = _sexpr(text)
    out = {"name": root[1], "about": (_get(root, "descr") or ["", ""])[1], "pads": [], "shapes": []}
    for n in root:
        if not isinstance(n, list) or not n:
            continue
        if n[0] == "pad":
            at = _get(n, "at")
            pos = _nums(at)
            rot = float(at[3]) if at and len(at) > 3 else 0.0
            layers = _get(n, "layers") or []
            if not any("Cu" in str(l) for l in layers[1:]):
                continue
            pad = {"n": n[1], "type": n[2], "shape": n[3], "x": pos[0], "y": pos[1], "r": rot, "polys": []}
            pad["w"], pad["h"] = _nums(_get(n, "size"))
            rr = _get(n, "roundrect_rratio")
            pad["rr"] = float(rr[1]) if rr else 0
            drill = _get(n, "drill")
            if drill:
                d = [float(x) for x in drill[1:] if isinstance(x, str) and re.fullmatch(r"-?[\d.]+", x)]
                pad["drill"] = d[:2] if len(d) > 1 else d * 2
            prim = _get(n, "primitives")
            for g in prim[1:] if prim else []:
                if g[0] == "gr_poly":
                    pad["polys"].append([_nums(p) for p in _get(g, "pts")[1:] if p[0] == "xy"])
            out["pads"].append(pad)
        elif n[0] in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly"):
            layer = (_get(n, "layer") or ["", ""])[1]
            if layer not in ("F.SilkS", "F.Fab", "F.CrtYd"):
                continue
            s = {"kind": n[0][3:], "layer": layer[2:]}
            for k in ("start", "mid", "end", "center"):
                if _get(n, k):
                    s[k] = _nums(_get(n, k))
            pts = _get(n, "pts")
            if pts:
                s["pts"] = [_nums(p) for p in pts[1:] if isinstance(p, list) and p[0] == "xy"]
            out["shapes"].append(s)
    return out
