# Parts Drawer: design

A parts inventory for one person's workbench. It answers four questions:

1. Do I have this part, and where is it?
2. What did each past project use? (every old parts list, kept)
3. How many boards can I build with what is on the shelf?
4. What do I have to buy?

## References and what was taken from each

| Tool | Taken | Left out, and why |
|---|---|---|
| [Part-DB](https://docs.part-db.de/) | "How many can I build", take all parts out in one step, history you can undo | Web server install, users and permissions |
| [PartsBox](https://partsbox.com/features.html) | Shortages feed one buy list, instant search over every field, matching list lines to stock | Online account, lots and traceability |
| [Binner](https://github.com/replaysMike/Binner) | Very fast typing-in of loose parts | Supplier API keys, Windows service |

## Approaches considered

- **Install Part-DB or InvenTree.** Most features, but a server to look after, and slow entry for a pile of loose parts.
- **A spreadsheet.** Nothing to learn, but no build count, no history, and it drifts out of date.
- **A small local program (chosen).** One folder, one database file, opens in the browser, works offline.

## Who it is for

One person or a small workshop, in any country, on Windows, macOS or Linux. Not a factory: no lots, serial numbers, user accounts or approvals.

## How it is made

- Python standard library and SQLite. `openpyxl` only for reading Excel files.
- Runs on the person's own computer. No account, nothing sent out.
- `app/values.py` understands values, `app/kinds.py` lists the starting kinds, `app/lists.py` reads files, `app/store.py` holds all stock rules, `app/server.py` serves it, `app/web/` is the screen.
- All data is in `data/`. A dated backup is made on each day's first start, and the last 30 are kept. One more is made before any upgrade of the database.

## Rules

- **A part is never invented as "in stock".** Parts that come from a project's list start as *Not counted* until a number is typed.
- **Every stock change is written to history** and can be undone. Stock cannot go below zero.
- **Matching is careful.** The same part number or LCSC number is the same part. A list line with only a value and size uses a part you own with that value and size, as long as any voltage or tolerance the line names is the same. Anything looser is offered as a swap, never done silently.
- **The buy list is calculated, not stored.** To buy = needed by planned builds + keep-at-least amount - on the shelf + anything added by hand. So two projects sharing a part are counted correctly.
- **Kinds belong to the person.** Each has a *base*, one of the starting kinds, which decides how it is drawn and how its values are read. Renaming "Resistors" changes nothing else.
- **Nothing about a country is fixed.** Currency and sales tax are settings. Prices in another currency are left out of an import, not converted.
- **One part can be in several places.** The total is the truth. Each second place holds a share of it, and the rest is in the main place. Parts are taken from the main place first, unless a place is named.
- **Counting is optional.** Plenty is enough for any build and is never bought. Few is not enough for a build and goes on the buy list. Neither pretends to be a number.

## Phones

- Off until switched on. The computer's own address (127.0.0.1) works the same either way.
- Phones use a second port, open only while phone access is on, and only to addresses inside a home network.
- A phone needs a random 192-bit key. It gets it by scanning a code, and keeps it in a cookie that scripts cannot read. "Disconnect all phones" makes a new key.
- A phone can count, take, add and move parts, but cannot see folders on the computer, change settings, delete, join or export.
- It is plain HTTP, because a home address cannot have a normal certificate. The screens say so. For the same reason the page cannot use the camera, so codes are scanned with the phone's own camera app.

## Why these two came first

People who gave up on an inventory say the same thing: changing counts by hand is a chore that breaks their work ([EEVblog](https://www.eevblog.com/forum/projects/parts-inventory-system-for-the-lab/), [Arduino Forum](https://forum.arduino.cc/t/inventory-management-of-electronic-components-stock/1292514)). Part-DB users asked for a phone page with labels to scan ([request](https://git.rz.uni-jena.de/vo68rek/Part-DB-symfony/-/issues/99)).

## Look

- Subject: the steel cabinet of small drawers on a workbench. The cabinet screen is the one bold thing; the rest stays quiet.
- Colours: bench grey `#E6EAEC`, sheet `#F8FAFA`, ink `#16242E`, cabinet steel `#2B4556`, anti-static-mat teal `#1F6E7A` for actions, Kapton-tape amber for low, red for out.
- Type: Bahnschrift (the DIN lettering used on engineering labels, already in Windows) for headings, drawer labels and numbers; Segoe UI for reading.
- Part bodies are drawn to scale, so an 0402 looks smaller than an 0805.

## Not in this version

Shop barcode scanning, access from outside the home network, live supplier prices, other languages.
