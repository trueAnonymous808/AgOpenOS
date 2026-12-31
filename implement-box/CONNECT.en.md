# From the tablet to the box: three ways

![Three ways](drawings/ways.en.svg)

The box takes all three, without a setting on it, and more than one at a time. Its valves shut by themselves when the cable is pulled,
whichever it is.

| | What it needs | Good to know |
|---|---|---|
| **1. ISOBUS plug** | a socket at the back of the tractor, a plug on the implement, a CAN adapter in the cab | like a factory implement: one plug, and the box also works on any tractor that has ISOBUS |
| **2. Network cable** | only a cable from the box to the switch in the cab, and 12 V | no CAN adapter at all. For the bought board with the network socket and for our own |
| **3. CAN adapter** | an adapter at the tablet and two twisted wires, and 12 V | the cheapest, when no socket is there |

> **Tried in a virtual machine only**, all three. Nobody has laid these cables yet. Lay them on a table first, as in [BUILD.en.md](BUILD.en.md).

## 1. With an ISOBUS plug

The nine contacts are the same on the socket and on the plug (ISO 11783-2, as in the papers of
[Erich Jaeger](https://www.targikielce.pl/storage/file/core_files/2024/2/20/e3b5e349aa8b764b5a03e209463d174e/TECHnote-ISOBUS-Stecker-multi-210426-PLEN-final.pdf)
and [Kramp](https://documents.kramp.com/Connection_ISOBUS_FR.pdf)):

| | Contact | Wire | Socket on the tractor: where from | Plug on the implement: where to |
|---|---|---|---|---|
| 1 | GND | 6 mm², black | minus of the battery | ground of the box |
| 2 | ECU_GND | 2.5 mm², black | minus of the battery | stays empty |
| 3 | PWR | 6 mm², red | plus of the battery over a **fuse of 20 A** close to it | 12 V of the box |
| 4 | ECU_PWR | 2.5 mm², red | plus over the ignition, fuse 10 A | only to contact 5 |
| 5 | TBC_DIS | | stays empty | joined to contact 4, in many plugs it is already |
| 6, 7 | TBC_PWR, TBC_RTN | 0.5 mm² | stay empty | stay empty |
| 8 | CAN_H | 0.5 mm², yellow, twisted with 9 | H of the CAN adapter | CAN H of the box |
| 9 | CAN_L | 0.5 mm², green | L of the CAN adapter | CAN L of the box |

- Sockets are sold with a contact insert in different colours. For this one **"120"**, the blue one of Erich Jaeger, fits: a plain twisted
  pair with 120 ohm. A socket with "active" in its name wants 12 V at contacts 6 and 7, too.
- The wires of 6 mm² do not fit into the plugs of the board. They end on a terminal strip in the box, thinner ones go on from there.
- **The current for the valves comes from the battery**, never through the AiO or the adapter.
- PWR straight from the battery stays on when the tractor stands. A relay of 40 A that the ignition switches, behind the fuse, ends that.
- **120 ohm at both ends of the CAN cable, and nowhere else.** The first end is in the cab: switched on at the adapter. For the other one
  measure with everything plugged in and the power off: CAN H to CAN L has to be about 60 ohm. If it is 120, the resistor of the box is
  needed (switch 3 on our own board, the jumper on 120R on the bought one). If it is 40, it is one too many.
- On a tractor with its own ISOBUS the socket is there already, and so is the end in the cab.

### The AiO in place of the CAN adapter: not ready yet

The AiO board already sits in the cab and has its own network cable to the tablet, so its second CAN bus could take the place of the
adapter. Two things are missing:

- **The program of the AiO does not pass this bus on to the tablet.** That has to be written first.
- **The official AiO 4.5 has one CAN bus only**, on contacts 16 and 17 of its plug, and a Keya motor uses that one
  ([its drawings](https://github.com/AgOpenGPS-Official/Boards)). The processor on it has a second one at its pins 0 and 1, which go nowhere on
  that board. A small module with a CAN transceiver for 3.3 V would have to be joined to them. Some other boards have the second bus led out.
- **Mind an old drawing of the plug.** One that shows CanH2 on contact 18 and CanL2 on 19 belongs to the AiO 2.5. On the
  [4.5](https://github.com/AgOpenGPS-Official/Boards/tree/HEAD/TeensyModules/AIO%20Standard%20v4/PCB%20Build/AIO%20v4.5%20Std) 18 is the
  power for the Cytron motor driver and 19 is joined to nothing. A CAN wire on 18 could get 12 V there.
  All 23 contacts of the 4.5: [aio45.en.svg](drawings/aio45.en.svg).

Until then the CAN adapter does the same, and the socket and its wires stay as they are when the AiO takes over.

## 2. With a network cable

1. A network cable from the box to the switch in the cab where the AiO is, too. In a closed box a waterproof coupling for RJ45 in the
   wall, on the way to the implement a cable for outdoors.
2. The address of the box is **192.168.5.140**. When AgOpenGPS or AgOpenWeb moves the boards to another network, it goes with them, and
   only the 140 at the end stays.
3. In the ISOBUS window of AgOpenWeb: adapter `Proemion`, address `192.168.5.140`, then start.
4. Touch **VT** beside the map, choose `Implement box`, then **Connect**. This is needed once.

AgOpenGPS has no choice for this in its ISOBUS window yet; there the box needs way 1 or 3.

A box of several boards: only the first one gets the network cable. The boards speak to each other over the CAN cable, with 120 ohm at both
ends of that.

## 3. With a CAN adapter

CAN H to H, CAN L to L, the 120 ohm switched on at the adapter and at the last board. Which adapters work, and what to choose in the
ISOBUS window: [the guide of AgOpenOS](../docs/GUIDE.en.md#isobus).
