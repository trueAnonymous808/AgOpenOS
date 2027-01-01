# A doboz tartja a hektáronkénti litert

Vetőmagra és műtrágyára: [KILOS.hu.md](KILOS.hu.md).

Olyan permetezőre való, amin villanyszelepek és motoros szabályzószelep van, de nincs rajta olyan számítógép, ami a dózist tartja.
Beírod a hektáronkénti litert, és a doboz tekeri a szabályzószelepet: ha gyorsabban mész, nő a nyomás, ha lassabban, csökken. Hogy hány
szakasz van nyitva, az neki mindegy.

> **Ez még kísérlet.** Számítógépen több száz kitalált permetezőn tartotta a dózist: átlagosan kb. 4%-ot tévedett, míg ha senki nem nyúl a
> szelephez, 16%-ot. Igazi gépen még nem volt. Először tiszta vízzel próbáld, és nézd közben a nyomásmérő órát.

**Ha a permetezőnek van saját számítógépe, ami a dózist tartja, hagyd rá**, és a doboz csak a szakaszokat kapcsolja. Ha ketten tekerik ugyanazt a
szelepet, egymás ellen dolgoznak.

## Mi kell hozzá?

| | Milyen | Hova |
|---|---|---|
| a saját panelünk | az [itteni](board/README.md). A bolti panelen nincs hova kötni a nyomásmérőt, és a reléi elkopnának: a motor óránként kb. 800-szor indul | |
| nyomásmérő | 4–20 mA-es, kétvezetékes, 0–10 bar, már 9 V-ról is működik, és bírja, amit permetezel | a szabályzószelep után, a szakaszszelepek elé |
| szabályzószelep | 12 V-os motorral és két vezetékkel; ha felcseréled őket, visszafelé forog, a két végén pedig magától megáll | marad, ahol van |

![Mi hova megy](drawings/dose.hu.svg)

| Vezeték | A panel dugója |
|---|---|
| a nyomásmérő plusza | INPUTS, 12V OUT |
| a nyomásmérő mínusza | INPUTS, PRESSURE |
| a motor két vezetéke | VALVES, az a két szám, ami az 5. lapon a − és a + gombon áll |

Ha a PRESSURE-re véletlenül 12 V kerül, a panelen egy kis biztosíték lekapcsol, és magától helyreáll, ha leveszed róla a vezetéket.

## Beállítás

1. **4. lap, „A dózis”.** Ki tartja a dózist: *Doboz: nyomás alapján*. Két fúvóka távolsága, és hogy hány barig mér a nyomásmérő. A legkisebb és a
   legnagyobb nyomás a fúvóka táblázatában van. Aztán a pipa.
2. **5. lap, álló helyzetben.** Tartsd nyomva a + gombot, amíg a motor a végén megáll, aztán a − gombot, és számold, hány másodperc alatt ér a
   másik végére. Ez az idő megy a 4. lapra. Ha a + gombra csökken a nyomás, cseréld fel a motor két vezetékét.
3. **Mennyit ad egy fúvóka?** Tiszta vízzel, állva, a motor a munkafordulaton: szakaszok kézzel, aztán indítás. Minden fúvóka szór, és az
   első lapon látod a nyomást. Ha az messze van attól, amivel dolgozni szoktál, állítsd le, és az 5. lapon tekerj rajta egy kicsit a + vagy
   a − gombbal. Aztán tarts kannát néhány fúvóka alá, mindegyik alá egy percig. Az átlagos liter és a leolvasott bar megy a 4. lapra.

   A fúvóka táblázata is jó: egy kék (03-as) 3 baron percenként 1,18 litert ad. De a kopott fúvóka többet.
4. **A hektáronkénti liter** az első lapon van a szakaszok alatt, a céltábla melletti keretben. Munka közben is átírhatod.

Mellette, a cseppnél az áll, hogy most mennyit adnak a fúvókák, és mekkora a nyomás. Alatta a csík a sebességé: a teknősnél a leglassabb,
a nyúlnál a leggyorsabb sebesség áll, amelynél a fúvókák ezt a dózist ki tudják adni. Amíg a csík se nem üres, se nem teli, addig jó.

## Mit ír ki?

| | |
|---|---|
| Túl lassú ehhez a dózishoz: menj gyorsabban | a fúvókáknak kisebb nyomás kellene, mint amivel még szórni tudnak. A legkisebbet tartja, és az több, mint amit kértél |
| Túl gyors ehhez a dózishoz: menj lassabban | ugyanez a legnagyobbal, és az kevesebb, mint amit kértél |
| Nem válaszol a nyomásmérő | lejött vagy elszakadt a vezetéke. A szelep ott marad, ahol van |
| Nem jön meg a nyomás | áll vagy lassú a szivattyú, koszos a szűrő, vagy üres a tartály. Vagy eldugult a nyomásmérő lyuka: ilyenkor az óra mozog, a szám a lapon nem. A szelep ott marad, amíg a nyomás újra meg nem változik |
| Fordítva jár a szabályzószelep | cseréld fel a motorja két vezetékét. Utána az 5. lapon nyomd meg a + vagy a − gombot, és újra próbálja |

Egy példa: fél méterre lévő kék (03-as) fúvókák, 200 liter hektáronként: 6 km/h-nál 2,2 bar kell, 8 km/h-nál 3,8 bar. 1,5 és 5 bar között
5-től 9 km/h-ig mehetsz.

## Jó tudni

- **A nyomásból számol, ezért az eldugult fúvókát nem veszi észre.** Néha hasonlítsd össze, mennyi fogyott a tartályból, és hány hektárt mutat a térkép.
- **A folyékony műtrágya nehezebb a víznél**, ugyanakkora nyomáson kevesebb jön belőle: kb. 12%-kal, ha egy liter 1,28 kg. Ennyivel kevesebbet
  írj be, vagy azzal mérd ki.
- Amíg semmi nem szór, a szelep ott marad, ahol volt, így a nyomás rögtön jó, amikor a szakaszok újra kinyitnak.
- Egy dózis van az egész táblára. Térképről nem vesz át.
