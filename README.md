# Post-it

Mindig minden ablak felett lévő post-itek Windowsra és macOS-re, böngészőből vezérelve.

- `postit_server.py` – az egész backend egy fájlban: Qt (PySide6) ablakok a post-iteknek
  (forgatás, árnyék, felhajtott sarok) + beépített HTTP szerver a vezérlőnek és az API-nak.
- `index.html` – a vezérlő felület, amit a szerver kiszolgál: http://127.0.0.1:8765/
- `stop.bat` – leállítja az összes futó példányt.
- `start.bat` – indítás konzolablak nélkül; első alkalommal telepíti a PySide6-ot (`pip install PySide6`).
- `postit.log` – csak hiba esetén jön létre.
- `notes.json` – az első indításkor jön létre, ebbe mentődnek a post-itek.
- `sync.json`, `google_token.json`, `google_client.json` – a Google-szinkronhoz (lásd lent).
- `notes-<azonosító>.json`, `sync-<azonosító>.json` – Google-fiókonként külön cetlik (a fájlnévben
  nincs e-mail-cím, csak annak kivonata).
  A személyes fájlok egyike sem kerül a git-tárolóba.
- `packaging/` – a Mac-es (`Post-it.app`) és a Windowsos (`Post-it.exe` + Inno Setup-telepítő)
  változat építése PyInstallerrel; `tests/` – tesztek; `.github/workflows/mac.yml` és
  `windows.yml` – a GitHub ezekkel építi meg a telepítőket (lásd lent).

## Telepítés

### Telepítővel (ajánlott)

1. GitHubon a tároló **Actions** fülén a **Windows-telepítő** legutóbbi zöld (sikeres) futása,
   lent az **Artifacts** résznél: `Post-it-windows` (ehhez be kell jelentkezni a GitHubra).
2. Csomagold ki, és indítsd el a `Post-it-setup.exe`-t. A program nincs aláírva, ezért a Windows
   (SmartScreen) elsőre figyelmeztet: **További információ → Futtatás mindenképp**.
3. Rendszergazdai jog nem kell: alapból a saját felhasználód mappájába települ
   (`%LOCALAPPDATA%\Programs\Post-it`), de a hely megváltoztatható. A licenc (MIT) elfogadása után
   kérésre a Windowsszal indul, és asztali parancsikont is kaphat. A Google-kliens benne van, nem
   kell külön betölteni.
4. A Start menü **Post-it** mappájában: *Post-it* (ha már fut, a vezérlőt nyitja meg),
   *Post-it adatmappa*, *Post-it a GitHubon*, *Licenc (MIT)*, *Post-it eltávolítása*.

Az adatok helye: `%APPDATA%\Post-it` (cetlik, beállítások, napló). **Frissítés:** az új
telepítőt futtasd – a cetlik megmaradnak. **Eltávolítás:** Gépházban az alkalmazások között
(Post-it → Eltávolítás); a cetlik mappája megmarad, azt kézzel törölheted.

Ha eddig forrásból (`start.bat`) futtattad: a telepített változat a saját adatmappáját használja.
A Google-fiókba belépve a cetlik szövege megjön; a helyük, színük és méretük átviteléhez másold át
a régi mappából a `notes*.json`, `sync*.json` és `settings.json` fájlokat a `%APPDATA%\Post-it`
mappába (előtte állítsd le mindkét változatot). A Google-bejelentkezést újra el kell végezni.

### Forrásból

1. Kell hozzá **Python 3.9 vagy újabb**: https://www.python.org/downloads/
   (a telepítőben pipáld be: *Add python.exe to PATH*).
2. Csomagold ki a `postit` mappát bárhova (például a Dokumentumok mappába).
3. Kattints duplán a `start.bat`-ra. Az első indításkor letölti a PySide6-ot
   (ehhez internet kell, egyszer kb. 1-2 perc), utána már azonnal indul.

Semmi nem kerül a mappán kívülre, kivéve, ha bekapcsolod az „Indítás a Windowsszal” beállítást
(az egy bejegyzés a saját felhasználód automatikusan induló programjai között). Eltávolítás:
kapcsold ki ezt a beállítást, futtasd a `stop.bat`-ot, és töröld a mappát.

## Indítás

Kattints duplán a `start.bat`-ra. A post-itek megjelennek, a vezérlő pedig megnyílik a böngészőben.
Ha a program már fut, újabb indításkor csak a vezérlőt nyitja meg. Ha egy régebbi verzió fut,
azt leállítja, és átveszi a helyét.

Kézi indítás: `python postit_server.py [--port 8765] [--no-browser]`

**Port:** a vezérlő címe alapból http://127.0.0.1:8765/ (csak erről a gépről érhető el). Ha a 8765-ös
portot egy másik program foglalja, a Post-it a következő szabadot veszi fel (8766, 8767, … legfeljebb
8784). Újabb indításkor ugyanígy végignézi ezeket, és ha valamelyiken már fut, csak a vezérlőt nyitja
meg. A tálcaikon menüjéből a vezérlő mindig a helyes címen nyílik meg.

## Tálcaikon

Amíg a program fut, a tálca jobb oldalán (az óra mellett, esetleg a `^` nyíl alatt) egy sárga
post-it ikon látszik. Kattintás: vezérlő megnyitása. Jobb klikk: új post-it, mind mutat/elrejt,
rendezés, indítás a Windowsszal, kilépés. A start.bat újbóli futtatása is megnyitja a vezérlőt,
ha a program már fut.

## Használat a post-iten

- Mozgatás: fogd meg bárhol, és húzd.
- Írás: kattints rá (húzás nélkül) – a kurzor oda kerül, ahová kattintottál. Szerkesztés közben a
  szövegen belüli húzás kijelöl, a cetli szélén vagy fejlécén fogva továbbra is mozgatható.
  Kilépés: Esc vagy kattintás máshova. Minden módosítás automatikusan mentődik. Átméretezés: a felpöndörödött jobb alsó sarkot húzd.
- Forgatás: görgess a fejlécen (Shift-tel finomabban), vagy jobb klikk → Forgatás.
- `✓`: kész – a cetli kizöldül, megjelenik egy pipa, majd eltűnik. A vezérlőben „Kész” jelölést
  kap, és a **Visszavonás** gombbal visszahozható.
- `+`: új post-it az aktuális mellé, `×`: elrejtés (megerősítést kér; a vezérlőből újra megjeleníthető).
- Jobb klikk a fejlécen: szín, forgatás, átlátszóság, betűméret, mindig felül, törlés, vezérlő megnyitása.

## A vezérlőben

- Post-itenként: szöveg, szín, forgatás, átlátszóság, betűméret, mindig felül, látható,
  **Pozíció visszaállítása** (ha eltűnt a képernyőről, a fő képernyő közepére kerül), törlés.
- **Rendezés**: rács, szín szerint, lépcsőzetes, jobb oldali oszlop, felső sor,
  parafatábla (szétszórva, döntve), kiegyenesítés.
- Ha egy post-it a képernyőn kívülre kerül (például lehúztál egy monitort), induláskor magától visszakerül.

## API

| Metódus | Útvonal | Leírás |
|---|---|---|
| GET | `/api/notes` | `{rev, notes}` |
| POST | `/api/notes` | új post-it (opcionális mezők) |
| PATCH | `/api/notes/<id>` | mezők módosítása |
| DELETE | `/api/notes/<id>` | törlés |
| POST | `/api/notes/<id>/reset` | látható helyre teszi |
| POST | `/api/notes/all` | minden post-it módosítása, pl. `{"visible": false}` |
| POST | `/api/hide_all` | `{"on": true\|false}` – minden cetli ideiglenes elrejtése / visszahozása |
| POST | `/api/arrange` | `{"mode": "grid"\|"color"\|"cascade"\|"right"\|"top"\|"board"\|"straighten"}` |
| GET | `/api/version` | verzió |
| GET / PATCH | `/api/settings` | `autostart`, `clickthrough`, `tooltips` (true/false), `hotkey_new`, `hotkey_toggle`, `hotkey_clickthrough` (pl. `"win+shift+n"`, `""` = ki) |
| POST | `/api/shutdown` | leállítás |
| GET | `/api/sync` | Google-szinkron állapota |
| POST | `/api/sync/login` · `/api/sync/now` · `/api/sync/logout` | bejelentkezés (a Google-oldal címét adja) · szinkron most · kijelentkezés |

Mezők: `text`, `color` (`#rrggbb`), `x`, `y`, `w`, `h`, `rotation` (fok), `done` (kész), `opacity` (0.2–1), `topmost`, `visible`, `font_size` (8–48).

Példa: `curl -X POST http://127.0.0.1:8765/api/notes -H "Content-Type: application/json" -d "{\"text\":\"Hívd fel Pétert\",\"color\":\"#ffb8d9\"}"`

A szerver csak a saját gépről (127.0.0.1) érhető el.

## Gyorsbillentyűk

Bárhonnan működnek (Windows globális gyorsbillentyűk):

- **Win+Shift+N** – új cetli az egér mellett, rögtön írhatsz bele.
- **Win+Shift+H** – minden cetli ideiglenes elrejtése / visszahozása (pl. képernyőmegosztás előtt).
  Ugyanezt csinálja a vezérlő **Mind elrejt / Mind mutat** gombja és a tálcaikon „Mind elrejt” pontja.
  A cetlik egyenkénti „Látható” beállítása (× gomb) ettől nem változik: visszahozáskor pontosan az
  előző állapot jön vissza. Amíg el vannak rejtve, a tálcaikon szürke és áthúzott. A gép
  feloldásakor és alvásból ébredéskor a cetlik maguktól visszajönnek.
- **Win+Shift+K** – átkattintható mód be/ki.

A ⚙ Beállításokban más kombináció is választható, vagy kikapcsolható. Ctrl+Alt kombinációk
szándékosan nincsenek: magyar billentyűzeten az AltGr = Ctrl+Alt, azzal írásjeleket gépelünk.
Ha egy kombinációt már egy másik program lefoglalt, a beállítások panel jelzi.

## Átkattintható mód

A vezérlő **Átkattintható** gombja, a **Win+Shift+K** gyorsbillentyű vagy a tálcaikon menüje bekapcsolja: a kattintás átmegy rajtuk a mögöttük lévő ablakokra, és az egér körül a post-it teljesen
átlátszóvá válik. Ilyenkor a post-itekre nem lehet kattintani – kikapcsolni a gyorsbillentyűvel, a
vezérlőből vagy a tálcaikonról lehet. A beállítás a `settings.json`-ba mentődik.

## Szinkron Google-fiókkal

A cetlik szövege, „kész” állapota, színe, mérete, forgatása, betűmérete, átlátszósága és „mindig
felül” beállítása szinkronban van a gépeid között. A **hely** és a láthatóság gépenként külön marad
(más a gépek képernyője: pl. 4 monitor és egy laptop). Ha egy cetli először jelenik meg egy gépen, az
eredeti gépen elfoglalt helyén indul; ha az ott nem látszana, a képernyő közepére kerül. A szöveg
és a megjelenés külön szinkronizálódik: ha az egyik gépen írsz, a másikon közben átszínezed, mindkettő
megmarad.

- Az adatok a saját Google Drive-od **rejtett alkalmazásmappájába** kerülnek (`postit.json`). Ezt a
  Drive felületén nem látod, és a program semmi mást nem lát a Drive-odból (`drive.appdata` jogosultság).
- Mindenki a saját fiókjával jelentkezik be, és csak a saját cetlijeit látja.
- Ha ugyanazt a cetlit két gépen is módosítod, a később módosított változat marad meg. A törlés is
  szinkronizálódik (90 napig emlékszik rá: ha egy gép ennél tovább ki van kapcsolva, a rajta lévő
  régi cetli visszajöhet).
- Helyi módosítás után kb. 1 másodpercen belül feltölt (csak ha tényleg változott valami), és
  10 másodpercenként megnézi, változott-e a Drive-on lévő fájl (ez egyetlen apró kérés, messze a
  Google kvótája alatt; letöltés csak változáskor). Változás után (itt vagy egy másik gépen) eleinte
  sűrűbben néz rá – 1, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 5, 8 másodperc múlva –, aztán visszaáll
  10 másodpercre. A gép
  feloldásakor is szinkronizál. Ha nincs internet, később újrapróbálja.
- A bejelentkezés (`google_token.json`) Windows-titkosítással (DPAPI) van mentve: csak a te Windows-
  felhasználód tudja visszafejteni. Kijelentkezéskor csak erről a gépről törlődik; a Google-nél
  nem vonja vissza a hozzáférést, mert az a fiók többi gépén is leállítaná a szinkront (teljes
  visszavonás: Google-fiók → Biztonság → Harmadik féltől származó alkalmazások).
- Minden Google-fióknak saját cetlijei vannak. Fiókváltáskor az előző fiók cetlijei eltűnnek a
  képernyőről, és visszajönnek, amikor arra a fiókra jelentkezel vissza. A gép legelső
  bejelentkezésekor a már meglévő (fiók nélküli) cetlik ahhoz a fiókhoz kerülnek.
- Ha a Google fiókváltáskor elsőre nem adja meg a Drive-jogot, a program magától újrakéri
  ugyanattól a fióktól (ilyenkor a jóváhagyó oldal kétszer jelenhet meg).

### Egyszeri beállítás (Google Cloud Console)

A program egy saját „OAuth-klienssel” lép be a Google-be. Ezt egyszer kell létrehozni, ingyenes:

1. Nyisd meg a https://console.cloud.google.com/ oldalt, és hozz létre egy új projektet (pl. „Post-it”).
2. **API-k és szolgáltatások → Könyvtár**: keresd meg a **Google Drive API**-t, és kapcsold be (*Engedélyezés*).
3. **Google Auth Platform → Első lépések**: alkalmazás neve „Post-it”, támogatási e-mail a sajátod,
   célközönség: **Külső (External)**, kapcsolattartó e-mail, majd *Létrehozás*.
4. **Adathozzáférés → Hatókörök hozzáadása**: `.../auth/drive.appdata`, `openid`,
   `.../auth/userinfo.email` → *Mentés*. (Mindhárom nem érzékeny, nem kell Google-ellenőrzés.)
5. **Célközönség → Alkalmazás közzététele** („In production”). **Fontos:** tesztelési állapotban
   a Google 7 naponként érvényteleníti a bejelentkezést.
6. **Kliensek → Kliens létrehozása**: típus **Asztali alkalmazás (Desktop app)**, név „Post-it” →
   *Létrehozás* → **JSON letöltése**. Mentsd el `google_client.json` néven a program mappájába.
7. Ugyanezt a fájlt másold be minden gép Post-it mappájába (a családtagokéba is): ugyanazzal a
   klienssel lát a program ugyanabba a rejtett mappába.

Utána: vezérlő → **⚙ Beállítások → Bejelentkezés Google-lel**. Ha a Google figyelmeztet, hogy az
alkalmazást nem ellenőrizte, az a saját, most létrehozott kliensed: *Speciális → Tovább*. A
bejelentkezéskor a Drive-hozzáférést is engedélyezni kell.

## Mac

### Telepítés

1. Töltsd le a telepítőt: GitHubon a tároló **Actions** fülén a **macOS-telepítő** legutóbbi zöld
   (sikeres) futása, lent az **Artifacts** résznél (ehhez be kell jelentkezni a GitHubra):
   - `Post-it-mac-apple-silicon` – ha az Apple menü (bal felső alma) → *Erről a Macről* „Chip: Apple M…”-et ír;
   - `Post-it-mac-intel` – ha „Processzor: … Intel …”-t. Ez csak kérésre készül: Actions →
     **macOS-telepítő** → **Run workflow**, „Intel-es Macre is” bepipálva.
2. Csomagold ki a letöltött zip-et, nyisd meg a `.dmg`-t, és húzd a **Post-it**-et az
   **Applications** (Alkalmazások) mappára.
3. **Első indítás:** a program nincs Apple-fejlesztői tanúsítvánnyal aláírva, ezért a macOS elsőre
   nem engedi megnyitni. Kattints duplán a Post-it-re → **Kész**, majd **Rendszerbeállítások →
   Adatvédelem és biztonság**, görgess le: „A Post-it használata le lett tiltva…” → **Megnyitás
   mindenképp** → jelszó. Ezt csak egyszer kell.
4. A sárga cetli ikon fent a **menüsorban** jelenik meg (Dock-ikon nincs), a vezérlő megnyílik a
   böngészőben.

**Frissítés:** az új `.dmg`-ből húzd be újra (Csere) – a cetlik és a beállítások megmaradnak.
**Eltávolítás:** kapcsold ki az „Indítás bejelentkezéskor”-t, lépj ki (menüsor-ikon → Kilépés),
töröld az alkalmazást és a `~/Library/Application Support/Post-it` mappát.

### Szinkron Macen

⚙ Beállítások → **Bejelentkezés Google-lel**. A bejelentkezés a macOS kulcskarikájába kerül.

A Google-kliens a telepítőbe van építve: a GitHub az építéskor a tároló **GOOGLE_CLIENT_JSON**
titkos beállításából teszi bele (tároló → *Settings → Secrets and variables → Actions*; értéke a
`google_client.json` teljes tartalma). Így a kód nyilvános maradhat, a kulcs nincs benne. Ha ez a
beállítás hiányzik, a programban megjelenik a **google_client.json betöltése…** gomb, és a fájlt
kézzel kell betölteni. (Asztali programnál a Google szerint ez a kulcs nem igazi titok: aki kibányássza
a telepítőből, más cetlijeihez és Drive-jához akkor sem fér hozzá.)

### Eltérések a Windowsos változattól

- Gyorsbillentyűk: **Ctrl+Cmd+N** (új cetli), **Ctrl+Cmd+H** (elrejtés), **Ctrl+Cmd+K**
  (átkattintható mód) – a Cmd+Shift kombinációkat más programok (Finder, Chrome) használják.
- ⚙ Beállítások → **Indítás bejelentkezéskor** (egy LaunchAgent a `~/Library/LaunchAgents`-ben).
- A cetlik minden asztalon (Space) és teljes képernyős programok fölött is látszanak.
- Az adatok helye: `~/Library/Application Support/Post-it`.

## Automatikus indítás

A vezérlőben: **⚙ Beállítások → Indítás a Windowsszal**. (Itt kapcsolhatók ki a cetlik ikonjain megjelenő súgók is.) Bejegyzést ír a
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` kulcsba (neve: `PostIt`),
rendszergazdai jog nem kell. Ilyenkor a vezérlő nem nyílik meg magától.
