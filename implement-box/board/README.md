# The board of the implement box

One board for 16 outputs, or for 8 with half of the parts left out. It does what two bought relay boards do, and three things more:

- **Transistors in place of relays.** Nothing that wears out or clicks, and one output drives a plain valve, two of them a motor valve
  both ways. Which one it is, is set on the page of the box, not with wires.
- **It measures every output.** A wire that is torn off, a short circuit, and a valve that has current though it is shut are written on
  the page in the cab, and that section goes off on the map, too.
- **It goes silent by itself.** When the program hangs, a chip beside the processor takes all outputs away 0.2 s later.

![The board](picture.png)

> **Nobody has made one yet.** The drawing passed all checks of KiCad, and the program for it was tried in an imitation. A first
> board nearly always needs a correction. Somebody who knows electronics should look through it before money is spent, and the first
> one belongs on a table, with lamps.

## Its connections

| Plug | What | How |
|---|---|---|
| POWER | 12 V twice, ground twice | wire of 4 mm² (or 2.5 mm² to both terminals), and a fuse of 20 A in the cable, too, close to the battery |
| ISOBUS | CAN H, CAN L, ground | twisted pair |
| OUTPUTS 1 to 16 | up to 3 A each, 15 A together | plain valve: between its number and GND. Motor valve: between 1 and 2, 3 and 4, and so on. No diodes |
| INPUTS | LOWERED | switch to GND. 12V OUT is for a sensor, INPUT 2 is not used yet |
| USB | | only to load the program |

The switches: 1 and 2 say which board of a box it is (both off: the first; 1 on: the second; 2 on: the third; both: the fourth), 3 is
the 120 ohm for the end of the CAN cable. A board with 16 outputs takes two numbers: a box of 32 is one that is the first and one that is
the third. Boards with 8 and with 16 can be mixed.

The lamps: 12V, 5V and 3.3V for the supplies, STATUS lit when all is well and blinking when it is not, one for every output and input.

A valve that takes less than 50 mA (an electronic one that only gets a signal) looks like a torn wire. A resistor of 220 ohm and 3 W
beside it helps.

## What is where

- `design.py` is the design: every part, every wire, every place. `make_schematic.py` and `make_board.py` draw it, `check.py` compares it with the program
- `implement-box.kicad_pro` opens it in KiCad 10. The two drawings are made by the scripts, except the thin tracks: those are from Freerouting
- `make_order.py` writes `fabrication/`: `gerbers.zip`, and for 8 and 16 outputs the parts and their places as JLCPCB takes them.
  `by-hand.csv` has the parts with pins through the board. They can be soldered at home

## What it costs

From the price list of JLCPCB and the prices at LCSC on 2026-12-31, for boards with 16 outputs that come with the small parts on them.
An estimate: nobody has asked for an offer, and shipping (about $25) and tax come on top.

| | 2 pieces | 5 pieces |
|---|---|---|
| board, parts, mounting, plugs, for each | $84 to $108 | $50 to $60 |

Two bought boards with 16 relays together are $90. So making our own pays from about five pieces on.

## Before the first one is ordered

1. Somebody who knows electronics looks through the circuit and the board.
2. On the maker's page every part is looked at in the preview, above all the dot at pin 1. The turns in `make_order.py` come from a list on
   the web, not from a board that was made.
3. The switches SW1: does "on" on the part point the same way as in the print?
4. With the first board: 12 V from a supply that is limited to 0.2 A, and a look at 5 V and 3.3 V before the program is loaded.
