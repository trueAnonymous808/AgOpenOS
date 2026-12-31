# A táblagéptől a dobozig: három út

![Három út](drawings/ways.hu.svg)

A doboz mindhármat tudja, beállítani rajta nem kell semmit, és egyszerre több is lehet bekötve. Ha kihúzzák a kábelt, a szelepek maguktól
elzárnak, bármelyik kábel az.

| | Mi kell hozzá? | Jó tudni |
|---|---|---|
| **1. ISOBUS-dugó** | aljzat a traktor hátuljára, dugó a munkagépre, CAN-átalakító a fülkébe | olyan, mint egy gyári gép: egyetlen dugó, és a doboz minden ISOBUS-os traktoron is működik |
| **2. Hálózati kábel** | csak egy kábel a doboztól a fülkében lévő elosztóig, és 12 V | CAN-átalakító egyáltalán nem kell. A bolti panelen és a sajátunkon is van hozzá aljzat |
| **3. CAN-átalakító** | átalakító a táblagépre, két összesodrott vezeték, és 12 V | ez a legolcsóbb, ha nincs aljzat |

> **Mindhármat csak virtuális gépen próbáltuk.** Ezeket a kábeleket még senki nem kötötte be. Először asztalon rakd össze, ahogy a
> [BUILD.hu.md](BUILD.hu.md) írja.

## 1. ISOBUS-dugóval

A kilenc érintkező az aljzaton és a dugón ugyanaz (ISO 11783-2, az [Erich Jaeger](https://www.targikielce.pl/storage/file/core_files/2024/2/20/e3b5e349aa8b764b5a03e209463d174e/TECHnote-ISOBUS-Stecker-multi-210426-PLEN-final.pdf)
és a [Kramp](https://documents.kramp.com/Connection_ISOBUS_FR.pdf) lapja szerint):

| | Érintkező | Vezeték | Aljzat a traktoron: honnan | Dugó a munkagépen: hova |
|---|---|---|---|---|
| 1 | GND | 6 mm², fekete | az akkumulátor mínusza | a doboz teste |
| 2 | ECU_GND | 2,5 mm², fekete | az akkumulátor mínusza | üresen marad |
| 3 | PWR | 6 mm², piros | az akkumulátor plusza, hozzá közel **20 A-es biztosítékkal** | a doboz 12 V-ja |
| 4 | ECU_PWR | 2,5 mm², piros | gyújtásról jövő plusz, 10 A-es biztosítékkal | csak az 5-ös érintkezőre |
| 5 | TBC_DIS | | üresen marad | a 4-essel összekötve, sok dugóban már eleve így van |
| 6, 7 | TBC_PWR, TBC_RTN | 0,5 mm² | üresen marad | üresen marad |
| 8 | CAN_H | 0,5 mm², sárga, a 9-essel összesodorva | a CAN-átalakító H-ja | a doboz CAN H-ja |
| 9 | CAN_L | 0,5 mm², zöld | a CAN-átalakító L-je | a doboz CAN L-je |

- Az aljzatot többféle színű betéttel árulják. Ide a **„120”-as** való, az Erich Jaegernél a kék: sima sodrott érpárhoz, 120 ohmmal.
  Amelyiknek a nevében „active” van, annak a 6-os és a 7-es érintkezőre is kell 12 V.
- A 6 mm²-es vezeték a panel dugójába nem fér bele. A dobozban egy sorkapcson ér véget, onnan vékonyabbak mennek tovább.
- **A szelepek árama az akkumulátorról jön**, sosem az AiO-n vagy az átalakítón át.
- Ha a PWR egyenesen az akkumulátorról jön, álló traktornál is áram alatt marad. A biztosíték után egy 40 A-es relé, amit a gyújtás
  kapcsol, ezt megoldja.
- **A CAN-kábel mindkét végére 120 ohm kell, máshova sehova.** Az egyik vége a fülkében van: az átalakítón kapcsold be. A másikhoz mérj
  úgy, hogy minden be van dugva, de nincs rajta áram: a CAN H és a CAN L között körülbelül 60 ohm legyen. Ha 120, akkor a doboz
  ellenállása is kell (a saját panelen a 3-as kapcsoló, a bolti panelen az átkötő 120R-re). Ha 40, akkor eggyel több van.
- Ha a traktornak van saját ISOBUS-a, az aljzat és a fülkében lévő vég is megvan már.

### Az AiO a CAN-átalakító helyett: ez még nincs kész

Az AiO panel eleve a fülkében van, és hálózati kábelen beszél a táblagéppel, így a második CAN-je átvehetné az átalakító helyét. Két
dolog hiányzik hozzá:

- **Az AiO programja még nem adja tovább ezt a CAN-t a táblagépnek.** Ezt előbb meg kell írni.
- **A hivatalos AiO 4.5-ön csak egy CAN van**, a csatlakozó 16-os és 17-es érintkezőjén, és a Keya motor azt használja
  ([a rajzai](https://github.com/AgOpenGPS-Official/Boards)). A rajta lévő processzornak van egy második is, a 0-s és az 1-es lábán, de azok azon a
  panelen nincsenek kivezetve. Egy kis, 3,3 V-os CAN-meghajtó modult kellene rájuk kötni. Van olyan panel is, amin a második CAN ki van vezetve.
- **Vigyázz a csatlakozó régi rajzával.** Amelyiken a 18-as CanH2, a 19-es CanL2, az az AiO 2.5-höz való. A
  [4.5-ösön](https://github.com/AgOpenGPS-Official/Boards/tree/HEAD/TeensyModules/AIO%20Standard%20v4/PCB%20Build/AIO%20v4.5%20Std) a 18-as a
  Cytron motorvezérlő tápja, a 19-es pedig nincs bekötve. A 18-asra kötött CAN-vezeték ott 12 V-ot kaphat.
  A 4.5-ös mind a 23 érintkezője: [aio45.hu.svg](drawings/aio45.hu.svg).

Addig a CAN-átalakító ugyanezt tudja, és amikor az AiO átveszi a helyét, az aljzat és a vezetékei maradnak, ahogy vannak.

## 2. Hálózati kábellel

1. Egy hálózati kábel a doboztól a fülkében lévő elosztóig, ahova az AiO is be van dugva. A zárt doboz falába vízálló RJ45-átvezető kell,
   a munkagépig pedig kültéri kábel.
2. A doboz címe **192.168.5.140**. Ha az AgOpenGPS vagy az AgOpenWeb másik hálózatra viszi a paneleket, a doboz is megy velük, csak a végén
   a 140 marad.
3. Az AgOpenWeb ISOBUS ablakában: átalakító `Proemion`, cím `192.168.5.140`, aztán indítás.
4. Koppints a térkép mellett a **VT** gombra, válaszd ki: `Implement box`, aztán **Kapcsolódás**. Ez egyszer kell.

Az AgOpenGPS ISOBUS ablakában ezt még nem lehet kiválasztani; ott az 1. vagy a 3. út való.

Ha a doboz több panelből áll, csak az első kap hálózati kábelt. A panelek egymással a CAN-kábelen beszélnek, annak a két végére kell a 120 ohm.

## 3. CAN-átalakítóval

CAN H a H-ra, CAN L az L-re, a 120 ohm bekapcsolva az átalakítón és az utolsó panelen. Hogy melyik átalakító jó, és mit kell választani az
ISOBUS ablakban: [az AgOpenOS útmutatója](../docs/GUIDE.hu.md#isobus).
