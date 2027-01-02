# AgOpenOS guide

Turns a tablet or small PC into a terminal: switch it on and the guidance program is there.

> **First time:** try it from the stick ("Only try it") and check all modules with the tractor
> standing still. Try AutoSteer slowly, on open and empty ground. Always have a way to switch the
> steering off by hand.

## What you need

- A tablet, laptop or mini PC: 64-bit Intel or AMD, at least 4 GB of memory and 16 GB of storage
- A USB stick of 4 GB or more (everything on it is erased)
- A network socket for the modules, or a USB network adapter

**Everything on the machine's disk is erased, Windows included.** Save what you need first. Copy the
`Fields` folder of AgOpenGPS on Windows to a stick; you can load it later.

## 1. Write the stick (on Windows)

1. Download `agopenos-….img.gz` from the [Releases page](https://github.com/trueAnonymous808/AgOpenOS/releases/latest).
2. Download **balenaEtcher** (etcher.balena.io).
3. In Etcher: *Flash from file*, *Select target*, *Flash!*
4. If Windows offers to format the stick at the end, choose **Cancel**.

Rufus works too: choose the file and press START.

## 2. Start from the stick

1. Plug the stick into the machine while it is off.
2. Switch it on and keep tapping the boot menu key, mostly **F12, F9, F11, F7 or Esc**. On many tablets
   it is **Volume down + power**.
3. Choose the stick ("USB", "UEFI: …").

From Windows: hold **Shift**, click Restart, then *Use a device*.

## 3. Install

1. Choose the language.
2. **Only try it** changes nothing on the machine. Check touch, WiFi and sound here. The **!** in the
   strip on the left takes you back to the installer.
3. **Install on this machine**, then choose the disk. Check its name and size.
4. Hold the red button for 3 seconds. It takes a few minutes.
5. Pull out the stick and touch **Restart**.

## 4. First start

There are two tabs on the left: **Guidance** (the program) and **System** (the machine).

After the installation the machine leads you through the **first steps**: language and time, WiFi, cable and modules, GPS and
correction. Each step shows whether it works. **Later** ends it; **System > Before work > Set up step by step** brings it back.
The same by hand:

1. **System > Networks > WiFi**: choose the network, type the password. A phone's hotspot works too.
2. **System > Networks > Cable network**: the machine is `192.168.5.10`, which suits AgOpenGPS modules as they
   come. WiFi works at the same time.
3. **System > Screen and language > Language and time**: time zone, WiFi region.
4. **System > Fields > USB stick**: choose your old fields, then **Copy to this machine**. It brings KML and
   ISO-XML files too: make a field from them in the guidance program.
5. **Guidance**: set up the vehicle, the tool and NTRIP. "Modules" at the top is green when all are alive.

## The guidance page on a phone or tablet

Switch on **System > Networks > WiFi > WiFi of this machine**. Read the first QR code with the phone's camera to join the WiFi, then
the second one to open the page. If the phone says there is no internet, stay connected. Meanwhile the machine is on
no other WiFi: NTRIP then needs another way to the internet, such as a phone or modem on USB.
At a start a WiFi it knows goes first: when that is near, the machine joins it and switches its own off. When it is not, its own
comes up after about half a minute.

On a WiFi that both are on, such as one at home or the phone's own, switch on **System > Networks > WiFi > Other devices on WiFi** instead. The
machine then stays on that WiFi and keeps its internet. Below the switch stand a QR code and the address of the page.

Faster: touch the **clock** at the bottom left, then **Connect a phone**. The same QR codes are there. On many phones the name
`http://agopenos.local:5174` works too, and it stays the same on every WiFi; some older Android phones do not know such names.

## Mobile internet with the SIM card in the machine

With an LTE modem inside, as in many Dell Latitudes, the menu shows **System > Networks > Mobile internet**. Switch it on and type the PIN of
the SIM card if it asks. That is needed once: the machine then switches off the card's PIN request. Leave the APN empty unless it
does not connect by itself. On a WiFi, that goes first; mobile internet takes over when there is none.
Without this page the system found no modem. Some modems are locked by their maker and do not start.

## ISOBUS

Plug the CAN adapter in; it is switched on by itself, at the speed of the ISOBUS. Then start the task controller in the ISOBUS
window of the guidance program, adapter `SocketCAN`, channel `can0`. Pulled and plugged in again it goes on by itself.

- **By themselves:** PEAK PCAN-USB, InnoMaker USB2CAN, candleLight, CANable, CANtact, Kvaser, and the KY-XLB-D11 sold with Keya motors. Rusoku TouCAN only with Secure Boot off.
- **Adapters that show up as a serial port** (USB-CAN analyzers of Seeed and Waveshare): System > Service > **Try the machine**,
  the switch "CAN adapter on ...". Never for the port of a GPS receiver or a module: they would no longer be heard.
- **On the network:** the WiFi adapters of Proemion. In the ISOBUS window choose `Proemion` and type the address of the adapter. If it joins
  the network only later, the task controller finds it by itself. Tried with a made-up adapter only.
- **Not yet:** SYS TEC.

Under **Try the machine**, "CAN / ISOBUS" shows whether the adapter was found, and whether nobody answers
on the bus. With nothing connected to the adapter that is normal: the task controller then writes "Failed to send TC Status message".

### The implement's own screen

The pages of an ISOBUS implement (its keys, settings and alarms) are shown on the tablet, too, as on a terminal of the factory.
With a CAN adapter in the machine the button **VT** stands beside the map. Touch it, choose `ISOBUS (can0)`, then **Connect**. That is
needed once; from then on it connects at every start. The first time the pages can take some minutes to come over, later they do not.

- To change a number, touch its field. An alarm of the implement opens its screen, even when it was closed.
- **With a terminal of the factory in the tractor, too:** the implement shows itself on one of them. Which one is chosen in the implement's
  own settings (VT number, preferred VT). Ours is **VT 1**. Under ⚙ there can be more than one (**Terminals**).
- **To switch it off:** ⚙, **Disconnect**.
- **Not yet:** the implement's functions on the buttons of a joystick, and the implement's screen over the WiFi adapters of Proemion.
- Tried with an imitation implement, also with the pages of real machines of ten makers. On a real one, try it standing still first.

### A spreader's or sprayer's own terminal, on a serial cable

A Rauch or Kuhn QUANTRON, a Bogballe CALIBRATOR, a Hardi HC 5500 and some more need no ISOBUS: the guidance program switches the sections through that
terminal, and gives it the speed or the rate. It takes a USB to RS232 adapter and a cable with three wires.
[How to connect each of them, and the first trial with an empty hopper](https://github.com/trueAnonymous808/AgOpenWeb/blob/develop/Docs/IMPLEMENT_TERMINAL.md).

1. At a QUANTRON tick **TUVR** and **GPS km/h** (System/Test > data transfer).
2. In the guidance program open **AgIO > COM ports**, switch **Implement terminal** on, and leave both boxes at **Automatic**. The dot turns green when it is found.
3. Give the implement in the program as many sections as the terminal has, as wide as there.

- A QUANTRON opens nothing before **Start** is pressed at it. From then on it opens and shuts by itself: keep people away.
- **With the cable pulled or the tablet without power, its sections stay open.** Stop it at the terminal then.
- A serial CAN adapter can stay plugged in beside it, once it is switched on under **Try the machine**.
- Seen so far on a QUANTRON-E2 on a bench, without the spreader, with a small trial program; here with an imitated one only.

## Every day

- **System > Before work** shows on one page whether GPS, the correction (NTRIP), the modules, the internet and the power
  are all right. Touch a line that is not green: it opens the page that helps. The clock leads there too.
- **Agronika's button** in the strip, the one with the rows of a field, answers questions beside the map: touch one, or type your own. "Why does it not steer?" looks at what
  the program says at that moment. It works without internet and sends nothing. It never steers or changes a setting: that
  stays with you.
- Shut down with **System > Restart, shut down**, or a short press of the power button.
- A power cut does no harm to the system. The last few seconds of work can be missing.
- If the program or the screen freezes or stops, it starts again by itself, a frozen screen after about half a
  minute. AutoSteer is off after that.
- The volume and brightness buttons of the tablet work, and a bar shows the level.
- **System > Screen and language > Screen and sound > Brightness by itself**: bright by day, darker at night, by the light sensor of the tablet or
  by sunrise and sunset. Set the day by day and the night at night, with the slider or the buttons. It is off as it comes.
- Touch the **clock** at the bottom left for brightness, volume and shutting down. With a monitor on a cable the
  picture itself gets darker; its own buttons save more power.
- A red **!** in the strip: touch it. It tells of a nearly full storage, a nearly empty battery or a machine that
  is too hot.
- On its battery the machine saves power by itself. When it stands still and nobody touched it for five minutes, the
  screen gets darker; a touch or the first movement makes it bright again.
- A machine with a battery that gets its power from the ignition can shut down by itself some minutes after the
  power is gone: **System > Restart, shut down**. It is off as it comes.
- **Charge only to 80%**, on the same page, keeps a battery young that is always plugged in. The switch is only there
  on a machine that can do it.
- **System > Service > Try the machine**: touch screen, sound, buttons, battery and what is plugged in, all on one page.
- Deleted a field by mistake? **System > Fields > Kept copies** brings it back. There is a copy of all fields there
  too, from each of the last 5 days on which something changed.
- **System > Fields > Save and restore > Copy fields by itself**: leave a stick in, and it gets a new copy every hour. Do not pull it
  out while the small stick on the left blinks. It is off as it comes. One stick can go round several machines: each has its own
  copy on it, with its name.
- The kept copies are on the same machine. Copy your fields to a stick now and then (**System > Fields**, or all in
  one: **System > Fields > Save and restore**).
- **Full backup** is the way to a new machine: it takes along the fields, the settings of the program, and the
  language, time zone and cable address of the system. The WiFi passwords are not in it. When you bring one back, you choose it by
  its date and machine.
- Plug in one USB stick at a time. With two, the machine cannot know which one you mean, and says so.
- Without internet some tablets lose the time: set it in **System > Screen and language > Language and time**.

### The map in 3D

Press the screen picture at the left, then **3D**. The machine then stands on the field with wheels, cab and
shadow, and the field ends in a sky. The tool has the colours of the sections, as on the flat map. The
arrows there tilt the map more or less; **2D** brings back the view from above. The choice stays after a restart.

The make of the machine and the kind of tool are read from the names you gave them in the guidance program, for
example "Fendt 724" or "Sprayer 24 m". Other ones can be chosen in the program:
in the settings of the vehicle under its type, and in the settings of the tool. Each vehicle and tool keeps its own, and the machines you work with see them too.

## Agronika: ask her, or tell her what to do

Agronika sits behind the button with the rows of a field in the strip. She answers and works on the machine itself, without internet. Nothing you ask leaves the machine.

- **Tell her what to do:** "Switch the steering on", "Five centimetres to the right", "Turn left", "Put a flag here". Type it, say it, or touch its tile in her panel; the tiles show how everything is just now. She can switch the steering, the
  sections, the automatic turns, contour following and the headland on and off, turn the tractor round, shift the line, choose the next one, put it under the tractor, place a flag, and change between day and night.
  Also one section by its number, the rows skipped in a turn, the tram lines, always the nearest line, the line back to where it was made, the map nearer, farther, tilted or from above, and the simulator.
  She does it only when you ask for it, and only on the screen that has control. The program's own rules hold, as if you had pressed its button: without a line the steering stays off, and she says why. **Undo** stands below where there is a way back.
  **She is no emergency stop:** to stop, use the steering wheel, the pedals or the steering switch.
- **Type your question in your own words**, or choose one from the list. **Show me** marks the button on the screen that the answer is about. When it is not sure what you mean, it asks which one; when it does not know, it says so.
- **Ask about farming as well:** there are 765 subjects, from the equipment, RTK and ISOBUS to soil, crops, weather, animals and safety. What she does not know she says.
- **Fitting it to your tractor:** tell her what you have. She says where the wheel angle sensor, the box, the antenna and the motor or valve belong, and why, what is on each pin of the box's plug, and what the box says at this moment.
- **Working it out:** seed, spray mix, slurry, bales, fuel, areas and units. Say it in your own words with the numbers. She shows what she reckons with, and each number can be touched and changed.
- **"Why does it not steer?"** It looks at what the machine knows at this moment and names what is missing.
- **"Why does the tractor weave?"** It judges from how the tractor drove in the last five minutes with AutoSteer on. Drive along a line first, then ask. Only a few numbers worked out from that are used, no positions.
- **Set it:** when other steering settings would be better, it shows the old and the new values. Nothing changes until you touch **Set it**, and only the screen that has control can do it. **Put the old values back** undoes it. Drive slowly at first, with the manual stop within reach, and ask again after a few minutes: then it tells whether it got better.
- **Uneven joints between the passes:** choose **There is a gap between two passes**, then touch **Measure the joints with a tape**. Drive three passes, measure what it asks for, and type or say the numbers. It works out how far the implement runs to the side, and sets its offset when you touch **Set it**. Switch AutoSteer off for that.

**It can speak and hear, too,** once you have fetched what it needs: **System → Agronika**, a page of her own with all her settings. That takes internet once, afterwards none.

- **Reading answers aloud:** in every language (20 to 150 MB). It never speaks unless it is asked: after a spoken question by itself, otherwise when you touch **Read aloud** under an answer.
- **Asking by voice:** in Hungarian, English, German, Polish and Ukrainian so far (356 MB). Touch **Touch and speak** and ask; it notices when you have finished. It needs a microphone and a processor with AVX2: Intel's Core processors have it from 2013 on, many cheap ones (Atom, Celeron, Pentium) do not. The page tells whether this machine can do it; typing works on every machine.
- **By its name:** touch **Call me by my name: Agronika** and agree. Then say "Hey Agronika, why does it not steer?" at any time; with the "Hey" it hears its name best. For this the microphone stays open. What is said stays on the machine and is not kept. The same button switches it off, and so does **Answers to her name** under **System → Agronika**.

Her steering advice and what she does in the program were tried in a simulator only, not on a tractor yet.

## Work log

**System > Fields > Work log** shows day by day which field you worked, with which machine, how long and how many hectares. It writes itself
while a field and a job are open and the machine moves; the simulator does not count. Overlaps count twice in the area.
**Save to USB stick** makes an Excel table of a month or of everything.

## A cable that loses contact

**System > Networks > Cable network > Loose contact**. Stand still, press **Start**, and move the cables and plugs one after the
other. The line of what loses contact turns red, and a tone sounds, so you need not look. Below it stands what lost
contact for a short time in the last 14 days, and where to look: this machine's network cable, the power or the switch that
several modules share, or the plug of one module.

## A PIN for the settings

**System > Service > Lock the settings**. The cable network, the picture's size and direction, updates, service access,
remote help and deleting fields then need the PIN. Brightness, volume, WiFi and copying fields stay free. The settings
of the vehicle and the steering are part of the guidance program, and this PIN does not lock them. Forgotten: start the
installer stick and choose **Repair**; the fields stay.

## Updates

A green dot on **System** shows that there is a new version. The machine looks once a day and installs nothing
by itself; you can switch the looking off.

**System > Updates**, over the internet or from a stick. A download that breaks off goes on where it stopped. For a stick, copy the `.aowup` (whole system)
or `.aowapp` (guidance program only) file to it, or write the installer stick again.

The version before stays on the machine. If the new one does not start, the machine goes back by
itself and tells you. Update in the evening in the yard, not before work.

The guidance program comes from the AgOpenWeb repository of the same owner: after **Sync fork** there,
GitHub builds and tests the new one at night and publishes it when every test passes. The next day **Look
for updates** finds it.

## Vehicles and tools on a stick

Vehicles and tools, with all their settings, go to a stick and back like the fields: one by one under
**System > Fields**, or all in one under **System > Fields > Save and restore > Vehicles and tools**. The program's own button "USB stick" leads there too. Nothing is written over: one of
the same name with other settings comes in as "Name (2)". A stick written by AgOpenWeb on Windows can be read here, and
the other way round. After another tractor's settings are loaded, check the measures and the steering before you drive.

## Fields to another terminal, without a stick

Both terminals must be on the same WiFi. Without a router, one of them makes the WiFi (**System > Networks > WiFi >
WiFi of this machine**) and the other joins it.

1. On the one that gets the fields: **System > Fields > Get from another machine**. A code of eight digits
   appears, good for 5 minutes.
2. On the one that has them: **System > Fields**, choose the fields, **Send to another machine**, type the code.

A field that is already there is left alone. The way between the two is encrypted, and nobody gets in without the code.

## Several machines on one field

Nothing has to be set up or registered: the machines meet at free public servers on the internet. Those promise nothing. When they are slow or away, guidance goes on, but the others are not up to date on the map and **sections do not switch off where another one has just worked**. For steady work use a relay of your own, for example on Cloudflare, see the end of this chapter.

Two or more tractors with AgOpenOS can work one field at the same time. Each shows the others on its map, as you see your own (kind of machine, implement, sections on and off) with their names, the line they follow and the strips they have done, and its sections switch off where another one has worked. No machine ever steers another one.

Once for every two machines (both need internet):

1. On both: **System > Work together**, and switch on **Connect with my machines**. Give each a name, such as "Red tractor".
2. On one press **Show a code**, on the other **Type a code**. From then on they know each other.

For the work:

1. The first machine opens the field and starts a job.
2. If the other one does not have the field yet, press **Get this field** there. Then open it on the Guidance page and start a job.
3. Press **Work together** on either one.

When the connection breaks off, both go on working. What was done meanwhile is sent as soon as there is a connection again; until then the sections do not know about it. Stay apart by eye: the picture of the other machine is a second or more behind.

What the machines tell each other is encrypted between them. The servers that pass it on can not read it. A relay of your own is free on Cloudflare, with an account there: [relay/README.md](../relay/README.md). Enter its address on every machine under *System > Work together*.

## Remote help

Someone far away can look at your machine and use it:

1. Stop the machine and have internet (**System > Networks > WiFi**).
2. **System > Service > Remote help > Switch on**. A number and a password appear.
3. The helper opens the free [RustDesk](https://rustdesk.com) program on a computer or phone, types the
   number, then the password.

The helper sees what you see and can click. A yellow sign stays on the strip while it is on. Switch it off
when you are done. A restart switches it off too, and the password is a new one every time. The
connection is made through RustDesk's public servers, encrypted.

## When something is wrong

| What happens | What to do |
|---|---|
| Does not start from the stick | Another USB socket. In the firmware (BIOS), allow USB boot. Where it can be chosen, UEFI mode is better; an old machine without UEFI works, too. |
| "Secure Boot" error | Update the firmware. If that does not help, switch Secure Boot off there. |
| The installer does not see the disk | Set the storage mode in the firmware to AHCI, not RAID / Intel RST. |
| Black screen | Choose *safe graphics* in the start menu. The menu shows by itself after three starts that failed. At the fourth the machine starts its previous version by itself. |
| The map stays white or empty | The same *safe graphics*. Slower, but it draws. |
| No WiFi | Linux may not know the chip. A USB WiFi adapter (Intel, MediaTek or Atheros chip) solves it. |
| The WiFi stays at "Connecting" | The router let the machine in, but has given no address yet: there is no internet until then. Wait a minute: when another WiFi the machine knows is near, it changes to that. Then start the router again. Does it work with the phone's hotspot? Then the machine is all right. |
| "Modules" is not green | **System > Networks > Cable network > Cable check** tells who is on the cable. If the address of the machine is what is wrong, one press puts it right. |
| Everything too small or too big | **System > Screen and language > Screen and sound > Size of everything** |
| Does not start at all | Installer stick, then **Repair**. Fields and settings stay. |
| Something happened and you do not know what | **System > Service > What went wrong**: loss of power, a program that stopped, GPS, correction or a module that went silent, how often and when the last time. |
| It steers badly, or something is wrong just now | Touch the **clock**, then **Something is wrong now**: it notes the time. |
| You ask for help | **System > Service > Data for finding a fault > Save to USB stick**, and send the file. It holds how the machine drove, what GPS, steering and modules said, the state of the machine, the logs, the settings and the fields used. **The places where you drove are in it**, and names of networks, but no passwords. This file goes only onto your stick. |
| You want faults to be found without a stick | **System > Service > Help to find faults > Yes, send**. After a fault the machine sends the logs of those minutes to the makers, at most once a day, **without** passwords, places, and names of fields and networks. It is off until you say yes. [What exactly](REPORTS.md) |

## Advice

**Which machine?**

- Best: a used rugged tablet or cab PC with a network socket, such as a Panasonic Toughpad FZ-G1 or a
  Getac F110. Bright screen, stands vibration and dust. The program is laid out for that size too (10
  inch, landscape).
- Low cost: a mini PC (Intel N100 or similar) with a touch monitor.
- For a cheap tablet, look for 4 GB of memory and a bright screen. Machines with 2 GB and very old Atoms
  only just manage.
- **Not suitable:** Android tablets, iPads, Raspberry Pi and other ARM machines, Surface Pro X. For Linux on a
  64-bit ARM machine there is a package of AgOpenWeb alone. An Android tablet or an iPad can still be a second
  screen, in its browser.
- Give it a proper 12 V supply that rides through engine cranking. A tablet with a battery is safest.
- Put the modules on the **cable**, and leave WiFi for the internet.

**Next to Windows, or instead of it?** Instead. Both on one disk is not supported and can easily break
both. To keep Windows, put a new disk (SSD) in, store the old one, and install on the new one. You can
go back at any time.

**What it can not do**

- This is AgOpenWeb, not AgOpenGPS for Windows. It does what the AgOpenWeb repository has: MPC, LQR and hybrid
  steering, automatic tuning. Nobody has tried these on a tractor with this system yet.
- The language is one: change it in the program or on the System page and the other follows. Both speak the
  same 33 languages. Native speakers have not checked the System page's texts yet: tell us if one reads oddly.
- It does not load firmware into modules. That needs a Windows PC.
- Someone who holds the machine can start it from a stick and read what is on it.
- It starts and runs on a real 12 inch Dell tablet, but nobody has worked a field with it yet: see
  [TESTING.md](TESTING.md).
