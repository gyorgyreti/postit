# PyInstaller-leírás: macOS-en Post-it.app (menüsor-alkalmazás, Dock-ikon nélkül).
# Építés (a tároló gyökeréből):  python packaging/make_icon.py && pyinstaller --noconfirm packaging/postit.spec
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
with open(os.path.join(ROOT, "postit_server.py"), encoding="utf-8") as f:
    VERSION = re.search(r"^VERSION = (\d+)", f.read(), re.M).group(1)

a = Analysis(
    [os.path.join(ROOT, "postit_server.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "index.html"), ".")],  # a google_client.json szándékosan nincs benne
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Post-it", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Post-it")

if sys.platform == "darwin":
    icon = os.path.join(ROOT, "build", "postit.icns")
    app = BUNDLE(
        coll,
        name="Post-it.app",
        icon=icon if os.path.exists(icon) else None,
        bundle_identifier="hu.postit.app",
        version="1.%s" % VERSION,
        info_plist={
            "CFBundleDisplayName": "Post-it",
            "CFBundleShortVersionString": "1.%s" % VERSION,
            "CFBundleVersion": VERSION,
            "LSUIElement": True,            # csak menüsor-ikon, nincs Dock-ikon
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
