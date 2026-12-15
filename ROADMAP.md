# Post-it – tervek

Ötletek és döntések, amelyek még nincsenek megvalósítva.

## Következő lépések (sorrendben)

1. ~~Szinkron Google-fiókkal~~ – kész (README: „Szinkron Google-fiókkal”). Adatmodell:
   *közös tartalom* (szöveg, kész, `updated`, `by`) és *saját megjelenés* (gépenként; új cetlinél
   az eredeti gépé a kiinduló érték). Google-fiókonként külön cetlikészlet. A `google_client.json`
   nem kerül a (nyilvános) tárolóba: a telepítőkbe a GitHub építéskor a `GOOGLE_CLIENT_JSON`
   titkos beállításból teszi bele; forrásból futtatva a vezérlőben kell betölteni.
2. ~~Mac-verzió + Mac-es telepítő~~ – kész (README: „Mac”); a GitHub Actions építi a `.dmg`-t
   (alapból csak Apple Siliconra, Intel-re kézi indítással). Feloldáskor/felébredéskor Macen is
   visszajönnek az elrejtett cetlik.
3. ~~Windows-telepítő~~ – kész (README: „Telepítés”): PyInstaller + Inno Setup, GitHub Actions;
   a build próbatelepítést, -indítást és -eltávolítást is végez.
- *Elvetve* (fizetős): Apple-aláírás és hitelesítés (Developer ID, évi 99 $), Windows-kódaláírás.
  Ezért első indításkor Macen „Open Anyway”, Windowson „Futtatás mindenképp” kell.

## Kisebb fejlesztések

- **Rejtett állapot fül**: amíg a cetlik el vannak rejtve, a képernyő szélén egy kis fül („📝 3”)
  jelezné, kattintásra visszahozná őket. (A szürke/áthúzott tálcaikon már kész.)
- *Elvetve*: a „Mind elrejt” automatikus lejárata – nem kell; feloldáskor/felébredéskor visszajönnek.
- **Emlékeztető időponttal**: jobb klikk → Emlékeztető (15 perc / 1 óra / ma 17:00 / holnap 9:00 /
  egyéni); a fejlécben „⏰ holnap 9:00” címke; esedékességkor előugrik, megrázkódik, tálca-értesítés;
  halasztás vagy törlés a címkére kattintva. (Opcionális: időpont felismerése a szövegből.)
- Kattintható linkek a cetliben; napi automatikus biztonsági mentés; kész cetlik takarítása.

## Későbbre félretéve: cetlik megosztása másokkal

Bizonyos cetlik **tartalma** (szöveg) megosztható másokkal, szinkronban. A megjelenés (hely, méret,
szín, láthatóság stb.) mindenkinél saját marad – ezért kell már az 1. lépésben kétfelé bontani az
adatmodellt.

- Kezelés: jobb klikk → **Megosztás…** → e-mail-cím(ek); a fejlécen 👥 ikon (súgó: kikkel, ki
  módosította utoljára); „Megosztás leállítása” / „Kilépés a megosztásból”.
- Egyidejű szerkesztésnél a későbbi nyer, de a felülírt változat megmarad („ütközés” jelzés,
  egy kattintással visszahozható).
- Két lehetséges megvalósítás:
  1. **Megosztott cetlinként egy Drive-fájl** (`drive.file` jogosultság – szintén nem érzékeny), a
     Google saját megosztásával. Nincs szerver; a címzettnek egyszer el kell fogadnia (Google
     fájlválasztó a vezérlőben). Ellenőrizni kell, hogy a fájlválasztó működik-e a helyi vezérlőoldalon.
  2. **Saját felhő (pl. Firebase)**: kényelmesebb (elfogadás nélkül, szinte azonnal megjelenik),
     de saját projektet kell üzemeltetni, és a megosztott tartalom nálunk tárolódik.
- Nyitott kérdések: a „kész” (✓) állapot közös legyen-e; melyik megvalósítás legyen.
