# PyInstaller recipe: python -m PyInstaller packaging/parts-drawer.spec
import os

root = os.path.dirname(SPECPATH)
app = os.path.join(root, "app")
a = Analysis([os.path.join(app, "desktop.py")], pathex=[app],
             datas=[(os.path.join(app, "web"), "web"), (os.path.join(root, "examples"), "examples")],
             hiddenimports=["demo", "openpyxl"], excludes=["tkinter", "PIL", "numpy", "unittest"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Parts Drawer", console=False, icon=os.path.join(app, "web", "icon.ico"))
COLLECT(exe, a.binaries, a.datas, name="Parts Drawer")
