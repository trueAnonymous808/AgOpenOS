# Building the box with our own board

> **Nobody has built one yet**, neither the board nor the box. Put it together on a table first, with lamps in place of the valves, and take it to a
> machine only when every point of "On the table" was right. The box switches sections. Never let it fold a frame, lift
> anything, or move what could hurt a person.

## What to buy

| Part | Pieces | What for |
|---|---|---|
| the board, with the small parts on it | 1 for up to 16 outputs | ordered with the files in `fabrication/`, see [README.md](README.md) |
| the parts in `fabrication/by-hand.csv` | | the terminals and the plugs for them, the network socket, the fuse holder, the switches |
| box **Kradex ZP240.190.105SJp-IP67 TM ABS**, clear lid, 240 x 190 x 105 mm ([maker](https://www.kradex.com.pl/product/enclosures_hermetically_sealed_with_cast_gasket/zp240_190_105s?lang=en)) | 1 | the board fits on its posts |
| self-tapping screws 3.9 x 6.5 mm | 5 | not longer, or they come out below |
| cable glands: M20 for the 12 V, M16 for the CAN cable, M12 for the valves | one for each cable | on the wall that looks down |
| waterproof coupling for RJ45 | 1 | only for a network cable |
| fuse for cars, "mini", 20 A | 2 | one in the board, one in a holder close to the battery |
| wire: 4 or 6 mm² for 12 V and ground, 1 mm² for the valves, a twisted pair of 0.5 mm² for CAN | | |
| terminal strip for 6 mm² | 2 | inside the box: the thick wire ends there, and two of 2.5 mm² go on to the board |

Another box is as good if the inside is at least 215 x 175 x 75 mm. The five holes of the board are in the [README](README.md).

## Putting it together

1. Solder the parts of `by-hand.csv`, if they did not come on the board. The screws of the terminals look outward, over the edge of the board.
2. Drill the holes for the glands into the long wall that will look down. Leave 13 mm to the short walls free: there is no room
   beside the board. Look twice that no hole is where the board or its posts are.
3. Screw the board onto the posts, the print towards the lid. Tighten by hand only, it is plastic.
4. Put the "mini" fuse of 20 A in.

![The board](picture.png)

## The wires

- **12 V**: over the fuse at the battery to a terminal strip in the box, from there with two wires of 2.5 mm² to both 12 V of POWER. The same for
  the ground. The plug takes no thicker wire, and one alone would get too much. Plus and minus the wrong way round only cost a fuse.
- **Plain valve**: one wire to its number, one to a GND of the same plug.
- **The plugs of POWER and METERING are alike.** Mark them, so that they are not put into each other's place.
- **Seed, fertiliser**: [KILOS.en.md](../KILOS.en.md). **Liquids**: [DOSE.en.md](../DOSE.en.md).
- **Motor valve with two wires**: between 1 and 2, or 3 and 4, and so on. If it runs the wrong way, swap the two.
- **Valve with 12 V, ground and signal**: 12 V from the fuse, ground to GND, the signal to its number.
- **No diodes, no relays.** The outputs take the spark of a coil themselves.
- **Switch for "lowered"**: between LOWERED and GND.
- **Pressure sensor**, only if the box is to hold the litres for a hectare: between 12V OUT and PRESSURE, see [DOSE.en.md](../DOSE.en.md).
- **To the tablet**: an ISOBUS plug, a network cable, or a CAN adapter, see [CONNECT.en.md](../CONNECT.en.md).

## Loading the program

There is no release yet. The file comes from the [test runs](https://github.com/trueAnonymous808/AgOpenOS/actions/workflows/implement-box-firmware.yml)
(`firmware-board`, in it `whole.bin`). It takes an account at GitHub, and a file stays for 7 days.

1. Only the USB cable on the board, nothing else.
2. Open [the loading page of Espressif](https://espressif.github.io/esptool-js/) in Chrome or Edge.
3. Hold *BOOT*, plug the cable in, let go. Then *Connect*, and choose the new port.
4. *Flash Address*: `0x0`, the file is `whole.bin`, then *Program*. When it is done, press *RESET*.

Loading it again loses what was set on the pages.

## On the table

It takes 12 V, best from a supply that can be limited to 0.2 A, and a small lamp of a car in place of every valve.

1. **Only the 12 V, limited to 0.2 A:** the lamps 12 V, 5 V and 3.3 V are lit. If one is not, or the supply reaches its limit, switch it off
   and look for the fault.
2. **No power, CAN joined:** the meter shows about 60 ohm between CAN H and CAN L.
3. **Power on, without the limit:** no output lights up, not even for a moment.
4. **On the terminal** the page of the box appears within half a minute. Set the machine, the widths and the valves, then touch the tick.
5. **Trying the valves:** hold a number, its lamp is lit. Let go, and it is out.
6. **Take one lamp off** and start the box: the page says which output has a torn wire.
7. **Start it by hand**, all lamps are lit. Pull the cable to the tablet out: all are out within four seconds. Put it back: they stay dark
   until you start it again.
8. **Take the power away** and give it back: all stay dark.
9. **Only with a dose:** a resistor of 1 kilo-ohm (1/4 W) between 12V OUT and PRESSURE takes the place of the sensor. Page 5 shows 4 to 5 bar then, and
   says that the sensor does not answer when you take it off.
10. **After an hour with all lamps lit**, touch the box: warm is right, hot is not.

If one of these is different, do not join it to a machine, and write down what you saw.

## On the implement

First with clean water or empty, with the machine standing, and nobody beside it. Have a switch within reach that takes the 12 V
from the box. The box is not an emergency stop.

Mount it with the glands down, not on the engine and not on black sheet metal in the sun.
