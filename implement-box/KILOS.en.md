# The box holds the kilograms for a hectare

For seed and fertiliser. You type in the kilograms for a hectare, and the box gives more when you drive faster and less when you drive
slower. There are two ways, after what the machine has:

- **a metering shaft**: a seed drill, a belt spreader, a box for granules. A motor turns the shaft in place of the wheel, and the box holds its speed.
- **a gate**: a disc spreader. A motor opens the gate as far as it takes, and a sensor tells how far that is.

> **It is an experiment.** On a computer it held the amount on thousands of made-up seeders and spreaders: with a shaft it was less than 1 %
> off, with a gate usually a few percent, as fine as the motor of the gate can be set. It has not been on a real one yet. Before the first
> field weigh what comes out on a measured stretch.

**If the machine has a computer of its own that holds the amount, leave that to it**, and let the box switch the sections only.

## What it needs

Our [own board](board/README.md). The bought one has no connections for these.

| With a metering shaft | |
|---|---|
| a 12 V motor with a gear | that turns the shaft as fast as it has to at your highest speed, and is as strong as the wheel was |
| a driver for that motor | one that takes a PWM signal of 5 V, for example a [Cytron MD13S](https://www.electrokit.com/upload/product/41018/41018267/MD13S%20User%27s%20Manual.pdf) for up to 13 A. It gets 12 V of its own from the battery, with a fuse that fits the motor |
| a sensor for the turns | inductive, three wires, **NPN, normally open**, works with 12 V. It looks at a toothed wheel on the shaft, and every tooth counts. 20 teeth are good, and at the slowest turn there has to be more than one in a second. PNP does not work |

| With a gate | |
|---|---|
| a 12 V actuator with a position sensor in it | two wires for the motor, that turns the other way when they are swapped and stops by itself at its ends, and three for the sensor (a potentiometer of 1 to 10 kilohm, or another one that is content with 4 V). Up to 2 A. The slower the finer: **8 seconds or more** from one end to the other |
| one gate | or two that hang on the same lever. The box sets only one |

![What goes where](drawings/kilos.en.svg)

| Wire | Plug of the board |
|---|---|
| sensor for the turns: brown, black, blue | INPUTS: 12V OUT, PULSES, GND |
| motor driver: PWM | METERING, SHAFT. Join a resistor of 10 kilohm between PWM and GND at the driver: then the motor stands still, too, when this wire is off |
| motor driver: GND, and DIR too | METERING, GND. If the shaft turns the wrong way, swap the two wires of the motor |
| sensor of the gate: the two ends, and the middle | METERING: +5V and GND, and GATE |
| motor of the gate | VALVES, the two numbers that stand on the keys − and + of page 5 |

**Before the box gets power for the first time look whether SHAFT and +5V are not swapped**, and keep your hands away from the shaft: with PWM at +5V
it turns at once, and nothing but the fuse stops it.

The lamp beside PULSES blinks with every tooth. When the program of the board hangs, the motor of the shaft stops by itself, like the valves.

## How to set it

1. **Page 4, "The dose".** Who holds the dose: *Box: by a metering shaft*, or *Box: by a gate*. Then what stands below it:
   - *Impulses in one turn of the shaft*: the teeth. *Fewest* and *most turns*: what the motor can do evenly, and what the shaft bears.
   - *Motor of the gate, end to end*: the seconds that it takes. *The gate also shuts it off*: yes, if nothing else holds the fertiliser back.
   - *When a section is shut*: *it goes on the same* if the others then give as much as before, like on a drill where a part of the shaft
     stands still. *It gives less* if one metering feeds all of them.

   Then the tick.
2. **Only with a gate: where its ends are.** On page 5, keep − pressed until the gate is shut, then look at page 4 what *the sensor now* gives, and
   type that in for *shut*. The same with + for *wide open*. Both have to be between 0.1 and 4.9 V, and 0.3 V apart. If + shuts the gate, swap the two wires of its motor.
3. **Page 6, "Weighing".** Standing, **with the power take-off and the discs switched off**. Put a bucket under all of it and touch the arrow. The shaft turns 20 times,
   or the gate opens for some seconds, and it stops by itself. Weigh, and type in what fell into the bucket. That is all: the box works out
   the rest. With a gate weigh a second time with another opening, and it knows how the fertiliser flows between the two.
4. **The kilograms for a hectare** stand on the first page under the sections, in the frame beside the target. They can be changed while working.

Beside them stand the kilograms that come out now, and the turns of the shaft or how far the gate is open. The strip under them is for the speed:
beside the tortoise stands the slowest speed, and beside the hare the fastest, at which the machine can give that much.

**Weigh again for every other seed or fertiliser**, and when the fertiliser has become damp.

## What it says

| | |
|---|---|
| It has not been weighed yet how much it gives | page 6. Before that it does not start |
| The metering shaft does not turn, or its sensor does not feel it | it has stopped and shut everything, so that the map shows what was not sown. Is the shaft stuck, the fuse blown, the sensor too far from the teeth (1 to 3 mm)? Start again when it is well |
| The metering shaft does not get to its speed | drive slower. If that was not fast: is something stuck, or the battery weak? |
| Too fast for this dose: drive slower | the shaft or the gate is at its most |
| Too slow for this dose: drive faster | the shaft would have to turn more slowly than it can. It holds the slowest, and that is more than you wanted |
| The sensor of the gate does not answer | a wire is off, or two touch each other, or what was typed in for *shut* and *wide open* is not right. The gate stays where it is. One that also shuts is shut when you stop |
| The gate does not get where it should | it is stuck, or its motor has no power |
| The gate goes the wrong way | swap the two wires of its motor |

## Good to know

- **The box goes by the shaft or the gate. It does not see an empty hopper or a bridge in it**, nor a clogged pipe. Look into it, and compare from
  time to time: what is gone from the hopper, and the hectares that the map shows.
- With a gate the amount depends on how the fertiliser flows, so it is never as exact as with a shaft.
- How far and how evenly a disc spreader throws is not the box's work: for that there is the table of its maker.
- One amount for the whole field. It takes none from a map.
