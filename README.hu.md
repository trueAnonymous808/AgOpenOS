# AgOpenOS

[English](README.md) · **Magyar** · [Русский](README.ru.md)

Tabletből vagy mini PC-ből sorvezető terminált csinál. Írd a rendszert pendrive-ra, telepítsd, és a gép
bekapcsolás után egyből az [AgOpenWebbel](https://github.com/trueAnonymous808/AgOpenWeb) indul: nincs asztal,
nincs bejelentkezés, nincs semmi más. A WiFi, a modulok kábele, a képernyő, a hang, a frissítés és a pendrive-os
mentés külön fülön van, ennek **Rendszer** a neve.

- **Útmutató:** [Magyar](docs/GUIDE.hu.md) · [English](docs/GUIDE.en.md) · [Русский](docs/GUIDE.ru.md)
- **Hogyan működik, és miért így** (angolul): [docs/DESIGN.md](docs/DESIGN.md)
- **Mit próbáltunk ki, és mit nem** (angolul): [docs/TESTING.md](docs/TESTING.md)

Ugyanennek a tulajdonosnak az AgOpenWebje fut rajta, azokkal a funkciókkal, amelyek abban megvannak. Az az
[eredeti AgOpenWeb](https://github.com/AgOpenGPS-Official/AgOpenWeb) egyik kiadása.

## Megépítés

Minden feltöltést a GitHub Actions épít meg és próbál ki (`.github/workflows/build.yml`). Kézzel, Linuxon vagy
Windowson Docker Desktoppal (Git Bash):

```bash
bash build/publish-app.sh ../AgOpenWeb out/app ../AgOpenAI      # a .NET 10 SDK kell hozzá; az utolsó csak a segítőhöz
bash build/in-docker.sh --app out/app --version 26.12.22
```

Az `--ask ../AgOpenAI` teszi bele Agronikát, a segítőt, azzal együtt, amivel beszél és hall; nélküle nincs benne.

A `--snapshot 20261222T000000Z` kapcsolóval később is ugyanazokat a Debian-csomagokat kapod. Az egyes építések
pontos csomaglistája az `out/packages-*.txt` fájlokban van.

## Kiadás

1. Egyszer kell: `bash tools/make-key.sh`, majd a kulcsot tedd el `UPDATE_KEY` nevű titokként (a program leírja, hogyan).
2. Magától: a GitHub minden éjjel megnézi a `<tulajdonos>/AgOpenWeb` repó `develop` ágát. Ha van újdonság,
   megépíti, kipróbálja, és ha minden próba sikerült, kiadja. A terminálokon a Frissítés oldalon jelenik meg.
3. Azonnal: Actions > Build and test > Run workflow, bejelölt *release* mellett. Ez kell akkor is, ha ebben a repóban
   változott valami.
4. Ha előbb meg akarod nézni: tölts fel egy címkét, például `v27.1.5`; ebből **piszkozat** kiadás lesz.

Ha 60 napig nincs itt új feltöltés, a GitHub kikapcsolja az éjszakai keresést; az Actions oldalon egy gombbal
újra bekapcsolható.

## Munka az oldalakon

A `python tests/mock.py` bármilyen gépen megmutatja az igazi oldalakat, kitalált eszközökkel; a `python
tests/mock.py live` a telepítőt mutatja. A gyors próbákat a `python -m unittest discover -s tests` futtatja, a `node tests/touch.mjs` pedig úgy
érinti az oldalt, ahogy az ujjak.

## Fájlok

| Hely | Mi ez |
|---|---|
| `build/` | a `build.sh` készíti a rendszert; a `packages.list` sorolja fel, mi van benne |
| `rootfs/` | úgy, ahogy van, a Debian rendszer fölé kerül |
| `rootfs/usr/lib/aow/server.py` | a Rendszer oldal szolgáltatása, root jog nélkül |
| `rootfs/usr/lib/aow/helper.py` | az a pár feladat, amihez root jog kell: telepítés, frissítés, pendrive, beállítások |
| `rootfs/usr/share/aow/ui/` | az oldal: sáv, Rendszer fül, telepítő, szövegek |
| `rootfs/etc/initramfs-tools/scripts/aow` | csak olvasható indulás, az adatpartíció ellenőrzése |
| `tests/vm/run.py` | QEMU-ban telepíti és kipróbálja a rendszert |

Licenc: Apache-2.0, mint az AgOpenWebé. Az AgOpenGPS logó az AgOpenGPS dokumentációjából való (MIT License,
Copyright (c) 2025 AgOpenGPS Community). A rendszerben lévő Debian-csomagoknak megmarad a saját licencük.
A távsegítség a [RustDesk](https://github.com/rustdesk/rustdesk), változtatás nélkül, ahogy a készítői kiadják (AGPL-3.0; a változata
és az ellenőrző összege a `build/build.sh` fájlban van). Ugyanígy változatlan a [SharpIsoTerm](https://github.com/chriskinal/SharpIsoTerm)
`aow-linkd` programja (MIT), amely a munkagép saját képernyőjét köti össze a CAN-kártyával. Agronika, a segítő, az [AgOpenAI](https://github.com/trueAnonymous808/AgOpenAI)
(Apache-2.0); hogy melyik változata, az a `.github/workflows/build.yml` fájlban áll. Az [ONNX Runtime](https://onnxruntime.ai) (MIT) és az
[eSpeak NG](https://github.com/espeak-ng/espeak-ng) (GPL-3.0-or-later) segítségével beszél, mindkettő a Debianból való, és a
[whisper.cpp](https://github.com/ggml-org/whisper.cpp) (MIT) segítségével hall. A hangok és a beszédfelismerő modell (NVIDIA Parakeet TDT 0.6B v3, CC-BY 4.0,
módosítva: az [AgOpenAI](https://github.com/trueAnonymous808/AgOpenAI/releases/tag/hearing-1) gazdálkodási szavakra tanította)
nincsenek benne a rendszerben: a vezető tölti le őket, és az oldal mindegyiknél kiírja a készítőt és a licencet. A címük és az
ellenőrző összegük a `rootfs/usr/share/aow/speech.json` fájlban és az AgOpenAI `knowledge/voices.json` fájljában van.
