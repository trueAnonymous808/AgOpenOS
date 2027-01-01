# AgOpenOS

[English](README.md) · [Magyar](README.hu.md) · **Русский**

Превращает планшет или мини-ПК в терминал навигации. Запишите образ на флешку, установите его, и
компьютер будет сразу запускаться в [AgOpenWeb](https://github.com/trueAnonymous808/AgOpenWeb): без рабочего
стола, без входа в систему, без всего лишнего. WiFi, кабель к модулям, экран, звук, обновления и копии на
флешку находятся на отдельной вкладке **Система**.

- **Руководство:** [Русский](docs/GUIDE.ru.md) · [English](docs/GUIDE.en.md) · [Magyar](docs/GUIDE.hu.md)
- **Как это устроено и почему** (на английском): [docs/DESIGN.md](docs/DESIGN.md)
- **Что проверено, а что нет** (на английском): [docs/TESTING.md](docs/TESTING.md)

Внутри работает AgOpenWeb того же владельца, с теми функциями, которые есть в нём. Это одна из редакций
[исходного AgOpenWeb](https://github.com/AgOpenGPS-Official/AgOpenWeb).

## Сборка

GitHub Actions собирает и проверяет каждую отправку в репозиторий (`.github/workflows/build.yml`). Вручную, в Linux или
в Windows с Docker Desktop (Git Bash):

```bash
bash build/publish-app.sh ../AgOpenWeb out/app ../AgOpenAI      # нужен .NET 10 SDK; последнее только для помощницы
bash build/in-docker.sh --app out/app --version 26.12.22
```

Ключ `--ask ../AgOpenAI` добавляет Агронику, помощницу, вместе с тем, чем она говорит и слышит; без него её нет.

Добавьте `--snapshot 20261222T000000Z`, чтобы и позже получить те же пакеты Debian. Точный список пакетов
каждой сборки лежит в `out/packages-*.txt`.

## Выпуск

1. Один раз: `bash tools/make-key.sh`, затем сохраните ключ как секрет `UPDATE_KEY` (программа объяснит, как).
2. Само собой: каждую ночь GitHub смотрит ветку `develop` репозитория `<владелец>/AgOpenWeb`. Если там есть новое, оно
   собирается, проверяется и, когда все проверки пройдены, публикуется. На терминалах оно появляется в разделе «Обновления».
3. Сразу: Actions > Build and test > Run workflow, с отметкой *release*. Это нужно и после изменения в этом
   репозитории.
4. Чтобы сначала посмотреть: отправьте метку, например `v27.1.5`; получится **черновик** выпуска.

Если здесь 60 дней не было изменений, GitHub выключает ночную проверку; на странице Actions есть кнопка, которая
включает её снова.

## Работа над страницами

`python tests/mock.py` показывает настоящие страницы с выдуманным оборудованием на любом компьютере; `python
tests/mock.py live` показывает установщик. `python -m unittest discover -s tests` запускает быстрые проверки, `node tests/touch.mjs` касается
страницы так, как это делают пальцы.

## Файлы

| Путь | Что это |
|---|---|
| `build/` | `build.sh` делает образ; в `packages.list` перечислено, что в нём есть |
| `rootfs/` | копируется поверх системы Debian как есть |
| `rootfs/usr/lib/aow/server.py` | служба страницы «Система», без прав root |
| `rootfs/usr/lib/aow/helper.py` | те немногие задачи, которым нужны права root: установка, обновление, USB, настройки |
| `rootfs/usr/share/aow/ui/` | страница: полоса, вкладка «Система», установщик, тексты |
| `rootfs/etc/initramfs-tools/scripts/aow` | запуск только для чтения, проверка раздела с данными |
| `tests/vm/run.py` | устанавливает и проверяет образ в QEMU |

Лицензия: Apache-2.0, как у AgOpenWeb. Логотип AgOpenGPS взят из документации AgOpenGPS (MIT License,
Copyright (c) 2025 AgOpenGPS Community). Пакеты Debian в образе сохраняют свои лицензии.
Удалённая помощь — это [RustDesk](https://github.com/rustdesk/rustdesk) без изменений, как его публикуют авторы (AGPL-3.0; версия
и контрольная сумма указаны в `build/build.sh`). Так же без изменений взят `aow-linkd` из [SharpIsoTerm](https://github.com/chriskinal/SharpIsoTerm) (MIT),
который связывает собственный экран орудия с картой CAN. Агроника, помощница, — это [AgOpenAI](https://github.com/trueAnonymous808/AgOpenAI)
(Apache-2.0); какая именно версия, указано в `.github/workflows/build.yml`. Она говорит с помощью [ONNX Runtime](https://onnxruntime.ai) (MIT) и
[eSpeak NG](https://github.com/espeak-ng/espeak-ng) (GPL-3.0-or-later), оба из Debian, а слышит с помощью
[whisper.cpp](https://github.com/ggml-org/whisper.cpp) (MIT). Голоса и модель распознавания речи (NVIDIA Parakeet TDT 0.6B v3, CC-BY 4.0,
изменена: [AgOpenAI](https://github.com/trueAnonymous808/AgOpenAI/releases/tag/hearing-1) обучил её словам сельского хозяйства)
в образ не входят: их скачивает водитель, а страница называет авторов и лицензию каждого файла. Адреса и
контрольные суммы лежат в `rootfs/usr/share/aow/speech.json` и в `knowledge/voices.json` проекта AgOpenAI.
