# A doboz megépítése a saját panelünkkel

> **Még senki nem építette meg**, se a panelt, se a dobozt. Először asztalon rakd össze, a szelepek helyén lámpákkal, és csak akkor vidd gépre,
> ha „Az asztalon” rész minden pontja rendben volt. A doboz szakaszokat kapcsol. Soha ne csukjon keretet, ne emeljen, és ne
> mozgasson olyat, ami embert sérthet.

## Mit kell venni?

| Alkatrész | Darab | Mire való |
|---|---|---|
| a panel, rajta a kis alkatrészekkel | 16 kimenetig 1 | a `fabrication/` mappa fájljaival kell megrendelni, lásd [README.md](README.md) |
| a `fabrication/by-hand.csv` alkatrészei | | sorkapcsok és a beléjük való dugók, hálózati aljzat, biztosítéktartó, kapcsolók |
| **Kradex ZP240.190.105SJp-IP67 TM ABS** doboz, átlátszó fedéllel, 240 x 190 x 105 mm ([gyártó](https://www.kradex.com.pl/product/enclosures_hermetically_sealed_with_cast_gasket/zp240_190_105s?lang=en)) | 1 | a panel pont a tartóira illik |
| önmetsző csavar, 3,9 x 6,5 mm | 5 | hosszabb ne legyen, mert alul kijön |
| tömszelence: M20 a 12 V-nak, M16 a CAN-kábelnek, M12 a szelepeknek | ahány kábel | a lefelé néző falra |
| vízálló RJ45-átvezető | 1 | csak hálózati kábelhez |
| „mini” autós biztosíték, 20 A | 2 | egy a panelbe, egy külön foglalatban az akkumulátor közelébe |
| vezeték: 4 vagy 6 mm² a 12 V-nak és a testnek, 1 mm² a szelepeknek, sodrott érpár 0,5 mm² a CAN-nek | | |
| sorkapocs 6 mm²-hez | 2 | a dobozon belül: a vastag vezeték itt ér véget, és innen két 2,5 mm²-es megy tovább a panelre |

Más doboz is jó, ha belül legalább 215 x 175 x 75 mm. A panel öt furatának helye a [README](README.md)-ben van.

## Összerakás

1. Forraszd be a `by-hand.csv` alkatrészeit, ha nem a panelen jöttek. A sorkapcsok nyílása kifelé, a panel széle felé néz.
2. Fúrd ki a tömszelencék helyét azon a hosszú falon, amelyik lefelé fog nézni. A rövid falaktól 13 mm-t hagyj ki: a panel mellett
   ott nincs hely. Nézd meg kétszer, hogy ne oda fúrj, ahol a panel vagy a tartói vannak.
3. Csavarozd a panelt a tartókra, a feliratok a fedél felé nézzenek. Csak kézzel húzd meg, mert műanyag.
4. Tedd be a 20 A-es „mini” biztosítékot.

![A panel](picture.png)

A panel feliratai angolok: POWER a tápfeszültség, VALVES a szelepek, INPUTS a bemenetek, LOWERED a „leeresztve” kapcsoló,
PRESSURE a nyomásmérő, PULSES a fordulatjeladó, METERING az adagolás (vetőmag, műtrágya), NETWORK a hálózati kábel, LAMPS a lámpák, GND a test.

## A vezetékek

- **12 V**: az akkumulátornál lévő biztosítékon át a dobozban lévő sorkapocsig, onnan két 2,5 mm²-es vezetékkel a POWER mindkét 12 V-jára.
  A testtel ugyanígy. A dugóba vastagabb nem fér, és egy vezetéknek egyedül sok lenne. Ha felcseréled a pluszt és a mínuszt, csak a biztosíték megy ki.
- **Egyszerű szelep**: az egyik vezeték a számára, a másik ugyanannak a dugónak egy GND-jére.
- **A POWER és a METERING dugója egyforma.** Jelöld meg őket, hogy ne cseréld fel a kettőt.
- **Vetőmag, műtrágya**: [KILOS.hu.md](../KILOS.hu.md). **Permetlé**: [DOSE.hu.md](../DOSE.hu.md).
- **Kétvezetékes motoros szelep**: az 1 és a 2 közé, vagy a 3 és a 4 közé, és így tovább. Ha fordítva jár, cseréld meg a kettőt.
- **Háromvezetékes szelep (12 V, test, jel)**: a 12 V a biztosíték után, a test a GND-re, a jel a számára.
- **Se dióda, se relé nem kell.** A kimenetek maguk elviszik a tekercs szikráját.
- **„Leeresztve” kapcsoló**: a LOWERED és a GND közé.
- **Nyomásmérő**, csak ha a doboz a hektáronkénti litert is tartja: a 12V OUT és a PRESSURE közé, lásd [DOSE.hu.md](../DOSE.hu.md).
- **A táblagéphez**: ISOBUS-dugó, hálózati kábel vagy CAN-átalakító, lásd [CONNECT.hu.md](../CONNECT.hu.md).

## A program betöltése

Kiadás még nincs. A fájl a [próbafutásokból](https://github.com/trueAnonymous808/AgOpenOS/actions/workflows/implement-box-firmware.yml)
tölthető le (`firmware-board`, benne a `whole.bin`). Ehhez be kell lépni a GitHubra, és a fájl 7 napig marad meg.

1. A panelen csak az USB-kábel legyen, más semmi.
2. Nyisd meg Chrome-ban vagy Edge-ben [az Espressif betöltő oldalát](https://espressif.github.io/esptool-js/).
3. Tartsd nyomva a *BOOT* gombot, dugd be a kábelt, engedd el. Utána *Connect*, és válaszd ki az új portot.
4. *Flash Address*: `0x0`, a fájl a `whole.bin`, aztán *Program*. Ha kész, nyomd meg a *RESET* gombot.

Ha újra betöltöd, a lapokon beállított dolgok elvesznek.

## Az asztalon

Kell hozzá 12 V, a legjobb egy olyan tápegység, amit 0,2 A-re lehet korlátozni, és minden szelep helyére egy kis autós lámpa.

1. **Csak a 12 V, 0,2 A-re korlátozva:** a 12 V, az 5 V és a 3.3 V lámpa ég. Ha valamelyik nem, vagy a táp eléri a határát, kapcsold ki, és
   keresd meg a hibát.
2. **Áram nélkül, bekötött CAN-nel:** a CAN H és a CAN L között a műszer körülbelül 60 ohmot mutat.
3. **Áram rá, már korlát nélkül:** egy kimenet sem villanhat fel, egy pillanatra sem.
4. **A terminálon** fél percen belül megjelenik a doboz lapja. Állítsd be a gépet, a szélességeket és a szelepeket, aztán nyomj a pipára.
5. **Szelepek kipróbálása:** tarts nyomva egy számot, és világít a lámpája. Elengeded, és elalszik.
6. **Vegyél le egy lámpát**, és indítsd el a dobozt: a lap kiírja, melyik kimeneten szakadt a vezeték.
7. **Indítsd el kézzel**, minden lámpa ég. Húzd ki a táblagéphez menő kábelt: négy másodpercen belül mind elalszik. Dugd vissza: sötétek
   maradnak, amíg újra el nem indítod.
8. **Vedd el az áramot**, aztán add vissza: mind sötét marad.
9. **Csak dózistartáshoz:** a nyomásmérő helyére tegyél egy 1 kiloohmos (1/4 W-os) ellenállást a 12V OUT és a PRESSURE közé. Az 5. lap ekkor 4–5 bart
   mutat, és ha leveszed, kiírja, hogy nem válaszol a nyomásmérő.
10. **Egy óra múlva, ha végig minden lámpa égett**, fogd meg a dobozt: ha langyos, jó, ha forró, nem.

Ha valamelyik nem így van, ne kösd gépre, és írd fel, mit láttál.

## A munkagépen

Először tiszta vízzel vagy üresen, álló géppel, és ne álljon mellette senki. Kézközelben legyen egy kapcsoló, amivel a doboztól el
lehet venni a 12 V-ot. A doboz nem vészleállító.

A tömszelencék lefelé nézzenek. Ne tedd a motorra, se fekete lemezre a napon.
