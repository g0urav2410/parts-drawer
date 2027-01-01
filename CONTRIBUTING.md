# Helping out

Ideas, bug reports and changes are all welcome, including from people who do not write code.

## Without code

- **A file that is read wrongly.** Open an issue with the heading row and one or two lines of it. Remove prices, names and addresses first. Real order files from DigiKey, Mouser, Farnell, RS and TME help most.
- **A part put in the wrong kind.** Tell us what you typed and where it should go.

## With code

There is nothing to build. Python's standard library runs the program and plain JavaScript draws it.

```
python app/server.py --demo --port 8138     # try your change; keeps nothing
python -m unittest discover -s tests        # must pass
```

| File | What it holds |
|---|---|
| `app/values.py` | Reading values, sizes, kinds and typed lines |
| `app/kinds.py` | The kinds a new inventory starts with |
| `app/lists.py` | Reading CSV and Excel files |
| `app/store.py` | The database and every stock rule |
| `app/kicad.py` | Footprints and symbols from KiCad |
| `app/server.py` | The local web server |
| `app/desktop.py` | The same program in a window of its own |
| `app/colours.py` | Picks clearly different colours for kinds of parts |
| `app/lights.py` | Lights in the drawers, through WLED |
| `app/web/` | The screens. `qr.js` draws the codes that phones scan |

Please keep to these:

- Add a test for each fix. For a file that is read wrongly, use its headings in the test.
- Quantities change only through `_move()`, so that history and undo stay right.
- A phone may only do what `PHONE_MAY` in `server.py` lists. Add to it with care, and test it in `tests/test_server.py`.
- No new dependencies without talking first. It should start on any computer that has Python.
- When the database layout changes, raise `VERSION` in `store.py` and add the step to `_upgrade()`. People's inventories must survive every update.
- Plain words on screen. Say what happened and what to do next.

## The Windows app

```
pip install -r requirements-app.txt pyinstaller
python -m PyInstaller packaging/parts-drawer.spec
```

The program is then in `dist/Parts Drawer`. `packaging/installer.iss` makes an installer from it with [Inno Setup](https://jrsoftware.org/isinfo.php). GitHub does both by itself for each version tag, then installs and opens the result as a test.

The app keeps a new inventory in the `Parts Drawer` folder in your own user folder. Settings can switch to another one.
