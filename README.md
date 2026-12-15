# Post-it

Mindig minden ablak felett lévő post-itek Windowsra, böngészőből vezérelve.

- `postit_server.py` – az egész backend egy fájlban: Qt (PySide6) ablakok a post-iteknek
  (forgatás, árnyék, felhajtott sarok) + beépített HTTP szerver a vezérlőnek és az API-nak.
- `index.html` – a vezérlő felület, amit a szerver kiszolgál: http://127.0.0.1:8765/
- `stop.bat` – leállítja az összes futó példányt.
- `start.bat` – indítás konzolablak nélkül; első alkalommal telepíti a PySide6-ot (`pip install PySide6`).
- `postit.log` – csak hiba esetén jön létre.
- `notes.json` – az első indításkor jön létre, ebbe mentődnek a post-itek.

## Telepítés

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

## Automatikus indítás

A vezérlőben: **⚙ Beállítások → Indítás a Windowsszal**. (Itt kapcsolhatók ki a cetlik ikonjain megjelenő súgók is.) Bejegyzést ír a
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run` kulcsba (neve: `PostIt`),
rendszergazdai jog nem kell. Ilyenkor a vezérlő nem nyílik meg magától.
