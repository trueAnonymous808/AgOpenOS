# What has been tested

> **Status, 23 December 2026:** a release is published only when every check in the virtual machines passes
> ([runs](https://github.com/trueAnonymous808/AgOpenOS/actions)). On a real 12 inch Dell tablet the
> installed system starts, fills the screen, and shows the map about 20 seconds after the maker's logo.
> The start with the AgOpenGPS logo, the Fields page and remote help still have to be tried on it.

The workflow installs each image in a QEMU virtual machine and prints a list of results on its
summary page. The records (`vm-records`) hold screenshots and logs.

## In the virtual machine

`tests/vm/run.py`, each scenario on a computer of its own:

- **main** (Secure Boot on): a 1920x1280 screen; starts the stick, tries touch, mouse and
  keyboard, installs by touch and mouse, starts the installed
  system (only the logo on the screen, no lines of text), checks who can reach what over the network, module UDP both ways, crashes of the program and
  of the screen, a frozen screen, shutting down after the power is gone (with a made-up battery), WiFi with a simulated radio pair (scan, wrong password, connect, forget, the name agopenos.local, the terminal's own WiFi with a phone on it, still on after a power cut, the cable check, also with a module that keeps another address range, WiFi for the
  internet with the modules on the cable), settings, the volume buttons, a darker picture without a backlight, the brightness by a made-up light sensor, a module and a cable that lose contact, the PIN, the charge limit of a made-up battery, the page "Before work" with the simulator on, the list of what went wrong (after crashes, a lost signal, a disk error and the power cuts), service access, three power cuts while writing.
- **update**: USB export and import, single fields copied, deleted and brought back (from the stick and from the kept copies), the daily copy, fields copied by themselves to a stick that another machine has used as well, two sticks at once, a full backup chosen by its date, fields sent to and got from another machine with a code, the work log as a table and the data for finding a fault on a stick, the clock set by hand, forged, good and broken system updates, good and broken program
  updates, a program update downloaded from GitHub; upright 800x1280 and 1366x768 screens.
- **remote**: remote help switched on, another computer connects straight to it, sees the map and clicks; the
  number from RustDesk's servers is fetched, a connection through those servers is not tried.
- **together**: this system in the virtual machine and the same program again beside it work one field through the relay:
  the code, the field handed over, strips both ways, the work log and the trace of the drive, sections off and on again, the picture on the map, the relay gone and back.
- **start**: how long it takes from switching on to the map, on a disk as slow as a cheap tablet's
  (9 s in the virtual machine; it was 14 s in 26.12.22.1).
- **bios**: an old machine without UEFI and with a disk that was used before: installed after a power cut in the middle of
  the installation, started, an update that does not start gives way to the one before; the same disk starts with UEFI, too, and there a damaged kernel gives way to the one before by a new start; a running system that becomes damaged gives way to the
  other one by itself, without a keyboard.
- **faults**: a program that hangs, killed services, a stick pulled while saving, bringing back and updating, a damaged
  update, power cuts while updating, a full storage, damaged settings, a wrong clock, a storage that can not be written; fault data goes to a letter box after a *Yes* only, once, and without names.
- **links**: the receiver, the network card, a phone's internet and WiFi go away and come back, for a moment and for long; the screen
  starts while addresses come and go.
- **crash**: the guidance program dies, hangs or loses its power during a job, and the job goes on; threads of its own take every processor: the steering and the work go on, and it can still be ended.
- **weak**: a machine with 2 GB whose processors together do as much as one of the build computer; the steering must not wait: its program goes before everything else.
- **acres**: a long day's worked ground in three quarters of an hour (ten times as fast): a page is not sent more and more, and the map on the screen is never late.
- **lost**: the screen freezes or loses its link to the program during the work; the driver is told that the sections went off.
- **wifi**: routers that offer WPA2 and WPA3 of which only one works, that give no address, a wrong password, and a card that comes late.
- **air**: WiFi that is there from the first moment, card and router, as on every real machine: a known router that refuses WPA3 is
  joined soon and goes before the machine's own WiFi, one that gives no address is left for another known one; modules on a USB
  adapter that looks like a phone, and an LTE stick that is slow to give an address.
- **older**: the newest release is updated to this version; the fields, the settings and the vehicle stay as they were.
- **ask**: Agronika's panel opens by touch beside the map and answers; what the page tells it when AutoSteer is refused or another
  screen has control; nothing of it runs before the first question, and nothing else needs it.
- **deeds**: what the driver tells Agronika to do, in the program itself with its simulator: each deed and what the program has after it, asked for twice, without a line, too late, from
  a screen without control, right after another order, and while the program says nothing for a moment; the tiles by finger, and two orders in typed words.
- **speak**: the helper's voice and what it hears with are fetched over the page; it understands a question said by its own voice; by touch and by its name, through a
  made-up microphone, up to the answer that the loudspeaker gives, and an order up to what the program has after it; that her page in System closes and opens the microphone for her name; and how evenly the steering commands come while it speaks and hears, also on a weak machine.
- **implement**: an imitation sprayer of eight sections on the ISOBUS and a field of six passes: it joins the task controller, its sections
  go by the map (fresh and worked ground, the boundary), the ISOBUS button and its own switch, a valve that does not open, its cable, the task
  controller, the adapter and the program gone and back. At the end the painted ground is laid over what its valves really sprayed.
- **terminal**: a fertiliser spreader's own terminal on a serial cable, as a QUANTRON-E2 speaks TUVR: found by itself while a serial CAN adapter is left alone, the rate set from the tablet, a field with
  Start and Stop at the terminal, the cable pulled, the program killed, and the tablet switched off while it spreads; what was painted is compared with what was spread.
- **implementweak**, **screenweak**: the trials implement and screen on a machine whose processors together do as much as one of the build
  computer. They go over a cable that loses nothing: a frame that is missing there is the fault of a program.
- **machines**: twelve descriptions that real implements sent once (Amazone, Kuhn, Sky, John Deere, Müller, Kverneland, Sulky and others, from a
  [public collection](https://github.com/gunicsba/AgIsoObjectPoolCollection)), each played by the imitation: joined, named, its sections switched one by one.
- **screen**: the implement's own pages on the terminal of the program (ISO 11783-6), beside the task controller on the same adapter: nothing on
  the bus without the driver's word; a key, a button, a number and an alarm reach the other side; the cable, the link, the adapter, the task
  controller and the program gone and back; then all of it with a finger on the screen.
- **pages**: the pages that real machines of ten makers sent to a terminal once (Berthoud, Digi-Star, Hardi, Horsch, John Deere, Kverneland,
  Väderstad and others, from the same collection), each sent by the imitation and shown.
- **cuts**, **cuts2**: 26 power cuts each at random moments of work, saving, copying and updating; every field is compared
  byte by byte, then all of it goes to a stick, is wiped and brought back.
- **day** (by hand only): hours of work with a moving receiver on a machine with 2 GB of memory; memory, processor,
  threads, and how evenly the steering commands come. Its second half runs on another computer.
- **repair**: the first steps after the installation; start partition and system overwritten, repaired with the data kept and a forgotten PIN removed, 2 GB of memory,
  safe graphics; 1024x600 and 2880x1920 screens, and a monitor that has lost its scale.

## Not tested

No virtual machine can show these. They need a real machine:

- Agronika's answers and the ways to tell her something, as native speakers say them, in every language but English and Hungarian
- what Agronika does in the program on a tractor that really drives
- remote help through the internet, and reading the picture from a real graphics chip
- any real tablet or mini PC: its WiFi chip, touch screen, sound, brightness, battery, power button
- a monitor whose plug is pulled out and put in again
- tablets with 32-bit firmware (`BOOTIA32.EFI`)
- drawing on a real 3D chip: the virtual machine has none, so there the map is drawn in software
- how the battery and the plug of a real tablet report themselves, and its temperature
- whether a real tablet keeps the charge limit, and has a light sensor that works
- turning the picture together with the touch points
- real steering, GPS and machine modules, and a day's work with AutoSteer
- the terminal's own WiFi on a real WiFi chip, and reading its QR codes with a real phone
- the cable check with real modules
- a real ISOBUS implement: the ones in the trials are imitations, and only their descriptions and pages are real
- opening agopenos.local on a real phone, and the work log and recorder on a real tractor
- a phone or LTE stick as the way to the internet
- a built-in LTE modem with a real SIM card: that it is found, its PIN, the provider's settings, WiFi and back, and the unlocking of a modem its maker locked
- start-up time and smoothness on a slow processor
- two real tractors on one field, a relay on Cloudflare, and a poor mobile network between them
- a stick written with Rufus or balenaEtcher
