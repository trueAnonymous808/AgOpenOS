# Building the box from a bought board

One board switches 8 relays: 8 sections with plain valves, or 4 with motor valves. For more, take two, three or four of the same
boards (table in [README.md](README.md)).

> **Nobody has built it yet.** The program has been tried in a virtual machine only. Build it on a table first, with lamps in place of
> the valves, and go to a machine only when every step of "On the table" is right. It switches sections. Never let it fold a boom,
> lift, or drive anything that can hurt somebody.

## What to buy

| Part | How many | For what |
|---|---|---|
| Waveshare **ESP32-S3-ETH-8DI-8RO-C** ($45 at [its maker](https://www.waveshare.com/esp32-s3-eth-8di-8ro-c.htm)) | 1 for 8 relays | the box itself. Mind the **-C** at the end: only that one has a CAN bus |
| Case, IP65 or better, at least 200 x 150 x 75 mm inside | 1 | the board is 175 x 90 x 40 mm and not waterproof |
| Cable glands, M20 for the thick cables and M12 for the valves | as many as cables | point them downwards, so that no water runs in |
| Fuse holder with a car fuse, 15 A | 1 | for the valves. Close to where the 12 V comes from |
| Diode 1N5408 or another one for 3 A | 1 for every plain valve | takes the spark away from the relay. Motor valves get none |
| ISOBUS plug for implements (ISO 11783-2, 9 pins) | 1 | if it goes onto a tractor with an ISOBUS socket |
| Twisted pair, 2 x 0.5 mm² or thicker | the way to the tractor | CAN H and CAN L. They have to be twisted |
| Wire 4 mm² for the 12 V and the ground, 1 mm² for each valve | | |
| Terminal strips for 4 mm² | 2 | inside the case, one for the 12 V behind the fuse, one for the ground: from there a thin wire goes to each relay and valve |
| Switch that closes or opens when the implement is lifted | 1, if you want it | the box shuts by itself when lifted |
| CAN adapter for the tablet, one that the guide of AgOpenOS names | 1 | only if the tractor has no ISOBUS of its own, and no network cable takes its place |

All valves together may take 12 A at the most, a single one 3 A. More than that needs a relay for cars behind each output.

## The wires

![The wires](drawings/bought.en.svg)

- **CAN**: H to H, L to L. Swapped, nothing breaks, but nothing works either.
- **A network cable in place of CAN**: from the board's network socket to the switch in the cab, then no CAN adapter is needed. All three ways to
  the tablet are in [CONNECT.en.md](CONNECT.en.md).
- **End of the cable**: a CAN cable needs 120 ohm at both of its ends, and nowhere else. The jumper beside the CAN terminals stands on
  *120R* on the last board, on *NC* on every other one.
- **Without an ISOBUS socket** on the tractor: 12 V and ground come from the battery. Then the board's own + hangs behind the fuse, too,
  and the other end of the CAN cable is the adapter at the tablet, with its 120 ohm switched on.
- **Pins 4 and 5 joined** in the implement's plug: this is how the tractor sees that something is plugged in, and takes its own end
  resistor away.
- **NO** is the left screw of each relay as you look at the case with "CH1" upright, **COM** the middle one. Without power a tester must
  not beep between the two.
- **Motor valves that have three wires** (open, shut, ground): the two middle screws go to "open" and "shut", the third wire to the ground.
- **Valves with three wires that shut by themselves** (12 V, ground, signal) count as plain ones: 12 V and ground stay on, the relay gives the signal.
- **More boards**: CAN, 12 V and ground go to each. The second one gets a bridge from DI7 to DGND, the third from DI8 to DGND, the fourth both.

## Loading the program

There is no release yet. The file comes from the [test runs](https://github.com/trueAnonymous808/AgOpenOS/actions/workflows/implement-box-firmware.yml)
(`firmware-board`, in it `whole.bin`); one has to be signed in at GitHub, and it is kept for 7 days.

1. Nothing but the USB cable is connected to the board.
2. Open [Espressif's page for loading](https://espressif.github.io/esptool-js/) in Chrome or Edge.
3. Hold the button *BOOT*, plug the cable in, let go. Then *Connect*, and choose the new port.
4. *Flash Address* `0x0`, the file `whole.bin`, *Program*. When it has finished, take the cable out.

Loading it again forgets what was set on the pages.

## On the table

A 12 V battery or supply, the fuse, and a small car lamp in place of every valve.

1. **Power off, CAN connected:** between CAN H and CAN L a tester shows about 60 ohm. 120: one end is missing. 40: one too many.
2. **Power on:** no relay may click before the program runs, and none may stay on.
3. **On the terminal** the page of the box comes up within half a minute. Set up the implement, the widths and the valves, and touch the tick.
4. **Try the valves:** hold a number, and its lamp is on. Let go, and it is off.
5. **Start it by hand**, all lamps on. Then pull the CAN cable: all of them off within four seconds. Plug it in again: they stay off until you start again.
6. **Pull the power** and give it back: all stay off.
7. **The switch for "lowered"**: the page says so, and lifted, the lamps go off.

If one of these is not as it says, do not connect it to a machine, and write down what you saw.

## On the implement

First with clean water, or empty, standing, with nobody near it. There must be a switch within reach that takes the 12 V away from the
box by hand. The box is no emergency stop.
