# What has been tested

> **Status, 22 December 2026:** the image builds, and all 86 checks in the virtual machines pass
> ([run](https://github.com/trueAnonymous808/AgOpenOS/actions/runs/51187948669)). On a real 12 inch tablet
> 26.12.22 started from the stick, but filled only a quarter of the screen and took no clicks; the
> versions after it are fixed for that in the virtual machine and still have to be tried on the tablet.

The workflow installs each image in a QEMU virtual machine and prints a list of results on its
summary page. The records (`vm-records`) hold screenshots and logs.

## In the virtual machine

`tests/vm/run.py`, four scenarios:

- **main** (Secure Boot on): a 1920x1280 screen; starts the stick, tries touch, mouse and
  keyboard, installs by touch and mouse, starts the installed
  system, checks who can reach what over the network, module UDP both ways, crashes of the program and
  of the screen, WiFi with a simulated radio pair (scan, wrong password, connect, forget, WiFi for the
  internet with the modules on the cable), settings, service access, three power cuts while writing.
- **update**: USB export and import, forged, good and broken system updates, good and broken program
  updates, a program update downloaded from GitHub; upright 800x1280 and 1366x768 screens.
- **start**: how long it takes from switching on to the map, on a disk as slow as a cheap tablet's
  (10 s in the virtual machine; it was 14 s in 26.12.22.1).
- **repair**: start partition and system overwritten, repaired with the data kept, 2 GB of memory,
  safe graphics; 1024x600 and 2880x1920 screens.

## Not tested

No virtual machine can show these. They need a real machine:

- any real tablet or mini PC: its WiFi chip, touch screen, sound, brightness, battery, power button
- tablets with 32-bit firmware (`BOOTIA32.EFI`)
- drawing on a real 3D chip: the virtual machine has none, so there the map is drawn in software
- turning the picture together with the touch points
- real steering, GPS and machine modules, and a day's work with AutoSteer
- a phone or LTE stick as the way to the internet
- start-up time and smoothness on a slow processor
- a stick written with Rufus or balenaEtcher
