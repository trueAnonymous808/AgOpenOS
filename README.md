# AgOpenOS

Turns a tablet or mini PC into a guidance terminal. Write the image to a USB stick, install it, and
the machine starts straight into [AgOpenWeb](https://github.com/AgOpenGPS-Official/AgOpenWeb): no
desktop, no login, nothing else. WiFi, the cable to the modules, screen, sound, updates and USB
copies are on a **System** tab of their own.

- **Guide:** [English](docs/GUIDE.en.md) · [Magyar](docs/GUIDE.hu.md)
- **How it works and why:** [docs/DESIGN.md](docs/DESIGN.md)
- **What has been tested, and what has not:** [docs/TESTING.md](docs/TESTING.md)

It is AgOpenWeb with its own functions. Extras of other AgOpenGPS versions, such as MPC, LQR and
hybrid steering, the auto-tuner, the state estimator and TDCP, are not in it.

## Build

GitHub Actions builds and tests every push (`.github/workflows/build.yml`). By hand, on Linux or
with Docker Desktop on Windows (Git Bash):

```bash
dotnet publish ../AgOpenWeb/Platforms/AgOpenWeb.Desktop/AgOpenWeb.Desktop.csproj -c Release -r linux-x64 \
  --self-contained true -p:DesktopOnly=true -p:PublishTrimmed=false -p:PublishSingleFile=false -o out/app
bash build/in-docker.sh --app out/app --version 26.12.22
```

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
tests/mock.py live` shows the installer. `python -m unittest discover -s tests` runs the quick tests.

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

Licence: Apache-2.0, as AgOpenWeb. The Debian packages in the image keep their own licences.
