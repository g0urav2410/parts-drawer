"""Lights in the drawers. Works with any controller that runs WLED, through WLED's own JSON interface."""
import http.client
import ipaddress
import json
import re
import socket
import struct
import threading

from store import Problem, whole

# Far enough apart to tell one from another on a real LED. Past the last one, parts wait for the next round.
COLOURS = [("Green", "00FF00"), ("Blue", "0030FF"), ("Red", "FF0000"), ("Yellow", "FFC000"), ("Purple", "B000FF"), ("White", "FFFFFF"), ("Cyan", "00FFD0")]
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
SLOT = re.compile(r"([A-Z])(\d{1,2})")


def clean(config, place):
    """What the person filled in, checked. 'row' stays None when it should be worked out."""
    host = re.sub(r"^https?://", "", str(config.get("host") or "").strip(), flags=re.I).split("/")[0].lower()
    if not host:
        raise Problem("Give the controller's address, for example 192.168.1.50.")
    if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:\d{1,5})?", host):
        raise Problem("That address does not look right. It is like 192.168.1.50 or wled-drawers.local.")
    row = config.get("row")
    row = None if row in (None, "") else whole(row, "Lights in each row", 1)
    corner = config.get("corner") or CORNERS[0]
    if corner not in CORNERS:
        raise Problem("Pick the corner where the strip starts.")
    if row and place["kind"] == "cabinet" and row < place["cols"]:
        raise Problem(f"{place['name']} has {place['cols']} drawers in a row, so each row needs at least {place['cols']} lights.")
    return {"host": host, "first": whole(config.get("first") or 1, "The first light", 1), "row": row, "corner": corner,
            "zigzag": bool(config.get("zigzag", True)), "between": whole(config.get("between") or 0, "Unused lights between rows")}


def used(config, place):
    """How far along the strip this place reaches."""
    rows = place["rows"] if place["kind"] == "cabinet" else 1
    return config["first"] - 1 + rows * config["row"] + (rows - 1) * config["between"]


def numbers(config, place, slot=""):
    """Which lights, counted from 0, belong to a drawer. A box is one drawer."""
    rows, cols, r, c = 1, 1, 0, 0
    if place["kind"] == "cabinet":
        m = SLOT.fullmatch(slot or "")
        rows, cols = place["rows"], place["cols"]
        if not m or ord(m[1]) - 65 >= rows or not 1 <= int(m[2]) <= cols:
            return []
        r, c = ord(m[1]) - 65, int(m[2]) - 1
    n = config["row"]
    if config["corner"].startswith("bottom"):
        r = rows - 1 - r
    if config["corner"].endswith("right") != (config["zigzag"] and r % 2 == 1):
        c = cols - 1 - c
    start = config["first"] - 1 + r * (n + config["between"])
    # An ordinary strip rarely has one light per drawer: take those whose middle is behind this one.
    got = [start + i for i in range(n) if int((i + .5) * cols / n) == c]
    return got or [start + int((c + .5) * n / cols)]


def ask(host, method, path, body=None, timeout=3):
    """One request to a controller. Only to addresses inside a home network."""
    name, _, port = host.partition(":")
    try:
        address = socket.gethostbyname(name)
    except OSError:
        raise Problem(f"No controller was found at {host}. Check the address in the WLED app.")
    if not ipaddress.ip_address(address).is_private:
        raise Problem("The controller must be on your own network.")
    c = http.client.HTTPConnection(address, int(port or 80), timeout=timeout)
    try:
        c.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json", "Host": host})
        r = c.getresponse()
        data = r.read(200_000)
        if r.status != 200:
            raise Problem(f"The controller at {host} did not accept that. Is it running WLED?")
        return json.loads(data)
    except (OSError, http.client.HTTPException):
        raise Problem(f"The controller at {host} did not answer. Check that it has power and is on the same Wi-Fi.")
    except ValueError:
        raise Problem(f"{host} answered, but it is not running WLED.")
    finally:
        c.close()


def look(host, timeout=3):
    """Name, number of lights and present state of a controller."""
    got = ask(host, "GET", "/json/si", timeout=timeout)
    try:
        state, info = got["state"], got["info"]
        segs = [{"id": int(s["id"]), "start": int(s["start"]), "stop": int(s["stop"]), "on": bool(s.get("on", True)), "bri": int(s.get("bri", 255))}
                for s in state["seg"] if int(s["stop"]) > int(s["start"])]
        return {"name": str(info.get("name") or "WLED"), "count": int(info["leds"]["count"]), "on": bool(state["on"]), "bri": int(state["bri"]), "segs": segs}
    except (KeyError, TypeError, ValueError):
        raise Problem(f"{host} answered, but it is not running WLED.")


def find(wait=1.5, target=("224.0.0.251", 5353)):
    """Ask the home network who runs WLED. Controllers announce themselves, so nobody has to look up an address."""
    name = b"".join(bytes([len(x)]) + x for x in (b"_wled", b"_tcp", b"local")) + b"\0"
    seen = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(wait)
        try:
            s.sendto(struct.pack(">6H", 0, 0, 1, 0, 0, 0) + name + struct.pack(">2H", 12, 0x8001), target)
            while len(seen) < 20:
                data, (address, _) = s.recvfrom(4096)
                if address not in seen and b"_wled" in data and len(data) > 3 and data[2] & 0x80:
                    seen.append(address)
        except OSError:  # nobody else answered in time, or there is no network
            pass
    out = []
    for address in seen:
        try:
            got = look(address, 2)
            out.append({"host": address, "name": got["name"], "count": got["count"]})
        except Problem:
            continue
    return out


class Lights:
    """What is glowing now. Lights go off by themselves, and the strip goes back to how it was."""

    def __init__(self):
        self.lock = threading.RLock()
        self.before = {}  # host -> how it was before we lit something
        self.timer = None

    def show(self, wanted, seconds):
        """wanted: {host: {light number: 'RRGGBB'}}. Everything else on those strips goes dark."""
        with self.lock:
            self._stop_timer()
            failed = None
            for host in [h for h in self.before if h not in wanted]:
                self._restore(host)
            for host, colours in wanted.items():
                try:
                    was = self.before.get(host) or look(host)
                    body = {"on": True, "bri": 255, "seg": self._segments(host, was, colours)}
                    self.before[host] = was
                    ask(host, "POST", "/json/state", body)
                except Problem as e:
                    failed = e
            if self.before:
                self.timer = threading.Timer(seconds, self.off)
                self.timer.daemon = True
                self.timer.start()
            if failed:
                raise failed

    @staticmethod
    def _segments(host, was, colours):
        most = max(colours, default=0)
        if most >= was["count"]:
            raise Problem(f"That drawer needs light {most + 1}, but {was['name']} has only {was['count']}. Set the strip's length in WLED, or check the numbers under More.")
        out, left = [], dict(colours)
        for seg in was["segs"]:
            start, stop = seg["start"], seg["stop"]
            dots = [0, stop - start, "000000"]
            for n in sorted(x for x in left if start <= x < stop):
                dots += [n - start, left.pop(n)]
            out.append({"id": seg["id"], "on": True, "bri": 255, "i": dots})
        if left:
            raise Problem(f"Light {min(left) + 1} is in no segment of {was['name']}. In WLED, make one segment over the whole strip.")
        return out

    def _restore(self, host):
        was = self.before.pop(host)
        try:
            ask(host, "POST", "/json/state", {"on": was["on"], "bri": was["bri"] or 1, "seg": [{"id": s["id"], "on": s["on"], "bri": s["bri"], "frz": False} for s in was["segs"]]})
        except Problem:
            pass  # switched off or out of reach: nothing left to put back

    def off(self):
        with self.lock:
            self._stop_timer()
            for host in list(self.before):
                self._restore(host)

    def _stop_timer(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None


def plan(parts, places, ids):
    """Give each part its own colour. Parts that share a drawer share its colour, because it has one light.
    Returns (what to light, parts shown, parts for the next round, parts without a light)."""
    wanted, shown, later, dark, drawer = {}, [], [], [], {}
    for id_ in dict.fromkeys(ids):
        p = parts.get(id_)
        if not p:
            continue
        piles = [(p["place_id"], p["slot"], p["qty"] - sum(s["qty"] for s in p["spots"]))] + [(s["place_id"], s["slot"], s["qty"]) for s in p["spots"]]
        if p["counted"] and p["qty"]:
            piles = [x for x in piles if x[2] > 0]  # no use in opening a drawer that is known to be empty
        spots = []
        for place_id, slot, _ in piles:
            place = places.get(place_id)
            if place and place["lights"]:
                leds = numbers(place["lights"], place, slot)
                if leds:
                    spots.append((place, slot, leds))
        if not spots:
            dark.append(id_)
            continue
        colour = next((drawer[(pl["id"], slot)] for pl, slot, _ in spots if (pl["id"], slot) in drawer), None)
        if colour is None:
            taken = len(set(drawer.values()))
            if taken >= len(COLOURS):
                later.append(id_)
                continue
            colour = taken
        for pl, slot, leds in spots:
            mine = drawer.setdefault((pl["id"], slot), colour)
            wanted.setdefault(pl["lights"]["host"], {}).update({n: COLOURS[mine][1] for n in leds})
        shown.append({"id": id_, "colour": COLOURS[colour][0], "hex": COLOURS[colour][1], "where": [f"{pl['name']} {slot}".strip() for pl, slot, _ in spots]})
    return wanted, shown, later, dark
