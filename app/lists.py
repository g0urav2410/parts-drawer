"""Reads parts lists, shop orders and stock sheets (CSV and Excel) and works out which column is which."""
import csv
import io
import re

import values as V

FIELDS = ["refs", "name", "value", "mpn", "lcsc", "sku", "qty", "footprint", "package", "brand", "supplier", "price", "url", "note",
          "category", "place", "drawer", "datasheet", "symbol", "tags", "specs", "min_qty", "counted", "price_taxed", "dnp"]

_SHOPS = {"digi-?key": "DigiKey", "mouser": "Mouser", "farnell": "Farnell", "newark": "Newark", "element ?14": "element14", "arrow": "Arrow",
          "tme": "TME", "rs": "RS", "tayda": "Tayda", "adafruit": "Adafruit", "sparkfun": "SparkFun", "reichelt": "Reichelt"}
_SHOP_RX = "|".join(_SHOPS)
_TAX = r"(gst|vat|sales tax|tax|mwst|tva|iva)"
_MONEY = r"(price|cost|rs\.?|inr|usd|eur|gbp|cny|[₹$€£¥])"

# Best match first inside each field.
_HEAD = {
    "refs": [r"^designators?$", r"^references?$", r"^refs?$", r"^reference designators?$", r"^on board$", r"^places on the board$", r"^parts$"],
    "name": [r"^description$", r"^desc\.?$", r"^product description$", r"^name$", r"^part$", r"^part name$", r"^component$", r"^item$", r"^title$"],
    "value": [r"^value$", r"^comment$"],
    "mpn": [r"^(manufacturer|manufacture|mfr\.?|mfg\.?)('s)? ?(part|p/?n) ?(number|no\.?|#)?$", r"^mf[rg]\.? ?(#|no\.?)$", r"^mpn$",
            r"^part ?(number|no\.?|#)( \(click\))?$"],
    "lcsc": [r"^(lcsc|jlc(pcb)?)( part)?( ?(#|number|no\.?))?$"],
    "sku": [rf"^({_SHOP_RX})( (part|stock|order))?( ?(#|number|no\.?|code))?$", r"^(shop|supplier|vendor)('s)? part ?(number|no\.?|#)$", r"^sku$",
            r"^(order|stock) code$"],
    "qty": [r"^(qty|quantity|pieces|pcs) per board$", r"^per board$", r"^order(ed)? (qty|quantity)\.?$", r"^(qty|quantity)( ordered)?\.?$",
            r"^(pieces|pcs|count|stock|in stock|on hand|amount|in stock qty)$", r"^pieces for \d+ boards$", r"^buy$"],
    "footprint": [r"^footprint$"],
    "package": [r"^package$", r"^package ?/ ?case$", r"^case$", r"^size$"],
    "brand": [r"^(brand|manufacturer|mfr\.?|mfg\.?|make)$"],
    "supplier": [r"buy from$", r"^(supplier|seller|vendor|where|shop|distributor)$"],
    "price": [rf"\bunit\b.*price", rf"^{_MONEY}.*\b(each|unit|piece)\b", rf"^{_MONEY}( ?\(.{{1,5}}\))?$", rf"^{_MONEY} (incl|with)\.? {_TAX}$"],
    "url": [r"^(product link|link|url|buy link|shop link|web page)$"],
    "note": [r"^(notes?|remarks?|watch out|other part ok\?)$", r"^job$"],
    "category": [r"^(category|kind|part type|type)$"],
    "place": [r"^(location|place|storage|storage location|bin|box|container|shelf)$"],
    "drawer": [r"^(drawer|slot|compartment)$"],
    "datasheet": [r"^datasheet( link| url)?$"],
    "symbol": [r"^symbol$"],
    "tags": [r"^(tags?|labels?|keywords)$"],
    "specs": [r"^(details|specs|specifications|parameters)$"],
    "min_qty": [r"^(keep at least|min(imum)?\.?( qty| quantity| stock)?|reorder (level|point))$"],
    "counted": [r"^counted$"],
    "price_taxed": [r"^price includes tax$"],
    "dnp": [r"^(dnp|dnf|do not (place|fit|populate))$"],
}


def read_file(name, data):
    """[(sheet name, rows of text)] from the bytes of a CSV or Excel file."""
    low = name.lower()
    if low.endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
        except ImportError:
            raise ValueError("Excel files need one extra piece. Run: pip install openpyxl. Or save the list as CSV.")
        try:
            book = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=False)
        except Exception:
            raise ValueError("This Excel file could not be opened. Open it in Excel and save it again, or save it as CSV.")
        return [(ws.title, [[_text(c) for c in row] for row in ws.iter_rows(values_only=True)]) for ws in book.worksheets]
    if low.endswith((".csv", ".tsv", ".txt")):
        for enc in ("utf-8-sig", "utf-16", "cp1252"):
            if enc == "utf-16" and data[:2] not in (b"\xff\xfe", b"\xfe\xff"):
                continue
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = data.decode("latin-1")
        try:
            delim = csv.Sniffer().sniff(text[:4000], ",;\t").delimiter
        except csv.Error:
            delim = "\t" if low.endswith(".tsv") else ","
        return [("", [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delim)])]
    raise ValueError("Use a CSV or Excel (.xlsx) file. Old .xls files: open in Excel and save as .xlsx.")


def _text(cell):
    if cell is None:
        return ""
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return str(cell).strip()


def _norm(h):
    return re.sub(r"\s+", " ", str(h).strip().lower()).rstrip(": ")


def _score(row):
    heads = [_norm(c) for c in row]
    return sum(any(re.search(rx, h) for h in heads for rx in rxs) for rxs in _HEAD.values())


def guess(rows):
    """{'header': row index, 'columns': {field: column index}}"""
    best = max(range(min(len(rows), 25)), key=lambda i: (_score(rows[i]), -i), default=0)
    if not rows or _score(rows[best]) < 2:
        return {"header": 0, "columns": {}}
    heads = [_norm(c) for c in rows[best]]
    body = [r for r in rows[best + 1:] if any(r)]
    cols, used = {}, set()
    for field in FIELDS:
        for rx in _HEAD[field]:
            hits = [i for i, h in enumerate(heads) if h and i not in used and re.search(rx, h)]
            if field == "refs" and rx == r"^parts$":
                hits = [i for i in hits if _mostly_refs(body, i)]
            if hits:
                # Lists priced for several amounts repeat columns; the last one is the smallest order.
                i = hits[-1] if field in ("supplier", "price", "url", "mpn") else hits[0]
                cols[field] = i
                used.add(i)
                break
    return {"header": best, "columns": cols}


def _mostly_refs(body, i):
    cells = [r[i] for r in body if i < len(r) and r[i]]
    good = sum(bool(re.match(r"^[A-Z]{1,4}\d+", c)) for c in cells)
    return bool(cells) and good >= len(cells) * 0.6


def guess_boards(name, rows, columns, header):
    """How many boards the quantities are for. 1 when the column says 'per board'."""
    if "qty" not in columns or not rows:
        return 1
    head = _norm(rows[header][columns["qty"]])
    if "per board" in head:
        return 1
    m = re.search(r"for (\d+) boards", head)
    if m:
        return int(m[1])
    if head in ("qty", "quantity"):
        return 1
    probe = " ".join([name.replace("-", " ").replace("_", " ")] + [" ".join(r) for r in rows[:header]])
    if re.search(r"\bone board\b", probe, re.I):
        return 1
    m = re.search(r"\b(\d+) boards\b", probe)
    return int(m[1]) if m else 1


def shop_of(rows, header):
    """The shop an order file came from, or ''. A plain parts list that only names LCSC numbers is not an order."""
    if not rows:
        return ""
    heads = [_norm(c) for c in rows[header]]
    for rx, shop in _SHOPS.items():
        if any(re.search(rf"^{rx}( (part|stock|order))?( ?(#|number|no\.?|code))$", h) for h in heads):
            return shop
    if any(h.startswith("lcsc") for h in heads) and any(h.startswith("order qty") or "unit price" in h for h in heads):
        return "LCSC"
    return ""


_CURRENCY = [("INR", r"₹|\brs\b\.?|\binr\b"), ("EUR", r"€|\beur\b"), ("GBP", r"£|\bgbp\b"), ("CNY", r"\bcny\b|\brmb\b|元"), ("JPY", r"\bjpy\b"),
             ("USD", r"\busd\b|us\$"), ("$", r"\$"), ("¥", r"¥")]
_SHARES_SIGN = {"$": {"USD", "CAD", "AUD", "NZD", "SGD", "HKD", "TWD", "MXN", "BRL", "ARS", "CLP", "COP"}, "¥": {"CNY", "JPY"}}


def price_currency(rows, header, columns):
    """'EUR', or a bare sign such as '$', or '' when the file does not say."""
    i = columns.get("price")
    if i is None or not rows:
        return ""
    probe = " ".join([_norm(rows[header][i]) if i < len(rows[header]) else ""] + [r[i].lower() for r in rows[header + 1:header + 6] if i < len(r)])
    return next((code for code, rx in _CURRENCY if re.search(rx, probe)), "")


def same_currency(found, mine):
    return not found or found == mine or mine in _SHARES_SIGN.get(found, ())


def number(text):
    """Reads 1,234.50 and 1.234,50 and 0,12."""
    m = re.search(r"\d[\d.,]*", str(text or ""))
    if not m:
        return None
    t = m[0].rstrip(".,")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", "") if re.fullmatch(r"[1-9]\d{0,2}(,\d{2,3})*,\d{3}", t) else t.replace(",", ".", 1)
    try:
        return float(t)
    except ValueError:
        return None


def _specs(text):
    """'Voltage: 50V; Tolerance: 1%' -> a dictionary"""
    return {k.strip(): v.strip() for k, _, v in (bit.partition(":") for bit in text.split(";")) if k.strip() and v.strip()}


def to_lines(rows, header, columns):
    """Clean lines ready to save, plus the rows that were left out."""
    heads = [_norm(c) for c in rows[header]] if rows else []
    price_col = columns.get("price")
    taxed = None
    price_div_col = None
    if price_col is not None and price_col < len(heads):
        h = heads[price_col]
        taxed = 1 if re.search(rf"\b(incl|with)\w*\.? {_TAX}", h) else 0 if re.search(rf"\b(before|excl?\w*|without|plus)\.? {_TAX}", h) else None
        # "Qty | Rs incl GST": the price is for the whole line, so divide by the qty beside it.
        if not re.search(r"each|unit|piece", h) and price_col and heads[price_col - 1] == "qty" and "qty" in columns and columns["qty"] != price_col - 1:
            price_div_col = price_col - 1
    if taxed is None and any(re.search(rf"before {_TAX}", " ".join(r).lower()) for r in rows[:header]):
        taxed = 0
    shop = shop_of(rows, header)
    lines, skipped = [], []
    for n, row in enumerate(rows[header + 1:], header + 2):
        if not any(row):
            continue

        def cell(field):
            i = columns.get(field)
            text = row[i].strip() if i is not None and i < len(row) else ""
            return text[1:] if re.match(r"'[=+\-@]", text) else text  # the guard our own export adds

        refs, name, value, mpn = cell("refs"), cell("name"), cell("value"), cell("mpn")
        lcsc = cell("lcsc")
        if not lcsc:
            m = re.search(r"\(?\b(C\d{4,8})\b\)?", mpn)
            if m:
                lcsc = m[1]
                mpn = (mpn[: m.start()] + mpn[m.end():]).strip(" ()")
        if not re.fullmatch(r"C\d{3,9}", lcsc):
            lcsc = ""
        if not mpn and V.looks_like_mpn(value):
            mpn = value
        ref_list = [r for r in re.split(r"[,;\s]+", refs) if r]
        qty = number(cell("qty")) if "qty" in columns else None
        if qty is None and "qty" not in columns and ref_list:
            qty = float(len(ref_list))
        total = re.match(r"(grand |parts |sub-?)?total\b", name or value or refs, re.I) and not mpn
        if not (name or value or mpn or lcsc) or total or qty is None or [_norm(c) for c in row] == heads:
            skipped.append({"row": n, "text": " | ".join(c for c in row if c)[:120]})
            continue
        price = number(cell("price"))
        if price is not None and price_div_col is not None:
            many = number(row[price_div_col])
            price = price / many if many else None
        footprint, package = cell("footprint"), cell("package")
        text = " ".join(x for x in (name, value, mpn) if x)
        links = {k: cell(k) if re.match(r"https?://", cell(k)) else "" for k in ("url", "datasheet")}
        mark = {"yes": 1, "no": 0}.get(cell("price_taxed").lower(), taxed)
        lines.append({
            "refs": " ".join(ref_list) if all(re.match(r"^[A-Za-z]{1,5}\d+", r) for r in ref_list) else refs,
            "name": name or value or mpn or lcsc,
            "value": value, "mpn": mpn, "lcsc": lcsc, "sku": cell("sku"), "qty": qty,
            "footprint_name": footprint or package,
            "package": V.clean_package(package) or V.clean_package(footprint) or V.parse_package(text),
            "brand": cell("brand"), "supplier": cell("supplier") or shop,
            "price": round(price, 4) if price else None, "price_taxed": mark if price else None,
            "described": bool(name), **links,
            "note": ("Other part OK? " if cell("note") and heads[columns["note"]].startswith("other part ok") else "") + cell("note"),
            "category": V.guess_category(text, refs, footprint), "given_category": cell("category"),
            "place": cell("place"), "drawer": cell("drawer"), "symbol": cell("symbol"), "tags": cell("tags"), "specs": _specs(cell("specs")),
            "skip": cell("dnp").lower() not in ("", "0", "no", "false"),
            "min_qty": int(number(cell("min_qty")) or 0), "counted": cell("counted").lower() not in ("no", "plenty", "few"),
            "level": cell("counted").lower() if cell("counted").lower() in ("plenty", "few") else "",
        })
    return lines, skipped
