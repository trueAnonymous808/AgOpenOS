# A doboz megépítése bolti panelből

Egy panel 8 relét kapcsol: 8 szakaszt egyszerű szelepekkel, vagy 4-et motoros szelepekkel. Ha több kell, ugyanebből a panelből
kettő, három vagy négy kell (táblázat: [README.md](README.md)).

> **Még senki nem építette meg.** A programot eddig csak virtuális gépen próbáltuk. Először asztalon rakd össze, a szelepek helyén
> lámpákkal, és csak akkor vidd gépre, ha az „Az asztalon” rész minden pontja rendben volt. A doboz szakaszokat kapcsol. Soha ne
> csukjon keretet, ne emeljen, és ne mozgasson olyat, ami embert sérthet.

## Mit kell venni?

| Alkatrész | Darab | Mire való |
|---|---|---|
| Waveshare **ESP32-S3-ETH-8DI-8RO-C** (45 dollár [a gyártójánál](https://www.waveshare.com/esp32-s3-eth-8di-8ro-c.htm)) | 8 relénként 1 | ez maga a doboz. Figyelj a végén a **-C**-re: csak azon van CAN |
| Doboz, legalább IP65, belül legalább 200 x 150 x 75 mm | 1 | a panel 175 x 90 x 40 mm, és nem vízálló |
| Tömszelence, M20 a vastag, M12 a szelepkábelekhez | ahány kábel | lefelé nézzenek, hogy ne folyjon be a víz |
| Biztosítéktartó 15 A-es autós biztosítékkal | 1 | a szelepeknek. Oda tedd, ahonnan a 12 V jön |
| 1N5408 dióda, vagy más, ami 3 A-t bír | egyszerű szelepenként 1 | elviszi a szikrát a relé elől. Motoros szelephez nem kell |
| ISOBUS-dugó munkagépre (ISO 11783-2, 9 pólusú) | 1 | ha a traktoron van ISOBUS-aljzat |
| Sodrott érpár, legalább 2 x 0,5 mm² | a traktorig | a CAN H és a CAN L. Muszáj sodrottnak lennie |
| 4 mm²-es vezeték a 12 V-nak és a testnek, 1 mm²-es a szelepeknek | | |
| Sorkapocs 4 mm²-hez | 2 | a dobozon belül: egy a 12 V-nak a biztosíték után, egy a testnek. Innen megy vékony vezeték minden reléhez és szelephez |
| Kapcsoló, ami a gép felemelésekor zár vagy nyit | 1, ha szeretnéd | felemelve a doboz magától elzár |
| CAN-átalakító a táblagéphez, olyan, amit az AgOpenOS útmutatója felsorol | 1 | csak akkor, ha a traktoron nincs ISOBUS, és hálózati kábellel sem kötöd be |

Az összes szelep együtt legfeljebb 12 A-t, egy szelep legfeljebb 3 A-t vihet. Ha több kell, minden kimenet mögé autós relé kell.

## A bekötés

![A bekötés](drawings/bought.hu.svg)

- **CAN**: H a H-ra, L az L-re. Felcserélve semmi nem megy tönkre, de nem is működik.
- **Hálózati kábel a CAN helyett**: a panel hálózati aljzatából a fülkében lévő elosztóba, ilyenkor CAN-átalakító nem kell. Mindhárom út a
  táblagépig: [CONNECT.hu.md](CONNECT.hu.md).
- **A kábel vége**: a CAN-kábel mindkét végére 120 ohm kell, máshova sehova. A CAN-kapcsok melletti átkötő az utolsó panelen
  *120R*-en álljon, az összes többin *NC*-n.
- **Ha a traktoron nincs ISOBUS-aljzat**, a 12 V és a test az akkumulátorról jön. Ilyenkor a panel saját +-a is a biztosíték után
  legyen, a CAN-kábel másik vége pedig a táblagép átalakítója, bekapcsolt 120 ohmmal.
- **A 4-es és az 5-ös érintkező** a munkagép dugójában össze van kötve: ebből látja a traktor, hogy van bedugva valami, és ilyenkor
  leveszi a saját lezáró ellenállását.
- **NO** a relé bal csavarja, ha úgy nézed a panelt, hogy a „CH1” felirat olvasható, **COM** a középső. Áram nélkül a műszer
  nem sípolhat a kettő között.
- **Háromvezetékes motoros szelep** (nyit, zár, test): a két középső csavar megy a „nyit” és a „zár” vezetékre, a harmadik a testre.
- **Háromvezetékes szelep, ami magától zár** (12 V, test, jel): egyszerű szelepnek számít. A 12 V és a test állandó, a relé adja a jelet.
- **Több panel**: a CAN, a 12 V és a test mindegyikhez megy. A másodikon a DI7-et, a harmadikon a DI8-at kell a DGND-vel összekötni,
  a negyediken mindkettőt.

## A program betöltése

Kiadás még nincs. A fájl a [próbafutásokból](https://github.com/trueAnonymous808/AgOpenOS/actions/workflows/implement-box-firmware.yml)
tölthető le (`firmware-board`, benne a `whole.bin`). Ehhez be kell lépni a GitHubra, és a fájl 7 napig marad meg.

1. A panelen csak az USB-kábel legyen, más semmi.
2. Nyisd meg Chrome-ban vagy Edge-ben [az Espressif betöltő oldalát](https://espressif.github.io/esptool-js/).
3. Tartsd nyomva a *BOOT* gombot, dugd be a kábelt, engedd el. Utána *Connect*, és válaszd ki az új portot.
4. *Flash Address*: `0x0`, a fájl a `whole.bin`, aztán *Program*. Ha kész, húzd ki a kábelt.

Ha újra betöltöd, a lapokon beállított dolgok elvesznek.

## Az asztalon

Kell egy 12 V-os akkumulátor vagy tápegység, a biztosíték, és minden szelep helyére egy kis autós lámpa.

1. **Áram nélkül, bekötött CAN-nel:** a CAN H és a CAN L között a műszer körülbelül 60 ohmot mutat. Ha 120-at: hiányzik az egyik vége. Ha 40-et: eggyel több van.
2. **Áram rá:** a program indulása előtt egy relé sem kattanhat, és egy sem maradhat behúzva.
3. **A terminálon** fél percen belül megjelenik a doboz lapja. Állítsd be a gépet, a szélességeket és a szelepeket, aztán nyomj a pipára.
4. **Szelepek kipróbálása:** tarts nyomva egy számot, és világít a lámpája. Elengeded, és elalszik.
5. **Indítsd el kézzel**, minden lámpa ég. Húzd ki a CAN-kábelt: négy másodpercen belül mind elalszik. Dugd vissza: sötétek maradnak, amíg újra el nem indítod.
6. **Vedd el az áramot**, aztán add vissza: mind sötét marad.
7. **A „leeresztve” kapcsoló**: a lap kiírja, és felemelt állásban a lámpák elalszanak.

Ha valamelyik nem így van, ne kösd gépre, és írd fel, mit láttál.

## A munkagépen

Először tiszta vízzel vagy üresen, álló géppel, és ne álljon mellette senki. Kézközelben legyen egy kapcsoló, amivel a doboztól el
lehet venni a 12 V-ot. A doboz nem vészleállító.
