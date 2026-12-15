"""Két szimulált gép, közös hamis Drive – a szinkronlogika tesztje (hálózat nélkül).

Futtatás: python tests/test_sync.py
"""
import importlib.util, json, os, sys, tempfile, time

SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "postit_server.py")
DRIVES = {}         # fiók e-mail -> {fid: (version, bytes)}  (minden fióknak saját Drive-ja)
DRIVE = DRIVES.setdefault("en@example.com", {})  # a két gép közös fiókja
COUNTER = {"n": 0, "uploads": 0}


def load(name):
    d = tempfile.mkdtemp(prefix=name + "_")
    spec = importlib.util.spec_from_file_location(name, SRC)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    sys.excepthook = sys.__excepthook__  # a program a naplóba írná a hibákat; itt a konzolra kellenek
    for k in ("DATA_FILE", "SYNC_FILE", "TOKEN_FILE", "CLIENT_FILE", "LOG_FILE"):
        setattr(m, k, os.path.join(d, os.path.basename(getattr(m, k))))
    m.DATA_DIR = d  # a fiókonkénti fájlok is ide kerüljenek, ne a program mappájába
    return m, d


class Fake:
    def _drive(self):
        return DRIVES.setdefault(self.token["email"], {})

    def _list_files(self):
        return [{"id": fid, "version": str(v)} for fid, (v, _) in sorted(self._drive().items())]

    def _download(self, fid):
        return self.mod.clean_remote(json.loads(self._drive()[fid][1]))

    def _upload(self, fid, body):
        COUNTER["uploads"] += 1
        COUNTER["n"] += 1
        fid = fid or "f%d" % COUNTER["n"]
        drive = self._drive()
        v = drive[fid][0] + 1 if fid in drive else 1
        drive[fid] = (v, body)
        return {"id": fid, "version": str(v)}

    def _http(self, method, url, *a, **kw):
        assert method == "DELETE"
        self._drive().pop(url.rsplit("/", 1)[1], None)


def machine(name):
    m, d = load(name)
    notes = []
    store = m.Store(notify=notes.append)
    S = type("S", (Fake, m.Syncer), {})
    s = S(store)
    s.mod = m
    s.token = {"refresh_token": "x", "email": "en@example.com"}  # mindkét gépen ugyanaz a fiók
    store.author = s.token["email"]
    return m, store, s


ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1
    print("  ok:", msg)


ma, A, sa = machine("gepA")
mb, B, sb = machine("gepB")
tick = lambda: time.sleep(0.01)

print("1. új cetli A-n -> B-n megjelenik A megjelenésével")
n = A.create({"text": "Tej", "color": "#ffb8d9", "w": 300})
sa.sync_once(); sb.sync_once()
bn = B.get(n["id"])
check(bn and bn["text"] == "Tej", "B megkapta a szöveget")
check(bn["color"] == "#ffb8d9" and bn["w"] == 300, "B A színével és méretével indul")
check(bn["by"] == "en@example.com", "szerző átjött")

print("2. közös megjelenés (szín, méret…), de a hely gépenként külön")
ax = A.get(n["id"])["x"]
B.update(n["id"], {"x": 5, "y": 7})
before = COUNTER["uploads"]
sb.sync_once(); sa.sync_once()
check(COUNTER["uploads"] == before, "csak a hely változott: nincs feltöltés")
tick(); B.update(n["id"], {"color": "#b3dcff", "w": 320, "x": 9})
sb.sync_once(); sa.sync_once()
an = A.get(n["id"])
check(an["color"] == "#b3dcff" and an["w"] == 320, "B színváltása és átméretezése A-n is megjelenik")
check(an["x"] == ax, "B helye nem írja felül A-ét")
before = COUNTER["uploads"]
sa.sync_once(); sb.sync_once(); sa.sync_once()
check(COUNTER["uploads"] == before, "utána nincs oda-vissza feltöltés")
tick(); A.update(n["id"], {"text": "Tej!"}); tick(); B.update(n["id"], {"rotation": 3.5})
sa.sync_once(); sb.sync_once(); sa.sync_once()
check(A.get(n["id"])["text"] == B.get(n["id"])["text"] == "Tej!", "egyidejűleg: A szövege megmaradt")
check(A.get(n["id"])["rotation"] == B.get(n["id"])["rotation"] == 3.5, "egyidejűleg: B forgatása is megmaradt")
tick(); A.update(n["id"], {"text": "Tej"})
sa.sync_once(); sb.sync_once()

print("3. szövegmódosítás B-n -> A-n")
tick(); B.update(n["id"], {"text": "Tej, kenyér"})
sb.sync_once(); sa.sync_once()
check(A.get(n["id"])["text"] == "Tej, kenyér", "A megkapta")
check(A.get(n["id"])["color"] == "#b3dcff", "a közös szín megmaradt")

print("4. ütközés: mindkettő módosít, a későbbi nyer")
A.update(n["id"], {"text": "A változat"}); tick()
B.update(n["id"], {"text": "B változat (később)"})
sa.sync_once(); sb.sync_once(); sa.sync_once()
check(A.get(n["id"])["text"] == B.get(n["id"])["text"] == "B változat (később)", "B későbbi változata nyert mindkét gépen")

print("5. kész jelölés: A-n eltűnik, visszavonás visszahozza")
tick(); B.update(n["id"], {"done": True, "visible": False})
sb.sync_once(); sa.sync_once()
a = A.get(n["id"])
check(a["done"] and not a["visible"], "A-n kész és rejtett")
tick(); A.update(n["id"], {"done": False, "visible": True})
sa.sync_once(); sb.sync_once()
b = B.get(n["id"])
check(not b["done"] and b["visible"], "B-n visszajött")

print("6. törlés terjed, és nem támad fel")
m2 = B.create({"text": "törlendő"}); sb.sync_once(); sa.sync_once()
check(A.get(m2["id"]) is not None, "A megkapta a törlendőt")
tick(); A.delete(m2["id"]); sa.sync_once(); sb.sync_once(); sa.sync_once()
check(B.get(m2["id"]) is None and A.get(m2["id"]) is None, "mindkét gépről törlődött")

print("7. törlés vs. későbbi szerkesztés: a szerkesztés nyer")
m3 = A.create({"text": "vita"}); sa.sync_once(); sb.sync_once()
A.delete(m3["id"]); tick()
B.update(m3["id"], {"text": "vita – szerkesztve"})
sa.sync_once(); sb.sync_once(); sa.sync_once()
check(A.get(m3["id"]) and A.get(m3["id"])["text"] == "vita – szerkesztve", "A-n visszajött a szerkesztett")

print("8. nincs változás -> nincs letöltés/feltöltés")
before = COUNTER["uploads"]
calls = {"dl": 0}
orig = sa._download
sa._download = lambda fid: (calls.__setitem__("dl", calls["dl"] + 1), orig(fid))[1]
sa.sync_once(); sa.sync_once()
check(COUNTER["uploads"] == before and calls["dl"] <= 1, "üresjáratban nincs forgalom (legfeljebb 1 letöltés)")
sa._download = orig

print("9. két gép egyszerre hozta létre a fájlt -> összefésül, egy marad")
DRIVE.clear(); A.set_meta(version=None); B.set_meta(version=None)
fa = A.create({"text": "csak A"}); fb = B.create({"text": "csak B"})
sa._upload(None, json.dumps({"notes": sa.store.sync_view()}).encode())
sb._upload(None, json.dumps({"notes": sb.store.sync_view()}).encode())
check(len(DRIVE) == 2, "két fájl van")
sa.dirty = True; sa.sync_once(); sb.dirty = True; sb.sync_once()
check(len(DRIVE) == 1, "egy fájl maradt")
check(A.get(fb["id"]) and B.get(fa["id"]), "mindkét gép mindent lát")
check(sorted(A.ids()) == sorted(B.ids()), "azonos cetlik")

print("10. régi (időbélyeg nélküli) cetlik és sérült távoli bejegyzés")
doc = {"notes": {"zz": {"text": 1}, "abc": "rossz", "def": {"updated": "x"}, "0a": {"text": "jó", "updated": 5}}}
r = ma.clean_remote(doc)
check(set(r) == {"0a"}, "csak az érvényes bejegyzés marad")
old_t = time.time() - 100 * 86400
out, _ = ma.merge_notes({}, {"aa": {"deleted": True, "updated": old_t}})
check("aa" not in out, "90 napnál régebbi törlés elfelejtődik")

print("11. újraindítás után megmarad (notes.json + sync.json)")
A2 = ma.Store(notify=lambda nid: None)
check(A2.get(fa["id"])["updated"] == A.get(fa["id"])["updated"], "updated mentődik")
n_lu = A.get(n["id"])["look_updated"]
check(n_lu > 0 and A2.get(n["id"])["look_updated"] == n_lu, "look_updated mentődik")
check(m2["id"] in A2.deleted, "törlések mentődnek")
check(A2.meta["machine"] == A.meta["machine"], "gépazonosító állandó")

if sys.platform == "win32":
    print("12. DPAPI-s token mentés/betöltés")
    sa.token = {"refresh_token": "titok-123", "email": "a@x", "access_token": "", "expires": 0}
    sa._save_token()
    raw = open(ma.TOKEN_FILE, encoding="utf-8").read()
    check("titok-123" not in raw and "dpapi" in raw, "a fájlban titkosítva van")
    check(sa._load_token()["refresh_token"] == "titok-123", "visszafejthető")
else:
    print("12. (DPAPI csak Windowson; a macOS-kulcskarikát a teszt szándékosan nem érinti)")
    sa.token = {"refresh_token": "titok-123", "email": "a@x", "access_token": "", "expires": 0}

print("12b. a google_client.json ellenőrzése")
check(ma.Syncer.check_client({"web": {"client_id": "x", "client_secret": "y"}})[0] is None, "webes kliens elutasítva")
check(ma.Syncer.check_client({"installed": {"client_id": "x"}})[0] is None, "titok nélkül elutasítva")
check(ma.Syncer.check_client({"installed": {"client_id": "x", "client_secret": "y"}})[0] == ("x", "y"), "asztali kliens elfogadva")
check(ma.parse_mac_hotkey("ctrl+cmd+n") == (0x1100, 45), "Mac gyorsbillentyű: Ctrl+Cmd+N")
check(ma.parse_mac_hotkey("ctrl+shift+f10") == (0x1200, 0x6D), "Mac gyorsbillentyű: Ctrl+Shift+F10")
check(ma.parse_mac_hotkey("n") is None and ma.parse_mac_hotkey("cmd+?") is None, "hibás kombináció elutasítva")
for key, choices in ma.HOTKEY_CHOICES.items():
    parse = ma.parse_mac_hotkey if ma.IS_MAC else ma.parse_hotkey
    check(all(parse(c) for c in choices if c), "minden választható %s érvényes ezen a rendszeren" % key)

print("13. bejelentkezési URL és visszatérés (hamis Google-lel)")
json.dump({"installed": {"client_id": "cid.apps.googleusercontent.com", "client_secret": "sec"}},
          open(ma.CLIENT_FILE, "w"))
url = sa.login_url("http://127.0.0.1:8765/oauth/callback")
import urllib.parse as up
qs = up.parse_qs(up.urlsplit(url).query)
check(qs["code_challenge_method"] == ["S256"] and "drive.appdata" in qs["scope"][0], "PKCE + drive.appdata")
state = qs["state"][0]
import base64
idt = "x." + base64.urlsafe_b64encode(json.dumps({"email": "uj@example.com"}).encode()).decode().rstrip("=") + ".y"
sa._token_request = lambda form: {"access_token": "at", "expires_in": 3600, "refresh_token": "rt",
                                  "scope": "openid email https://www.googleapis.com/auth/drive.appdata", "id_token": idt}
check(sa.finish_login("kod", state) == "uj@example.com", "e-mail kiolvasva")
check(sa.store.account == "uj@example.com" and len(sa.store.ids()) > 0,
      "a gép első bejelentkezése: a meglévő cetlik ehhez a fiókhoz kerülnek")
check(sa.store.author == "uj@example.com", "szerző beállítva")
check(sa.finish_login("kod", state) == "uj@example.com",
      "ha a böngésző kétszer hívja vissza, a második is sikeres (nem hibát mutat)")
try:
    sa.finish_login("kod", "ismeretlen-state"); check(False, "ismeretlen state")
except ValueError:
    check(True, "ismeretlen state: hiba")
check(qs.get("include_granted_scopes") == ["true"], "korábban megadott jogok is kérve")
st2 = up.parse_qs(up.urlsplit(sa.login_url("http://127.0.0.1:8765/oauth/callback")).query)["state"][0]
sa._token_request = lambda form: {"access_token": "at", "refresh_token": "rt", "scope": "openid email", "id_token": idt}
try:
    sa.finish_login("kod", st2); check(False, "Drive-jog nélkül")
except ma.NeedRetry as e:
    q2 = up.parse_qs(up.urlsplit(e.url).query)
    check(q2.get("login_hint") == ["uj@example.com"] and q2["prompt"] == ["consent"],
          "Drive-jog nélkül: automatikus újrakérés ugyanattól a fióktól, fiókválasztó nélkül")
    st3 = q2["state"][0]
try:
    sa.finish_login("kod", st2); check(False, "ismételt visszahívás")
except ma.NeedRetry:
    check(True, "ismételt visszahívás ugyanoda irányít tovább")
try:
    sa.finish_login("kod", st3); check(False, "Drive-jog másodjára sem")
except ma.NeedRetry:
    check(False, "nem kér újra a végtelenségig")
except ValueError as e:
    check("Drive" in str(e), "ha másodjára sincs Drive-jog: érthető hiba")
revoked = []
_old_http = sa._http
sa._http = lambda method, url, **kw: revoked.append(url) or b""
sa.logout()
sa._http = _old_http
check(not any("revoke" in u for u in revoked), "kijelentkezés nem vonja vissza a hozzáférést (a többi gép tovább szinkronizál)")

print("14. fiókonként külön cetlik ugyanazon a gépen")
mc, C, sc = machine("gepC")
C.create({"text": "régi helyi cetli"})
check(not C.account and len(C.ids()) == 1, "kezdetben helyi készlet")
C.use_account("Gyuri@Example.com")
check(C.account == "gyuri@example.com" and len(C.ids()) == 1, "első bejelentkezés: a helyi cetlik a fiókhoz kerülnek")
check(json.load(open(mc.DATA_FILE, encoding="utf-8")) == [], "a helyi készlet kiürült (nincs dupla)")
sc.token = {"refresh_token": "x", "email": "gyuri@example.com"}; sc.dirty = True; sc.sync_once()
gy_ids = set(C.ids())
seen = []
C.notify = seen.append
C.use_account("kuckó@example.com")
sc.token = {"refresh_token": "x", "email": "kuckó@example.com"}; C.author = "kuckó@example.com"
check(C.ids() == [] and set(seen) >= gy_ids, "másik fiók: üres készlet, az előző cetlijei eltűntek a képernyőről")
sc.dirty = True; sc.sync_once()
check(C.ids() == [], "a másik fiók Drive-járól nem jön át az első fiók cetlije")
k = C.create({"text": "kuckó cetlije"}); sc.sync_once()
check(len(DRIVES["kuckó@example.com"]) == 1 and len(DRIVES["gyuri@example.com"]) == 1, "fiókonként külön Drive-fájl")
gy_doc = json.loads(list(DRIVES["gyuri@example.com"].values())[0][1])
check(k["id"] not in gy_doc["notes"], "a kuckó cetlije nem került a gyuri Drive-jára")
C.use_account("gyuri@example.com")
sc.token = {"refresh_token": "x", "email": "gyuri@example.com"}; sc.sync_once()
check(set(C.ids()) == gy_ids, "visszaváltva ismét a gyuri cetlijei látszanak")
C.use_account("")
check(C.ids() == [] and not C.account, "kijelentkezve: a helyi készlet (üres)")
C.use_account("kuckó@example.com")
check([n["text"] for n in C.snapshot()["notes"]] == ["kuckó cetlije"], "a kuckó cetlijei megmaradtak")
import glob
names = " ".join(os.path.basename(x) for x in glob.glob(os.path.join(os.path.dirname(mc.DATA_FILE), "*")))
check("example" not in names and "gyuri" not in names, "a fájlnevekben nincs e-mail-cím")

print("15. mentés, ha egy másik program épp fogja a fájlt")
tdir = tempfile.mkdtemp(prefix="replace_")
src, dst = os.path.join(tdir, "a.tmp"), os.path.join(tdir, "a.json")
open(src, "w").write("uj")
real_replace, fails = os.replace, [2]
def flaky(a, b):
    if fails[0]:
        fails[0] -= 1
        raise PermissionError(5, "A hozzáférés megtagadva")
    real_replace(a, b)
ma.os.replace = flaky
try:
    ma.replace_file(src, dst)
finally:
    ma.os.replace = real_replace
check(open(dst).read() == "uj", "átmeneti zárolás után újrapróbálva sikerül")
check(ma.ssl_context() is ma.ssl_context(), "TLS-beállítás egyszer készül")

print("16. feloldás / felébredés felismerése (a Mac-es figyelő logikája)")
rd = ma.ResumeDetector(1000.0, 50.0, False)
check(not rd.step(1003.0, 53.0, False), "normál futás: nincs esemény")
check(rd.step(1603.0, 56.0, False), "10 perc alvás (a monoton óra állt): felébredés")
check(not rd.step(1606.0, 59.0, True), "képernyő zárolása: nincs esemény")
check(not rd.step(1609.0, 62.0, None), "ismeretlen állapot: nincs esemény, a zárolás megmarad")
check(rd.step(1612.0, 65.0, False), "feloldás: esemény")
check(not rd.step(1615.0, 68.0, False), "utána újra csend")

print("17. változás után sűrűbb lekérés, majd vissza 10 mp-re")
sa.burst = len(sa.BURST)
check([sa.next_interval() for _ in range(3)] == [10, 10, 10], "nyugalomban 10 mp")
sa.burst = 0
seq = [sa.next_interval() for _ in range(16)]
check(seq == [1, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 5, 8, 10, 10], "változás után 1×5, 2×4, 3×3, 5, 8, majd 10 mp")
mx, X, sx = machine("gepX")
my, Y, sy = machine("gepY")
xn = X.create({"text": "gyors"})
sx.sync_once(); sy.sync_once(); sx.sync_once()
before = COUNTER["uploads"]
check(sx.sync_once() is False and sy.sync_once() is False, "változás nélkül: nincs változás jelezve")
check(COUNTER["uploads"] == before, "változás nélkül nincs feltöltés")
tick(); X.update(xn["id"], {"text": "gyorsabb"})
check(sx.sync_once() is True, "helyi változás: feltölt, és jelzi a változást")
check(sy.sync_once() is True and Y.get(xn["id"])["text"] == "gyorsabb", "a másik gép átveszi, és jelzi a változást")

print("18. foglalt port: a következő szabadot veszi fel, és ott megtalálja a futó példányt")
import socket as _socket, threading as _threading
from http.server import HTTPServer, BaseHTTPRequestHandler
_probe = _socket.socket(); _probe.bind(("127.0.0.1", 0)); base = _probe.getsockname()[1]; _probe.close()
class Foreign(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()
    def log_message(self, *a):
        pass
try:
    foreign = HTTPServer(("127.0.0.1", base), Foreign)
except OSError:
    foreign = None
if foreign is None:
    check(True, "(a próbaport foglalt lett, kihagyva)")
else:
    _threading.Thread(target=foreign.serve_forever, daemon=True).start()
    srv, got = ma.open_server(base, tries=5)
    check(srv is not None and got != base, "idegen program a %d-es porton: a Post-it a %d-est kapta" % (base, got))
    ma.Handler.port = got
    _threading.Thread(target=srv.serve_forever, daemon=True).start()
    again, got2 = ma.open_server(base, tries=5)
    check(again is None and got2 == got, "második indítás: megtalálja a futó példányt (csak a vezérlőt nyitja meg)")
    srv.shutdown(); srv.server_close(); foreign.shutdown(); foreign.server_close()

print("\nMinden rendben: %d ellenőrzés" % ok)
sys.exit(0)
