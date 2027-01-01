# AgOpenOS

**English** · [Magyar](README.hu.md) · [Русский](README.ru.md)

Turns a tablet or mini PC into a guidance terminal. Write the image to a USB stick, install it, and
the machine starts straight into [AgOpenWeb](https://github.com/trueAnonymous808/AgOpenWeb): no
desktop, no login, nothing else. WiFi, the cable to the modules, screen, sound, updates and USB
copies are on a **System** tab of their own.

- **Guide:** [English](docs/GUIDE.en.md) · [Magyar](docs/GUIDE.hu.md) · [Русский](docs/GUIDE.ru.md)
- **How it works and why:** [docs/DESIGN.md](docs/DESIGN.md)
- **What has been tested, and what has not:** [docs/TESTING.md](docs/TESTING.md)

It is the AgOpenWeb of the same owner, with the functions that has: an edition of the
[original AgOpenWeb](https://github.com/AgOpenGPS-Official/AgOpenWeb).

## Build

GitHub Actions builds and tests every push (`.github/workflows/build.yml`). By hand, on Linux or
with Docker Desktop on Windows (Git Bash):

```bash
bash build/publish-app.sh ../AgOpenWeb out/app ../AgOpenAI      # needs the .NET 10 SDK; the last one only for the helper
bash build/in-docker.sh --app out/app --version 26.12.22
```

`--ask ../AgOpenAI` puts in Agronika, the helper, with what it speaks and hears with; without it there is none.

Add `--snapshot 20261222T000000Z` to get the same Debian packages again later. The exact package
list of each build is in `out/packages-*.txt`.

## Release

1. Once: `bash tools/make-key.sh`, then store the key as the `UPDATE_KEY` secret (the script says how).
2. By itself: every night the workflow looks at `<owner>/AgOpenWeb`, branch `develop`. Something new is
   built, tested and, when every test passes, published. Terminals see it under Updates.
3. At once: Actions > Build and test > Run workflow, with *release* ticked. Use this after a change in this
   repository too.
4. To look at it first: push a tag such as `v27.1.5`; that makes a **draft** release.

GitHub switches the nightly look off after 60 days without a commit here; Actions shows a button to
switch it on again.

## Work on the pages

`python tests/mock.py` shows the real pages with made-up hardware on any computer; `python
tests/mock.py live` shows the installer. `python -m unittest discover -s tests` runs the quick tests, `node tests/touch.mjs` touches the page as fingers do.

## Files

| Path | What |
|---|---|
| `build/` | `build.sh` makes the image; `packages.list` is what is in it |
| `rootfs/` | copied over the Debian system as it is |
| `rootfs/usr/lib/aow/server.py` | the System page's service, without root |
| `rootfs/usr/lib/aow/helper.py` | the few jobs that need root: install, update, USB, settings |
| `rootfs/usr/share/aow/ui/` | the page: strip, System tab, installer, texts |
| `rootfs/etc/initramfs-tools/scripts/aow` | read-only start, check of the data partition |
| `tests/vm/run.py` | installs and tries the image in QEMU |

Licence: Apache-2.0, as AgOpenWeb. The AgOpenGPS logo is from the AgOpenGPS documentation (MIT License,
Copyright (c) 2025 AgOpenGPS Community). The Debian packages in the image keep their own licences.
Remote help is [RustDesk](https://github.com/rustdesk/rustdesk), unchanged as its makers publish it (AGPL-3.0; the version
and its checksum are in `build/build.sh`). So is `aow-linkd` of [SharpIsoTerm](https://github.com/chriskinal/SharpIsoTerm) (MIT),
which brings the implement's own screen to the CAN card. Agronika, the helper, is [AgOpenAI](https://github.com/trueAnonymous808/AgOpenAI)
(Apache-2.0); its commit is in `.github/workflows/build.yml`. It speaks with [ONNX Runtime](https://onnxruntime.ai) (MIT) and
[eSpeak NG](https://github.com/espeak-ng/espeak-ng) (GPL-3.0-or-later), both from Debian, and hears with
[whisper.cpp](https://github.com/ggml-org/whisper.cpp) (MIT). The voices and the speech model (NVIDIA Parakeet TDT 0.6B v3, CC-BY 4.0,
changed: [AgOpenAI](https://github.com/trueAnonymous808/AgOpenAI/releases/tag/hearing-1) taught it farm words)
are not in the image: the driver fetches them, and the page names the makers and the licence of each. Their addresses and
checksums are in `rootfs/usr/share/aow/speech.json` and in AgOpenAI's `knowledge/voices.json`.
