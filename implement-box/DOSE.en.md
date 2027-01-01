# The box holds the litres for a hectare

For seed and fertiliser: [KILOS.en.md](KILOS.en.md).

For a sprayer with electric valves and a motorised regulating valve, but without a computer that holds the dose. You type in the litres
for a hectare, and the box turns the regulating valve: faster, and there is more pressure, slower, and there is less. How many sections
are open does not matter to it.

> **It is an experiment.** It held the dose on hundreds of made-up sprayers in a trial on a computer: about 4 % off on average, where a
> valve that nobody touches was 16 % off. It has not been on a real one yet. The first time use clean water, and watch the pressure gauge.

**If the sprayer has a computer of its own that holds the dose, leave that to it**, and let the box switch the sections only. Two that turn
the same valve fight each other.

## What it needs

| | Which | Where |
|---|---|---|
| our own board | the [one from here](board/README.md). The bought one has no input for the sensor, and its relays would wear out: the motor starts about 800 times an hour | |
| a pressure sensor | 4 to 20 mA, with two wires, 0 to 10 bar, works from 9 V on, for the liquids that you spray | behind the regulating valve, before the valves of the sections |
| a regulating valve | with a 12 V motor on two wires that turns the other way when they are swapped, and that stops by itself at its ends | as it is |

![What goes where](drawings/dose.en.svg)

| Wire | Plug of the board |
|---|---|
| the sensor, plus | INPUTS, 12V OUT |
| the sensor, minus | INPUTS, PRESSURE |
| the two wires of the motor | VALVES, the two numbers that stand on the keys − and + of page 5 |

If 12 V gets to PRESSURE by mistake, a small fuse on the board trips, and is well again when the wire is off.

## How to set it

1. **Page 4, "The dose".** Who holds the dose: *Box: liquid, by pressure*. The distance between two nozzles, and up to how many bar the sensor goes. The least
   and the most pressure stand in the table of the nozzle. Then the tick.
2. **Page 5, standing.** Keep + pressed until the motor stops at its end, then −, and count the seconds until the other end. That time goes
   onto page 4. If + brings less pressure, swap the two wires of the motor.
3. **What one nozzle gives.** With clean water, standing, the engine as at work: sections by hand, then start. Every nozzle sprays, and the
   first page shows the pressure. If that is far from what you work with, stop, and a moment of + or − on page 5. Then hold a jug under a few
   nozzles for a minute each. The litres, on average, and the bar that you read go onto page 4.

   The table of the nozzle does, too: a blue one (03) gives 1.18 litres a minute at 3 bar. But worn nozzles give more.
4. **The litres for a hectare** stand on the first page under the sections, in the frame beside the target. They can be changed while working.

Beside them, at the drop, stand the litres that the nozzles give now, and the pressure. The strip under them is for the speed: beside the
tortoise stands the slowest speed, and beside the hare the fastest, at which the nozzles can give that dose. As long as the strip is neither
empty nor full, it is right.

## What it says

| | |
|---|---|
| Too slow for this dose: drive faster | the nozzles would need less pressure than they can spray with. It holds the least, and that is more than you wanted |
| Too fast for this dose: drive slower | the same with the most, and that is less than you wanted |
| The pressure sensor does not answer | the wire is off, or broken. The valve stays where it is |
| The pressure is not reached | the pump is off or too slow, the filter is dirty, or the tank is empty. Or the hole of the pressure sensor is clogged: then the gauge moves, and the number on the page does not. The valve stays where it is until the pressure changes again |
| The regulating valve turns the wrong way | swap the two wires of its motor. A finger on + or − on page 5, and it tries again |

An example, for nozzles half a metre apart, blue (03), with 200 litres for a hectare: 6 km/h is 2.2 bar, 8 km/h is 3.8 bar. Between 1.5 and 5 bar you
can drive from 5 to 9 km/h.

## Good to know

- **It goes by the pressure, so it does not see a clogged nozzle.** Compare from time to time: what is gone from the tank, and the hectares
  that the map shows.
- **Liquid fertiliser is heavier than water**, and a nozzle gives less of it at the same pressure: about 12 % less when a litre weighs 1.28 kg.
  Type in that much less, or measure with it.
- While nothing is sprayed the valve stays where it is, so the pressure is right when the sections open again.
- One dose for the whole field. It takes none from a map.
