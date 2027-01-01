# A doboz tartja a hektáronkénti kilogrammot

Vetőmagra és műtrágyára való. Beírod, hány kilogramm menjen egy hektárra, és a doboz többet ad, ha gyorsabban mész, kevesebbet, ha lassabban.
Kétféleképpen megy, aszerint, hogy a gépen mi van:

- **adagoló tengely**: vetőgép, szalagos szóró, mikrogranulátum-szóró. A tengelyt a kerék helyett motor forgatja, és a doboz tartja a fordulatát.
- **tolózár**: tárcsás műtrágyaszóró. A tolózárat motor nyitja akkorára, amekkora kell, és egy érzékelő mutatja, mennyire van nyitva.

> **Ez még kísérlet.** Számítógépen több ezer kitalált vetőgépen és szórón tartotta a mennyiséget: tengellyel 1%-nál kevesebbet tévedett,
> tolózárral többnyire néhány százalékot, annyit, amilyen finoman a tolózár motorját állítani lehet. Igazi gépen még nem volt. Az első tábla
> előtt mérd le egy kimért szakaszon, mennyi jön ki.

**Ha a gépnek van saját számítógépe, ami a mennyiséget tartja, hagyd rá**, és a doboz csak a szakaszokat kapcsolja.

## Mi kell hozzá?

A [saját panelünk](board/README.md). A bolti panelen ezeket nincs hova kötni.

| Adagoló tengelyhez | |
|---|---|
| 12 V-os motor áttétellel | elég gyorsan forgassa a tengelyt a legnagyobb sebességednél is, és legyen olyan erős, mint a kerék volt |
| motorvezérlő | olyan, ami 5 V-os PWM-jelet kap, például egy [Cytron MD13S](https://www.electrokit.com/upload/product/41018/41018267/MD13S%20User%27s%20Manual.pdf) 13 A-ig. A 12 V-ot külön kapja az akkumulátorról, a motorhoz illő biztosítékkal |
| fordulatjeladó | induktív, háromvezetékes, **NPN, alaphelyzetben nyitott (NO)**, 12 V-ról működik. Egy fogaskereket figyel a tengelyen, és minden fog egy jel. 20 fog jó, és a leglassabb forgásnál is több jöjjön egynél másodpercenként. A PNP nem jó |

| Tolózárhoz | |
|---|---|
| 12 V-os mozgató, benne állásérzékelővel | két vezeték a motoré: ha felcseréled őket, visszafelé jár, a két végén pedig magától megáll. Három az érzékelőé (1–10 kiloohmos potméter, vagy más, aminek 4 V is elég). Legfeljebb 2 A. Minél lassabb, annál finomabb: **legalább 8 másodperc** egyik végétől a másikig |
| egy tolózár | vagy kettő, de közös karon. A doboz csak egyet állít |

![Mi hova megy](drawings/kilos.hu.svg)

| Vezeték | A panel dugója |
|---|---|
| fordulatjeladó: barna, fekete, kék | INPUTS: 12V OUT, PULSES, GND |
| motorvezérlő: PWM | METERING, SHAFT. A vezérlőnél köss egy 10 kiloohmos ellenállást a PWM és a GND közé: így akkor is áll a motor, ha ez a vezeték leszakad |
| motorvezérlő: GND, és a DIR is | METERING, GND. Ha rossz irányba forog a tengely, cseréld fel a motor két vezetékét |
| a tolózár érzékelője: a két széle és a közepe | METERING: +5V és GND, a közepe GATE |
| a tolózár motorja | VALVES, az a két szám, ami az 5. lapon a − és a + gombon áll |

**Mielőtt a doboz először áramot kap, nézd meg, nincs-e felcserélve a SHAFT és a +5V**, és ne nyúlj a tengelyhez: ha a PWM a +5V-ra megy,
a tengely azonnal forog, és csak a biztosíték állítja meg.

A PULSES melletti lámpa minden fognál villan egyet. Ha a panel programja lefagy, a tengely motorja magától megáll, ahogy a szelepek is elzárnak.

## Beállítás

1. **4. lap, „A dózis”.** Ki tartja a dózist: *Doboz: adagoló tengellyel* vagy *Doboz: tolózárral*. Aztán ami alatta van:
   - *Jelek száma egy fordulat alatt*: a fogak száma. *Legkisebb* és *legnagyobb fordulat*: amit a motor még egyenletesen tud, és amit a tengely elbír.
   - *Tolózár motorja: végtől végig*: hány másodperc alatt ér végig. *A tolózár zárja el is*: igen, ha más nem tartja vissza a műtrágyát.
   - *Ha egy szakasz zárva van*: *ugyanúgy megy tovább*, ha a többi ilyenkor is annyit ad, mint előtte; ilyen az a vetőgép, ahol a tengely
     egy része megáll. *Kevesebbet ad*, ha egyetlen adagoló lát el minden szakaszt.

   Aztán a pipa.
2. **Csak tolózárnál: hol van a két vége?** Az 5. lapon tartsd nyomva a − gombot, amíg a tolózár bezár, aztán nézd meg a 4. lapon, mennyit mutat
   *az érzékelő most*, és írd be a *zárva* sorba. Ugyanez a + gombbal a *teljesen nyitva* sorhoz. Mindkettő 0,1 és 4,9 V közé essen, és legalább 0,3 V legyen köztük. Ha a + gomb
   zárja a tolózárat, cseréld fel a motorja két vezetékét.
3. **6. lap, „Leforgatási próba”.** Állva, **kikapcsolt kardánnal és álló tárcsákkal**. Tegyél edényt az egész alá, és érintsd meg a nyilat. A tengely
   20-at fordul, vagy a tolózár pár másodpercre kinyit, aztán magától megáll. Mérd le, mennyi esett az edénybe, és írd be. Ennyi: a többit a doboz
   kiszámolja. Tolózárnál mérd le még egyszer más nyitással, és akkor a kettő között is tudja, hogyan folyik a műtrágya.
4. **A hektáronkénti kilogramm** az első lapon van a szakaszok alatt, a céltábla melletti keretben. Munka közben is átírhatod.

Mellette az áll, hogy most mennyi jön ki, és mennyit fordul a tengely, vagy mennyire van nyitva a tolózár. Alatta a csík a sebességé: a teknősnél
a leglassabb, a nyúlnál a leggyorsabb sebesség áll, amelynél a gép ennyit ki tud adni.

**Minden más vetőmagnál és műtrágyánál mérd le újra**, és akkor is, ha a műtrágya átnedvesedett.

## Mit ír ki?

| | |
|---|---|
| Még nem volt leforgatási próba | 6. lap. Addig nem indul el |
| Nem forog az adagoló tengely, vagy nem érzi a jeladója | megállt, és mindent elzárt, így a térképen látszik, hol maradt ki. Megszorult a tengely, kiment a biztosíték, vagy messze van a jeladó a fogaktól (1–3 mm a jó)? Ha rendben van, indítsd újra |
| Az adagoló tengely nem bír ilyen gyorsan forogni | menj lassabban. Ha nem is mentél gyorsan: nem szorul valami, nem gyenge az akkumulátor? |
| Túl gyors ehhez a dózishoz: menj lassabban | a tengely vagy a tolózár már a legtöbbet adja |
| Túl lassú ehhez a dózishoz: menj gyorsabban | a tengelynek lassabban kellene forognia, mint ahogy tud. A leglassabbat tartja, és az több, mint amit kértél |
| Nem válaszol a tolózár érzékelője | lejött egy vezetéke, vagy kettő összeér, vagy nem jó, amit a *zárva* és a *teljesen nyitva* sorba írtál. A tolózár ott marad, ahol van. Ha elzárni is az zár, leállításkor akkor is bezár |
| Nem ér oda a tolózár, ahova kell | megszorult, vagy nem kap áramot a motorja |
| Fordítva jár a tolózár | cseréld fel a motorja két vezetékét |

## Jó tudni

- **A doboz a tengelyt vagy a tolózárat figyeli. Azt nem látja, ha kiürült a tartály, ha beboltozódott benne az anyag**, vagy ha eldugult egy cső. Nézz
  bele, és néha hasonlítsd össze: mennyi fogyott a tartályból, és hány hektárt mutat a térkép.
- Tolózárnál az is számít, hogyan folyik a műtrágya, ezért sosem lesz olyan pontos, mint tengellyel.
- Hogy a tárcsás szóró milyen messzire és milyen egyenletesen szór, az nem a doboz dolga: ahhoz a gyártó szórástáblázata kell.
- Egy mennyiség az egész táblára. Térképről nem vesz át semmit.
