# Post-it – tervek

Ötletek és döntések, amelyek még nincsenek megvalósítva.

## Következő lépések (sorrendben)

1. **Szinkron Google-fiókkal (gépek között)**
   - Bejelentkezés Google-lel (⚙ Beállítások), a cetlik a felhasználó saját Google Drive-jának
     rejtett alkalmazásmappájába kerülnek (`drive.appdata` jogosultság – nem érzékeny kategória,
     nem kell hozzá Google-ellenőrzés, és szerver sem kell).
   - Mindenki (pl. a feleségem is) a saját fiókjával lép be, és csak a saját cetlijeit látja.
   - Ütközésnél cetlinként a frissebb módosítás nyer; a törlések is szinkronizálódnak.
   - **Adatmodell már most kétfelé bontva:**
     - *közös tartalom*: szöveg, kész állapot, utolsó módosítás ideje és szerzője;
     - *saját megjelenés*: hely, méret, forgatás, szín, átlátszóság, betűméret, látható, mindig felül –
       ez gépenként külön (más a laptop és az otthoni monitor képernyője).
2. **Mac-verzió** – Qt miatt a kód nagy része fut; külön kell: gyorsbillentyűk (Cmd), indítás
   bejelentkezéskor (LaunchAgent), menüsor-ikon, mindig felül teljes képernyős appok felett is.
3. **Telepítőcsomagok** – PyInstaller + Windows-telepítő, Macen .dmg; GitHub Actions készítené
   mindkettőt. Aláírás nélkül a Windows SmartScreen / a Mac Gatekeeper figyelmeztet.

## Kisebb fejlesztések

- **Elrejtés lejárata**: a „Mind elrejt” (Win+Shift+H) magától lejár (alapból 30 perc; választható
  15 perc / 1 óra / 2 óra / soha), és a gép feloldásakor / felébredéskor is visszajönnek a cetlik.
- **Rejtett állapot jelzése**: amíg el vannak rejtve, a tálcaikon szürke/áthúzott, és a képernyő
  szélén egy kis fül („📝 3”) jelzi, kattintásra visszahozza őket.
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
