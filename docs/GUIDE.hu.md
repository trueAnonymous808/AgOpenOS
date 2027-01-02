# AgOpenOS – útmutató

A tabletből vagy kis PC-ből egy terminál lesz: bekapcsolod, és egyből a sorvezető jön fel.

> **Első alkalommal:** próbáld ki pendrive-ról („Csak kipróbálom"), és álló traktorral nézd végig a
> modulokat. Az automata kormányzást először nyílt, üres területen, lassan próbáld. Kézi leállító
> (kormánykapcsoló, vészleállító) mindig legyen.

## Mire van szükség?

- Tablet, laptop vagy mini PC: 64 bites Intel vagy AMD, legalább 4 GB memória és 16 GB tárhely
- 4 GB-os vagy nagyobb pendrive (minden törlődik róla)
- Hálózati aljzat a moduloknak, vagy USB-s hálózati adapter

**A gép lemezéről minden törlődik, a Windows is.** Ami kell róla, azt előbb mentsd le. A Windowsos
AgOpenGPS `Fields` mappáját másold pendrive-ra, később be tudod tölteni.

## 1. A pendrive megírása (Windowson)

1. Töltsd le az `agopenos-….img.gz` fájlt a [kiadások oldaláról](https://github.com/trueAnonymous808/AgOpenOS/releases/latest).
2. Töltsd le a **balenaEtcher** programot (etcher.balena.io).
3. Etcher: *Flash from file* → a letöltött fájl, *Select target* → a pendrive, *Flash!*
4. Ha a Windows a végén formázni akarja a pendrive-ot, nyomj **Mégsét**.

Rufusszal is megy: válaszd ki a fájlt, és nyomj START-ot.

## 2. Indítás pendrive-ról

1. Dugd be a pendrive-ot a kikapcsolt gépbe.
2. Kapcsold be, és közben nyomkodd a boot menü gombját. Ez legtöbbször **F12, F9, F11, F7 vagy Esc**.
   Tableten sokszor a **Hangerő le + bekapcsoló**.
3. Válaszd a pendrive-ot („USB", „UEFI: …").

Windowsból is lehet: tartsd nyomva a **Shiftet**, és kattints az Újraindításra, majd *Eszköz
használata* → USB.

## 3. Telepítés

1. Válassz nyelvet.
2. **Csak kipróbálom**: a gépen semmi nem változik. Itt nézd meg, megy-e az érintés, a WiFi és a hang.
   Ha minden jó, a bal oldali sáv **!** gombjával jutsz vissza a telepítőhöz.
3. **Telepítés erre a gépre** → válaszd ki a lemezt. Nézd meg a nevét és a méretét!
4. Tartsd nyomva 3 másodpercig a piros gombot. Pár perc, és kész.
5. Húzd ki a pendrive-ot, és nyomd meg az **Újraindítás** gombot.

## 4. Első indulás

Bal oldalt két fül van: **Vezetés** (a program) és **Rendszer** (a gép beállításai).

Telepítés után a gép végigvezet az **első lépéseken**: nyelv és idő, WiFi, kábel és modulok, GPS és korrekció. Minden
lépésnél látszik, működik-e. A **Később** gombbal kiléphetsz; újra: **Rendszer → Munka előtt → Beállítás lépésről lépésre**.
Ugyanez kézzel:

1. **Rendszer → Hálózatok → WiFi**: válaszd ki a hálózatot, írd be a jelszót. A telefon megosztott internete is jó.
2. **Rendszer → Hálózatok → Kábeles hálózat**: a gép címe alapból `192.168.5.10`. Az AgOpenGPS modulokhoz ez így
   jó. A WiFi közben is megy, a kettő nem zavarja egymást.
3. **Rendszer → Képernyő és nyelv → Nyelv és idő**: időzóna, WiFi régió.
4. **Rendszer → Táblák → Pendrive**: jelöld ki a régi tábláidat, majd **Másolás erre a gépre**. KML és
   ISO-XML fájlt is áthoz: abból a sorvezető programban készíthetsz táblát.
5. **Vezetés**: jármű, munkagép, NTRIP beállítása. A bal felső „Modulok" lámpa zöld, ha mindegyik modul él.

## A sorvezető oldala telefonon vagy tableten

Kapcsold be: **Rendszer → Hálózatok → WiFi → Ennek a gépnek a WiFije**. Az első QR-kódot olvasd be a telefon kamerájával, ezzel csatlakozik a
WiFire, a másodikkal megnyílik az oldal. Ha a telefon azt írja, hogy nincs internet, akkor is maradj rajta. Közben a
gép nincs másik WiFin: az NTRIP-hez ilyenkor más internet kell, például USB-n bedugott telefon vagy modem.
Indításkor az ismert WiFi az első: ha a közelben van, a gép arra csatlakozik, és a sajátját kikapcsolja. Ha nincs, kb. fél perc múlva indul a sajátja.

Ha a gép és a telefon ugyanazon a WiFin van (otthon, vagy a telefon megosztott netjén), inkább ezt kapcsold be: **Rendszer → Hálózatok → WiFi →
Más eszközök WiFin**. Így a gép rajta marad azon a WiFin, és megmarad az internete. A kapcsoló alatt ott a QR-kód és az oldal címe.

Gyorsabban: koppints bal alul az **órára**, majd a **Telefon csatlakoztatása** gombra. Ott is ott vannak a QR-kódok. Sok telefonon
a `http://agopenos.local:5174` név is működik, és ez minden WiFin ugyanaz; néhány régebbi androidos telefon nem ismeri az ilyen nevet.

## Mobilnet a gépben lévő SIM-kártyával

Ha a gépben LTE modem van (sok Dell Latitude ilyen), a menüben megjelenik a **Rendszer → Hálózatok → Mobilnet** oldal. Kapcsold be, és ha kéri,
írd be a SIM-kártya PIN-kódját. Ezt csak egyszer kell: a gép utána kikapcsolja a kártya PIN-kérését. Az APN mezőt hagyd üresen, csak
akkor írj bele, ha magától nem csatlakozik. Ha a gép WiFin van, az az első, a mobilnet akkor veszi át, amikor nincs WiFi.
Ha nincs ilyen oldal, a rendszer nem talált modemet. Néhány modemet a gyártója lezárt, az ilyen nem indul el.

## ISOBUS

Dugd be a CAN-átalakítót: a rendszer magától bekapcsolja, az ISOBUS sebességén. Utána a vezetőprogram ISOBUS ablakában indítsd el a
Task Controllert, az átalakító `SocketCAN`, a csatorna `can0`. Ha kihúzod és visszadugod, magától folytatja.

- **Magától működik:** PEAK PCAN-USB, InnoMaker USB2CAN, candleLight, CANable, CANtact, Kvaser, és a Keya-motorhoz adott KY-XLB-D11. A Rusoku TouCAN csak kikapcsolt Secure Boottal.
- **Soros portként látszó átalakító** (Seeed és Waveshare USB-CAN analyzer): Rendszer > Szerviz > **A gép kipróbálása**, a
  „CAN-átalakító itt: ...” kapcsoló. GPS-vevő vagy modul portjánál soha ne kapcsold be: onnantól nem jönne róla adat.
- **Hálózaton át:** a Proemion WiFi-s átalakítói. Az ISOBUS ablakban válaszd a `Proemion`-t, és írd be az átalakító címét. Ha csak később
  csatlakozik a hálózatra, a Task Controller magától megtalálja. Eddig csak utánzott átalakítóval próbáltuk.
- **Még nem megy:** a SYS TEC.

**A gép kipróbálása** oldalon a „CAN / ISOBUS” sor mutatja, megvan-e az átalakító, és azt is, ha a buszon senki nem
válaszol. Ha semmi nincs az átalakítóra kötve, ez rendben van: a Task Controller ilyenkor azt írja, hogy „Failed to send TC Status message”.

### A munkagép saját képernyője

Az ISOBUS-os munkagép lapjai (gombok, beállítások, riasztások) a táblagépen is megjelennek, ahogy egy gyári terminálon.
Ha van CAN-átalakító a gépben, a térkép mellett megjelenik a **VT** gomb. Koppints rá, válaszd ki: `ISOBUS (can0)`, aztán **Kapcsolódás**.
Ezt csak egyszer kell, utána minden induláskor magától kapcsolódik. Az első alkalommal a lapok átküldése eltarthat pár percig, később már nem.

- Számot úgy írsz át, hogy a mezőjére koppintasz. A munkagép riasztása akkor is megnyílik, ha a képernyője be volt csukva.
- **Van a traktorban gyári terminál is:** a munkagép csak az egyiken jelenik meg. Hogy melyiken, azt a munkagép saját beállításai között lehet megadni
  (VT száma, elsődleges VT). A miénk a **VT 1**. A ⚙ gombnál többet is kérhetsz (**Terminálok**).
- **Kikapcsolni:** ⚙, **Lecsatlakozás**.
- **Még nem megy:** a munkagép funkcióit botkormány gombjaira tenni, és a Proemion WiFi-s átalakítóin át a munkagép képernyője.
- Eddig utánzott munkagéppel próbáltuk, tíz gyártó valódi gépeinek lapjaival is. Valódi gépen először állva próbáld ki.

### Szóró vagy permetező saját terminálja, soros kábelen

A Rauch és a Kuhn QUANTRON, a Bogballe CALIBRATOR, a Hardi HC 5500 és még néhány terminál ISOBUS nélkül is megy: a vezetőprogram ezen a
terminálon át kapcsolja a szakaszokat, és átadja neki a sebességet vagy a kijuttatott mennyiséget. USB–RS232 átalakító és háromeres kábel kell hozzá.
[Melyiket hogyan kösd be, és az első próba üres tartállyal (angolul)](https://github.com/trueAnonymous808/AgOpenWeb/blob/develop/Docs/IMPLEMENT_TERMINAL.md).

1. A QUANTRON-on pipáld be a **TUVR** és a **GPS km/h** sort (Rendszer/Teszt > Adatátvitel).
2. A vezetőprogramban nyisd meg: **AgIO > COM portok**, kapcsold be a **Munkagép terminálja** sort, és hagyd mindkét mezőt **Automatikus** állásban. Ha megtalálta, a pont zöld lesz.
3. A programban a munkagépnek ugyanannyi és ugyanolyan széles szakasza legyen, mint a terminálon.

- A QUANTRON semmit nem nyit ki, amíg rajta meg nem nyomod a **Start** gombot. Utána magától nyit és zár: senki ne álljon a közelében.
- **Ha kihúzod a kábelt, vagy a táblagép áram nélkül marad, a szakaszai nyitva maradnak.** Ilyenkor a terminálon állítsd le.
- Soros CAN-átalakító is maradhat mellette bedugva, ha **A gép kipróbálása** oldalon be van kapcsolva.
- Eddig egy QUANTRON-E2-n láttuk működni, asztalon, szóró nélkül, egy kis próbaprogrammal; itt csak utánzott terminállal próbáltuk.

## Mindennapi használat

- **Rendszer → Munka előtt**: egy oldalon látszik, rendben van-e a GPS, a korrekció (NTRIP), a modulok, az internet és
  az áram. Ami nem zöld, arra koppints: megnyílik az az oldal, ahol segíthetsz rajta. Az órától is eljutsz ide.
- A szélső sávon **Agronika gombja**, amelyikre szántóföld sorai vannak rajzolva, válaszol a kérdésekre, a térkép mellett: koppints egy kérdésre, vagy írd be a sajátodat. A „Miért
  nem kormányoz?” azt nézi, mit jelez éppen a program. Internet nélkül is működik, és semmit nem küld el. Nem kormányoz, és
  beállítást sem módosít: az a te dolgod marad.
- Kikapcsolás: **Rendszer → Újraindítás, kikapcsolás**, vagy a bekapcsoló gomb röviden.
- Ha elveszik az áram, a rendszer nem sérül meg. Az utolsó pár másodperc munka hiányozhat.
- Ha a program vagy a képernyő lefagy vagy leáll, magától újraindul; a lefagyott képernyő kb. fél perc után.
  Ilyenkor az automata kormányzás kikapcsol.
- A tablet hangerő- és fényerőgombjai működnek, a szintet egy sáv mutatja.
- **Rendszer → Képernyő és nyelv → Képernyő és hang → Automatikus fényerő**: nappal világos, éjjel sötétebb, a tablet fényérzékelője vagy a
  napkelte és napnyugta szerint. A nappalit nappal, az éjszakait éjjel állítsd be, a csúszkával vagy a gombokkal. Alapból ki van kapcsolva.
- Bal alul az **órára** koppintva ott a fényerő, a hangerő és a kikapcsolás. Kábeles monitornál maga a kép
  lesz sötétebb; a monitor saját gombjai több áramot spórolnak.
- Ha piros **!** van a szélső sávon, koppints rá: megírja, ha mindjárt megtelik a tárhely, lemerül az
  akkumulátor, vagy nagyon meleg a gép.
- Akkuról a gép magától spórol. Ha áll, és öt percig senki nem nyúlt hozzá, a képernyő sötétebb lesz; érintésre
  vagy az első mozdulásra újra világos.
- Az akkumulátoros gép, ami a gyújtásról kap áramot, magától is kikapcsolhat pár perccel az áram elvétele után:
  **Rendszer → Újraindítás, kikapcsolás**. Alapból ez ki van kapcsolva.
- Ugyanott a **Töltés csak 80%-ig** kíméli az akkut, ha a gép mindig töltőn van. Csak olyan gépen látszik, ami tudja.
- **Rendszer → Szerviz → A gép kipróbálása**: érintés, hang, gombok, akku, és ami be van dugva, egy oldalon.
- Véletlenül töröltél egy táblát? A **Rendszer → Táblák** oldalon a megőrzött másolatok közül visszahozhatod. Ott van
  minden tábla másolata is az utolsó 5 olyan napról, amikor valami változott.
- **Rendszer → Táblák → Mentés és visszatöltés → Táblák mentése magától**: hagyj bent egy pendrive-ot, és óránként friss másolat kerül rá.
  Amíg bal oldalt villog a pendrive jele, ne húzd ki. Alapból ez ki van kapcsolva. Egy pendrive több géphez is jó: mindegyiknek
  külön másolata van rajta, a gép nevével.
- A megőrzött másolatok ugyanazon a gépen vannak. Mentsd a táblákat időnként pendrive-ra is (**Rendszer → Táblák**, vagy
  mindent egyben: **Rendszer → Táblák → Mentés és visszatöltés**).
- Új gépre a **teljes mentés** visz át: benne vannak a táblák, a program beállításai, és a rendszer nyelve, időzónája és
  kábelcíme is. A WiFi-jelszavak nincsenek benne. Visszatöltéskor te választod ki, melyik nap és melyik gép mentése kell.
- Egyszerre egy pendrive legyen bedugva. Kettőnél a gép nem tudhatja, melyikre gondolsz, és ezt meg is írja.
- Internet nélkül egyes tabletek elfelejtik az időt: a **Rendszer → Képernyő és nyelv → Nyelv és idő** oldalon beállíthatod.

### 3D-s térkép

Nyomd meg bal oldalon a képernyőt ábrázoló képet, majd a **3D** gombot. Ekkor a gép kerekekkel, fülkével és
árnyékkal áll a táblán, a távolban pedig az ég látszik. A munkagépen ugyanazok a szakaszszínek vannak, mint
felülnézetben. Az ottani nyilakkal jobban vagy kevésbé döntheted a térképet, a **2D** visszahozza a
felülnézetet. A választás újraindítás után is megmarad.

A gép márkáját és a munkagép fajtáját a program a nevükből találja ki, például „Fendt 724” vagy „Permetező 24 m”.
Mást a programban választhatsz: a jármű
beállításainál a típus alatt, illetve a munkagép beállításainál. Minden jármű és munkagép
megjegyzi a sajátját, és a veled dolgozó gépek is így látják.

## Agronika: kérdezd, vagy mondd meg neki, mit tegyen

Agronika a szélső sávban a szántóföld soraiból rajzolt gomb mögött van. Magán a gépen dolgozik, internet nélkül is. Amit kérdezel, nem hagyja el a gépet.

- **Mondd meg neki, mit tegyen:** „Kapcsold be a kormányzást”, „Öt centivel jobbra”, „Fordulj balra”, „Tegyél ide egy zászlót”. Beírhatod, elmondhatod, vagy a panelján megérintheted a csempéjét; a csempék mutatják, mi hogyan áll éppen. Be- és kikapcsolja a kormányzást, a
  szakaszokat, az automatikus fordulást, a kontúrkövetést és a fordulósávot, megfordul a traktorral, eltolja a nyomvonalat, a következőre vált, vagy a traktor alá teszi, zászlót tesz le, és vált a nappali és az éjszakai nézet között.
  Kapcsol egyetlen szakaszt is a száma szerint, beállítja a fordulónál kihagyott sorokat, a művelőutakat és azt, hogy mindig a legközelebbi vonalra álljon, visszateszi a vonalat az eredeti helyére, közelebb, távolabb, döntve vagy felülről mutatja a térképet, és kapcsolja a szimulátort.
  Csak akkor teszi, ha kéred, és csak azon a képernyőn, amelyiknél az irányítás van. A program szabályai ugyanúgy érvényesek, mintha a gombját nyomtad volna meg: vonal nélkül a kormányzás kikapcsolva marad, és megmondja, miért. Ahol van visszaút, ott a **Csináld vissza** gomb alatta áll.
  **Nem vészleállító:** megálláshoz a kormánykereket, a pedálokat vagy a kormányzás kapcsolóját használd.
- **Írd be a kérdésed a saját szavaiddal**, vagy válassz a listából. A **Mutasd** megjelöli a képernyőn azt a gombot, amelyikről a válasz szól. Ha nem biztos benne, mire gondolsz, visszakérdez, ha pedig nem tudja a választ, megmondja.
- **A gazdálkodásról is kérdezheted:** 765 témája van, a felszereléstől, az RTK-tól és az ISOBUS-tól a talajig, a növényekig, az időjárásig, az állatokig és a biztonságig. Ha valamit nem tud, megmondja.
- **Felszerelés a te traktorodra:** mondd meg, mi van a traktoron. Megmondja, hova kerüljön a kormányszög-érzékelő, a doboz, az antenna és a motor vagy a szelep, és miért, mi van a doboz csatlakozójának egyes lábain, és mit jelez éppen a doboz.
- **Számolás:** vetőmag, permetlé, hígtrágya, bála, üzemanyag, terület és mértékegységek. Mondd el a saját szavaiddal, a számokkal együtt. Megmutatja, mivel számol, és mindegyik számot megérintheted és átírhatod.
- **„Miért nem kormányoz?”** Megnézi, mit tud a gép abban a pillanatban, és megmondja, mi hiányzik.
- **„Miért kígyózik a traktor?”** Abból ítéli meg, hogyan ment a traktor az utolsó öt percben bekapcsolt robotkormánnyal. Előbb menj egy darabon a vonalon, utána kérdezd. Ehhez csak néhány kiszámolt adatot használ, helyzetet nem.
- **Állítsd be:** ha más kormánybeállítás jobb lenne, megmutatja a régi és az új értékeket. Semmi nem változik, amíg meg nem nyomod az **Állítsd be** gombot, és ezt csak az a képernyő teheti meg, amelyiknél az irányítás van. A **Vissza a régi értékekre** gomb visszavonja. Először lassan menj, a kézi leállítás legyen kéznél, és pár perc múlva kérdezd meg újra: akkor megmondja, jobb lett-e.
- **Egyenetlen csatlakozás a sorok között:** válaszd a **Kimarad egy sáv két sor között** kérdést, aztán nyomd meg a **Csatlakozások mérése szalaggal** gombot. Menj három menetet, mérd meg, amit kér, és írd be vagy mondd be a számokat. Kiszámolja, mennyivel jár oldalra a munkagép, és az **Állítsd be** gombbal átállítja az eltolását. Ehhez kapcsold ki az automata kormányzást.

**Beszélni és hallani is tud**, ha egyszer letöltöd, ami kell hozzá: **Rendszer → Agronika**, itt van minden beállítása. Ehhez egyszer kell internet, utána már nem.

- **Válaszok felolvasása:** minden nyelven megy (20–150 MB, magyarul 63 MB). Magától sosem szólal meg: a szóban feltett kérdésre hangosan válaszol, a többi választ az **Olvasd fel** gombbal hallgathatod meg.
- **Kérdezés szóban:** egyelőre magyarul, angolul, németül, lengyelül és ukránul megy (356 MB). Nyomd meg az **Érintsd meg és beszélj** gombot, és kérdezz; észreveszi, ha befejezted. Mikrofon kell hozzá, és olyan processzor, amelyik tudja az AVX2-t: az Intel Core processzorok 2013 óta tudják, sok olcsóbb (Atom, Celeron, Pentium) nem. Az oldal megmondja, hogy ez a gép alkalmas-e rá; írásban minden gépen lehet kérdezni.
- **A nevén szólítva:** nyomd meg a **Szólíts a nevemen: Agronika** gombot, és fogadd el. Ezután bármikor mondhatod: „Hé, Agronika, miért nem kormányoz?” A „Hé” elöl segít, úgy hallja meg a legbiztosabban a nevét. Ilyenkor a mikrofon nyitva marad. Amit mondtok, a gépen marad, és nem őrzi meg. Ugyanaz a gomb kapcsolja ki, vagy a **Hallgat a nevére** kapcsoló a **Rendszer → Agronika** oldalon.

A kormányzási tanácsait és azt, amit a programban megtesz, eddig csak szimulátorban próbáltuk, traktoron még nem.

## Munkanapló

**Rendszer → Táblák → Munkanapló**: naponta látszik, melyik táblán, melyik géppel, mennyi ideig és hány hektárt dolgoztál. Magától íródik,
amíg tábla és munka van megnyitva, és a gép mozog; a szimulátor nem számít bele. Az átfedés kétszer számít a területbe.
Pendrive-ra Excel-táblázatként mentheted, egy hónapot vagy az összeset.

## Érintkezési hiba keresése

**Rendszer → Hálózatok → Kábeles hálózat → Érintkezési hiba**. Állj meg, nyomd meg az **Indítás** gombot, és mozgasd meg egymás után a
kábeleket és a csatlakozókat. Amelyik elveszti a kapcsolatot, annak a sora piros lesz, és egy hang is szól, így nem kell
odanézned. Alatta az áll, mi szakadt meg rövid időre az utolsó 14 napban, és hol keresd: ennek a gépnek a hálózati
kábelénél, a modulok közös áramánál vagy hálózati elosztójánál, vagy egy modul csatlakozójánál.

## PIN-kód a beállításokhoz

**Rendszer → Szerviz → Beállítások zárolása**. Ezután PIN-kód kell a kábeles hálózathoz, a kép méretéhez és irányához, a
frissítéshez, a szerviz hozzáféréshez, a távsegítséghez és a táblák törléséhez. A fényerő, a hangerő, a WiFi és a táblák
másolása szabad marad. A jármű és a kormányzás beállításai a sorvezető programban vannak, azokat ez a kód nem zárja le. Ha
elfelejtetted: indítsd el a telepítő pendrive-ot, és válaszd a **Javítás** gombot; a táblák megmaradnak.

## Frissítés

Ha van új verzió, zöld pötty van a **Rendszer** fülön. A gép naponta egyszer megnézi, de magától semmit nem
telepít; ezt a keresést ki is kapcsolhatod.

**Rendszer → Frissítés**. Interneten vagy pendrive-ról. A megszakadt letöltés onnan folytatódik, ahol
abbamaradt. Pendrive-ról: másold rá az `.aowup` (egész
rendszer) vagy `.aowapp` (csak a sorvezető) fájlt, vagy írd meg újra a telepítő pendrive-ot.

Az előző verzió a gépen marad. Ha az új nem indul el, a gép magától visszaáll, és meg is írja. Munka előtt ne
frissíts, inkább este az udvaron.

A sorvezető program a saját AgOpenWeb repóból jön: ott a **Sync fork** után a GitHub éjjel megépíti és
kipróbálja az újat, és ha minden teszt jó, kiadja. Másnap a **Frissítés keresése** gomb megtalálja.

## Traktorok és munkagépek pendrive-on

A traktorok és a munkagépek minden beállításukkal ugyanúgy átvihetők, mint a táblák: egyenként a **Rendszer → Táblák**
oldalon, vagy mind egyszerre: **Rendszer → Táblák → Mentés és visszatöltés → Traktorok és munkagépek**. A program saját „USB stick” gombja
is ide hoz. Semmit nem ír felül: az azonos nevű, de más
beállítású gép „Név (2)” néven jön be. A windowsos AgOpenWebbel írt pendrive itt is olvasható, és fordítva. Ha egy
másik traktor beállításait töltöd be, elindulás előtt nézd át a méreteket és a kormányzást.

## Táblák átadása másik gépre, pendrive nélkül

A két gép legyen ugyanazon a WiFin. Ha nincs router, az egyik gép csináljon WiFit (**Rendszer → Hálózatok → WiFi →
Ennek a gépnek a WiFije**), a másik pedig csatlakozzon rá.

1. Amelyik kapja a táblákat, azon: **Rendszer → Táblák → Átvétel másik gépről**. Megjelenik egy nyolc
   számjegyű kód, 5 percig jó.
2. Amelyiken a táblák vannak, azon: **Rendszer → Táblák**, jelöld ki a táblákat, **Küldés másik gépre**, és
   írd be a kódot.

Ami tábla már megvan a másik gépen, ahhoz nem nyúl. Az átvitel titkosított, kód nélkül senki nem fér hozzá.

## Több gép egy táblán

Semmit nem kell beállítani, és regisztrálni sem kell: a gépek ingyenes nyilvános szervereken találkoznak az interneten. Ezekre nincs garancia. Ha lassúak vagy nem elérhetők, a vezetés megy tovább, de a többi gép nem friss a térképen, és **a szakaszok nem kapcsolnak le ott, ahol egy másik gép épp az előbb dolgozott**. Rendszeres munkához jobb egy saját közvetítő, például a Cloudflare-en, lásd a fejezet végén.

Két vagy több AgOpenOS-es traktor dolgozhat egyszerre ugyanazon a táblán. Mindegyik térképén úgy látszik a többi gép, ahogy a sajátodat látod: a fajtája (traktor, kombájn, csuklós traktor), a munkagépe és a be- és kikapcsolt szakaszai. Mellette ott a neve, a vonal, amelyet követ, és a megművelt sávjai is, és a szakaszok lekapcsolnak ott, ahol másik gép már dolgozott. Egyik gép sem kormányozza a másikat.

Két-két géppel csak egyszer kell megcsinálni (mindkettőhöz internet kell):

1. Mindkettőn: **Rendszer > Közös munka**, és kapcsold be a **Kapcsolat a gépeimmel** kapcsolót. Adj nevet mindkettőnek, például „Piros traktor”.
2. Az egyiken nyomd meg a **Kód mutatása**, a másikon a **Kód beírása** gombot. Ettől kezdve ismerik egymást.

A munkához:

1. Az első gépen nyisd meg a táblát, és kezdj munkát.
2. Ha a másikon még nincs meg a tábla, ott nyomd meg a **Tábla átvétele** gombot. Utána nyisd meg a Vezetés oldalon, és kezdj munkát.
3. Bármelyiken nyomd meg a **Közös munka** gombot.

Ha megszakad a kapcsolat, mindkettő dolgozik tovább. Amit közben megműveltek, azt pótolják, amint újra van kapcsolat; addig a szakaszok nem tudnak róla. Egymásra szemmel figyeljetek: a másik gép képe egy másodpercet vagy többet is késhet.

Amit a gépek egymásnak küldenek, az titkosítva megy. A szerverek, amelyek továbbadják, nem tudják elolvasni. Saját közvetítő ingyen csinálható a Cloudflare-en, ahhoz ott regisztrálni kell: [relay/README.md](../relay/README.md). A címét minden gépen be kell írni: **Rendszer → Közös munka**.

## Távsegítség

Ha elakadsz, valaki messziről is beléphet a gépedre:

1. Állj meg a géppel, és legyen internet (**Rendszer → Hálózatok → WiFi**).
2. **Rendszer → Szerviz → Távsegítség → Bekapcsolás**. Megjelenik egy szám és egy jelszó.
3. A segítő a saját gépén vagy telefonján megnyitja az ingyenes [RustDesk](https://rustdesk.com) programot,
   beírja a számot, majd a jelszót.

Amit te látsz, azt látja ő is, és kattintani is tud. Amíg be van kapcsolva, sárga jel van a szélső
sávon. Ha végeztetek, kapcsold ki. Újraindításkor magától kikapcsol, és minden bekapcsoláskor új a jelszó.
A kapcsolat a RustDesk nyilvános szerverein át épül fel, titkosítva.

## Ha baj van

| Mi történik? | Mit tegyél? |
|---|---|
| Nem indul a pendrive-ról | Másik USB-aljzat. A BIOS-ban legyen engedve az USB indítás. Ha választható, az UEFI mód a jobb, de UEFI nélküli régi gépen is működik. |
| „Secure Boot" hiba | Frissítsd a BIOS-t. Ha nem segít, kapcsold ki a Secure Bootot a BIOS-ban. |
| A telepítő nem látja a lemezt | A BIOS-ban a tároló módja legyen AHCI, ne RAID / Intel RST. |
| Fekete a kép | Indításkor a menüben válaszd a *safe graphics* sort. A menü három sikertelen indulás után magától megjelenik. A negyediknél a gép magától az előző változatot indítja. |
| Fehér vagy üres a térkép | Szintén a *safe graphics*. Lassabb, de rajzol. |
| Nincs WiFi | Lehet, hogy a chipet nem ismeri a Linux. Egy USB-s WiFi adapter (Intel, MediaTek vagy Atheros chip) megoldja. |
| A WiFi „Csatlakozás" állapotban marad | A router beengedte a gépet, de még nem adott neki címet, addig nincs internet. Várj egy percet: ha van a közelben másik ismert WiFi, a gép átvált arra. Ha nincs, indítsd újra a routert. A telefon hotspotjával működik? Akkor a géppel nincs baj. |
| A „Modulok" lámpa nem zöld | A **Rendszer → Hálózatok → Kábeles hálózat** oldalon a **Kábel ellenőrzése** kiírja, ki van a kábelen. Ha a gép címe a rossz, egy gombnyomással átállítható. |
| Kicsi vagy nagy minden | **Rendszer → Képernyő és nyelv → Képernyő és hang → Minden mérete** |
| El sem indul | Telepítő pendrive → **Javítás**. A táblák és a beállítások megmaradnak. |
| Történt valami, és nem tudod, mi | **Rendszer → Szerviz**, legfelül a „Mi volt a baj?” lista: áramkimaradás, leállt program, elnémult GPS, korrekció vagy modul, hányszor és mikor utoljára. |
| Rosszul kormányoz, vagy épp most van valami baj | Koppints az **órára**, majd a **Most baj van** gombra: feljegyzi az időpontot. |
| Segítséget kérsz | **Rendszer → Szerviz → Adatok a hibakereséshez → Mentés pendrive-ra**, és küldd el a fájlt. Benne van, hogyan ment a gép, mit mondott a GPS, a kormányzás és a modulok, a gép állapota, a naplók, a beállítások és a használt táblák. **Az is benne van, hol jártál**, meg hálózatnevek, jelszó viszont nincs. Ez a fájl csak a pendrive-odra kerül. |
| Szeretnéd, hogy pendrive nélkül is kiderüljön a hiba | **Rendszer → Szerviz → Segítség a hibakereséshez → Igen, küldje**. Hiba után a gép elküldi azoknak a perceknek a naplóit a készítőknek, naponta legfeljebb egyszer, jelszavak, helyek, tábla- és hálózatnevek **nélkül**. Amíg nem mondasz igent, ki van kapcsolva. [Pontosan mi megy el](REPORTS.md) |

## Tanácsok

**Milyen gépet vegyek?**

- A legjobb: használt ipari tablet vagy vezetőfülkébe való PC, amin van hálózati aljzat, például
  Panasonic Toughpad FZ-G1 vagy Getac F110. Fényes kijelző, bírja a rázást és a port. A program
  képernyője is ekkora (10 colos, fekvő) kijelzőre készült.
- Olcsó megoldás: mini PC (Intel N100 vagy hasonló) és egy érintős monitor.
- Olcsó tabletnél az a fontos, hogy legyen benne legalább 4 GB memória és elég fényes legyen. A 2 GB-os
  és a nagyon régi Atom gépek épphogy csak mennek.
- **Nem jó:** androidos tablet, iPad, Raspberry Pi és más ARM-os gép, Surface Pro X. 64 bites ARM-os
  gépen futó Linuxra külön AgOpenWeb csomag van. Androidos tablet vagy iPad második képernyőnek jó, a
  böngészőjében.
- Adj neki rendes 12 V-os tápot, ami az indítózást is kibírja. Akkumulátoros tablet a legbiztosabb.
- A modulokat **kábelen** kösd be. A WiFi legyen az interneté.

**Windows mellé vagy helyette?** Helyette. Egy lemezen a kettő együtt nincs támogatva, és könnyen
elronthatja mindkettőt. Ha a Windowst meg akarod tartani: cserélj benne lemezt (SSD-t), tedd el a
régit, és az újra telepíts. Így bármikor vissza tudsz állni.

**Mit nem tud?**

- Ez az AgOpenWeb program, nem a windowsos AgOpenGPS. Azt tudja, ami az AgOpenWeb repóban van: MPC, LQR és
  hibrid kormányzás, automata hangolás. Ezeket ezzel a rendszerrel traktoron még nem próbálta ki senki.
- A nyelv közös: ha a programban vagy a Rendszer oldalon átállítod, a másik is átáll. Mindkettő ugyanazt
  a 33 nyelvet tudja. A Rendszer oldal fordításait anyanyelvűek még nem nézték át: szólj, ha valami furcsa.
- Modulokat firmware-rel feltölteni erről nem lehet, ahhoz Windowsos gép kell.
- Aki kézbe veszi a gépet, az pendrive-ról elindíthatja, és hozzáfér az adatokhoz.
- Egy igazi 12 colos Dell tableten elindul és fut, de földön még nem dolgoztak vele. A részletek:
  [TESTING.md](TESTING.md).
