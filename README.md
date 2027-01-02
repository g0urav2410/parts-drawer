# Parts Drawer

Know what electronic parts you have, where they are, and what you can build with them.

For makers, repairers, students and small workshops. It runs on your own computer, works without internet, and needs no account.

![The home screen: search, your shelf at a glance, what you can build and what is low](docs/images/home.jpg)

## What it does

- **Fast typing.** `10k 0603 x50 in A3` is a complete entry. It works out the kind, size, amount and drawer, and offers to add to a part you already have.
- **No need to count everything.** Mark a part Plenty, Few or None with one tap. Plenty is enough for any build, and Few goes on the buy list. Count exactly only where it matters.
- **Works from your phone.** Scan a code once, then count and take parts while you stand at the drawers. Labels can carry a code that opens their drawer.
- **Finds things the way you say them.** `0.1uF`, `100nF` and `104` find the same capacitor. `4k7` finds `4.7k`.
- **Shows your storage.** Cabinets are drawn drawer by drawer, with the parts lying in them, so you see what is nearly empty. Boxes and bags have names. One part can be in several places, each with its own amount.
- **Lights up the drawer.** With an LED strip and a [WLED](https://kno.wled.ge) controller, the right drawer glows when you look for a part. For a project, each part has its own colour. [How to set it up](docs/LIGHTS.md).
- **Keeps every project's parts list.** See how many you can build, what is short, and take the parts off the shelf in one step.
- **Writes the buy list.** From the boards you plan and the parts running low.
- **Remembers.** Every stock change is in the history and can be undone. A backup is made on each day you use it.
- **Shows your shelf at a glance.** The home screen draws a resistor whose bands are your kinds of parts, as wide as the stock you have. Each kind has its own colour everywhere.
- **Fits your workshop.** 29 kinds of parts, from resistors to screws. Rename them, choose which details each keeps, or add your own.
- **The same on all your computers.** Share your inventory through Google Drive, OneDrive, Dropbox or any folder that is kept in step. It is a backup away from your computer, too. [How to set it up](docs/SYNC.md).
- **Works with KiCad.** Parts carry a footprint, symbol and datasheet, and your shelf can appear as a library inside KiCad.

| | |
|---|---|
| ![Drawers show how full they are](docs/images/storage.jpg) | ![A part and its details](docs/images/part.jpg) |
| ![A project and what is missing](docs/images/project.jpg) | <img src="docs/images/phone.jpg" alt="Counting on a phone, one card at a time" width="260"> |

## Get it

**Windows 10 and 11, 64-bit:** [download the installer](https://github.com/g0urav2410/parts-drawer/releases/latest), open it, and you are done. No Python needed. The app is not signed, so Windows may say it does not know the publisher. Choose "More info", then "Run anyway".

**macOS, Linux, or from the source:** follow the steps below.

## Try it

You need [Python](https://www.python.org/downloads/) 3.11 or newer.

```
git clone https://github.com/g0urav2410/parts-drawer.git
cd parts-drawer
python app/server.py --demo
```

The demo has made-up parts and keeps nothing.

## Use it from the source

As an app with its own window:

```
pip install -r requirements-app.txt
python app/desktop.py
```

Or in your browser, with nothing to install but Python:

| System | Start |
|---|---|
| Windows | Double-click `Start Parts Drawer.bat` |
| macOS, Linux | `sh start.sh` |

It then opens at http://localhost:8137. To read Excel files as well as CSV, run `pip install openpyxl` once.

The home screen shows the three steps to get going: bring in your lists, say where you keep things, and count.

To build the Windows app yourself, see [CONTRIBUTING.md](CONTRIBUTING.md#the-windows-app).

## Bringing in what you already have

Drop any of these on the Projects screen:

- a parts list from KiCad, JLCPCB, or your own CSV or Excel sheet
- an order file from a shop. LCSC's layout is known exactly. DigiKey, Mouser and others are recognised by their column names
- your own stock sheet, with places and drawers

If a column is read wrongly, pick the right one before saving. Prices in another currency are left out instead of being mixed up. There are samples in [examples](examples).

## Your data

Everything is in the `data` folder: one SQLite file, your attached PDFs and photos, and the backups. Git ignores that folder. Settings can export all parts as a sheet, which any Parts Drawer can read back.

To use the same inventory on several computers, turn that on in Settings. Your parts lists and datasheets then also go to the cloud folder you picked. [The guide](docs/SYNC.md) says what is in it. Do not put the `data` folder itself into a cloud folder.

The program listens only to your own computer, until you turn on phone access in Settings. Then it also answers phones on your home network that have scanned your code. That connection is not encrypted, so use it only on a network you trust, and never forward its port to the internet.

## Not tried yet

Tell us how it goes if you try one of these:

- the app window on macOS and Linux (the automatic tests cover the rest of the program there)
- the KiCad library inside KiCad. It follows KiCad's documented format
- lights in the drawers on a real LED strip. They were only tested with a pretend WLED controller
- sharing between two real computers. It was tried with Google Drive on one computer that played both, and with many made-up cases. OneDrive and Dropbox were not tried
- phone access from a real phone. It was only checked at phone size on a computer
- real order files from DigiKey and Mouser

## Not there yet

- Scanning the barcodes on shop bags
- Use from outside your home network
- Prices and datasheets fetched from shops
- Other languages

Help with any of these is welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and [how it is designed](docs/DESIGN.md).

## Licence

[MIT](LICENSE). Use it, change it, share it.
