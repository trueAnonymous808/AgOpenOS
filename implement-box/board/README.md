# The board of the implement box

One board for 16 outputs, or for 8 with half of the parts left out. It does what two bought relay boards do, and more:

- **Transistors in place of relays.** Nothing that wears out or clicks, and one output drives a plain valve, two of them a motor valve
  both ways. Which one it is, is set on the page of the box, not with wires.
- **It measures every output.** A wire that is torn off, a short circuit, and a valve that has current though it is shut are written on
  the page in the cab, and that section goes off on the map, too.
- **It holds the amount for a hectare**: [litres](../DOSE.en.md) with a sensor for the pressure, [kilograms of seed or fertiliser](../KILOS.en.md) with a
  metering shaft or a gate.
- **It goes silent by itself.** When the program hangs, a chip beside the processor takes all outputs away 0.2 s later, and the motor of a metering shaft stops, too.
- **Two ways to the tablet**: the CAN cable of an ISOBUS, or a plain network cable. [How to join it](../CONNECT.en.md), [in Hungarian](../CONNECT.hu.md).
- **It fits a waterproof box with a clear lid** that is sold ready made, on its own posts, without a hole drilled in the floor. The lamps
  can be seen through the lid.

![The board](picture.png)

How to build one: [BUILD.en.md](BUILD.en.md), [BUILD.hu.md](BUILD.hu.md)

> **Nobody has made one yet.** The drawing passed all checks of KiCad, three reviews against the papers of the parts' makers, and the
> program for it was tried in an imitation. A first board nearly always needs a correction, so the first one belongs on a table, with lamps.

## Its connections

| Plug | What | How |
|---|---|---|
| POWER | 12 V twice, ground twice | 2.5 mm² to each of the four, thicker does not go in. A fuse of 20 A in the cable, too, close to the battery |
| ISOBUS | CAN H, CAN L, ground | twisted pair |
| NETWORK | network cable | to the switch in the cab. Its address is 192.168.5.140 |
| VALVES 1 to 16 | 15 A together | plain valve, up to 3 A: between its number and GND. Motor valve, up to 2 A, for the seconds of a stroke 3 A: between 1 and 2, 3 and 4, and so on. No diodes |
| INPUTS | LOWERED | switch to GND, or a sensor: NPN, between 12V OUT, here and GND |
| INPUTS | PULSES | the sensor at a metering shaft: NPN, between 12V OUT, here and GND. Up to 2000 impulses a second |
| INPUTS | PRESSURE | a sensor of 4 to 20 mA between 12V OUT and here, and the box [holds the litres for a hectare](../DOSE.en.md) |
| METERING | SHAFT, GND | for the driver of the motor that turns a metering shaft: PWM of 5 V, 15 kHz. The box [holds the kilograms for a hectare](../KILOS.en.md) then |
| METERING | +5V, GATE, GND | the sensor of a gate, 0 to 5 V. Its motor goes to two of the VALVES |
| USB | | only to load the program |

The switches: 1 and 2 say which board of a box it is (both off: the first; 1 on: the second; 2 on: the third; both: the fourth), 3 is
the 120 ohm for the end of the CAN cable. A board with 16 outputs takes two numbers: a box of 32 is one that is the first and one that is
the third. Boards with 8 and with 16 can be mixed.

The lamps: 12 V, 5 V and 3.3 V for the supplies, OK lit when all is well and blinking when it is not, one for every output and input,
two in the network socket.

A valve that takes less than 50 mA (an electronic one that only gets a signal) looks like a torn wire. A resistor of 220 ohm and 3 W
beside it helps.

An aerial can be put on the processor, and its place in the wall of the box is marked. The program does not use WiFi, so it needs none.

## What is where

- `design.py` is the design: every part, every wire, every place. `make_schematic.py` and `make_board.py` draw it, `check.py` compares it with the program
- `implement-box.kicad_pro` opens it in KiCad 10. The two drawings are made by the scripts, except most of the thin tracks: those are from Freerouting
- `make_order.py` writes `fabrication/`: `gerbers.zip`, and for 8 and 16 outputs the parts and their places as JLCPCB takes them.
  `by-hand.csv` has the parts with pins through the board, which can be soldered at home, and the plugs that go into them

The board is 200 x 110 mm with four layers. Its five holes of 4.3 mm are at (5, 6), (195, 6), (5, 104), (195, 104) and (100, 55).

## What it costs

From the price list and the calculator of JLCPCB and the prices at LCSC on 2026-12-31, for black boards that come with the small parts on
them, and the terminals and plugs beside them (green ones are $8 less for the lot). An estimate: nobody has asked for an offer. Shipping (about $25), tax and the box (about €27) come on top.

| For each | 2 pieces | 5 pieces |
|---|---|---|
| 8 outputs | $95 to $115 | $55 to $65 |
| 16 outputs | $105 to $125 | $65 to $75 |

Two bought boards with 16 relays together are $90. So making our own pays from about five pieces on.

## What the reviews found

Three reviews compared the circuit with the makers' papers before anything was ordered, the last one the input for the pressure and the plug for
seed and fertiliser. Corrected:

- the currents of outputs 9 to 16 were read in pairs the wrong way round (in the program)
- the transistors to ground were too weak for motor valves
- the supply: stronger, cooler, 3.3 V no longer from a part that only burns the rest
- a ground wire that comes loose no longer sends the current of the valves through the ISOBUS cable, a small fuse is in the way
- the time after which the outputs go silent no longer depends on how hot the box is
- one disturbed message to the output chips no longer shuts all valves for a moment, it is sent again first
- a wire ran beneath the metal case of the network socket, with only paint between them
- the capacitors at the crystal of the network chip, and resistors that keep outputs and CAN quiet while the processor starts
- a sensor with a transistor at LOWERED or PULSES pulls its wire down to 2 V only, and the processor might not have seen it
- 12 V on PRESSURE or SHAFT by mistake would have burnt a resistor
- the plug of POWER put into METERING would have sent its current backwards through the chips
- a ground wire that comes loose at the driver of the motor no longer sends the current of that motor through the board

Left as it is, and why:

- **A tractor that starts with a very weak battery** (below about 4.5 V) restarts the box. All valves are shut then, and it is back within
  seconds. A capacitor that bridges that would be as large as a thumb.
- **The surge that an alternator makes when the battery comes off** is held to what the output chips bear only with an alternator that
  limits it itself, as those of today do. On an old one, never take the battery off while it runs.
- **No filter coil in the CAN line.** The CAN chip does without one, and a wrong one does harm.
- **How exactly the box knows the voltage of the battery.** It only needs to know whether there is one.
- **The network chip, its socket and the crystal bear 85 °C**, and in the closed box in the sun it can get to about 80. So: not on the engine, not on black
  sheet metal in the sun.

## Before the first one is ordered

1. Somebody who knows electronics looks through the circuit and the board.
2. On the maker's page every part is looked at in the preview, above all the dot at pin 1. The turns in `make_order.py` come from lists on
   the web, not from a board that was made, and the lists do not agree about all of them. These most of all: U4 (the processor), D23, D25,
   D27, D30, D36, D37, D39 (three legs), U1, U2, U5 and U7 (five and six legs).
3. The switches SW1: does "on" on the part point the same way as in the print?
4. With the first board: 12 V from a supply that is limited to 0.2 A, and a look at 5 V and 3.3 V before the program is loaded.
