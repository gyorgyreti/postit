"""Alkalmazásikon a tálcaikon rajzából: build/postit.iconset/*.png, macOS-en build/postit.icns,
Windowson build/postit.ico (ehhez Pillow kell: pip install pillow).

Futtatás (a tároló gyökeréből): python packaging/make_icon.py
"""
import os
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
import postit_server as ps  # noqa: E402

out = os.path.join(ROOT, "build")
iconset = os.path.join(out, "postit.iconset")
os.makedirs(iconset, exist_ok=True)
for size in (16, 32, 128, 256, 512):
    ps.UI._tray_pixmap(size=size).save(os.path.join(iconset, "icon_%dx%d.png" % (size, size)))
    ps.UI._tray_pixmap(size=size * 2).save(os.path.join(iconset, "icon_%dx%d@2x.png" % (size, size)))
ps.UI._tray_pixmap(size=256).save(os.path.join(out, "postit.png"))
if sys.platform == "darwin":
    subprocess.run(["iconutil", "-c", "icns", iconset, "-o", os.path.join(out, "postit.icns")], check=True)
    print("build/postit.icns kész")
elif sys.platform == "win32":
    from PIL import Image
    big = os.path.join(iconset, "icon_256x256.png")
    ps.UI._tray_pixmap(size=256).save(big)
    Image.open(big).save(os.path.join(out, "postit.ico"),
                         sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("build/postit.ico kész")
else:
    print("PNG-ikonok kész")
