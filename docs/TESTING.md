# What has been tested

> **Status, 22 December 2026:** the image has not been built or started yet. Only the quick tests and the
> pages (with made-up hardware, around a real AgOpenWeb) have run. The virtual machine tests below are
> written and wait for their first run.

The workflow installs each image in a QEMU virtual machine and prints a list of results on its
summary page. The records (`vm-records`) hold screenshots and logs.

## In the virtual machine

`tests/vm/run.py`, three scenarios:

- **main** (Secure Boot on): starts the stick, installs by touching the screen, starts the installed
  system, checks who can reach what over the network, module UDP both ways, crashes of the program and
  of the screen, WiFi with a simulated radio pair (scan, wrong password, connect, forget, WiFi for the
  internet with the modules on the cable), settings, service access, three power cuts while writing.
- **update**: USB export and import, forged, good and broken system updates, good and broken program
  updates.
- **repair**: start partition and system overwritten, repaired with the data kept, 2 GB of memory,
  safe graphics.

## Not tested

No virtual machine can show these. They need a real machine:

- any real tablet or mini PC: its WiFi chip, touch screen, sound, brightness, battery, power button
- tablets with 32-bit firmware (`BOOTIA32.EFI`)
- turning the picture together with the touch points
- real steering, GPS and machine modules, and a day's work with AutoSteer
- a phone or LTE stick as the way to the internet
- the download of an update from a published release
- start-up time and smoothness on a slow processor
- a stick written with Rufus or balenaEtcher
