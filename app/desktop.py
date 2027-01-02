"""Parts Drawer as an app: the same program in a window of its own. Needs pywebview."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request

import server

FROZEN = getattr(sys, "frozen", False)
NAME = "Parts Drawer"


def note_path():
    """Where the app remembers which folder holds the inventory."""
    base = os.environ.get("APPDATA") if os.name == "nt" else \
        os.path.expanduser("~/Library/Application Support") if sys.platform == "darwin" else \
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base or os.path.expanduser("~"), NAME, "folder.txt")


def remember(folder):
    os.makedirs(os.path.dirname(note_path()), exist_ok=True)
    with open(note_path(), "w", encoding="utf-8") as f:
        f.write(folder)


def data_folder():
    """The folder picked before, or a new one in the person's own folder."""
    try:
        with open(note_path(), encoding="utf-8") as f:
            kept = f.read().strip()
    except OSError:
        kept = ""
    if kept:
        if os.path.isdir(kept):
            return kept
        # Never start an empty inventory in silence when the real one is on a drive that is not plugged in.
        raise server.Problem(f"The folder with your parts was not found:\n\n{kept}\n\nConnect that drive and start again. "
                             f"To begin with a new folder instead, delete this file:\n\n{note_path()}")
    beside = os.path.join(os.path.dirname(server.HERE), "data")
    return beside if not FROZEN and os.path.isdir(beside) else os.path.join(os.path.expanduser("~"), NAME)


def say(text):
    """A message when there is no window yet."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, NAME, 0x30)
    else:
        print(text, file=sys.__stderr__)


class Window:
    def __init__(self, view, arguments):
        self.view, self.arguments, self.restart_with = view, arguments, None

    def show(self):
        self.view.restore()
        self.view.show()

    @staticmethod
    def open_folder(path):
        if os.name == "nt":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])

    def pick_folder(self, start):
        import webview
        got = self.view.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
        return os.path.abspath(got[0] if isinstance(got, (list, tuple)) else got) if got else ""

    def change_folder(self, now):
        folder = self.pick_folder(now)
        if not folder or os.path.normcase(folder) == os.path.normcase(os.path.abspath(now)):
            return False
        inner = os.path.join(folder, "data")  # they picked the program's folder, not the data in it
        if not os.path.exists(os.path.join(folder, "parts.db")) and os.path.exists(os.path.join(inner, "parts.db")):
            folder = inner
        if not os.path.exists(os.path.join(folder, "parts.db")) and os.listdir(folder):
            raise server.Problem("That folder has other files in it. Pick one that holds a Parts Drawer inventory, or an empty one.")
        self.restart_with = folder
        threading.Timer(0.3, self.view.destroy).start()
        return True


def call(port, name):
    r = urllib.request.Request(f"http://127.0.0.1:{port}/api/{name}", b"{}", {"X-Parts-Drawer": "1"})
    with urllib.request.urlopen(r, timeout=5) as f:
        return json.load(f)["ok"]


def run(a, data):
    import webview
    webview.settings["ALLOW_DOWNLOADS"] = True  # exported lists
    address, ours, app = f"http://localhost:{a.port}", None, None
    try:
        ours, app = server.start(data, a.port, a.demo)
    except server.Busy as e:
        if not e.ours:
            raise server.Problem(f"Another program on this computer is using what Parts Drawer needs (port {a.port}). Close it and start again.")
        if call(a.port, "show_window"):
            return None  # it is open already, and is now in front
    view = webview.create_window(NAME, address, width=1360, height=860, min_size=(420, 560), background_color="#0C4A35", text_select=True)
    if ours:
        app.window = Window(view, a)
        threading.Thread(target=ours.serve_forever, daemon=True).start()
    if a.check:
        view.events.loaded += lambda: check(view, a.check)
    try:
        # What the window itself remembers, such as light or dark, stays with the inventory.
        webview.start(private_mode=False, storage_path=os.path.join(data, "window"), icon=os.path.join(server.WEB, "icon.ico"))
    finally:
        if ours:
            ours.shutdown()
            server.stop(ours, app)
    return app.window.restart_with if ours else None


def check(view, report):
    """For automatic tests: write down what the window shows, then close it."""
    import time
    for _ in range(40):
        got = view.evaluate_js("({title: document.title, parts: S.parts.length, app: S.window, version: S.version, text: main.innerText.slice(0, 80)})")
        if got and got["title"] != NAME:
            break
        time.sleep(0.25)
    with open(report, "w", encoding="utf-8") as f:
        json.dump(got, f)
    view.destroy()


def main():
    ap = argparse.ArgumentParser(description="Parts Drawer in its own window")
    ap.add_argument("--data", help="the folder that holds the inventory")
    ap.add_argument("--port", type=int, default=server.PORT)
    ap.add_argument("--demo", action="store_true", help="try it with made-up parts; nothing is kept")
    ap.add_argument("--check", metavar="FILE", help=argparse.SUPPRESS)
    a = ap.parse_args()
    try:
        if a.demo:
            with tempfile.TemporaryDirectory(prefix="parts-drawer-demo-", ignore_cleanup_errors=True) as folder:
                run(a, folder)
            return 0
        data = os.path.abspath(a.data) if a.data else data_folder()
        os.makedirs(data, exist_ok=True)
        if FROZEN:  # there is no black window to print into
            sys.stdout = sys.stderr = open(os.path.join(data, "log.txt"), "w", encoding="utf-8", buffering=1)
        other = run(a, data)
        if other:
            remember(other)
            again = [sys.executable] if FROZEN else [sys.executable, os.path.abspath(__file__)]
            subprocess.Popen([*again, "--port", str(a.port)])
        return 0
    except server.Problem as e:
        say(str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
