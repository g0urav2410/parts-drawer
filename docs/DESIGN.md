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
- Runs on the person's own computer. No account, and nothing is sent out unless the person shares the inventory through a cloud folder.
- `app/values.py` understands values, `app/kinds.py` lists the starting kinds, `app/lists.py` reads files, `app/store.py` holds all stock rules, `app/sync.py` shares it between computers, `app/server.py` serves it, `app/web/` is the screen.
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

## Lights in the drawers

- Speaks WLED instead of a protocol of its own. WLEDger, InvenTree's locator and Pick-n-Light use WLED too, so people can keep the hardware they have. Their code is not used here.
- Setting it up asks only what cannot be worked out. Controllers are found by themselves, and the lights per row come from the strip's length.
- The link between drawer and light is calculated from the corner and the direction, not typed in for each drawer. A test walks through the drawers.
- Seven colours at most at a time, because more are hard to tell apart on real LEDs. The screen also names the colour in words.
- Lights go off by themselves, also when the program closes, and the strip gets its former state back.
- Phones can light a drawer, but cannot see or change the controller's address.

## The same inventory on several computers

Ways considered:

- **The live database in a cloud folder.** Nothing to build, but cloud apps ignore the locks of a database and can copy it half written.
- **Signing in to Google.** Works without the Drive app, but for one service only, and the project would have to register and look after an access to Google.
- **Whole copies through any folder that is kept in step (chosen).** Works with every cloud service and with Syncthing, without an account or a key in this program.

How it works:

- Each computer writes only its own file, so two computers never write the same one. Files are written beside the old one and then swapped.
- Each copy says which copies of the other computers it already includes (a version vector). A copy with nothing new is ignored. One that adds to ours is taken over, after a local backup. If both sides changed, the person is asked. Clocks play no part in this.
- Two inventories are never merged by themselves. Adding up stock counts from two sides would give numbers that nobody counted.
- Two copies with the same content are equal, whoever wrote them. Footprints that the program suggests by itself do not count as a change.
- The phone key and the KiCad folders are removed from the copy before it leaves the computer.
- A copy is checked before it is used: its checksum, its structure, and that it holds no code that would run by itself.
- While an inventory is exchanged, no request is being answered. A screen that still shows the old one is told to look again before it can change anything.
- If the cloud folder is gone, it is not made again by itself, because the cloud app may simply not be running.

## The app window

`app/desktop.py` opens the same screens in a window with pywebview, which uses the browser engine already in the system. The program behind it is unchanged, so KiCad and phones work the same way. Starting it twice brings the first window forward. If the folder with the inventory is missing, for example on a drive that is not plugged in, it says so and never starts an empty one.

## Look

- Subject: a circuit board. Solder-mask green, gold pads for the things you press, white silkscreen lettering.
- Two bold things: the resistor on the home screen, whose bands are your kinds of parts, and the cabinet, whose drawers show how full they are. The rest stays quiet.
- Every kind of part has one colour, the same shade on every screen: the resistor's bands, the part pictures and the drawer labels. There are 32, chosen by calculation to be as far apart as possible. A kind gets its colour with its first part: the free one that differs most from those in use, or another the person picks.
- The bands are as wide as there is stock: each part counts for something, and more the more pieces there are. A square root keeps one big reel from pushing the rest off. A name sits under its band only where it fits. The others are listed below, and a long list is folded. Colour is never the only sign: there is always a word too.
- Type: Bahnschrift (the DIN lettering used on engineering labels, already in Windows) for headings, drawer labels and numbers; Segoe UI for reading.
- Text has a contrast of at least 4.5 to 1, in light and in dark.
- Part bodies keep their order of size, so an 0402 looks smaller than an 0805.

## Not in this version

Shop barcode scanning, two people changing the inventory at the same moment, access from outside the home network, live supplier prices, other languages.
