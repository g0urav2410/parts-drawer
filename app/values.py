"""Understands electronics text: values, packages, categories and quick-add lines."""
import re


_MULT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0,
         "k": 1e3, "K": 1e3, "M": 1e6, "R": 1.0, "r": 1.0}

_CAP = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?([pnuµμm])\s?[Ff]\b")
_CAP_MID = re.compile(r"(?<![\w.])(\d+)([pnuµμ])(\d+)\b")
_IND = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?([nuµμm])\s?H\b")
_RES_OHM = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?([kKMm]?)\s?(?:[Ωω\u2126]|[Oo]hms?\b)")
_RES = re.compile(r"(?<![\w.\-])(\d+(?:\.\d+)?)([kKMRr])(?![\w\-])")
_RES_MID = re.compile(r"(?<![\w.\-])(\d+)([kKMRr])(\d+)(?![\w\-])")
_VOLT = re.compile(r"(?<![\w.\-])(\d+(?:\.\d+)?)\s?V\b(?!\w)")


def parse_value(text):
    """('C', 1e-07) for '100nF 50V'. None when there is no plain R, C or L value."""
    text = str(text or "")
    m = _CAP.search(text)
    if m:
        return "C", _round(float(m[1]) * _MULT[m[2]])
    m = _IND.search(text)
    if m:
        return "L", _round(float(m[1]) * _MULT[m[2]])
    m = _RES_OHM.search(text)
    if m:
        mult = _MULT[m[2]] if m[2] != "m" else 1e-3
        return "R", _round(float(m[1]) * mult)
    m = re.search(r"resistor\s+(\d+(?:\.\d+)?)\s([kKM])\b", text, re.I)
    if m:
        return "R", _round(float(m[1]) * _MULT[m[2]])
    m = _CAP_MID.search(text)
    if m:
        return "C", _round(float(f"{m[1]}.{m[3]}") * _MULT[m[2]])
    m = _RES_MID.search(text)
    if m:
        return "R", _round(float(f"{m[1]}.{m[3]}") * _MULT[m[2]])
    m = _RES.search(text)
    if m:
        return "R", _round(float(m[1]) * _MULT[m[2]])
    return None


def _round(x):
    return float(f"{x:.6g}")


def _num(x):
    return f"{x:.4g}" if x < 10000 else f"{x:.0f}"


def format_value(kind, num):
    if kind == "R":
        for size, unit in ((1e6, "M"), (1e3, "k")):
            if num >= size:
                return _num(num / size) + unit
        return _num(num) + "R"
    unit = {"C": "F", "L": "H"}[kind]
    for size, pre in ((1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p")):
        if num >= size * 0.999999:
            return _num(num / size) + pre + unit
    return _num(num / 1e-12) + "p" + unit


def code3(kind, num):
    """The three-digit code printed on parts: 104 for 100nF, 103 for 10k."""
    base = {"C": 1e-12, "R": 1.0, "L": 1e-6}[kind]
    n = num / base
    if n < 10:
        return ""
    exp = 0
    while n >= 99.5:
        n /= 10
        exp += 1
    if exp > 9 or abs(n - round(n)) > 0.01:
        return ""
    return f"{round(n)}{exp}"


def value_words(kind, num):
    """Every way somebody might type this value into the search box."""
    words = {format_value(kind, num).lower(), code3(kind, num)}
    if kind == "C":
        for size, pre in ((1e-6, "u"), (1e-9, "n"), (1e-12, "p")):
            v = num / size
            if 0.001 <= v < 1e6:
                words.add(f"{_num(v)}{pre}f")
                words.add(f"{_num(v)}{pre}")
    if kind == "R":
        words.add(_num(num))
        for size, pre in ((1e6, "m"), (1e3, "k"), (1, "r")):
            v = num / size
            if v >= 1:
                s = _num(v)
                words.add(s + pre)
                if "." in s:
                    words.add(s.replace(".", pre))
    words.discard("")
    return sorted(words)


def parse_volts(text):
    m = _VOLT.search(str(text or ""))
    return float(m[1]) if m else None


_PKG = [
    (re.compile(r"(?<![\d.])(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)(?!\d)"), None),
    (re.compile(r"\b(SOT-?23-?[3568]|SOT-?23|SOT-?223|SOT-?89|SOT-?323|SOT-?363|SOT-?353|SC-?70(?:-\d)?)", re.I), None),
    (re.compile(r"\b(SOD-?\d+[A-Z]*)", re.I), None),
    (re.compile(r"\b(TO-?(?:92|220|247|252|263)(?:-\d)?)", re.I), None),
    (re.compile(r"\b((?:[WVU]*QFN|DFN|LQFP|TQFP|SOIC|SOP|TSSOP|MSOP|SSOP|DIP|PDIP|SO)(?:-HR)?-?\d+)", re.I), None),
    (re.compile(r"(?:^|[\s_(])(SMA|SMB|SMC)(?=$|[\s_),])"), None),
]


def parse_package(text):
    text = str(text or "").strip()
    if not text:
        return ""
    probe = text.replace("_", " ")
    for rx, _ in _PKG:
        m = rx.search(probe)
        if m:
            got = m[1].upper()
            return re.sub(r"^(SOT|SOD|TO|SC)(\d)", r"\1-\2", got)
    m = re.match(r"CP_Elec_([\d.]+x[\d.]+)", text)
    if m:
        return f"Can {m[1]}mm"
    return ""


def clean_package(text):
    """A short package name; falls back to the text itself, tidied."""
    short = parse_package(text)
    if short:
        return short
    text = re.sub(r"^[\w.\-]+:", "", str(text or ""))  # KiCad writes Library:Name
    return text.replace("_", " ").strip()[:60]


_REF_CAT = {
    "C": "Capacitors", "R": "Resistors", "RN": "Resistors", "L": "Inductors", "FB": "Inductors",
    "D": "Diodes", "TVS": "Diodes", "ZD": "Diodes", "LED": "LEDs", "Q": "Transistors", "U": "Chips", "IC": "Chips",
    "J": "Connectors", "CN": "Connectors", "P": "Connectors", "USB": "Connectors", "SW": "Switches", "S": "Switches",
    "K": "Relays", "RV": "Potentiometers", "VR": "Potentiometers", "T": "Transformers", "BT": "Batteries", "LS": "Speakers and buzzers",
    "BZ": "Speakers and buzzers", "M": "Motors", "DS": "Displays", "A": "Modules", "F": "Fuses", "Y": "Crystals", "X": "Crystals", "H": "Hardware", "MH": "Hardware",
}

# Order matters: the first hit wins.
_WORD_CAT = [
    ("Fuses", r"(?<!e-)(?<!e)\bfuse|polyfuse|\bptc\b"),
    ("Tools", r"\bmultimeter|\bsoldering iron|\bscrewdriver|\btweezers|\bpliers|oscilloscope|\bcutters?\b"),
    ("Supplies", r"\bsolder\b(?!ing)|\bflux\b|heat ?shrink|\bglue\b|isopropyl|\btape\b|\bfilament\b"),
    ("Enclosures", r"\benclosure|project box|\bcase for\b"),
    ("Circuit boards", r"\bperf ?board|\bprotoboard|\bstrip ?board|\bbare pcb|\bpcbs?\b|breadboard"),
    ("Dev boards", r"\barduino|\braspberry|\bdev(?:elopment)?[ -]?(?:board|kit)|devkit|\bnucleo|\bd1 mini|supermini|\bnano every|\bpico\b|blue ?pill|teensy|feather|xiao"),
    ("Relays", r"\brelays?\b"),
    ("Power supplies", r"power supply|\badapter\b|wall ?wart|\bcharger\b|\bpsu\b|mean ?well"),
    ("Speakers and buzzers", r"\bspeaker|\bbuzzer|\bpiezo"),
    ("Transformers", r"\btransformer"),
    ("Potentiometers", r"potentiometer|\btrim ?pot|\btrimmer|\bfader\b"),
    ("Displays", r"\boled\b|\blcd\b|\btft\b|e-?paper|e-?ink|\bdisplays?\b|7[- ]segment|\bst7789|\bssd1306"),
    ("Sensors", r"\bsensors?\b|hc-?sr\d|\bdht\d|\bbm[ep]\d|\bldr\b|microphone|\bmic\b|\bpir\b|\bradar\b|ld24\d\d|photodiode|\bir receiver"),
    ("Motors", r"\bmotors?\b|\bservo|\bstepper\b|\bsg90\b"),
    ("Batteries", r"batter(?:y|ies)\b(?! (?:charger|holder|connector|protection))|\b18650\b|\blipo\b|\bcr2032\b"),
    ("Modules", r"\bmodule|wroom|wrover|-mini-1|breakout|\besp-01|\besp-12|\bnrf24"),
    ("Connectors", r"connector|terminal|header|socket|\bjack\b|\busb-?c\b|\bjst\b|\bplug\b|wago|receptacle|type-?c|\bkf\d{3}|\bdc-005"),
    ("LEDs", r"\bleds?\b(?! (?:power|strip|controller|data|driver))|ws281|sk681"),
    ("Switches", r"\bbuttons?\b|tact|push ?button|toggle|\bswitch(?:es)?\b(?! (?:ic|control))|encoder"),
    ("Crystals", r"crystal|oscillator|\bmhz\b"),
    ("Diodes", r"diode|schottky|zener|\btvs\b|\besd\b|\b1n\d{4}|\bss\d\d\b|b5819|\bsm[abf]j?\d+|usblc6|\besd\d"),
    ("Transistors", r"mosfet|transistor|\bnpn\b|\bpnp\b|\bbc8\d\d|2n7002|mmbt|\bao[dn3]\d|irfr|irlz|bss138|nce\d"),
    ("Capacitors", r"capacitor|\bcaps?\b|electrolytic"),
    ("Resistors", r"resistor"),
    ("Inductors", r"inductor|ferrite|\bbead\b|\bchoke"),
    ("Hardware", r"\bscrews?\b|\bnuts?\b|standoff|spacer|heat ?sink|magnet|\bbolts?\b|\bwashers?\b|\bbearing|threaded insert"),
    ("Wire and cable", r"\bwires?\b|\bcables?\b|\bjumpers?\b|\bawg\b|silicone lead"),
    ("Chips", r"\bic\b|regulator|\bldo\b|buffer|driver|converter|\bbuck\b|\be-?fuse|op-?amp|\bmcu\b|esp32|esp8266|stm32|atmega|"
              r"nrf5|sn74|\b74[a-z]+\d|\bmt3608|ap2112|ams1117|tps\d|\bne555|lm\d{3}|\bchip\b"),
]


def guess_category(text="", refs="", footprint=""):
    m = re.match(r"\s*([A-Za-z]+)\d", str(refs or ""))
    by_ref = _REF_CAT.get(m[1].upper()) if m else None
    low = f"{text} {footprint}".lower()
    if by_ref:
        if by_ref == "Chips" and re.search(dict(_WORD_CAT)["Modules"], low):
            return "Modules"
        if by_ref == "Diodes" and re.search(r"\bled\b|led_|ws281|sk681", low):
            return "LEDs"
        return by_ref
    value = parse_value(text)
    for cat, rx in _WORD_CAT:
        if re.search(rx, low):
            return cat
    if value:
        return {"R": "Resistors", "C": "Capacitors", "L": "Inductors"}[value[0]]
    return "Other"


_COLOUR = r"\b(red|green|blue|white|warm white|cool white|yellow|amber|orange|pink|purple|rgbw?|infrared|uv|black|brown|grey|gray)\b"
_CURRENT = r"(?<![\w.])(\d+(?:\.\d+)?\s?[mu]?A)(?![\w])"
_VOLTAGE = r"(?<![\w.\-])(\d+(?:\.\d+)?\s?k?V)(?!\w)"
_DETAILS = {  # kind: {detail: pattern}
    "Resistors": {"Tolerance": r"(\d+(?:\.\d+)?\s?%)", "Power": r"(?<![\w.])(\d+/\d+\s?W|\d+(?:\.\d+)?\s?m?W)\b"},
    "Capacitors": {"Voltage": _VOLTAGE, "Dielectric": r"\b(X[5-8][RST]|Y5V|C0G|NP0)\b", "Tolerance": r"(\d+\s?%)"},
    "Inductors": {"Current": _CURRENT, "Tolerance": r"(\d+\s?%)"},
    "Crystals": {"Frequency": r"(\d+(?:\.\d+)?\s?[kM]Hz)", "Load": r"(\d+(?:\.\d+)?\s?pF)"},
    "Fuses": {"Current": _CURRENT, "Voltage": _VOLTAGE},
    "Diodes": {"Type": r"\b(schottky|zener|tvs|esd)\b", "Voltage": _VOLTAGE, "Current": _CURRENT},
    "LEDs": {"Colour": _COLOUR},
    "Transistors": {"Type": r"\b([NP]-?channel|NPN|PNP)\b", "Voltage": _VOLTAGE, "Current": _CURRENT},
    "Connectors": {"Pins": r"(?<![\w.])(\d+)[ -]?(?:pins?|way)\b", "Pitch": r"(\d+(?:\.\d+)?\s?mm)(?= pitch)", "Current": _CURRENT},
    "Wire and cable": {"Thickness": r"(\d+\s?AWG|\d+(?:\.\d+)?\s?mm2)", "Colour": _COLOUR},
    "Batteries": {"Voltage": _VOLTAGE, "Capacity": r"(\d+(?:\.\d+)?\s?m?Ah)\b"},
    "Motors": {"Type": r"\b(servo|stepper|dc|brushless)\b", "Voltage": _VOLTAGE},
}


def read_details(kind, text):
    """{'Voltage': '50V', 'Dielectric': 'X7R'} from the words of a part. Only what is plainly written."""
    out = {}
    for name, rx in _DETAILS.get(kind, {}).items():
        m = re.search(rx, str(text or ""), re.I if name in ("Type", "Colour", "Dielectric", "Pins") else 0)
        if m:
            out[name] = m[1]
    return out


def norm_mpn(text):
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def looks_like_mpn(text):
    text = str(text or "").strip()
    return bool(len(text) >= 5 and " " not in text and re.search(r"\d", text)
                and re.search(r"[A-Za-z]", text) and not parse_value(text) and not parse_package(text) == text.upper())


def mpn_in(name):
    """The part number a typed name starts with: 'AO3400A SOT-23 mosfet' -> 'AO3400A'. Empty when it starts with plain words."""
    first = str(name or "").split(" ")[0].strip(",;()")
    if re.fullmatch(r"\d+(?:[.,/x-]\d+)*-?[A-Za-zΩµ%]{0,6}", first):
        return ""  # 16MHz, 40-pin, 2x20
    return first if looks_like_mpn(first) or re.fullmatch(r"[A-Z]{2,4}\d{2,}[A-Z]*", first) else ""


_QTY = [
    re.compile(r"(?<!\S)[xX×]\s?(\d+)(?!\S)"),
    re.compile(r"(?<!\S)(\d+)\s?[xX×](?!\S)"),
    re.compile(r"(?<!\S)(\d+)\s?(?:pcs?|pieces?|nos?|units?)\.?(?!\S)", re.I),
]


_LEVELS = {"plenty": "plenty", "lots": "plenty", "many": "plenty", "few": "few"}


def parse_quick(line):
    """'10k 0603 x50 in A3' -> its pieces. Nothing is saved here."""
    text = " ".join(str(line or "").split())
    out = {"qty": None, "level": "", "place": "", "package": "", "kind": None, "num": None, "category": "Other", "name": ""}
    m = re.match(r"(.*\S)\s+(?:in\s+|@\s*)(\S.*)$", text)  # the last "in", as its own word: "0.96 inch" is not a place
    if m:
        out["place"] = m[2].strip()
        text = m[1]
        for rx in _QTY:  # "10k in A3 x50" works too
            q = rx.search(out["place"])
            if q:
                out["qty"] = int(q[1])
                out["place"] = (out["place"][: q.start()] + " " + out["place"][q.end():]).strip()
                break
    if out["qty"] is None:
        for rx in _QTY:
            q = rx.search(text)
            if q:
                out["qty"] = int(q[1])
                text = " ".join((text[: q.start()] + " " + text[q.end():]).split())
                break
    if out["qty"] is None:  # "10k 0603 plenty in A3": no counting needed
        for key in ("place", "name"):
            words = (text if key == "name" else out["place"]).split()
            if len(words) > 1 and words[-1].lower().strip(".,") in _LEVELS:
                out["level"] = _LEVELS[words.pop().lower().strip(".,")]
                if key == "name":
                    text = " ".join(words)
                else:
                    out["place"] = " ".join(words)
                break
    v = parse_value(text)
    out["package"] = parse_package(text)
    out["category"] = guess_category(text)
    if v:
        out["kind"], out["num"] = v
    out["name"] = text
    return out
