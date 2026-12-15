"""Cetliablak képernyő nélkül (offscreen): szövegterület, átméretezés a sarokból szerkesztés közben.

Futtatás: python tests/test_note_ui.py
"""
import importlib.util, os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "postit_server.py")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(tempfile.gettempdir(), "postit_note.png")
d = tempfile.mkdtemp()
spec = importlib.util.spec_from_file_location("ps", SRC)
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)
for k in ("DATA_FILE", "SYNC_FILE", "TOKEN_FILE", "CLIENT_FILE", "SETTINGS_FILE", "LOG_FILE"):
    setattr(ps, k, os.path.join(d, os.path.basename(getattr(ps, k))))
ps.DATA_DIR = d
sys.excepthook = sys.__excepthook__
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
app = QApplication([])
bridge = ps.Bridge()
store = ps.Store(notify=bridge.sync.emit)
ui = ps.UI(app, store, bridge, "http://x/")
text = "CHURN DM (Direkt Marketing) kinél van?\n\nmodifyCustomer\ncutCutDG üzenetek...\nKi fogadja?" + "".join("\nsor %d" % i for i in range(6, 40))
n = store.create({"text": text, "color": "#dcc2ff", "x": 100, "y": 100, "w": 300, "h": 220, "rotation": 0})
app.processEvents()
win = ui.windows[n["id"]]
item = win.item
r = item.text_rect()
print("szövegterület alja: %.0f, papír alja: %d, különbség: %.0f px (korábban %d)" % (r.bottom(), item.h, item.h - r.bottom(), ps.GRIP + 6 - 6 + 0))
assert item.h - r.bottom() <= 8, "a szövegterület nem ér le az aljáig"
win.grab().save(OUT)
px = item.editor.font().pixelSize()
print("betűméret: 12 ->", px, "képpont")
assert px == 16, "a betűméret minden rendszeren képpontban azonos legyen (12 pt = 16 px)"

# Szerkesztés közben: húzás a jobb alsó sarokból -> átméretez
item.start_edit()
app.processEvents()
assert item.editing
vp = item.editor.viewport()
sb = item.editor.verticalScrollBar()
view = win.viewport()
def at(ipt):  # a cetli koordinátáiból a nézet koordinátáiba
    return win.mapFromScene(item.mapToScene(ipt))
def drag(ipt, dx=30, dy=25):
    p = at(ipt)
    QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, p)
    for i in range(1, 6):
        QTest.mouseMove(view, p + QPoint(dx * i // 5, dy * i // 5))
    QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, p + QPoint(dx, dy))
    app.processEvents()
for name, ipt in (("szövegmező", lambda: QPointF(item.w - 24, item.h - 9)),
                  ("görgetősáv", lambda: QPointF(item.w - 13, item.h - 9))):
    pt = ipt()
    target = item.proxy.widget().childAt(item.proxy.mapFromParent(pt).toPoint())
    print(name, "alatti widget:", type(target).__name__, "| görgetősáv látszik:", sb.isVisible(),
          "| sarokban:", item.grip_rect().contains(pt))
    w0, h0 = store.get(n["id"])["w"], store.get(n["id"])["h"]
    drag(pt)
    w1, h1 = store.get(n["id"])["w"], store.get(n["id"])["h"]
    print("  %dx%d -> %dx%d, szerkesztés marad: %s" % (w0, h0, w1, h1, item.editing))
    assert w1 > w0 and h1 > h0, name + ": nem méretez át"

# Szöveg közepén húzás: kijelölés, nem átméretezés
w0, h0 = store.get(n["id"])["w"], store.get(n["id"])["h"]
drag(QPointF(60, 80), 80, 0)
assert (store.get(n["id"])["w"], store.get(n["id"])["h"]) == (w0, h0), "szövegben húzás átméretezett"
print("szövegben húzás: kijelölt szöveg:", repr(item.editor.textCursor().selectedText()[:20]), "| nincs átméretezés")
QTest.mouseMove(view, at(QPointF(item.w - 24, item.h - 9))); app.processEvents()
c1 = vp.cursor().shape()
QTest.mouseMove(view, at(QPointF(60, 80))); app.processEvents()
c2 = vp.cursor().shape()
print("kurzor a sarokban:", c1, "| a szövegen:", c2)
assert c1 == Qt.SizeFDiagCursor and c2 == Qt.IBeamCursor
# Nem szerkesztés közben is működik a sarok (régi út)
item.stop_edit(); app.processEvents()
w0, h0 = store.get(n["id"])["w"], store.get(n["id"])["h"]
drag(QPointF(item.w - 24, item.h - 9))
print("szerkesztésen kívül: %dx%d -> %s" % (w0, h0, (store.get(n["id"])["w"], store.get(n["id"])["h"])))
assert store.get(n["id"])["w"] > w0
win.grab().save(OUT.replace(".png", "_after.png"))
print("OK")
