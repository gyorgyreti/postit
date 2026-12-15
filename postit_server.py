#!/usr/bin/env python3
"""
Post-it szerver Windowsra és macOS-re – egyetlen Python fájl.

- A post-iteket Qt (PySide6) ablakokként jeleníti meg: mindig felül,
  forgathatóan, árnyékkal, papírhatással.
- Egy kis HTTP szervert futtat (alapból http://127.0.0.1:8765), amely
  kiszolgálja az index.html vezérlőt és egy JSON API-t.
- A post-itek a notes.json fájlba mentődnek (a szkript mellé; telepített változatnál a
  felhasználó adatmappájába: %APPDATA%\\Post-it, ill. ~/Library/Application Support/Post-it).

Függőség:  pip install PySide6        (a start.bat ezt magától elintézi)

Indítás:   pythonw postit_server.py          (konzolablak nélkül)
           python  postit_server.py --no-browser --port 8765

API:
  GET    /api/version
  GET    /api/settings               -> {"autostart": bool}
  PATCH  /api/settings               -> {"autostart": bool, "clickthrough": bool, "tooltips": bool}
  GET    /api/notes                  -> {"rev": n, "notes": [...]}
  POST   /api/notes                  -> új post-it (opcionális mezők a body-ban)
  PATCH  /api/notes/<id>             -> mezők módosítása
  DELETE /api/notes/<id>             -> törlés
  POST   /api/notes/<id>/reset       -> látható helyre teszi a post-itet
  POST   /api/notes/all              -> minden post-it módosítása (pl. {"visible": false})
  POST   /api/hide_all               -> {"on": true|false}: minden cetli ideiglenes elrejtése / visszahozása
                                        (a cetlik "visible" beállítása nem változik)
  POST   /api/arrange                -> rendezés: {"mode": "grid"|"cascade"|"right"|"top"|
                                                   "color"|"board"|"straighten"}
  POST   /api/shutdown               -> program leállítása
  GET    /api/sync                   -> Google-szinkron állapota
  POST   /api/sync/login             -> {"url": ...}: a Google bejelentkező oldala
  POST   /api/sync/client            -> a google_client.json tartalmának betöltése
  POST   /api/sync/now               -> szinkron azonnal
  POST   /api/sync/logout            -> kijelentkezés (a cetlik a gépen maradnak)
  GET    /oauth/callback             -> ide irányít vissza a Google

Mezők: text, color (#rrggbb), x, y, w, h, rotation (-180..180 fok), opacity (0.2-1),
       topmost (bool), visible (bool), done (bool – kész), font_size (8-48)
"""

import argparse
import base64
import hashlib
import json
import math
import os
import random
import re
import secrets
import socket
import ssl
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = 13

IS_MAC = sys.platform == "darwin"
FROZEN = getattr(sys, "frozen", False)  # telepített (PyInstallerrel csomagolt) változat
HERE = os.path.dirname(os.path.abspath(__file__))
RES_DIR = getattr(sys, "_MEIPASS", HERE)  # a programmal együtt szállított fájlok (index.html)


def _data_dir():
    """Forrásból futtatva a program mappája; telepített változatnál a felhasználó adatmappája
    (az alkalmazás mappája ott nem írható, és frissítéskor lecserélődik)."""
    if not FROZEN:
        return HERE
    if IS_MAC:
        d = os.path.expanduser("~/Library/Application Support/Post-it")
    elif sys.platform == "win32":
        d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Post-it")
    else:
        d = os.path.join(os.path.expanduser("~/.local/share"), "Post-it")
    os.makedirs(d, exist_ok=True)
    return d


DATA_DIR = _data_dir()
DATA_FILE = os.path.join(DATA_DIR, "notes.json")
HTML_FILE = os.path.join(RES_DIR, "index.html")
LOG_FILE = os.path.join(DATA_DIR, "postit.log")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
SYNC_FILE = os.path.join(DATA_DIR, "sync.json")             # szinkron állapota: törlések, gépazonosító
TOKEN_FILE = os.path.join(DATA_DIR, "google_token.json")    # bejelentkezés (Windowson DPAPI, Macen Keychain)
CLIENT_FILE = os.path.join(DATA_DIR, "google_client.json")  # a Google Cloud Console-ból letöltött OAuth-kliens

# Közös tartalom és közös megjelenés (szinkronizálódik, külön időbélyeggel: updated / look_updated).
# A hely (x, y) gépenként külön marad (más a képernyő); új cetlinél a létrehozó gépé a kiinduló érték.
CONTENT_KEYS = ("text", "done")
SHARED_LOOK_KEYS = ("color", "w", "h", "rotation", "opacity", "font_size", "topmost")
LOOK_KEYS = SHARED_LOOK_KEYS + ("x", "y")
TOMBSTONE_DAYS = 90  # ennyi ideig emlékszünk egy törlésre (hogy egy másik gép ne hozza vissza)

# Átkattintható mód: ennyire halványodnak el a post-itek, és ekkora lyuk nyílik az egér körül
CT_OPACITY = 1.0  # átkattintható módban nem halványodik (1.0 = változatlan)
CT_RADIUS = 400

# Választható gyorsbillentyűk (az első az alapértelmezett).
if IS_MAC:
    # Cmd+Shift+N/H/K foglalt (Finder, Chrome…), ezért Ctrl+Cmd; az Option (Alt) a magyar
    # billentyűzeten írásjelekhez kell, egyedül nem használjuk.
    HOTKEY_CHOICES = {
        "hotkey_new": ["ctrl+cmd+n", "ctrl+alt+cmd+n", "ctrl+shift+f9", ""],
        "hotkey_toggle": ["ctrl+cmd+h", "ctrl+alt+cmd+h", "ctrl+shift+f10", ""],
        "hotkey_clickthrough": ["ctrl+cmd+k", "ctrl+alt+cmd+k", "ctrl+shift+f11", ""],
    }
else:
    # Ctrl+Alt kombinációk szándékosan nincsenek: magyar billentyűzeten a Ctrl+Alt = AltGr,
    # azzal írásjeleket gépelünk.
    HOTKEY_CHOICES = {
        "hotkey_new": ["win+shift+n", "win+alt+n", "ctrl+shift+f9", ""],
        "hotkey_toggle": ["win+shift+h", "win+alt+h", "ctrl+shift+f10", ""],
        "hotkey_clickthrough": ["win+shift+k", "win+alt+k", "ctrl+shift+f11", ""],
    }

APP_SETTINGS = {"clickthrough": False, "tooltips": True}
APP_SETTINGS.update({key: choices[0] for key, choices in HOTKEY_CHOICES.items()})


def load_app_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        for key, default in (("clickthrough", False), ("tooltips", True)):
            APP_SETTINGS[key] = bool(data.get(key, default))
        for key, choices in HOTKEY_CHOICES.items():
            if data.get(key) in choices:
                APP_SETTINGS[key] = data[key]
    except (OSError, ValueError):
        pass


def save_app_settings():
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(APP_SETTINGS, f, ensure_ascii=False, indent=2)


def replace_file(src, dst):
    """os.replace, de Windowson pár újrapróbával: ha egy másik program (víruskereső, keresőindexelő,
    felhőszinkron) épp olvassa a célfájlt, a csere egy pillanatra „hozzáférés megtagadva” hibát ad."""
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.05 * (attempt + 1))


def log_exception(exc_type, exc, tb):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "".join(traceback.format_exception(exc_type, exc, tb)) + "\n")


sys.excepthook = log_exception

try:
    from PySide6.QtCore import QAbstractNativeEventFilter, QEasingCurve, QObject, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
    from PySide6.QtGui import (QColor, QCursor, QFont, QGuiApplication, QIcon, QLinearGradient,
                               QPainter, QPainterPath, QPen, QPixmap, QRadialGradient)
    from PySide6.QtWidgets import (QApplication, QGraphicsItem, QGraphicsObject, QGraphicsProxyWidget,
                                   QGraphicsScene, QGraphicsView, QMenu, QMessageBox,
                                   QPlainTextEdit, QSystemTrayIcon, QWidget)
except ImportError:
    log_exception(*sys.exc_info())
    print("Hiányzik a PySide6. Telepítsd:  python -m pip install PySide6", file=sys.stderr)
    sys.exit(1)


DEFAULTS = {
    "text": "",
    "color": "#fff799",
    "x": None,
    "y": None,
    "w": 260,
    "h": 240,
    "rotation": 0.0,
    "opacity": 1.0,
    "topmost": True,
    "visible": True,
    "done": False,
    "font_size": 12,
}

PALETTE = {
    "Sárga": "#fff799",
    "Rózsaszín": "#ffb8d9",
    "Zöld": "#c2f5b5",
    "Kék": "#b3dcff",
    "Narancs": "#ffd08a",
    "Lila": "#dcc2ff",
}

ARRANGE_MODES = ("grid", "cascade", "right", "top", "color", "board", "straighten")

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def natural_tilt(limit=4.0):
    """Kis véletlen döntés (legalább ~0.8°, hogy látszódjon)."""
    r = random.uniform(0.8, limit)
    return round(r if random.random() < 0.5 else -r, 1)


def clean(data):
    """Csak az ismert mezőket engedi át, ésszerű értéktartományba szorítva."""
    out = {}
    if not isinstance(data, dict):
        return out
    for key, val in data.items():
        try:
            if key == "text":
                out[key] = str(val)
            elif key == "color" and isinstance(val, str) and HEX_RE.match(val):
                out[key] = val.lower()
            elif key in ("x", "y"):
                out[key] = None if val is None else int(round(float(val)))
            elif key == "w":
                out[key] = max(150, min(2000, int(val)))
            elif key == "h":
                out[key] = max(100, min(2000, int(val)))
            elif key == "rotation":
                r = float(val)
                r = (r + 180.0) % 360.0 - 180.0
                out[key] = round(r, 1)
            elif key == "opacity":
                out[key] = max(0.2, min(1.0, float(val)))
            elif key in ("topmost", "visible", "done"):
                out[key] = bool(val)
            elif key == "font_size":
                out[key] = max(8, min(48, int(val)))
        except (TypeError, ValueError):
            pass
    return out


# ---------------------------------------------------------------------------
# Adattár (szálbiztos)
# ---------------------------------------------------------------------------
class Store:
    def __init__(self, notify):
        self.lock = threading.RLock()
        self.notes = {}  # id -> dict (beszúrási sorrendben)
        self.rev = 0
        self.notify = notify  # notify(nid): a megjelenítő frissítése
        self.deleted = {}     # id -> törlés ideje (a szinkronhoz)
        self.meta = {}        # sync.json: gépazonosító, a távoli fájl verziója stb.
        self.author = ""      # a bejelentkezett Google-fiók e-mail-címe (ki módosította utoljára)
        self.on_content = None  # tartalmi változáskor hívódik (a szinkron indításához)
        self.account = ""     # melyik fiók cetlijei látszanak ("" = helyi, fiók nélkül)
        self.data_file, self.meta_file = self.paths("")
        self._load()
        self._load_meta()

    # --- fiókok: mindegyiknek külön cetlikészlete van ezen a gépen ---
    @staticmethod
    def paths(account):
        """A fiók fájljai. A fájlnévben az e-mail-cím lenyomata áll, nem maga a cím."""
        if not account:
            return DATA_FILE, SYNC_FILE
        key = hashlib.sha256(account.strip().lower().encode("utf-8")).hexdigest()[:12]
        return os.path.join(DATA_DIR, "notes-%s.json" % key), os.path.join(DATA_DIR, "sync-%s.json" % key)

    @staticmethod
    def _has_account_profiles():
        import glob
        return bool(glob.glob(os.path.join(DATA_DIR, "notes-*.json")))

    def use_account(self, account):
        """Átváltás egy fiók cetlijeire ("" = helyi készlet). A gép legelső bejelentkezésekor a
        meglévő helyi cetlik ehhez a fiókhoz kerülnek (így a korábbi cetlik nem vesznek el)."""
        account = (account or "").strip().lower()
        with self.lock:
            if account == self.account:
                return
            data_file, meta_file = self.paths(account)
            adopt = (account and not self.account and not os.path.exists(data_file)
                     and not self._has_account_profiles())
            old_ids = list(self.notes)
            machine = self.meta.get("machine")
            if adopt:
                self.account, self.data_file, self.meta_file = account, data_file, meta_file
                self._save()
                self._save_meta()
                legacy_data, legacy_meta = self.paths("")
                for path, content in ((legacy_data, []), (legacy_meta, {"machine": machine})):
                    with open(path + ".tmp", "w", encoding="utf-8") as f:
                        json.dump(content, f)
                    replace_file(path + ".tmp", path)
                self.rev += 1
                return
            self.account, self.data_file, self.meta_file = account, data_file, meta_file
            self.notes, self.deleted, self.meta = {}, {}, {}
            self._load()
            self._load_meta()
            if machine:
                self.meta["machine"] = machine  # a gépazonosító fióktól független
            self.rev += 1
            new_ids = list(self.notes)
        for nid in old_ids + [n for n in new_ids if n not in old_ids]:
            self.notify(nid)  # a régi fiók cetlijei eltűnnek, az újéi megjelennek

    def _load_meta(self):
        try:
            with open(self.meta_file, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.deleted = {str(k): float(v) for k, v in (data.pop("deleted", None) or {}).items()}
                self.meta = data
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        if not self.meta.get("machine"):
            self.meta["machine"] = uuid.uuid4().hex[:12]
            self._save_meta()

    def _save_meta(self):
        tmp = self.meta_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(self.meta, deleted=self.deleted), f, ensure_ascii=False, indent=2)
        replace_file(tmp, self.meta_file)

    def set_meta(self, **kw):
        with self.lock:
            if any(self.meta.get(k) != v for k, v in kw.items()):
                self.meta.update(kw)
                self._save_meta()

    def _touch(self, note):
        """Tartalmi módosítás: idő és szerző (ütközésnél cetlinként a frissebb nyer)."""
        note["updated"] = round(time.time(), 3)
        note["by"] = self.author

    def _load(self):
        if not os.path.exists(self.data_file):
            return
        try:
            with open(self.data_file, encoding="utf-8") as f:
                items = json.load(f)
            for item in items:
                nid = str(item.get("id") or uuid.uuid4().hex[:8])
                note = dict(DEFAULTS)
                if "rotation" not in item:  # régebbi mentés: kap egy kis döntést
                    note["rotation"] = natural_tilt()
                note.update(clean(item))
                note["id"] = nid
                try:
                    note["updated"] = float(item.get("updated") or 0)
                except (TypeError, ValueError):
                    note["updated"] = 0.0
                note["by"] = str(item.get("by") or "")
                try:
                    note["look_updated"] = float(item.get("look_updated") or 0)
                except (TypeError, ValueError):
                    note["look_updated"] = 0.0
                self.notes[nid] = note
        except Exception:
            log_exception(*sys.exc_info())

    def _save(self):
        tmp = self.data_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(list(self.notes.values()), f, ensure_ascii=False, indent=2)
        replace_file(tmp, self.data_file)

    def _changed(self, nid, notify, content=False):
        self.rev += 1
        self._save()
        if content and self.on_content:
            self.on_content()
        if notify:
            self.notify(nid)

    def snapshot(self):
        with self.lock:
            return {"rev": self.rev, "notes": [dict(n) for n in self.notes.values()]}

    def ids(self):
        with self.lock:
            return list(self.notes.keys())

    def get(self, nid):
        with self.lock:
            n = self.notes.get(nid)
            return dict(n) if n else None

    def create(self, data=None):
        with self.lock:
            nid = uuid.uuid4().hex[:8]
            note = dict(DEFAULTS)
            note["rotation"] = natural_tilt()  # mint a valóságban: sosem teljesen egyenes
            note.update(clean(data or {}))
            note["id"] = nid
            self._touch(note)
            self.notes[nid] = note
            self._changed(nid, True, content=True)
            return dict(note)

    def update(self, nid, data, notify=True):
        with self.lock:
            note = self.notes.get(nid)
            if note is None:
                return None
            changes = clean(data)
            if any(note.get(k) != v for k, v in changes.items()):
                content = any(k in CONTENT_KEYS and note.get(k) != v for k, v in changes.items())
                look = any(k in SHARED_LOOK_KEYS and note.get(k) != v for k, v in changes.items())
                note.update(changes)
                if content:
                    self._touch(note)
                if look:
                    note["look_updated"] = round(time.time(), 3)
                self._changed(nid, notify, content or look)
            return dict(note)

    def update_all(self, data):
        with self.lock:
            for nid, note in list(self.notes.items()):
                if note.get("done") and data.get("visible"):
                    continue  # a "Mind mutat" a kész cetliket nem hozza elő
                self.update(nid, data)
            return self.snapshot()

    def delete(self, nid):
        with self.lock:
            if self.notes.pop(nid, None) is None:
                return False
            self.deleted[nid] = round(time.time(), 3)
            self._save_meta()
            self._changed(nid, True, content=True)
            return True

    # --- szinkron ---
    def sync_view(self):
        """A helyi tartalom a szinkronhoz: id -> bejegyzés (törlésnél {"deleted": True, ...})."""
        with self.lock:
            out = {nid: {"deleted": True, "updated": t} for nid, t in self.deleted.items()}
            for nid, n in self.notes.items():
                out[nid] = {"text": n["text"], "done": n["done"], "updated": n.get("updated", 0.0),
                            "by": n.get("by", ""), "look": {k: n[k] for k in LOOK_KEYS},
                            "look_updated": n.get("look_updated", 0.0)}
            return out

    def apply_remote(self, entries):
        """A szinkronban nyertes távoli bejegyzések átvétele. Ha közben helyben frissebb
        módosítás történt, az marad (a következő szinkron feltölti)."""
        changed = []
        with self.lock:
            for nid, e in entries.items():
                cur = self.notes.get(nid)
                if e.get("deleted") or cur is None:
                    cur_t = cur.get("updated", 0.0) if cur else self.deleted.get(nid, 0.0)
                    if e["updated"] < cur_t:
                        continue
                if e.get("deleted"):
                    self.deleted[nid] = e["updated"]
                    if cur is not None:
                        del self.notes[nid]
                        changed.append(nid)
                    continue
                self.deleted.pop(nid, None)
                done = bool(e["done"])
                lu = float(e.get("look_updated") or 0)
                if cur is None:  # új cetli egy másik gépről: az ottani megjelenéssel (és hellyel) indul
                    cur = dict(DEFAULTS)
                    cur.update(clean(e.get("look") or {}))
                    cur.update(id=nid, visible=not done, look_updated=lu)
                    self.notes[nid] = cur
                else:
                    if lu >= cur.get("look_updated", 0.0):  # közös megjelenés (a hely nem)
                        shared = {k: v for k, v in clean(e.get("look") or {}).items() if k in SHARED_LOOK_KEYS}
                        cur.update(shared, look_updated=max(lu, cur.get("look_updated", 0.0)))
                    if e["updated"] < cur.get("updated", 0.0):  # helyben frissebb a tartalom: marad
                        changed.append(nid)
                        continue
                    if cur["done"] != done:  # másik gépen lett kész / visszavonva
                        cur["visible"] = not done
                cur.update(text=str(e["text"]), done=done, updated=e["updated"], by=str(e.get("by", "")))
                changed.append(nid)
            self._save_meta()
            if changed:
                self.rev += 1
                self._save()
        for nid in changed:
            self.notify(nid)
        return len(changed)

    def prune_deleted(self, cutoff):
        with self.lock:
            old = [nid for nid, t in self.deleted.items() if t < cutoff]
            for nid in old:
                del self.deleted[nid]
            if old:
                self._save_meta()


# ---------------------------------------------------------------------------
# Megjelenítés (Qt, a fő szálon)
# ---------------------------------------------------------------------------
HEADER = 26      # fejléc magassága
MARGIN = 30      # hely az árnyéknak az ablakban
CURL = 18        # felpöndörödött sarok mérete
GRIP = 24        # átméretező terület a jobb alsó sarokban


def shade(hex_color, factor=1.0, alpha=255):
    c = QColor(hex_color)
    return QColor(max(0, min(255, int(c.red() * factor))),
                  max(0, min(255, int(c.green() * factor))),
                  max(0, min(255, int(c.blue() * factor))), alpha)


def rot(vx, vy, deg):
    """Vektor elforgatása (képernyő-koordináták, y lefelé, pozitív = óramutató)."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return vx * c - vy * s, vx * s + vy * c


class Bridge(QObject):
    """Szálak közötti hívások a Qt fő szálára."""
    sync = Signal(str)
    reset = Signal(str)
    arrange = Signal(str)
    quit = Signal()
    settings = Signal()
    hotkey = Signal(str)   # "new" / "toggle" / "unhide" / "clickthrough"
    hotkeys_reload = Signal()  # macOS: a gyorsbillentyűk újraregisztrálása a fő szálon


class HoleItem(QGraphicsItem):
    """Átkattintható módban az egér körül "kiradírozza" a post-itet (szöveggel együtt)."""

    def __init__(self):
        super().__init__()
        self.center = None
        self.setZValue(1000)
        self.setAcceptedMouseButtons(Qt.NoButton)

    def boundingRect(self):
        return QRectF(-3000, -3000, 6000, 6000)

    def set_center(self, pt):
        if pt != self.center:
            self.center = pt
            self.update()

    def paint(self, painter, option, widget=None):
        if self.center is None:
            return
        g = QRadialGradient(self.center, CT_RADIUS)
        g.setColorAt(0.0, QColor(0, 0, 0, 255))
        g.setColorAt(0.55, QColor(0, 0, 0, 255))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setCompositionMode(QPainter.CompositionMode_DestinationOut)
        painter.setPen(Qt.NoPen)
        painter.setBrush(g)
        painter.drawEllipse(self.center, CT_RADIUS, CT_RADIUS)


class DoneOverlay(QGraphicsItem):
    """A kész-animáció külön rétegen, a szövegmező FÖLÖTT."""

    def __init__(self, note_item):
        super().__init__(note_item)
        self.note_item = note_item
        self.setZValue(10)
        self.setAcceptedMouseButtons(Qt.NoButton)

    def resync(self):
        self.prepareGeometryChange()

    def boundingRect(self):
        return QRectF(0, 0, self.note_item.w, self.note_item.h)

    def paint(self, painter, option, widget=None):
        if self.note_item.done_progress > 0:
            painter.setRenderHint(QPainter.Antialiasing)
            self.note_item.paint_done(painter, self.note_item.paper_path())


class NoteItem(QGraphicsObject):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.mode = None
        self.w, self.h = 260, 240
        self.setAcceptHoverEvents(True)

        self.editor = QPlainTextEdit()
        self.editor.setFrameShape(QPlainTextEdit.NoFrame)
        self.editor.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)  # csak ha nem fér ki
        self.editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.editor.viewport().setAutoFillBackground(False)
        self.editor.setAttribute(Qt.WA_TranslucentBackground)
        self.editor.setPlaceholderText("Kattints ide és írj…")
        self.proxy = QGraphicsProxyWidget(self)
        self.proxy.setWidget(self.editor)

        # Miro-féle viselkedés: húzásra mozog, kattintásra szerkeszt.
        # Amíg nem szerkesztünk, a szövegmező nem kap egér-eseményt – minden a cetlié.
        self.editing = False
        self.done_progress = 0.0
        self.done_overlay = DoneOverlay(self)
        self.proxy.setAcceptedMouseButtons(Qt.NoButton)
        self.editor.viewport().setCursor(Qt.SizeAllCursor)
        self.editor.installEventFilter(self)
        # A szövegmező a papír aljáig ér, a jobb alsó sarokba is benyúlik: szerkesztés közben
        # a sarokban kezdett húzás ott is átméretez (lásd sceneEventFilter)
        self._grip_filter_on = False
        self._grip_hover = False
        self._resizing = False
        # A szövegmező saját menüje a cetli ablakába ágyazva jelenne meg (levágva) – helyette
        # önálló, magyar menüt nyitunk
        self.editor.setContextMenuPolicy(Qt.CustomContextMenu)
        self.editor.customContextMenuRequested.connect(lambda _p: self.text_menu())

    # --- geometria ---
    def set_size(self, w, h):
        self.prepareGeometryChange()
        self.w, self.h = w, h
        self.proxy.setGeometry(QRectF(10, HEADER + 4, w - 20, h - HEADER - 4 - 6))
        self.setTransformOriginPoint(w / 2, h / 2)
        self.setPos(-w / 2, -h / 2)
        if hasattr(self, "done_overlay"):
            self.done_overlay.resync()
        self.update()

    def boundingRect(self):
        return QRectF(-MARGIN, -MARGIN, self.w + 2 * MARGIN, self.h + 2 * MARGIN)

    def shape(self):
        # Egér (rámutatás, kattintás) csak a papíron és az átméretező sarokban – az árnyékon nem
        p = self.paper_path()
        g = QPainterPath()
        g.addRect(self.grip_rect())
        return p.united(g)

    def check_rect(self):
        # Szerkesztés közben nincs pipa gomb – ott a szöveg "elfogadásának" tűnne
        if self.editing:
            return QRectF()
        return QRectF(self.w - 54, 2, 24, HEADER - 4)

    def close_rect(self):
        return QRectF(self.w - 28, 2, 24, HEADER - 4)

    def plus_rect(self):
        return QRectF(4, 2, 24, HEADER - 4)

    def grip_rect(self):
        # A felhajtott sarok körül, kicsit a papíron túlra is kinyúlik, hogy könnyű legyen elkapni
        return QRectF(self.w - GRIP - 4, self.h - GRIP - 4, GRIP + 12, GRIP + 12)

    def header_rect(self):
        return QRectF(0, 0, self.w, HEADER)

    def paper_path(self):
        w, h = self.w, self.h
        p = QPainterPath()
        p.moveTo(0, 0)
        p.lineTo(w, 0)
        p.lineTo(w, h - CURL)
        p.quadTo(w - CURL * 0.35, h - CURL * 0.35, w - CURL, h)
        p.lineTo(0, h)
        p.closeSubpath()
        return p

    # --- rajzolás ---
    def paint(self, painter, option, widget=None):
        w, h = self.w, self.h
        color = self.win.state.get("color", "#fff799")
        painter.setRenderHint(QPainter.Antialiasing)
        paper = self.paper_path()

        # Lágy árnyék: mindig lefelé-jobbra esik a képernyőn, forgatástól függetlenül
        ox, oy = rot(3.0, 7.0, -self.win.state.get("rotation", 0.0))
        # A papír alakját követi (a levágott sarokkal együtt), egymásra rakott
        # egyre vékonyabb, áttetsző körvonalakkal elmosva.
        shadow = paper.translated(ox, oy)
        painter.setBrush(Qt.NoBrush)
        for i in range(14, 0, -1):
            pen = QPen(QColor(0, 0, 0, 6), i * 1.6)
            pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(shadow)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.drawPath(shadow)

        # Papír alapszín + enyhe függőleges színátmenet (alul kicsit sötétebb, ott elemelkedik)
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0.0, shade(color, 1.02))
        g.setColorAt(0.75, shade(color, 1.0))
        g.setColorAt(1.0, shade(color, 0.93))
        painter.setBrush(g)
        painter.drawPath(paper)

        painter.save()
        painter.setClipPath(paper)

        # Ragasztós csík a tetején
        hg = QLinearGradient(0, 0, 0, HEADER)
        hg.setColorAt(0.0, shade(color, 0.93))
        hg.setColorAt(1.0, shade(color, 0.97, 120))
        painter.setBrush(hg)
        painter.drawRect(QRectF(0, 0, w, HEADER))

        painter.restore()

        # Felpöndörödött sarok
        curl = QPainterPath()
        curl.moveTo(w, h - CURL)
        curl.quadTo(w - CURL * 0.35, h - CURL * 0.35, w - CURL, h)
        curl.quadTo(w - CURL * 0.85, h - CURL * 0.85, w, h - CURL)
        cg = QLinearGradient(w - CURL, h - CURL, w - CURL * 0.4, h - CURL * 0.4)
        cg.setColorAt(0.0, shade(color, 0.86))
        cg.setColorAt(1.0, shade(color, 1.10))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 45))
        painter.drawPath(curl.translated(-1.5, -1.5))   # a felhajló fül árnyéka a papíron
        painter.setBrush(cg)
        painter.setPen(QPen(shade(color, 0.70, 200), 0.8))
        painter.drawPath(curl)

        # Vékony keret (szerkesztés közben erősebb, hogy látszódjon)
        painter.setBrush(Qt.NoBrush)
        if self.editing:
            painter.setPen(QPen(shade(color, 0.55, 230), 1.8))
        else:
            painter.setPen(QPen(shade(color, 0.78, 170), 1.0))
        painter.drawPath(paper)

        # Átkattintható módban apró jelzés a post-it alján
        if self.win.ui.clickthrough:
            from PySide6.QtGui import QFontMetrics
            painter.setFont(note_font("Segoe UI", 6.5))
            painter.setPen(QColor(90, 85, 70, 150))
            box = QRectF(10, h - 15, w - 10 - CURL - 6, 12)
            hk = APP_SETTINGS.get("hotkey_clickthrough")
            label = ("Átkattintható mód · kikapcsolás: %s" % hotkey_label(hk) if hk
                     else "Átkattintható mód · kikapcsolás: tálcaikon vagy vezérlő")
            txt = QFontMetrics(f).elidedText(label, Qt.ElideRight, int(box.width()))
            painter.drawText(box, Qt.AlignLeft | Qt.AlignVCenter, txt)

        # Gombok
        painter.setPen(QPen(QColor(90, 85, 70, 200), 1.8))
        pr, cr = self.plus_rect(), self.close_rect()
        c = pr.center()
        painter.drawLine(QPointF(c.x() - 5, c.y()), QPointF(c.x() + 5, c.y()))
        painter.drawLine(QPointF(c.x(), c.y() - 5), QPointF(c.x(), c.y() + 5))
        c = cr.center()
        painter.drawLine(QPointF(c.x() - 4.5, c.y() - 4.5), QPointF(c.x() + 4.5, c.y() + 4.5))
        painter.drawLine(QPointF(c.x() - 4.5, c.y() + 4.5), QPointF(c.x() + 4.5, c.y() - 4.5))
        if not self.editing:
            c = self.check_rect().center()
            tick = QPainterPath(QPointF(c.x() - 5.5, c.y() + 0.5))
            tick.lineTo(c.x() - 1.5, c.y() + 4.5)
            tick.lineTo(c.x() + 6, c.y() - 4.5)
            pen = QPen(QColor(90, 85, 70, 200), 1.9)
            pen.setCapStyle(Qt.RoundCap); pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(tick)


    def paint_done(self, painter, paper):
        """Kész-animáció: zöldre vált, középen kirajzolódik egy pipa."""
        t = self.done_progress
        w, h = self.w, self.h
        green = min(1.0, t / 0.22)
        painter.save()
        painter.setClipPath(paper)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(76, 175, 80, int(225 * green)))
        painter.drawPath(paper)
        painter.restore()

        draw = max(0.0, min(1.0, (t - 0.15) / 0.32))   # 1) a pipa kirajzolása, helyben
        if draw <= 0:
            return
        size = min(w, h) * 0.5
        cx, cy = w / 2, (h + HEADER) / 2
        pts = [QPointF(cx - 0.42 * size, cy + 0.02 * size),
               QPointF(cx - 0.12 * size, cy + 0.32 * size),
               QPointF(cx + 0.45 * size, cy - 0.30 * size)]
        l1 = math.hypot(pts[1].x() - pts[0].x(), pts[1].y() - pts[0].y())
        l2 = math.hypot(pts[2].x() - pts[1].x(), pts[2].y() - pts[1].y())
        length = draw * (l1 + l2)
        path = QPainterPath(pts[0])
        if length <= l1:
            path.lineTo(pts[0] + (pts[1] - pts[0]) * (length / l1))
        else:
            path.lineTo(pts[1])
            path.lineTo(pts[1] + (pts[2] - pts[1]) * ((length - l1) / l2))

        # 2) kirajzolás után: megnő és összemegy a saját közepe körül
        pulse = max(0.0, min(1.0, (t - 0.47) / 0.22))
        scale = 1.0 + 0.22 * math.sin(math.pi * pulse)
        mid = QPointF((pts[0].x() + pts[2].x()) / 2, (pts[2].y() + pts[1].y()) / 2)
        painter.save()
        painter.translate(mid)
        painter.scale(scale, scale)
        painter.translate(-mid)
        for color, width, off in ((QColor(0, 70, 0, 70), size * 0.17, 2.5), (QColor(255, 255, 255), size * 0.14, 0)):
            pen = QPen(color, width)
            pen.setCapStyle(Qt.RoundCap); pen.setJoinStyle(Qt.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path.translated(off, off))
        painter.restore()

    # --- szerkesztő mód ---
    def text_rect(self):
        return self.proxy.geometry()

    def text_menu(self):
        ed = self.editor
        has_sel = ed.textCursor().hasSelection()
        doc = ed.document()
        m = QMenu()  # szülő nélkül: önálló felugró ablak, nem vágódik le
        m.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        a = m.addAction("Visszavonás", ed.undo); a.setShortcut("Ctrl+Z"); a.setEnabled(doc.isUndoAvailable())
        a = m.addAction("Mégis", ed.redo); a.setShortcut("Ctrl+Y"); a.setEnabled(doc.isRedoAvailable())
        m.addSeparator()
        a = m.addAction("Kivágás", ed.cut); a.setShortcut("Ctrl+X"); a.setEnabled(has_sel)
        a = m.addAction("Másolás", ed.copy); a.setShortcut("Ctrl+C"); a.setEnabled(has_sel)
        a = m.addAction("Beillesztés", ed.paste); a.setShortcut("Ctrl+V"); a.setEnabled(ed.canPaste())
        a = m.addAction("Törlés", lambda: ed.textCursor().removeSelectedText()); a.setEnabled(has_sel)
        m.addSeparator()
        a = m.addAction("Mindet kijelöl", ed.selectAll); a.setShortcut("Ctrl+A")
        m.addSeparator()
        m.addAction("Post-it beállítások…", lambda: QTimer.singleShot(0, lambda: self.win.show_menu(QCursor.pos())))
        m.exec(QCursor.pos())
        ed.setFocus()

    def scrollbar_rect(self):
        sb = self.editor.verticalScrollBar()
        if not sb.isVisible():
            return QRectF()
        r = self.text_rect()
        return QRectF(r.right() - sb.width() - 2, r.top(), sb.width() + 4, r.height())

    def start_edit(self, pos=None, keep_cursor=False):
        """Szerkesztés indítása; pos: a kattintás helye (a cetli koordinátáiban)."""
        ed = self.editor
        fresh = not self.editing
        if fresh:
            self.editing = True
            if not self._grip_filter_on and self.scene() is not None:
                self.proxy.installSceneEventFilter(self)
                self._grip_filter_on = True
            self.proxy.setAcceptedMouseButtons(Qt.AllButtons)
            ed.viewport().setCursor(Qt.IBeamCursor)
            self.update()
        self.win.activateWindow()
        self.win.raise_()
        self.setFocus()
        self.proxy.setFocus()
        ed.setFocus(Qt.MouseFocusReason)
        if keep_cursor:
            return
        cur = ed.textCursor()
        if pos is not None and self.text_rect().contains(pos):
            local = self.proxy.mapFromParent(pos).toPoint()
            cur = ed.cursorForPosition(ed.viewport().mapFrom(ed, local))
        elif fresh:
            from PySide6.QtGui import QTextCursor
            cur.movePosition(QTextCursor.MoveOperation.End)  # fejlécre/szélére kattintva: a szöveg végére
        ed.setTextCursor(cur)

    def stop_edit(self):
        if not self.editing:
            return
        self.editing = False
        self.proxy.setAcceptedMouseButtons(Qt.NoButton)
        self._grip_hover = False
        self.editor.viewport().setCursor(Qt.SizeAllCursor)
        self.editor.verticalScrollBar().unsetCursor()
        self.editor.clearFocus()
        if self.win.save_timer.isActive():
            self.win.save_timer.stop()
            self.win._save_text()
        self.update()

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if obj is self.editor:
            if ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape:
                self.stop_edit()
                return True
            if ev.type() == QEvent.FocusOut and ev.reason() != Qt.PopupFocusReason:
                self.stop_edit()
        return False

    def sceneEventFilter(self, watched, ev):
        """Szerkesztés közben a jobb alsó sarok (átméretezés) a szövegmező fölött is működik.
        A jelenet eseményeit szűrjük: a beágyazott widgetnek továbbított események
        képernyő-koordinátái nem megbízhatók."""
        if watched is not self.proxy or not self.editing:
            return False
        from PySide6.QtCore import QEvent
        t = ev.type()
        if self.mode == "resize":
            if t == QEvent.GraphicsSceneMouseMove:
                if not self._resizing:  # az átméretezés közben érkező újabb mozgást kihagyjuk
                    self._resizing = True
                    try:
                        self.win.do_resize(ev.screenPos())
                    finally:
                        self._resizing = False
                return True
            if t == QEvent.GraphicsSceneMouseRelease:
                self.mode = None
                self.win.do_resize(ev.screenPos())  # pontosan az elengedés helyéig
                self.win.end_resize()
                return True
            return False
        if t not in (QEvent.GraphicsSceneMousePress, QEvent.GraphicsSceneMouseMove, QEvent.GraphicsSceneHoverMove):
            return False
        in_grip = self.grip_rect().contains(self.mapFromItem(self.proxy, ev.pos()))
        if t == QEvent.GraphicsSceneMousePress:
            if ev.button() == Qt.LeftButton and in_grip:
                self.mode = "resize"
                self.win.begin_resize(ev.screenPos())
                ev.accept()
                return True
            return False
        self._set_grip_hover(in_grip)
        return False

    def _set_grip_hover(self, on):
        """Átméretező kurzor a sarokban (a szövegmező és a görgetősáv fölött is)."""
        if on == self._grip_hover:
            return
        self._grip_hover = on
        vp, sb = self.editor.viewport(), self.editor.verticalScrollBar()
        if on:
            vp.setCursor(Qt.SizeFDiagCursor)
            sb.setCursor(Qt.SizeFDiagCursor)
        else:
            vp.setCursor(Qt.IBeamCursor if self.editing else Qt.SizeAllCursor)
            sb.unsetCursor()

    # --- egér ---
    def hover_tip(self, p):
        if self.plus_rect().contains(p):
            return "Új post-it"
        if self.check_rect().contains(p):
            return "Kész – a cetli zöldre vált, majd eltűnik (a vezérlőben visszavonható)"
        if self.close_rect().contains(p):
            return "Elrejtés (a vezérlőből újra megjeleníthető)"
        if self.grip_rect().contains(p):
            return "Átméretezés"
        if self.header_rect().contains(p):
            return "Húzás: mozgatás · görgetés: forgatás · jobb klikk: beállítások"
        return ""

    def hoverMoveEvent(self, e):
        p = e.pos()
        tip = self.hover_tip(p) if APP_SETTINGS["tooltips"] else ""
        if tip != self.toolTip():
            self.setToolTip(tip)
        if self.close_rect().contains(p) or self.plus_rect().contains(p) or self.check_rect().contains(p):
            self.setCursor(Qt.PointingHandCursor)
        elif self.grip_rect().contains(p):
            self.setCursor(Qt.SizeFDiagCursor)
        elif self.paper_path().contains(p):
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.unsetCursor()

    def hoverLeaveEvent(self, e):
        self.unsetCursor()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            e.ignore()
            return
        p = e.pos()
        self._press_screen = e.screenPos()
        if self.close_rect().contains(p):
            self.mode = "close"   # elengedéskor gomb, elhúzva mozgatás
        elif self.plus_rect().contains(p):
            self.mode = "plus"
        elif self.check_rect().contains(p):
            self.mode = "check"
        elif self.grip_rect().contains(p):
            self.mode = "resize"
            self.win.begin_resize(e.screenPos())
        elif not self.editing and self.scrollbar_rect().contains(p):
            # Görgetősávra kattintás: szerkesztő mód, a kurzor és a görgetés marad
            self.start_edit(keep_cursor=True)
            self.mode = None
        elif self.paper_path().contains(p):
            # Még nem tudjuk, kattintás lesz-e vagy húzás
            self.mode = "pending"
            self._press_screen = e.screenPos()
            self._press_pos = p
        else:
            e.ignore()
            return
        e.accept()

    def mouseMoveEvent(self, e):
        if self.mode in ("pending", "close", "plus", "check"):
            d = e.screenPos() - self._press_screen
            if abs(d.x()) + abs(d.y()) > 4:
                self.mode = "move"
                self.win.begin_move(self._press_screen)
        if self.mode == "move":
            self.win.do_move(e.screenPos())
        elif self.mode == "resize":
            self.win.do_resize(e.screenPos())

    def mouseReleaseEvent(self, e):
        mode, self.mode = self.mode, None
        p = e.pos()
        if mode == "pending":
            # Húzás nélküli kattintás: szerkesztés (a fejlécre kattintva a szöveg végére)
            self.start_edit(self._press_pos)
        elif mode == "move":
            self.win.end_move()
        elif mode == "resize":
            self.win.end_resize()
        elif mode == "close" and self.close_rect().contains(p):
            self.win.ask_hide()
        elif mode == "plus" and self.plus_rect().contains(p):
            self.win.ui.new_near(self.win)
        elif mode == "check" and self.check_rect().contains(p):
            self.win.mark_done()

    def wheelEvent(self, e):
        # Görgetés a fejlécen: forgatás (Shift-tel finomabban)
        if not self.header_rect().contains(e.pos()):
            e.ignore()
            return
        step = 0.5 if e.modifiers() & Qt.ShiftModifier else 2.0
        self.win.rotate_by(step if e.delta() > 0 else -step)
        e.accept()

    def contextMenuEvent(self, e):
        # Szerkesztés közben a szövegen a szövegmező saját menüje (másolás, beillesztés) jön
        if not (self.editing and self.text_rect().contains(e.pos())):
            self.win.show_menu(e.screenPos())
            e.accept()
        else:
            e.ignore()


class NoteWindow(QGraphicsView):
    def __init__(self, ui, nid):
        self.scene_ = QGraphicsScene()
        super().__init__(self.scene_)
        self.scene_.setParent(self)
        self.ui = ui
        self.nid = nid
        self.state = {}
        self.applying = False
        self.topmost = None

        flags = Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
        if ui.clickthrough:
            flags |= Qt.WindowTransparentForInput
        if IS_MAC:
            flags |= Qt.NoDropShadowWindowHint  # saját árnyékot rajzolunk
        self.setWindowFlags(flags)
        if IS_MAC:  # a Qt.Tool ablak Macen eltűnne, amikor másik program aktív
            self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        # Súgó (tooltip) akkor is, ha a cetli ablaka nem aktív
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.viewport().setAttribute(Qt.WA_AlwaysShowToolTips)
        # Csak magára a nézetre vonatkozzon – különben a párbeszédablakok és a
        # jobb klikkes menü is átlátszó (fekete) hátteret örökölne.
        self.setStyleSheet("QGraphicsView { background: transparent; border: none; }")
        self.viewport().setAutoFillBackground(False)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setWindowTitle("Post-it")

        self.item = NoteItem(self)
        self.scene_.addItem(self.item)
        self.hole = HoleItem()
        self.scene_.addItem(self.hole)

        self.save_timer = QTimer(self, singleShot=True, interval=300)
        self.save_timer.timeout.connect(self._save_text)
        self.rot_timer = QTimer(self, singleShot=True, interval=400)
        self.rot_timer.timeout.connect(lambda: self._commit(["rotation", "x", "y"]))
        self.item.editor.textChanged.connect(self._text_changed)

    def showEvent(self, e):
        super().showEvent(e)
        if IS_MAC:  # minden megjelenítéskor: a Qt az ablakjelzők módosításakor új natív ablakot készít
            mac_float_window(self)

    # --- állapot alkalmazása ---
    def apply(self, note):
        self.state = dict(note)
        if not note["visible"] or self.ui.hide_all:
            self.hide()
            return
        ed = self.item.editor
        ed.setFont(note_font(self.ui.font_family, note["font_size"]))
        ed.setStyleSheet(
            "QPlainTextEdit { background: transparent; color: #333; border: none;"
            " selection-background-color: %(sel)s; selection-color: #222; }"
            "QScrollBar:vertical { background: transparent; width: 7px; margin: 2px 0 2px 0; }"
            "QScrollBar::handle:vertical { background: %(h)s; border-radius: 3px; min-height: 24px; }"
            "QScrollBar::handle:vertical:hover { background: %(hh)s; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
            % {"sel": shade(note["color"], 0.78).name(),
               "h": "rgba(%d,%d,%d,140)" % shade(note["color"], 0.6).getRgb()[:3],
               "hh": "rgba(%d,%d,%d,200)" % shade(note["color"], 0.5).getRgb()[:3]})
        if ed.toPlainText() != note["text"]:
            self.applying = True
            cur = ed.textCursor()
            pos = cur.position()
            ed.setPlainText(note["text"])
            cur = ed.textCursor()
            cur.setPosition(min(pos, len(note["text"])))
            ed.setTextCursor(cur)
            self.applying = False

        if self.topmost != note["topmost"]:
            self.topmost = note["topmost"]
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowStaysOnTopHint, self.topmost)
            if was_visible:
                self.show()
        self.setWindowOpacity(note["opacity"] * (CT_OPACITY if self.ui.clickthrough else 1.0))
        self.relayout()
        self.show()
        if self.topmost:
            self.raise_()
        self.item.update()

    def apply_clickthrough(self):
        on = self.ui.clickthrough
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowTransparentForInput, on)  # ez elrejti az ablakot…
        if not on:
            self.hole.set_center(None)
        self.item.update()
        if self.state:
            self.setWindowOpacity(self.state["opacity"] * (CT_OPACITY if on else 1.0))
        if was_visible:
            self.show()                                       # …ezért újra megjelenítjük
            if self.topmost:
                self.raise_()

    def track_cursor(self, gpos):
        """Átkattintható módban: lyuk az egér körül, ha az egér a közelben van."""
        if not self.isVisible():
            return
        local = self.mapFromGlobal(gpos)
        r = self.rect().adjusted(-CT_RADIUS, -CT_RADIUS, CT_RADIUS, CT_RADIUS)
        self.hole.set_center(self.mapToScene(local) if r.contains(local) else None)

    def relayout(self):
        s = self.state
        w, h, a = s["w"], s["h"], s.get("rotation", 0.0)
        r = math.radians(a)
        bw = abs(w * math.cos(r)) + abs(h * math.sin(r))
        bh = abs(w * math.sin(r)) + abs(h * math.cos(r))
        W, H = int(math.ceil(bw + 2 * MARGIN)), int(math.ceil(bh + 2 * MARGIN))
        self.item.set_size(w, h)
        self.item.setRotation(a)
        self.scene_.setSceneRect(-W / 2, -H / 2, W, H)
        cx, cy = s["x"] + w / 2, s["y"] + h / 2
        self.setGeometry(int(round(cx - W / 2)), int(round(cy - H / 2)), W, H)
        self.centerOn(0, 0)

    def _commit(self, keys, notify=False):
        self.ui.store.update(self.nid, {k: self.state[k] for k in keys}, notify=notify)

    # --- szöveg ---
    def _text_changed(self):
        if not self.applying:
            self.save_timer.start()

    def _save_text(self):
        text = self.item.editor.toPlainText()
        self.state["text"] = text
        self.ui.store.update(self.nid, {"text": text}, notify=False)

    # --- mozgatás ---
    def begin_move(self, screen_pos):
        self._m0 = screen_pos
        self._wp0 = self.pos()
        self._xy0 = (self.state["x"], self.state["y"])

    def do_move(self, screen_pos):
        d = screen_pos - self._m0
        self.move(self._wp0 + d)

    def end_move(self):
        d = self.pos() - self._wp0
        self.state["x"] = self._xy0[0] + d.x()
        self.state["y"] = self._xy0[1] + d.y()
        self._commit(["x", "y"])

    # --- átméretezés: a (forgatott) bal felső sarok helyben marad ---
    def begin_resize(self, screen_pos):
        s = self.state
        self._r0 = screen_pos
        self._wh0 = (s["w"], s["h"])
        cx, cy = s["x"] + s["w"] / 2, s["y"] + s["h"] / 2
        dx, dy = rot(-s["w"] / 2, -s["h"] / 2, s["rotation"])
        self._anchor = (cx + dx, cy + dy)

    def do_resize(self, screen_pos):
        s = self.state
        d = screen_pos - self._r0
        lx, ly = rot(d.x(), d.y(), -s["rotation"])
        w = max(150, int(self._wh0[0] + lx))
        h = max(100, int(self._wh0[1] + ly))
        dx, dy = rot(-w / 2, -h / 2, s["rotation"])
        cx, cy = self._anchor[0] - dx, self._anchor[1] - dy
        s["w"], s["h"] = w, h
        s["x"], s["y"] = int(round(cx - w / 2)), int(round(cy - h / 2))
        self.relayout()

    def end_resize(self):
        self._commit(["x", "y", "w", "h"])

    # --- forgatás ---
    def rotate_by(self, deg):
        r = self.state.get("rotation", 0.0) + deg
        self.state["rotation"] = round((r + 180.0) % 360.0 - 180.0, 1)
        self.relayout()
        self.item.update()
        self.rot_timer.start()

    # --- párbeszédek ---
    def _ask(self, title, text):
        box = QMessageBox(QMessageBox.Question, title, text, QMessageBox.Yes | QMessageBox.No, self)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        box.button(QMessageBox.Yes).setText("Igen")
        box.button(QMessageBox.No).setText("Mégse")
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def mark_done(self):
        if getattr(self, "done_anim", None) is not None:
            return
        self.item.stop_edit()
        base = self.windowOpacity()
        anim = self.done_anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(1470)  # ~1,5 mp
        anim.setEasingCurve(QEasingCurve.Linear)

        def step(v):
            self.item.done_progress = v
            self.item.done_overlay.update()
            fade = max(0.0, (v - 0.78) / 0.22)          # a végén elhalványul
            self.setWindowOpacity(base * (1.0 - fade))

        def finished():
            self.done_anim = None
            self.item.done_progress = 0.0
            self.hide()
            self.setWindowOpacity(base)
            self.ui.store.update(self.nid, {"done": True, "visible": False})

        anim.valueChanged.connect(step)
        anim.finished.connect(finished)
        anim.start()

    def ask_hide(self):
        if self._ask("Post-it elrejtése",
                     "Elrejted ezt a post-itet?\n\nA böngészős vezérlőből bármikor újra megjelenítheted."):
            self.ui.store.update(self.nid, {"visible": False})

    def ask_delete(self):
        if self._ask("Post-it törlése", "Biztosan törlöd ezt a post-itet? Ez nem vonható vissza."):
            self.ui.store.delete(self.nid)

    def show_menu(self, screen_pos):
        store, nid, s = self.ui.store, self.nid, self.state
        m = QMenu()  # szülő nélkül, hogy semmiképp ne öröklődjön / vágódjon
        m.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        sub = m.addMenu("Szín")
        for name, hexc in PALETTE.items():
            sub.addAction(name, lambda c=hexc: store.update(nid, {"color": c}))
        sub = m.addMenu("Forgatás")
        for deg in (0, -3, 3, -6, 6, -15, 15):
            sub.addAction("%+d°" % deg if deg else "Egyenes (0°)",
                          lambda d=deg: store.update(nid, {"rotation": d}))
        sub = m.addMenu("Átlátszóság")
        for pct in (100, 85, 70, 50):
            sub.addAction("%d%%" % pct, lambda p=pct: store.update(nid, {"opacity": p / 100}))
        sub = m.addMenu("Betűméret")
        for fs in (10, 12, 14, 18, 24):
            sub.addAction(str(fs), lambda f=fs: store.update(nid, {"font_size": f}))
        m.addSeparator()
        act = m.addAction("Mindig felül", lambda: store.update(nid, {"topmost": not s.get("topmost", True)}))
        act.setCheckable(True)
        act.setChecked(s.get("topmost", True))
        m.addAction("Elrejtés", lambda: store.update(nid, {"visible": False}))
        m.addAction("Vezérlő megnyitása", self.ui.open_browser)
        m.addSeparator()
        m.addAction("Törlés…", self.ask_delete)
        m.exec(screen_pos)


class UI:
    def __init__(self, app, store, bridge, url):
        self.app = app
        self.store = store
        self.url = url
        self.windows = {}
        self.clickthrough = APP_SETTINGS["clickthrough"]
        self.ct_timer = QTimer(interval=30)
        self.ct_timer.timeout.connect(self._track_cursor)
        from PySide6.QtGui import QFontDatabase
        families = set(QFontDatabase.families())
        self.font_family = next((f for f in ("Segoe Print", "Noteworthy", "Chalkboard SE", "Comic Sans MS", "Segoe UI") if f in families), "Sans Serif")
        bridge.sync.connect(self.sync)
        bridge.reset.connect(self.reset)
        bridge.arrange.connect(self.arrange)
        bridge.quit.connect(app.quit)
        bridge.hotkey.connect(self.on_hotkey)
        self.hide_all = False
        self.session_watcher = None
        try:  # gép feloldásakor / felébredéskor visszajönnek az elrejtett cetlik
            if sys.platform == "win32":
                self.session_watcher = SessionWatcher(self._on_resume)
            elif IS_MAC:
                self.session_watcher = MacSessionWatcher(self._on_resume)
        except Exception:
            log_exception(*sys.exc_info())
        for nid in store.ids():
            self.sync(nid)
        self._make_tray()
        bridge.settings.connect(self.apply_settings)
        if self.clickthrough:
            self.ct_timer.start()

    # --- gyorsbillentyűk ---
    def on_hotkey(self, action):
        if action == "new":
            self.quick_new()
        elif action == "toggle":
            self.set_hide_all(not self.hide_all)
        elif action == "unhide":
            self.set_hide_all(False)
        elif action == "hide":
            self.set_hide_all(True)
        elif action == "clickthrough":
            self.set_clickthrough(not self.clickthrough)

    def _on_resume(self):
        """Gép feloldása / felébredés: elrejtett cetlik vissza, és szinkron (más gépen is dolgozhattál)."""
        self.set_hide_all(False)
        if SYNC:
            SYNC.kick()

    def set_hide_all(self, on):
        """Minden cetli ideiglenes elrejtése/visszahozása (a cetlik saját beállítása nem változik)."""
        if on == self.hide_all:
            return
        self.hide_all = on
        HIDE_STATE["on"] = on
        for nid, win in list(self.windows.items()):
            note = self.store.get(nid)
            if note:
                win.apply(note)
        self.store.rev += 1  # a vezérlő is lássa
        self._update_tray()

    def quick_new(self):
        """Új cetli az egér mellett, rögtön szerkeszthető."""
        self.set_hide_all(False)
        pos = QCursor.pos()
        g = self.area_at(pos.x(), pos.y())
        w, h = DEFAULTS["w"], DEFAULTS["h"]
        x = max(g.left() + 10, min(pos.x() + 16, g.right() - w - 10))
        y = max(g.top() + 10, min(pos.y() - h // 3, g.bottom() - h - 10))
        note = self.store.create({"x": x, "y": y})
        win = self.windows.get(note["id"])
        if win:
            def focus():
                win.raise_()
                win.activateWindow()
                win.item.start_edit()
            QTimer.singleShot(80, focus)

    # --- átkattintható mód ---
    def set_clickthrough(self, on):
        APP_SETTINGS["clickthrough"] = bool(on)
        save_app_settings()
        self.apply_settings()

    def apply_settings(self):
        if not APP_SETTINGS["tooltips"]:
            for win in self.windows.values():
                win.item.setToolTip("")
        on = APP_SETTINGS["clickthrough"]
        if on == self.clickthrough:
            return
        self.clickthrough = on
        for win in self.windows.values():
            win.apply_clickthrough()
        if on:
            self.ct_timer.start()
        else:
            self.ct_timer.stop()
        self.store.rev += 1  # a böngésző is vegye észre
        self._update_tray()

    def _track_cursor(self):
        pos = QCursor.pos()
        for win in self.windows.values():
            win.track_cursor(pos)

    # --- tálcaikon (az óra mellett): jelzi, hogy fut, és innen minden elérhető ---
    @staticmethod
    def _tray_pixmap(hidden=False, size=64):
        """Sárga cetli; ha a cetlik el vannak rejtve, szürke és áthúzott. (64-es rácson rajzolva.)"""
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        k = size / 64.0
        p.scale(k, k)
        p.translate(32, 32)
        p.rotate(-6)
        path = QPainterPath()
        path.moveTo(-24, -24); path.lineTo(24, -24); path.lineTo(24, 12)
        path.lineTo(12, 24); path.lineTo(-24, 24); path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawPath(path.translated(2, 3))
        p.setBrush(QColor("#d4d4d4" if hidden else "#ffe94d"))
        p.setPen(QPen(QColor("#8c8c8c" if hidden else "#b8a300"), 2))
        p.drawPath(path)
        fold = QPainterPath()
        fold.moveTo(24, 12); fold.lineTo(12, 12); fold.lineTo(12, 24); fold.closeSubpath()
        p.setBrush(QColor("#b4b4b4" if hidden else "#d9c42a"))
        p.drawPath(fold)
        p.setPen(QPen(QColor(120, 120, 120) if hidden else QColor(120, 105, 20), 3))
        for y in (-10, 0, 10):
            p.drawLine(-14, y, 6 if y == 10 else 14, y)
        if hidden:  # áthúzás, világos szegéllyel, hogy sötét tálcán is látsszon
            p.resetTransform()
            p.scale(k, k)
            for color, width in ((QColor(255, 255, 255, 220), 11), (QColor("#505050"), 6)):
                p.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(8, 56, 56, 8)
        p.end()
        return pm

    def _make_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon(self._tray_pixmap())
        self.icons = {False: icon, True: QIcon(self._tray_pixmap(hidden=True))}
        self.app.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon)
        self._update_tray()
        m = self.tray_menu = QMenu()
        m.addAction("Vezérlő megnyitása", self.open_browser)
        m.addAction("Új post-it", lambda: self.store.create({}))
        m.addSeparator()
        self.act_hide_all = m.addAction("Mind elrejt")
        self.act_hide_all.setCheckable(True)
        self.act_hide_all.toggled.connect(self.set_hide_all)
        sub = m.addMenu("Rendezés")
        for mode, label in (("grid", "Rács"), ("color", "Szín szerint"), ("cascade", "Lépcsőzetes"),
                            ("right", "Jobb oldali oszlop"), ("top", "Felső sor"),
                            ("board", "Parafatábla"), ("straighten", "Kiegyenesítés")):
            sub.addAction(label, lambda md=mode: self.arrange(md))
        m.addSeparator()
        self.act_autostart = m.addAction("Indítás bejelentkezéskor" if IS_MAC else "Indítás a Windowsszal")
        self.act_autostart.setCheckable(True)
        self.act_autostart.setVisible(autostart_supported())
        self.act_autostart.toggled.connect(self._toggle_autostart)
        m.aboutToShow.connect(self._refresh_tray_menu)
        m.addSeparator()
        self.act_ct = m.addAction("Átkattintható mód")
        self.act_ct.setCheckable(True)
        self.act_ct.toggled.connect(self.set_clickthrough)
        m.addAction("Kilépés", self.app.quit)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _update_tray(self):
        """Tálcaikon és súgója az aktuális állapot szerint."""
        if not self.tray:
            return
        self.tray.setIcon(self.icons[self.hide_all])
        extra = []
        if self.hide_all:
            extra.append("cetlik elrejtve")
        if self.clickthrough:
            extra.append("átkattintható mód")
        self.tray.setToolTip("Post-it – fut" + (" (%s)" % ", ".join(extra) if extra else "") +
                             "\nKattints a vezérlőhöz")

    def _refresh_tray_menu(self):
        hk = APP_SETTINGS.get("hotkey_clickthrough")
        self.act_ct.setText("Átkattintható mód" + ("   (%s)" % hotkey_label(hk) if hk else ""))
        self.act_hide_all.blockSignals(True)
        self.act_hide_all.setChecked(self.hide_all)
        hk = APP_SETTINGS.get("hotkey_toggle")
        self.act_hide_all.setText("Mind elrejt" + ("   (%s)" % hotkey_label(hk) if hk else ""))
        self.act_hide_all.blockSignals(False)
        self.act_ct.blockSignals(True)
        self.act_ct.setChecked(self.clickthrough)
        self.act_ct.blockSignals(False)
        self.act_autostart.blockSignals(True)
        self.act_autostart.setChecked(get_autostart())
        self.act_autostart.blockSignals(False)

    def _toggle_autostart(self, on):
        try:
            set_autostart(on)
        except OSError:
            pass

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_browser()

    def open_browser(self):
        webbrowser.open(self.url)

    # --- képernyők ---
    @staticmethod
    def primary_area():
        return QGuiApplication.primaryScreen().availableGeometry()

    @staticmethod
    def area_at(x, y):
        from PySide6.QtCore import QPoint
        scr = QGuiApplication.screenAt(QPoint(int(x), int(y)))
        return (scr or QGuiApplication.primaryScreen()).availableGeometry()

    @staticmethod
    def is_reachable(note):
        """A fejléc közepe látható-e valamelyik képernyőn (különben nem lehet megfogni)."""
        from PySide6.QtCore import QPoint
        cx, cy = note["x"] + note["w"] / 2, note["y"] + note["h"] / 2
        hx, hy = rot(0, -note["h"] / 2 + HEADER / 2, note.get("rotation", 0.0))
        p = QPoint(int(cx + hx), int(cy + hy))
        return any(s.availableGeometry().contains(p) for s in QGuiApplication.screens())

    # --- szinkron ---
    def sync(self, nid):
        note = self.store.get(nid)
        win = self.windows.get(nid)
        if note is None:
            if win:
                win.close()
                win.deleteLater()
                del self.windows[nid]
            return
        if note["x"] is None or note["y"] is None:
            g = self.primary_area()
            k = len(self.windows) % 10
            note = self.store.update(nid, {"x": g.right() - note["w"] - 40 - 30 * k,
                                           "y": g.top() + 40 + 30 * k}, notify=False)
        elif not self.is_reachable(note):
            note = self._centered(note)
        if win is None:
            win = self.windows[nid] = NoteWindow(self, nid)
        win.apply(note)

    def _centered(self, note):
        g = self.primary_area()
        ids = self.store.ids()
        k = ids.index(note["id"]) % 8 if note["id"] in ids else 0
        x = g.center().x() - note["w"] // 2 + (k - 4) * 25
        y = g.center().y() - note["h"] // 2 + (k - 4) * 25
        return self.store.update(note["id"], {"x": x, "y": y}, notify=False)

    def reset(self, nid):
        note = self.store.get(nid)
        if note is None:
            return
        self._centered(note)
        self.store.update(nid, {"visible": True, "done": False}, notify=False)
        self.sync(nid)
        win = self.windows.get(nid)
        if win:
            win.raise_()

    def new_near(self, win):
        s = win.state
        x, y = s["x"] + 40, s["y"] + 40
        g = self.area_at(s["x"] + s["w"] / 2, s["y"] + s["h"] / 2)
        x = max(g.left(), min(x, g.right() - s["w"]))
        y = max(g.top(), min(y, g.bottom() - s["h"]))
        self.store.create({"x": x, "y": y, "w": s["w"], "h": s["h"], "color": s["color"],
                           "font_size": s["font_size"], "opacity": s["opacity"],
                           "topmost": s["topmost"]})  # a döntést magától kapja

    # --- rendezés ---
    def arrange(self, mode):
        notes = [n for n in self.store.snapshot()["notes"] if n["visible"] and not n.get("done")]
        if not notes:
            return
        g = self.primary_area()
        gap, pad = 18, 24
        L, T, R, B = g.left() + pad, g.top() + pad, g.right() - pad, g.bottom() - pad
        updates = {}

        if mode == "straighten":
            for n in notes:
                updates[n["id"]] = {"rotation": 0}

        elif mode in ("grid", "color"):
            if mode == "color":
                order = list(PALETTE.values())
                notes.sort(key=lambda n: order.index(n["color"]) if n["color"] in order else len(order))
            cw = max(n["w"] for n in notes) + gap
            ch = max(n["h"] for n in notes) + gap
            cols = max(1, int((R - L + gap) // cw))
            rows = math.ceil(len(notes) / cols)
            if rows * ch > (B - T) and rows > 1:   # nem fér ki: sűrítjük, átfedéssel
                ch = max(60, (B - T - (ch - gap)) / (rows - 1))
            for i, n in enumerate(notes):
                c, r = i % cols, i // cols
                updates[n["id"]] = {"x": L + c * cw, "y": T + r * ch, "rotation": natural_tilt(2.5)}

        elif mode == "cascade":
            step = 32
            per = max(1, int(min(R - L - 300, B - T - 260) // step))
            for i, n in enumerate(notes):
                k, blk = i % per, i // per
                updates[n["id"]] = {"x": L + 60 + k * step + blk * 60, "y": T + 40 + k * step, "rotation": natural_tilt(2.5)}

        elif mode == "right":
            x, y, colw = R, T, 0
            for n in notes:
                if y + n["h"] > B and y > T:
                    x -= colw + gap
                    y, colw = T, 0
                updates[n["id"]] = {"x": x - n["w"], "y": y, "rotation": natural_tilt(2.5)}
                y += n["h"] + gap
                colw = max(colw, n["w"])

        elif mode == "top":
            x, y, rowh = L, T, 0
            for n in notes:
                if x + n["w"] > R and x > L:
                    y += rowh + gap
                    x, rowh = L, 0
                updates[n["id"]] = {"x": x, "y": y, "rotation": natural_tilt(2.5)}
                x += n["w"] + gap
                rowh = max(rowh, n["h"])

        elif mode == "board":
            # Parafatábla: rácsba osztva, véletlen eltolással és enyhe döntéssel
            rng = random.Random()
            cw = max(n["w"] for n in notes) + gap * 2
            ch = max(n["h"] for n in notes) + gap * 2
            cols = max(1, int((R - L) // cw))
            rows = max(1, math.ceil(len(notes) / cols))
            cw = (R - L) / cols
            ch = max(ch * 0.6, (B - T) / rows) if rows > 1 else (B - T)
            for i, n in enumerate(notes):
                c, r = i % cols, i // cols
                jx = rng.uniform(0, max(0, cw - n["w"] - gap))
                jy = rng.uniform(0, max(0, min(ch, B - T) - n["h"] - gap))
                updates[n["id"]] = {"x": L + c * cw + jx, "y": T + r * ch + jy,
                                    "rotation": round(rng.uniform(-7, 7), 1)}
        else:
            return

        for nid, data in updates.items():
            self.store.update(nid, data)


# ---------------------------------------------------------------------------
# Automatikus indítás: Windowson HKCU\...\Run, macOS-en LaunchAgent (rendszergazdai jog egyikhez sem kell)
# ---------------------------------------------------------------------------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "PostIt"

try:
    import winreg
except ImportError:  # nem Windows
    winreg = None


LAUNCH_AGENT = os.path.expanduser("~/Library/LaunchAgents/hu.postit.app.plist")


def autostart_supported():
    return winreg is not None or IS_MAC


def mac_app_path():
    """A telepített Post-it.app útvonala (forrásból futtatva None)."""
    exe = sys.executable
    i = exe.find(".app/Contents/MacOS/")
    return exe[:i + 4] if FROZEN and i > 0 else None


def autostart_command():
    exe = sys.executable
    if FROZEN:
        return '"%s" --no-browser' % exe
    if os.path.basename(exe).lower() == "python.exe":
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(w):
            exe = w  # konzolablak nélkül
    return '"%s" "%s" --no-browser' % (exe, os.path.abspath(__file__))


def get_autostart():
    if IS_MAC:
        return os.path.exists(LAUNCH_AGENT)
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(enabled):
    if IS_MAC:
        if not enabled:
            if os.path.exists(LAUNCH_AGENT):
                os.remove(LAUNCH_AGENT)
            return
        import plistlib
        app = mac_app_path()
        args = (["/usr/bin/open", "-g", "-a", app, "--args", "--no-browser"] if app
                else [sys.executable, os.path.abspath(__file__), "--no-browser"])
        os.makedirs(os.path.dirname(LAUNCH_AGENT), exist_ok=True)
        with open(LAUNCH_AGENT, "wb") as f:
            plistlib.dump({"Label": "hu.postit.app", "ProgramArguments": args, "RunAtLoad": True,
                           "ProcessType": "Interactive"}, f)
        return
    if winreg is None:
        raise OSError("ezen a rendszeren nem támogatott")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def settings():
    return {"autostart": get_autostart(), "autostart_supported": autostart_supported(), "platform": sys.platform,
            "clickthrough": APP_SETTINGS["clickthrough"], "tooltips": APP_SETTINGS["tooltips"],
            "hotkey_new": APP_SETTINGS["hotkey_new"], "hotkey_toggle": APP_SETTINGS["hotkey_toggle"],
            "hotkey_clickthrough": APP_SETTINGS["hotkey_clickthrough"],
            "hotkey_choices": HOTKEY_CHOICES, "hotkey_status": HOTKEYS.status if HOTKEYS else {}}


# ---------------------------------------------------------------------------
# Globális gyorsbillentyűk (Windows RegisterHotKey, saját üzenetkezelő szálon)
# ---------------------------------------------------------------------------
_MODS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
_MOD_NOREPEAT = 0x4000


def parse_hotkey(combo):
    """'win+shift+n' -> (módosítók, virtuális billentyűkód) vagy None."""
    if not combo:
        return None
    mods, vk = 0, None
    for part in combo.lower().split("+"):
        if part in _MODS:
            mods |= _MODS[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif re.match(r"^f([1-9]|1[0-2])$", part):
            vk = 0x70 + int(part[1:]) - 1
        else:
            return None
    return (mods, vk) if vk and mods else None


def hotkey_label(combo):
    return "+".join(p.capitalize() if len(p) > 1 else p.upper() for p in combo.split("+")) if combo else "ki"


class HotkeyThread(threading.Thread):
    WM_HOTKEY, WM_QUIT, WM_RELOAD = 0x0312, 0x0012, 0x8001
    IDS = {1: ("hotkey_new", "new"), 2: ("hotkey_toggle", "toggle"), 3: ("hotkey_clickthrough", "clickthrough")}

    def __init__(self, bridge):
        super().__init__(daemon=True)
        self.bridge = bridge
        self.tid = None
        self.status = {}
        self.registered = threading.Event()

    def run(self):
        import ctypes
        from ctypes import wintypes
        self.user32 = ctypes.windll.user32
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        self.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # üzenetsor létrehozása
        self._register()
        while self.user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == self.WM_HOTKEY and msg.wParam in self.IDS:
                self.bridge.hotkey.emit(self.IDS[msg.wParam][1])
            elif msg.message == self.WM_RELOAD:
                self._register()
        for hid in self.IDS:
            self.user32.UnregisterHotKey(None, hid)

    def _register(self):
        status = {}
        for hid, (key, name) in self.IDS.items():
            self.user32.UnregisterHotKey(None, hid)
            parsed = parse_hotkey(APP_SETTINGS.get(key, ""))
            if not parsed:
                status[name] = "ki"
                continue
            ok = self.user32.RegisterHotKey(None, hid, parsed[0] | _MOD_NOREPEAT, parsed[1])
            status[name] = "ok" if ok else "foglalt"
        self.status = status
        self.registered.set()

    def reload(self):
        if self.tid:
            import ctypes
            self.registered.clear()
            ctypes.windll.user32.PostThreadMessageW(self.tid, self.WM_RELOAD, 0, 0)
            self.registered.wait(1.0)

    def stop(self):
        if self.tid:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.tid, self.WM_QUIT, 0, 0)


class SessionWatcher(QAbstractNativeEventFilter):
    """Windows: a gép feloldását és az alvásból ébredést jelzi (callback a Qt szálon)."""
    WM_WTSSESSION_CHANGE, WTS_SESSION_UNLOCK = 0x02B1, 0x8
    WM_POWERBROADCAST, PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC = 0x0218, 0x7, 0x12

    def __init__(self, callback):
        super().__init__()
        import ctypes
        from ctypes import wintypes
        self.MSG = wintypes.MSG
        self.callback = callback
        # soha meg nem jelenő felső szintű ablak: ez kapja a munkamenet- és energiaüzeneteket
        self.widget = QWidget()
        self.hwnd = int(self.widget.winId())
        self.wtsapi = ctypes.windll.wtsapi32
        if not self.wtsapi.WTSRegisterSessionNotification(wintypes.HWND(self.hwnd), 0):  # 0 = saját munkamenet
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "WTSRegisterSessionNotification sikertelen "
                        "(hiba: %d) – feloldáskor nem jönnek vissza a cetlik\n" % ctypes.GetLastError())
        QApplication.instance().installNativeEventFilter(self)
        QApplication.instance().aboutToQuit.connect(self.close)

    def close(self):
        from ctypes import wintypes
        QApplication.instance().removeNativeEventFilter(self)
        self.wtsapi.WTSUnRegisterSessionNotification(wintypes.HWND(self.hwnd))

    def nativeEventFilter(self, event_type, message):
        try:
            et = event_type.data() if hasattr(event_type, "data") else event_type
            if et == b"windows_generic_MSG":
                msg = self.MSG.from_address(int(message))
                if (msg.hWnd or 0) == self.hwnd and (
                        (msg.message == self.WM_WTSSESSION_CHANGE and msg.wParam == self.WTS_SESSION_UNLOCK) or
                        (msg.message == self.WM_POWERBROADCAST and
                         msg.wParam in (self.PBT_APMRESUMESUSPEND, self.PBT_APMRESUMEAUTOMATIC))):
                    QTimer.singleShot(300, self.callback)  # ne a natív üzenetkezelőben dolgozzunk
        except Exception:
            log_exception(*sys.exc_info())
        return False, 0


class ResumeDetector:
    """Feloldás / felébredés felismerése időnkénti mintákból (a Mac-es figyelő logikája, platformfüggetlen).
    Alvás: a falióra többet lépett, mint a monoton óra (macOS-en a monoton óra alvás közben áll).
    Feloldás: a képernyő az előző mintán zárolva volt, most nincs."""
    SLEEP_GAP = 20.0  # ennyi másodpercnyi eltérés felett aludt a gép

    def __init__(self, wall, mono, locked=False):
        self.wall, self.mono, self.locked = wall, mono, bool(locked)

    def step(self, wall, mono, locked):
        slept = (wall - self.wall) - (mono - self.mono) > self.SLEEP_GAP
        unlocked = self.locked and locked is False
        self.wall, self.mono = wall, mono
        if locked is not None:
            self.locked = locked
        return slept or unlocked


def note_font(family, size):
    """Betűtípus a cetlihez. A méret Windows-pontban értendő (1 pt = 96/72 képpont), és képpontban állítjuk
    be: a Qt macOS-en 1 pt = 1 képpontot használ, így ugyanaz a betűméret ott kisebb lenne."""
    f = QFont(family)
    f.setPixelSize(max(1, round(size * 96 / 72)))
    return f


def mac_screen_locked():
    """macOS: zárolva van-e a képernyő (CGSessionCopyCurrentDictionary → CGSSessionScreenIsLocked).
    None, ha nem állapítható meg."""
    import ctypes
    if "cg" not in _MACCF:
        cf = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGSessionCopyCurrentDictionary.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        cf.CFDictionaryGetValue.restype = ctypes.c_void_p
        cf.CFDictionaryGetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        cf.CFGetTypeID.restype = ctypes.c_ulong
        cf.CFGetTypeID.argtypes = [ctypes.c_void_p]
        cf.CFBooleanGetTypeID.restype = ctypes.c_ulong
        cf.CFBooleanGetValue.restype = ctypes.c_bool
        cf.CFBooleanGetValue.argtypes = [ctypes.c_void_p]
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        _MACCF.update(cf=cf, cg=cg, key=cf.CFStringCreateWithCString(None, b"CGSSessionScreenIsLocked", 0x08000100))
    cf, cg = _MACCF["cf"], _MACCF["cg"]
    d = cg.CGSessionCopyCurrentDictionary()
    if not d:
        return None  # nincs grafikus munkamenet (pl. SSH)
    try:
        v = cf.CFDictionaryGetValue(d, _MACCF["key"])
        if not v:
            return False  # a kulcs csak zárolt képernyőnél van jelen
        return bool(cf.CFBooleanGetValue(v)) if cf.CFGetTypeID(v) == cf.CFBooleanGetTypeID() else True
    finally:
        cf.CFRelease(d)


_MACCF = {}


class MacSessionWatcher(QObject):
    """macOS: 3 másodpercenként megnézi, aludt-e a gép, illetve feloldották-e a képernyőt."""
    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        self.detector = ResumeDetector(time.time(), time.monotonic(), self._locked())
        self.timer = QTimer(self, interval=3000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def _locked(self):
        try:
            return mac_screen_locked()
        except Exception:
            if not _MACCF.get("logged"):
                _MACCF["logged"] = True
                log_exception(*sys.exc_info())
            return None

    def _tick(self):
        if self.detector.step(time.time(), time.monotonic(), self._locked()):
            self.callback()


# ---------------------------------------------------------------------------
# Szinkron Google-fiókkal (a felhasználó saját Drive-jának rejtett alkalmazásmappájába)
# ---------------------------------------------------------------------------
def merge_notes(local, remote, now=None):
    """Cetlinként a frissebb módosítás nyer (egyenlőségnél a távoli). A régi törléseket elfelejti.
    Visszaad: (az új távoli állapot, a helyben átveendő bejegyzések)."""
    cutoff = (now or time.time()) - TOMBSTONE_DAYS * 86400
    out, to_local = {}, {}
    for nid in set(local) | set(remote):
        mine, theirs = local.get(nid), remote.get(nid)
        if theirs is None:
            win = mine
        elif mine is None:
            win = theirs
        else:
            win = mine if mine["updated"] > theirs["updated"] else theirs
            if not mine.get("deleted") and not theirs.get("deleted"):
                # a tartalom és a közös megjelenés külön nyer (egyenlőségnél a távoli)
                look = mine if mine.get("look_updated", 0) > theirs.get("look_updated", 0) else theirs
                if look is not win:
                    win = dict(win, look=look.get("look", {}), look_updated=look.get("look_updated", 0))
        if win.get("deleted") and win["updated"] < cutoff:
            continue
        out[nid] = win
        if win is not mine and (mine is None or _content(mine) != _content(win)
                                or _shared_look(mine) != _shared_look(win)):
            to_local[nid] = win
    return out, to_local


def _content(e):
    return (bool(e.get("deleted")), e.get("text"), bool(e.get("done")))


def _shared_look(e):
    look = e.get("look") or {}
    return tuple(look.get(k) for k in SHARED_LOOK_KEYS)


def clean_remote(doc):
    """A Drive-ról letöltött fájl ellenőrzése: csak érvényes bejegyzések maradnak."""
    out = {}
    notes = doc.get("notes") if isinstance(doc, dict) else None
    for nid, e in (notes.items() if isinstance(notes, dict) else ()):
        if not isinstance(e, dict) or not re.match(r"^[0-9a-f]{1,32}$", str(nid)):
            continue
        try:
            t = float(e.get("updated") or 0)
        except (TypeError, ValueError):
            continue
        if e.get("deleted"):
            out[nid] = {"deleted": True, "updated": t}
        else:
            look = e.get("look") if isinstance(e.get("look"), dict) else {}
            try:
                lu = float(e.get("look_updated") or 0)
            except (TypeError, ValueError):
                lu = 0.0
            out[nid] = {"text": str(e.get("text") or ""), "done": bool(e.get("done")), "updated": t,
                        "by": str(e.get("by") or ""), "look": {k: v for k, v in look.items() if k in LOOK_KEYS},
                        "look_updated": lu}
    return out


def _dpapi(data, protect):
    """Windows DPAPI: csak ugyanez a Windows-felhasználó tudja visszafejteni."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    crypt32 = ctypes.windll.crypt32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), "Post-it" if protect else None, None, None, None, 0x1, ctypes.byref(dst)):
        raise OSError("DPAPI hiba: %d" % ctypes.GetLastError())
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)


class NeedRetry(Exception):
    """A bejelentkezést automatikusan újra kell kérni (url: hova irányítsunk tovább)."""
    def __init__(self, url):
        super().__init__(url)
        self.url = url


class AuthExpired(Exception):
    """A Google visszavonta a hozzáférést: újra be kell jelentkezni."""


class Syncer(threading.Thread):
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    REVOKE_URL = "https://oauth2.googleapis.com/revoke"
    FILES = "https://www.googleapis.com/drive/v3/files"
    UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
    SCOPE_DRIVE = "https://www.googleapis.com/auth/drive.appdata"
    FILE_NAME = "postit.json"
    # ennyi másodpercenként rákérdez, változott-e a távoli fájl: egyetlen apró kérés (gépenként óránként
    # 360), ami messze a Drive kvótája alatt van; letöltés csak akkor, ha a fájl tényleg változott
    POLL = 10
    # változás után (itt vagy egy másik gépen) eleinte sűrűbben néz rá, aztán fokozatosan vissza 10 mp-re:
    # ha épp egy másik gépen is dolgozol, a válaszlépések hamar átjönnek
    BURST = (1, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 5, 8)

    def __init__(self, store):
        super().__init__(daemon=True)
        self.store = store
        self.tlock = threading.RLock()  # token és állapot
        self.wake = threading.Event()
        self.next_at = time.time() + 1
        self.dirty, self.dirty_since = True, 0.0
        self.pending = {}  # state -> (code_verifier, redirect_uri, idő, újrapróba-e)
        self.busy = False
        self.error = ""
        self.need_relogin = False
        self.last_ok = None
        self.backoff = 0
        self.burst = len(self.BURST)  # hányadik sűrített lekérésnél tart (len = nincs sűrítés)
        self.sync_lock = threading.RLock()  # szinkron és fiókváltás egyszerre nem futhat
        self.login_lock = threading.Lock()
        self.login_results = {}  # state -> e-mail vagy hibaüzenet (ha a böngésző kétszer hívja vissza)
        self.token = self._load_token()
        store.author = (self.token or {}).get("email", "")
        if self.token:
            store.use_account(self.token.get("email", ""))
        store.on_content = self.mark_dirty

    # --- beállítás és token ---
    @staticmethod
    def client():
        """(client_id, client_secret) vagy (None, hibaüzenet)."""
        path = next((p for p in (CLIENT_FILE, os.path.join(RES_DIR, "google_client.json")) if os.path.exists(p)),
                    None)
        if path is None:
            return None, "Még nincs betöltve a google_client.json."
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except OSError:
            return None, "A google_client.json nem olvasható."
        except ValueError:
            return None, "A google_client.json nem érvényes JSON."
        return Syncer.check_client(data)

    @staticmethod
    def check_client(data):
        c = data.get("installed") if isinstance(data, dict) else None
        if not isinstance(c, dict):
            return None, "A google_client.json nem asztali alkalmazás (Desktop app) típusú OAuth-kliens."
        if not c.get("client_id") or not c.get("client_secret"):
            return None, "A google_client.json-ból hiányzik a client_id vagy a client_secret."
        return (c["client_id"], c["client_secret"]), ""

    @staticmethod
    def _load_token():
        try:
            with open(TOKEN_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if "dpapi" in data:
                data = json.loads(_dpapi(base64.b64decode(data["dpapi"]), False).decode("utf-8"))
            elif data.get("keychain"):
                data = json.loads((keychain_load() or b"{}").decode("utf-8"))
            return data if data.get("refresh_token") else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def _save_token(self):
        if self.token is None:
            try:
                os.remove(TOKEN_FILE)
            except OSError:
                pass
            if IS_MAC:
                keychain_delete()
            return
        raw = json.dumps(self.token).encode("utf-8")
        if sys.platform == "win32":
            data = {"dpapi": base64.b64encode(_dpapi(raw, True)).decode()}
        elif IS_MAC:
            keychain_save(raw)
            data = {"keychain": True}
        else:
            data = self.token
        tmp = TOKEN_FILE + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # csak a felhasználó olvashatja
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        replace_file(tmp, TOKEN_FILE)

    def status(self):
        # zár nélkül: tokenfrissítés (hálózat) közben se akadjon meg a vezérlő
        creds, err = self.client()
        tok = self.token
        return {"configured": creds is not None, "config_error": err,
                "signed_in": tok is not None, "email": (tok or {}).get("email", ""),
                "busy": self.busy, "error": self.error, "need_relogin": self.need_relogin,
                "last_sync": self.last_ok}

    # --- bejelentkezés (OAuth 2.0, asztali alkalmazás: loopback + PKCE) ---
    def login_url(self, redirect_uri, login_hint="", retry=False):
        """A Google bejelentkező oldalának címe. retry: a Drive-jog utólagos elkérése ugyanattól a fióktól
        (login_hint), fiókválasztó nélkül."""
        creds, err = self.client()
        if creds is None:
            raise ValueError(err)
        state = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        with self.tlock:
            now = time.time()
            self.pending = {k: v for k, v in self.pending.items() if now - v[2] < 900}
            self.pending[state] = (verifier, redirect_uri, now, retry)
        params = {
            "client_id": creds[0], "redirect_uri": redirect_uri, "response_type": "code",
            "scope": "openid email " + self.SCOPE_DRIVE, "code_challenge": challenge,
            "code_challenge_method": "S256", "state": state, "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent" if retry else "consent select_account"}
        if login_hint:
            params["login_hint"] = login_hint
        return self.AUTH_URL + "?" + urllib.parse.urlencode(params)

    def finish_login(self, code, state):
        """A Google visszairányítása után: kód beváltása tokenre. Hibánál ValueError (magyar üzenettel).
        Ha ugyanaz a visszatérés kétszer érkezik, a második ugyanazt az eredményt kapja."""
        with self.login_lock:
            if state in self.login_results:
                ok, result = self.login_results[state]
                if ok:
                    return result
                if ok is None:
                    raise NeedRetry(result)
                raise ValueError(result)
            try:
                email = self._finish_login(code, state)
            except NeedRetry as exc:
                self.login_results[state] = (None, exc.url)
                raise
            except (ValueError, AuthExpired, HttpError, OSError) as exc:
                msg = exc.detail() if isinstance(exc, HttpError) else str(exc)
                self.login_results[state] = (False, msg)
                with open(LOG_FILE, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + "Bejelentkezés sikertelen: %s\n" % msg)
                raise ValueError(msg)
            self.login_results[state] = (True, email)
            if len(self.login_results) > 20:
                self.login_results.pop(next(iter(self.login_results)))
            return email

    def _finish_login(self, code, state):
        with self.tlock:
            item = self.pending.pop(state, None)
        if item is None:
            raise ValueError("A bejelentkezés lejárt vagy érvénytelen. Kezdd újra a vezérlőből.")
        creds, err = self.client()
        if creds is None:
            raise ValueError(err)
        verifier, redirect_uri, _, retried = item
        tok = self._token_request({"code": code, "client_id": creds[0], "client_secret": creds[1],
                                   "redirect_uri": redirect_uri, "grant_type": "authorization_code",
                                   "code_verifier": verifier})
        granted = tok.get("scope", "").split()
        if self.SCOPE_DRIVE not in granted:
            if not retried:
                # Fiókváltáskor a Google első körben néha csak az azonosítást adja meg, a Drive-jogot nem.
                # Ilyenkor egyszer automatikusan újrakérjük ugyanattól a fióktól; másodjára már megadja.
                raise NeedRetry(self.login_url(redirect_uri, login_hint=self._id_email(tok), retry=True))
            names = ", ".join(s.rsplit("/", 1)[-1] for s in granted) or "semmi"
            raise ValueError("A Google nem adott Drive-hozzáférést (most megadott jogosultságok: %s). "
                             "Ha a Google jóváhagyó oldalán van Drive-os jelölőnégyzet, pipáld be. Ha nincs, "
                             "a Google Cloud-beállítás valószínűleg még nem lépett életbe (ez akár egy órát is "
                             "tarthat): várj egy kicsit, és próbáld újra." % names)
        if not tok.get("refresh_token"):
            raise ValueError("A Google nem adott tartós hozzáférést. Próbáld újra.")
        email = self._id_email(tok)
        if not email:
            raise ValueError("A Google nem adta meg a fiók e-mail-címét. Próbáld újra.")
        with self.sync_lock:  # amíg fut egy szinkron, nem váltunk fiókot
            with self.tlock:
                self.token = {"refresh_token": tok["refresh_token"], "access_token": tok.get("access_token", ""),
                              "expires": time.time() + float(tok.get("expires_in", 0)), "email": email}
                self._save_token()
                self.need_relogin, self.error, self.last_ok = False, "", None
            self.store.author = email
            self.store.use_account(email)  # ennek a fióknak a cetlijei
            self.dirty = True
        self.kick()
        return email

    @staticmethod
    def _id_email(tok):
        """Az id_token-ből a fiók e-mail-címe (a token közvetlenül a Google-től jön TLS-en, ezért elég kiolvasni)."""
        try:
            payload = tok["id_token"].split(".")[1]
            return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))).get("email", "")
        except (KeyError, IndexError, ValueError, AttributeError):
            return ""

    def logout(self):
        """Kijelentkezés erről a gépről. A Google-hozzáférést szándékosan nem vonjuk vissza: az a fiók
        összes gépén (pl. a Macen is) megszüntetné a szinkront, és a következő belépést is megnehezíti."""
        with self.sync_lock:
            with self.tlock:
                self.token = None
                self._save_token()
                self.error, self.need_relogin, self.last_ok = "", False, None
            self.store.author = ""
            self.store.use_account("")  # kijelentkezve a helyi (fiók nélküli) cetlik látszanak

    def _token_request(self, form):
        try:
            return json.loads(self._http("POST", self.TOKEN_URL, form=form, auth=False))
        except HttpError as e:
            if e.code in (400, 401):
                raise AuthExpired(e.detail())
            raise

    def _access_token(self):
        with self.tlock:
            tok = self.token
            if tok is None:
                raise AuthExpired("nincs bejelentkezve")
            if tok.get("access_token") and tok.get("expires", 0) > time.time() + 60:
                return tok["access_token"]
            creds, err = self.client()
            if creds is None:
                raise ValueError(err)
            new = self._token_request({"client_id": creds[0], "client_secret": creds[1],
                                       "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
            tok["access_token"] = new["access_token"]
            tok["expires"] = time.time() + float(new.get("expires_in", 3600))
            return tok["access_token"]

    def _http(self, method, url, data=None, headers=None, form=None, auth=True, timeout=20, retry=True):
        hdrs = dict(headers or {})
        if form is not None:
            data = urllib.parse.urlencode(form).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        if auth:
            hdrs["Authorization"] = "Bearer " + self._access_token()
        req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ssl_context()) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            body = e.read()
            if auth and e.code == 401 and retry:  # lejárt a hozzáférési token: frissítés, újra
                with self.tlock:
                    if self.token:
                        self.token["expires"] = 0
                return self._http(method, url, data, headers, None, auth, timeout, False)
            raise HttpError(e.code, body)

    # --- Drive ---
    def _list_files(self):
        q = urllib.parse.urlencode({"spaces": "appDataFolder", "orderBy": "createdTime",
                                    "q": "name='%s' and trashed=false" % self.FILE_NAME,
                                    "fields": "files(id,version)"})
        return json.loads(self._http("GET", self.FILES + "?" + q)).get("files", [])

    def _download(self, fid):
        try:
            return clean_remote(json.loads(self._http("GET", "%s/%s?alt=media" % (self.FILES, fid)).decode("utf-8")))
        except ValueError:
            return {}  # sérült fájl: felülírjuk a helyes összefésült állapottal

    def _upload(self, fid, body):
        if fid:
            try:
                return json.loads(self._http("PATCH", "%s/%s?uploadType=media&fields=id,version" % (self.UPLOAD, fid),
                                             body, {"Content-Type": "application/json"}))
            except HttpError as e:
                if e.code != 404:
                    raise
        boundary = "postit" + secrets.token_hex(8)
        meta = json.dumps({"name": self.FILE_NAME, "parents": ["appDataFolder"], "mimeType": "application/json"})
        multipart = ("--{b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{m}\r\n"
                     "--{b}\r\nContent-Type: application/json\r\n\r\n").format(b=boundary, m=meta).encode()
        multipart += body + ("\r\n--%s--" % boundary).encode()
        return json.loads(self._http("POST", self.UPLOAD + "?uploadType=multipart&fields=id,version", multipart,
                                     {"Content-Type": "multipart/related; boundary=" + boundary}))

    # --- ütemezés ---
    def mark_dirty(self):
        """Helyi változás: 1 másodperc múlva (folyamatos gépelés közben legfeljebb 5 mp-enként) feltölt."""
        now = time.time()
        with self.tlock:
            if not self.dirty:
                self.dirty, self.dirty_since = True, now
            self.next_at = min(now + 1, max(self.dirty_since + 5, now))
        self.wake.set()

    def kick(self):
        with self.tlock:
            self.next_at = time.time()
        self.wake.set()

    def run(self):
        while True:
            wait = self.next_at - time.time()
            if wait > 0:
                self.wake.wait(wait)
                self.wake.clear()
                continue
            self.next_at = time.time() + self.next_interval()
            if self.token is None:
                continue
            self.busy = True
            try:
                with self.sync_lock:
                    if self.token is None:  # közben kijelentkeztek
                        continue
                    changed = self.sync_once()
                self.error, self.backoff, self.last_ok = "", 0, time.time()
                if changed:
                    self.burst = 0
                    with self.tlock:
                        self.next_at = min(self.next_at, time.time() + self.next_interval())
            except AuthExpired:
                with self.tlock:
                    self.token = None
                    self._save_token()
                    self.need_relogin, self.error = True, ""
                self.store.author = ""
            except (urllib.error.URLError, socket.timeout, ConnectionError):
                self.error = "Nincs kapcsolat a Google-lel – később újrapróbálja."
                self._retry_later()
            except HttpError as e:
                if e.code == 429 or e.code >= 500:
                    self.error = "A Google most nem elérhető – később újrapróbálja."
                else:
                    log_exception(*sys.exc_info())
                    self.error = "Szinkronhiba (%s) – később újrapróbálja." % e.detail()
                self._retry_later()
            except Exception:
                log_exception(*sys.exc_info())
                self.error = "Szinkronhiba (részletek: postit.log) – később újrapróbálja."
                self._retry_later()
            finally:
                self.busy = False

    def next_interval(self):
        """A következő lekérésig hátralévő idő: változás után BURST szerint, egyébként POLL."""
        if self.burst < len(self.BURST):
            self.burst += 1
            return self.BURST[self.burst - 1]
        return self.POLL

    def _retry_later(self):
        self.dirty = True
        self.backoff = min(300, max(15, self.backoff * 2))
        self.next_at = time.time() + self.backoff

    def sync_once(self):
        files = self._list_files()
        if (not self.dirty and len(files) == 1 and files[0].get("version")
                and files[0]["version"] == self.store.meta.get("version")):
            return False  # se itt, se a Drive-on nem változott semmi
        self.dirty = False
        remote = {}
        for f in files:  # ha két gép egyszerre hozta létre, több fájl is lehet: összefésüljük
            remote = merge_notes(self._download(f["id"]), remote)[0] if remote else self._download(f["id"])
        local = self.store.sync_view()
        out, to_local = merge_notes(local, remote)
        if to_local:
            self.store.apply_remote(to_local)
        self.store.prune_deleted(time.time() - TOMBSTONE_DAYS * 86400)
        fid = files[0]["id"] if files else None
        version = files[0].get("version") if files else None
        uploaded = out != remote or len(files) != 1
        if uploaded:  # feltöltés csak akkor, ha a helyi állapot eltér a Drive-on lévőtől
            body = json.dumps({"format": 1, "notes": out, "saved_at": round(time.time(), 3),
                               "saved_on": socket.gethostname()}, ensure_ascii=False).encode("utf-8")
            res = self._upload(fid, body)
            fid, version = res.get("id"), res.get("version")
            for f in files:
                if f["id"] != fid:
                    try:
                        self._http("DELETE", "%s/%s" % (self.FILES, f["id"]))
                    except HttpError:
                        pass
        self.store.set_meta(version=version)
        return bool(to_local) or uploaded


class HttpError(Exception):
    def __init__(self, code, body):
        super().__init__("HTTP %d" % code)
        self.code, self.body = code, body

    def detail(self):
        try:
            d = json.loads(self.body.decode("utf-8"))
            return d.get("error_description") or str(d.get("error"))
        except (ValueError, AttributeError):
            return "HTTP %d" % self.code


SYNC = None  # Syncer


# ---------------------------------------------------------------------------
# macOS
# ---------------------------------------------------------------------------
_MAC_MODS = {"cmd": 0x100, "shift": 0x200, "alt": 0x800, "ctrl": 0x1000}
_MAC_KEYS = dict(zip("asdfhgzxcvbqweryt", (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17)))
_MAC_KEYS.update({"o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46})
_MAC_KEYS.update({"f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76, "f5": 0x60, "f6": 0x61, "f7": 0x62,
                  "f8": 0x64, "f9": 0x65, "f10": 0x6D, "f11": 0x67, "f12": 0x6F})


def parse_mac_hotkey(combo):
    """'ctrl+cmd+n' -> (Carbon módosítók, billentyűkód) vagy None. (A kód a billentyű helye, nem a betű.)"""
    if not combo:
        return None
    mods, key = 0, None
    for part in combo.lower().split("+"):
        if part in _MAC_MODS:
            mods |= _MAC_MODS[part]
        elif part in _MAC_KEYS:
            key = _MAC_KEYS[part]
        else:
            return None
    return (mods, key) if key is not None and mods else None


class MacHotkeys:
    """macOS globális gyorsbillentyűk: Carbon RegisterEventHotKey (nem kell hozzá kisegítő engedély).
    A fő szálon működik: a Qt eseményhurka kézbesíti az eseményeket."""
    SIGNATURE = 0x50535449  # 'PSTI'

    def __init__(self, bridge):
        import ctypes
        from ctypes import POINTER, c_int32, c_uint32, c_ulong, c_void_p
        self.ct = ctypes
        self.bridge = bridge
        self.status = {}
        self.refs = {}
        self.registered = threading.Event()
        c = self.carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")

        class EventTypeSpec(ctypes.Structure):
            _fields_ = [("eventClass", c_uint32), ("eventKind", c_uint32)]

        class HotKeyID(ctypes.Structure):
            _fields_ = [("signature", c_uint32), ("id", c_uint32)]

        self.HotKeyID = HotKeyID
        handler_t = ctypes.CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)
        self._cb = handler_t(self._on_event)  # referencia kell, különben a szemétgyűjtő eldobja
        c.GetApplicationEventTarget.restype = c_void_p
        c.GetApplicationEventTarget.argtypes = []
        c.InstallEventHandler.restype = c_int32
        c.InstallEventHandler.argtypes = [c_void_p, handler_t, c_ulong, POINTER(EventTypeSpec), c_void_p,
                                          POINTER(c_void_p)]
        c.RegisterEventHotKey.restype = c_int32
        c.RegisterEventHotKey.argtypes = [c_uint32, c_uint32, HotKeyID, c_void_p, c_uint32, POINTER(c_void_p)]
        c.UnregisterEventHotKey.restype = c_int32
        c.UnregisterEventHotKey.argtypes = [c_void_p]
        c.GetEventParameter.restype = c_int32
        c.GetEventParameter.argtypes = [c_void_p, c_uint32, c_uint32, c_void_p, c_ulong, c_void_p,
                                        POINTER(HotKeyID)]
        self.target = c.GetApplicationEventTarget()
        spec = EventTypeSpec(0x6B657962, 5)  # kEventClassKeyboard, kEventHotKeyPressed
        self.handler_ref = c_void_p()
        err = c.InstallEventHandler(self.target, self._cb, 1, ctypes.byref(spec), None,
                                    ctypes.byref(self.handler_ref))
        if err:
            raise OSError("InstallEventHandler hiba: %d" % err)
        bridge.hotkeys_reload.connect(self._register)

    def _on_event(self, call_ref, event, user_data):
        try:
            hk = self.HotKeyID()
            # kEventParamDirectObject ('----'), typeEventHotKeyID ('hkid')
            err = self.carbon.GetEventParameter(event, 0x2D2D2D2D, 0x686B6964, None,
                                                self.ct.sizeof(hk), None, self.ct.byref(hk))
            if not err and hk.signature == self.SIGNATURE and hk.id in HotkeyThread.IDS:
                self.bridge.hotkey.emit(HotkeyThread.IDS[hk.id][1])
        except Exception:
            log_exception(*sys.exc_info())
        return 0

    def _register(self):
        for ref in self.refs.values():
            self.carbon.UnregisterEventHotKey(ref)
        self.refs = {}
        status = {}
        for hid, (key, name) in HotkeyThread.IDS.items():
            parsed = parse_mac_hotkey(APP_SETTINGS.get(key, ""))
            if not parsed:
                status[name] = "ki"
                continue
            ref = self.ct.c_void_p()
            err = self.carbon.RegisterEventHotKey(parsed[1], parsed[0], self.HotKeyID(self.SIGNATURE, hid),
                                                  self.target, 0, self.ct.byref(ref))
            if err:
                status[name] = "foglalt"
            else:
                self.refs[hid] = ref
                status[name] = "ok"
        self.status = status
        self.registered.set()

    def start(self):
        self._register()

    def reload(self):
        self.registered.clear()
        self.bridge.hotkeys_reload.emit()  # más szálról hívva a fő szálon fut le
        self.registered.wait(1.0)

    def stop(self):
        for ref in self.refs.values():
            self.carbon.UnregisterEventHotKey(ref)
        self.refs = {}


_OBJC = {}


def mac_float_window(widget):
    """macOS: a cetli minden asztalon (Space) és teljes képernyős alkalmazások fölött is látsszon,
    és ne tűnjön el, amikor másik program aktív."""
    import ctypes
    if QGuiApplication.platformName() != "cocoa":  # pl. képernyő nélküli teszt: nincs natív NSWindow
        return
    try:
        if "lib" not in _OBJC:
            lib = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
            lib.sel_registerName.restype = ctypes.c_void_p
            lib.sel_registerName.argtypes = [ctypes.c_char_p]
            _OBJC["lib"] = lib
        lib = _OBJC["lib"]

        def send(obj, sel, restype, argtypes, *args):
            fn = ctypes.cast(lib.objc_msgSend, ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes))
            return fn(obj, lib.sel_registerName(sel), *args)

        window = send(int(widget.winId()), b"window", ctypes.c_void_p, ())
        if not window:
            return
        # NSWindowCollectionBehavior: CanJoinAllSpaces | Stationary | FullScreenAuxiliary
        send(window, b"setCollectionBehavior:", None, (ctypes.c_ulong,), (1 << 0) | (1 << 4) | (1 << 8))
        send(window, b"setHidesOnDeactivate:", None, (ctypes.c_bool,), False)
    except Exception:
        if not _OBJC.get("logged"):
            _OBJC["logged"] = True
            log_exception(*sys.exc_info())


def keychain_save(raw):
    """macOS Keychain: a jelszó a standard bemeneten megy (nem látszik a folyamatlistában)."""
    import subprocess
    cmd = "add-generic-password -U -s Post-it -a google -X %s\n" % raw.hex()
    try:
        subprocess.run(["/usr/bin/security", "-i"], input=cmd.encode(), capture_output=True, timeout=15)
    except subprocess.SubprocessError as exc:
        raise OSError("a kulcskarika nem válaszolt: %s" % exc)
    if keychain_load() != raw:
        raise OSError("nem sikerült a kulcskarikába menteni")


def keychain_load():
    import subprocess
    try:
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "Post-it", "-a", "google", "-w"],
                           capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def keychain_delete():
    import subprocess
    try:
        subprocess.run(["/usr/bin/security", "delete-generic-password", "-s", "Post-it", "-a", "google"],
                       capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass


HOTKEYS = None  # HotkeyThread (Windows) vagy MacHotkeys
HIDE_STATE = {"on": False}  # gyorsbillentyűvel ideiglenesen elrejtve (nem mentődik)


# ---------------------------------------------------------------------------
# HTTP szerver
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    store = None
    bridge = None
    port = 8765

    def log_message(self, *args):
        pass  # csendes

    # Csak helyi hívások: Host ellenőrzés (DNS rebinding ellen) és szűk CORS
    def _allowed_origin(self):
        origin = self.headers.get("Origin")
        ok = {"null", "http://127.0.0.1:%d" % self.port, "http://localhost:%d" % self.port}
        return origin if origin in ok else None

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in ("127.0.0.1:%d" % self.port, "localhost:%d" % self.port)

    def _send(self, code, obj=None, body=None, ctype="application/json; charset=utf-8"):
        if body is None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8") if obj is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        origin = self._allowed_origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except ValueError:
            return None

    def _guard(self):
        if not self._host_ok():
            self._send(403, {"error": "forbidden host"})
            return False
        origin = self.headers.get("Origin")
        if origin and not self._allowed_origin():
            self._send(403, {"error": "forbidden origin"})
            return False
        return True

    def _match(self, pattern):
        m = re.match(pattern, self.path.split("?", 1)[0])
        return m.group(1) if m else None

    def do_OPTIONS(self):
        if self._guard():
            self._send(204)

    def do_GET(self):
        if not self._guard():
            return
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            try:
                with open(HTML_FILE, "rb") as f:
                    self._send(200, body=f.read(), ctype="text/html; charset=utf-8")
            except OSError:
                self._send(404, {"error": "index.html nem található"})
        elif path == "/api/notes":
            snap = self.store.snapshot()
            snap["clickthrough"] = APP_SETTINGS["clickthrough"]
            snap["hidden_all"] = HIDE_STATE["on"]
            snap["sync"] = SYNC.status() if SYNC else None
            self._send(200, snap)
        elif path == "/api/settings":
            self._send(200, settings())
        elif path == "/api/sync":
            self._send(200, SYNC.status() if SYNC else {})
        elif path == "/oauth/callback":
            self._oauth_callback()
        elif path == "/api/version":
            self._send(200, {"version": VERSION, "arrange_modes": ARRANGE_MODES})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._guard():
            return
        data = self._body()
        if data is None:
            return self._send(400, {"error": "hibás JSON"})
        path = self.path.split("?", 1)[0]
        reset_id = self._match(r"^/api/notes/([0-9a-f]+)/reset$")
        if path == "/api/notes":
            self._send(201, self.store.create(data))
        elif path == "/api/hide_all":
            on = bool(data.get("on")) if isinstance(data, dict) else False
            self.bridge.hotkey.emit("hide" if on else "unhide")
            self._send(200, {"hidden_all": on})
        elif path == "/api/notes/all":
            if isinstance(data, dict) and data.get("visible"):
                self.bridge.hotkey.emit("unhide")   # a "Mind mutat" a gyorsbillentyűs elrejtést is feloldja
            self._send(200, self.store.update_all(data))
        elif reset_id:
            if self.store.get(reset_id) is None:
                return self._send(404, {"error": "nincs ilyen post-it"})
            self.bridge.reset.emit(reset_id)
            self._send(202, {"ok": True})
        elif path == "/api/arrange":
            mode = data.get("mode") if isinstance(data, dict) else None
            if mode not in ARRANGE_MODES:
                return self._send(400, {"error": "ismeretlen rendezés", "modes": ARRANGE_MODES})
            self.bridge.arrange.emit(mode)
            self._send(202, {"ok": True})
        elif path == "/api/shutdown":
            self._send(200, {"ok": True})
            self.bridge.quit.emit()
        elif path == "/api/sync/login" and SYNC:
            try:
                url = SYNC.login_url("http://127.0.0.1:%d/oauth/callback" % self.port)
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
            self._send(200, {"url": url})
        elif path == "/api/sync/client" and SYNC:
            creds, err = Syncer.check_client(data)  # a vezérlőben kiválasztott google_client.json
            if creds is None:
                return self._send(400, {"error": err})
            tmp = CLIENT_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            replace_file(tmp, CLIENT_FILE)
            self._send(200, SYNC.status())
        elif path == "/api/sync/now" and SYNC:
            SYNC.dirty = True
            SYNC.kick()
            self._send(200, SYNC.status())
        elif path == "/api/sync/logout" and SYNC:
            SYNC.logout()
            self._send(200, SYNC.status())
        else:
            self._send(404, {"error": "not found"})

    def _oauth_callback(self):
        """Ide irányít vissza a Google a bejelentkezés után."""
        q = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
        get = lambda k: (q.get(k) or [""])[0]
        if get("error"):
            ok, msg = False, ("A bejelentkezést megszakítottad." if get("error") == "access_denied"
                              else "A Google hibát jelzett: " + get("error"))
        elif not SYNC:
            ok, msg = False, "A szinkron nem érhető el."
        else:
            try:
                SYNC.finish_login(get("code"), get("state"))
            except NeedRetry as exc:  # a Drive-jog elkérése még egyszer, ugyanattól a fióktól
                return self._redirect(exc.url)
            except (ValueError, AuthExpired, HttpError, OSError) as exc:
                ok, msg = False, "A bejelentkezés nem sikerült: " + (exc.detail() if isinstance(exc, HttpError) else str(exc))
            else:  # siker: vissza a vezérlőbe, ott egy pipa jelzi
                return self._redirect("/#signed-in")
        import html
        page = ("<!DOCTYPE html><meta charset='utf-8'><title>Post-it – Google-fiók</title>"
                "<body style='font:16px Segoe UI,sans-serif;background:#f4f2ee;color:#2b2a28;"
                "display:grid;place-items:center;height:90vh'><div style='background:#fff;padding:28px 36px;"
                "border-radius:12px;border:1px solid #e4e0d8;max-width:520px'><p style='font-size:18px'>⚠ %s</p>"
                "<p><a href='/#sync'>Vissza a vezérlőbe</a></p></div>" % html.escape(msg))
        self._send(200, body=page.encode("utf-8"), ctype="text/html; charset=utf-8")

    def _redirect(self, url):
        self.send_response(302)
        self.send_header("Location", url)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_PATCH(self):
        if not self._guard():
            return
        if self.path.split("?", 1)[0] == "/api/settings":
            data = self._body()
            if not isinstance(data, dict):
                return self._send(400, {"error": "hibás JSON"})
            try:
                changed = False
                for key in ("clickthrough", "tooltips"):
                    if key in data:
                        APP_SETTINGS[key] = bool(data[key])
                        changed = True
                hk_changed = False
                for key, choices in HOTKEY_CHOICES.items():
                    if key in data:
                        if data[key] not in choices:
                            return self._send(400, {"error": "ismeretlen gyorsbillentyű"})
                        APP_SETTINGS[key] = data[key]
                        changed = hk_changed = True
                if hk_changed and HOTKEYS:
                    HOTKEYS.reload()
                if changed:
                    save_app_settings()
                    self.bridge.settings.emit()
                if "autostart" in data:
                    set_autostart(bool(data["autostart"]))
            except OSError as exc:
                return self._send(500, {"error": str(exc)})
            return self._send(200, settings())
        nid = self._match(r"^/api/notes/([0-9a-f]+)$")
        data = self._body()
        if data is None:
            return self._send(400, {"error": "hibás JSON"})
        note = self.store.update(nid, data) if nid else None
        if note is None:
            return self._send(404, {"error": "nincs ilyen post-it"})
        self._send(200, note)

    def do_DELETE(self):
        if not self._guard():
            return
        nid = self._match(r"^/api/notes/([0-9a-f]+)$")
        if nid and self.store.delete(nid):
            self._send(200, {"ok": True})
        else:
            self._send(404, {"error": "nincs ilyen post-it"})


class Server(ThreadingHTTPServer):
    """Kizárólagos port: Windowson a Python alapból SO_REUSEADDR-t használ, amivel egy
    második példány is rá tud ülni ugyanarra a portra – ezt tiltjuk le."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


_SSL_CTX = None


def ssl_context():
    """TLS-beállítás a Google felé. A rendszer tanúsítványai mellé a certifi csomagét is betölti: a Macre
    csomagolt (és a python.org-os) Python nem látja a macOS tanúsítványtárát, enélkül minden HTTPS-kérés
    CERTIFICATE_VERIFY_FAILED hibával elbukik."""
    global _SSL_CTX
    if _SSL_CTX is None:
        ctx = ssl.create_default_context()
        try:
            import certifi
            ctx.load_verify_locations(certifi.where())
        except (ImportError, OSError):
            pass
        _SSL_CTX = ctx
    return _SSL_CTX


def https_selftest():
    """--selftest-https: eléri-e a program a Google-t ellenőrzött TLS-sel (a Mac-es build próbájához)."""
    try:
        urllib.request.urlopen("https://oauth2.googleapis.com/", timeout=15, context=ssl_context()).close()
    except urllib.error.HTTPError:
        pass  # a szerver válaszolt (pl. 404): a TLS rendben volt
    except Exception as exc:
        sys.stderr.write("HTTPS hiba: %s\n" % exc)
        return 1
    return 0


def http_json(url, method="GET", body=None, timeout=2.0):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


PORT_TRIES = 20  # ha a kért port foglalt, a következő ennyi portot próbálja (8765, 8766, …)


def port_url(port):
    return "http://127.0.0.1:%d/" % port


def open_server(port, tries=PORT_TRIES):
    """Szerver indítása. Visszaad: (szerver vagy None, port).
    Ha egy porton már ugyanez a verzió fut: (None, annak a portja) – csak a vezérlőt kell megnyitni.
    Ha más verziójú Post-it fut rajta: leállítja, és átveszi a helyét.
    Ha egy másik program foglalja: a következő portot próbálja."""
    for p in range(port, port + tries):
        try:
            return Server(("127.0.0.1", p), Handler), p
        except OSError:
            pass
        try:
            running = http_json(port_url(p) + "api/version").get("version")
        except Exception:
            continue  # nem Post-it (vagy nem válaszol): másik program foglalja, megyünk tovább
        if running == VERSION:
            return None, p
        try:
            http_json(port_url(p) + "api/shutdown", "POST", {})
        except Exception:
            pass
        deadline = time.time() + 6
        while time.time() < deadline:
            time.sleep(0.3)
            try:
                return Server(("127.0.0.1", p), Handler), p
            except OSError:
                continue
    raise SystemExit("Nincs szabad port (%d–%d)." % (port, port + tries - 1))


def main():
    ap = argparse.ArgumentParser(description="Post-it szerver")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="ne nyissa meg a vezérlőt induláskor")
    ap.add_argument("--selftest-https", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.selftest_https:
        sys.exit(https_selftest())
    load_app_settings()

    server, port = open_server(args.port)
    url = port_url(port)
    Handler.port = port
    if server is None:  # már fut ez a verzió: csak megnyitjuk a vezérlőt
        webbrowser.open(url)
        return

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Post-it")
    bridge = Bridge()
    store = Store(notify=bridge.sync.emit)
    Handler.store, Handler.bridge = store, bridge
    global SYNC
    SYNC = Syncer(store)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    if get_autostart():  # ha közben áthelyezted a mappát vagy a Pythont, frissítjük az útvonalat
        try:
            set_autostart(True)
        except OSError:
            pass

    ui = UI(app, store, bridge, url)
    SYNC.start()  # a felület után: a távoli cetlik már megjelenhetnek
    global HOTKEYS
    if sys.platform == "win32":
        HOTKEYS = HotkeyThread(bridge)
        HOTKEYS.start()
        HOTKEYS.registered.wait(1.0)
    elif IS_MAC:
        try:
            HOTKEYS = MacHotkeys(bridge)
            HOTKEYS.start()
        except Exception:
            HOTKEYS = None
            log_exception(*sys.exc_info())
    if not store.ids() and not store.account:
        store.create({"text": "Szia! Én egy post-it vagyok.\n\nFejléc: húzás, görgetés = forgatás,\n"
                              "jobb klikk = beállítások.\nJobb alsó sarok: átméretezés."})
    if not args.no_browser:
        QTimer.singleShot(400, ui.open_browser)
    try:
        app.exec()
    finally:
        if HOTKEYS:
            HOTKEYS.stop()
        server.shutdown()


if __name__ == "__main__":
    main()
