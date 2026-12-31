# AgOpenOS design

A dedicated terminal image: the machine starts straight into AgOpenWeb, and everything about the
machine itself (WiFi, cable network, screen, sound, updates, USB) is on a separate System tab.

## Decisions

| Question | Choice | Why | Considered instead |
|---|---|---|---|
| Base | Debian 13 (trixie), amd64 | Signed shim, GRUB and kernel, so Secure Boot works without own keys. Chromium is a normal package. Long support and wide firmware. | Ubuntu: Chromium only as a snap. Yocto/Buildroot: own drivers and own signing. |
| Image | `mmdebstrap` and one script, a compressed read-only root (squashfs) | One root file serves the stick, the installed system and the updates. | live-build with debian-installer: many screens, not touch friendly, a writable system. mkosi with systemd-boot: needs own Secure Boot keys on every tablet. |
| Kiosk | `cage` and Chromium on Wayland | Smallest stack with working touch and GPU; the client needs WebGL and WebAssembly. | WebKitGTK (`--launcher`): slower WebGL, and the host would die with its window. |
| Program | AgOpenWeb's own headless host and web client. Its repository stays as it is; the language link and [Work together](TOGETHER.md) are added when the image is built | "Sync fork" keeps working. | Patching a System panel into the client: a conflict at every sync, and no System tab when the program is down. |
| System tab | A page around the program: a narrow strip with *Guidance* and *System* | Works while the program is stopped or broken, which is when WiFi and updates are needed most. | An add-on card: switched off upstream for now. |

## Disk

| Partition | Size | Content |
|---|---|---|
| ESP | 512 MiB | shim, GRUB, kernels of both slots, `grubenv` |
| AOW-A, AOW-B | 3 GiB each | the system, read-only squashfs |
| AOW-DATA | rest, ext4 | fields, settings, WiFi profiles, logs, program updates |

The root is a read-only squashfs with a RAM overlay, so the system files can not be damaged by a
power cut. Only `/data` is written. It is journaled and is checked in the initramfs at every start.

## Start

`shim -> GRUB -> kernel -> boot=aow (initramfs) -> systemd -> agopenweb + aow-system -> aow-kiosk`

Without UEFI the old BIOS starts the same GRUB menu from the first sector and the gap before the first partition (`bios.py`); no Secure Boot there.

What takes time runs side by side: while `aow-boot` applies the settings and `aow-screen` waits for the graphics
driver, the screen's session starts already, and `kiosk` waits for both before it opens the screen. Our Python parts are
compiled when the image is built (`start.py`). The screen's session does not wait for the network. GRUB does not wait for a key; its menu comes by itself after failed starts.
The saved logs tell how long the machine took to start and with what.

GRUB reads `aow_slot`. After a system update the new slot is on trial: when it does not report a
good start (`aow-health`), the next start goes back to the old slot by itself. One that showed its map and was switched off before
it was confirmed has one more try. After three starts
in a row without a good one, the start menu is shown, and the fourth goes to the other system by itself: both places are filled
from the first day. A kernel that GRUB can not read gives way at once, and the page tells which version did not start.
Without a monitor, where the page rests, a program that answers is reason enough to stay. (GRUB's file is written at the installation and by the repair from the
stick, never by an update: a machine installed with 26.12.29 or older shows the menu only.)

`aow-watch` (root) begins 6 s after the networks, with the WiFi alone and only with what the map leaves of the processor: a known
network that is not joined by itself is tried, a router that refuses WPA3 is asked without it, a router that is slow to give an
address is not waited for (`address.py`), and one that gives none is left for another known one. 14 s later it looks after the rest, too, every 5 s:
a phone or LTE stick on USB that gave no address within 15 s was taken for an adapter to the modules; when nobody speaks there, it is asked again; the page gives a sign of life every 3 s, and a page silent for 30 s gets
its screen started again. The program's page gives one to ours, which loads it again when it stays away. The
same service counts down and shuts the machine down after its power is gone, when that is switched on.

`aow-buttons` (root) turns the volume and brightness buttons of the machine into steps; nothing else on the screen listens to them.
It also sets the brightness by the light when that is switched on (`light.py`): by the light sensor, or without one by
the height of the sun in the time zone's city, worked out on the machine. The day has one level and the night another;
in between it is mixed. What it found is in `/run/aow/light.json`, for the page, which darkens a monitor without a backlight.

## What Agronika does in the program

`deeds.js` of AgOpenAI stands in the program's own page beside our language script and is the only part that sends a command: one of twenty deeds, by what the program's own button sends. Our page can only name a deed
(`act`) and hears back what came of it; "done" is what the program's state says afterwards, not that it was sent. An order carries the time until which it is wanted, so nothing is done late. How everything is (`now`) comes
with each change and every two seconds; when it is older than five, the tiles go. The build stops when the program has lost one of the commands or names that this needs.

## Work log

`together/Recorder.cs` is compiled into the program and looks at it once a second. `AgOpenWeb/WorkLog/<day>.json` has one row
for each field, job, vehicle and tool: seconds moved, seconds with a section on, metres, square metres (the program's own
count of what this machine painted). It is written every 30 s. It is beside the fields, so a full backup has it.
`records.py` makes the Excel table without any library.

## Recorder

Nothing here is ever sent. `helper.py job usb-record` puts the last 1, 3 or 30 days into one zip on a stick:

| Folder | Written by | Where | Kept |
|---|---|---|---|
| `drive/` | AgOpenWeb's `DriveRecorder`: every fix while moving, in AgOpenGPS's columns | `AgOpenWeb/Recordings` | 200 MB |
| `program/` | `Recorder.cs`: every second while moving, at rest when something changes and every 10 s | `/data/agopenweb/trace` | 150 MB |
| `system/` | `watch.py`: every 10 s, written once a minute | `/data/system/trace` | 60 days |

With them go the journal, the list of faults, the settings (whatever is named like a password, key, token or user name is
taken out) and the text files of the fields used. "Something is wrong now" is a line in the journal and in the list of faults.
The program's files are read as its own user, and no link is followed.

## Name on the network

`avahi-daemon` answers for `agopenos.local`, only while other devices may come in over WiFi: `helper.py` starts and stops it with the
firewall. A second machine on the same network becomes `agopenos-2.local`; the page shows the name it really has.

## Kept copies

`/data/agopenweb/kept` holds `deleted_<time>/Fields/…` (deleting only moves) and `auto_<time>/Fields/…`, made by
`aow-keep.timer` as the program's user, at most once a day and only after a change. Files that did not change are
hard links to the copy before. The newest 20 and 5 stay; below 1.5 GB of free storage the oldest go first.

## Privileges

- `aow-system` (user `aowsys`, no root) serves the page and the API on `127.0.0.1:5180` only. Each
  request needs a random token made at every start, a local `Host`, and no foreign `Origin`.
- It talks to NetworkManager through a polkit rule. Everything that needs root is one of a fixed
  list of jobs (`aow-do@<job>.service`); polkit lets `aowsys` start those units and no others. The
  job validates its request again.
- Updates carry an Ed25519 signature; the public key is in the image. An unsigned file is refused.
- The firewall accepts module traffic on the cable. On WiFi nothing is accepted until "Other
  devices on WiFi" is switched on, or the terminal makes a WiFi of its own; then only on that adapter.
- A built-in mobile modem is handled by ModemManager, started by a udev rule only where there is one, and allowed only the
  modem's own ports: it would else ask every serial port, also the GPS and the modules. The SIM card's PIN is tried once, never
  stored, and its request is switched off. ModemManager's scripts for radios locked by their maker are switched on.
- The service login is locked. The Service page gives a random password that is valid until the
  next restart, and starts SSH for that time.

- The PIN (optional) is kept as a salted hash that only root and `aowsys` read. `server.py` refuses the locked jobs without
  it, for five minutes after the last use no longer, and waits a minute after five wrong ones. It keeps a driver's
  hand off the settings; it is no protection from someone who takes the disk out. Repair from the stick removes it.

Someone who can hold the machine can start it from another stick. That is accepted, as it is on any
PC without a BIOS password and disk encryption.

## Update files

A system update (`.aowup`) or program update (`.aowapp`) is a tar: `manifest.json`, `manifest.sig`,
then the files the manifest lists with their SHA-256. The installer stick holds the same files
unpacked, so a stick is also an update and a repair medium.
