# PyInstaller-leírás: macOS-en Post-it.app (menüsor-alkalmazás, Dock-ikon nélkül), Windowson
# dist/Post-it/Post-it.exe (ebből készül a telepítő: packaging/postit.iss).
# Építés (a tároló gyökeréből):  python packaging/make_icon.py && pyinstaller --noconfirm packaging/postit.spec
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
with open(os.path.join(ROOT, "postit_server.py"), encoding="utf-8") as f:
    VERSION = re.search(r"^VERSION = (\d+)", f.read(), re.M).group(1)

# A Google-kliens (google_client.json) nincs a tárolóban. Ha a POSTIT_CLIENT_JSON környezeti változó egy
# ilyen fájlra mutat (a GitHub az építéskor a GOOGLE_CLIENT_JSON titkos beállításból írja ki), beépül a
# programba, így a felhasználónak nem kell betöltenie.
datas = [(os.path.join(ROOT, "index.html"), ".")]
client = os.environ.get("POSTIT_CLIENT_JSON", "")
if client and os.path.exists(client):
    if os.path.basename(client) != "google_client.json":
        raise SystemExit("POSTIT_CLIENT_JSON: a fájl neve google_client.json legyen")
    datas.append((client, "."))

a = Analysis(
    [os.path.join(ROOT, "postit_server.py")],
    pathex=[ROOT],
    datas=datas,
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
ico = os.path.join(ROOT, "build", "postit.ico")
version_info = None
if sys.platform == "win32":  # a Post-it.exe Tulajdonságok → Részletek lapja
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    nums = (1, int(VERSION), 0, 0)
    text = "1.%s" % VERSION
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[StringFileInfo([StringTable("040E04B0", [
            StringStruct("CompanyName", "gyorgyreti"),
            StringStruct("FileDescription", "Post-it – asztali cetlik"),
            StringStruct("FileVersion", text),
            StringStruct("InternalName", "Post-it"),
            StringStruct("LegalCopyright", "Copyright (c) 2026 gyorgyreti – MIT-licenc"),
            StringStruct("OriginalFilename", "Post-it.exe"),
            StringStruct("ProductName", "Post-it"),
            StringStruct("ProductVersion", text)])]),
              VarFileInfo([VarStruct("Translation", [0x040E, 1200])])])
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Post-it", console=False,
          icon=ico if sys.platform == "win32" and os.path.exists(ico) else None, version=version_info)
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
