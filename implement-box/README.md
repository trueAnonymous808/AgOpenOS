# The implement box

One program that makes an ISOBUS implement of a plain one: a sprayer, a spreader, a seeder, a slurry tanker. It switches the valves
of up to 16 sections and has its own pages on the terminal in the cab, where all of it is set up. It works with AgOpenWeb and with any
other terminal and task controller of the standard.

There are two ways to one, with the same program. It finds out by itself what it runs on:

- **with a bought board** with 8 relays: [BUILD.en.md](BUILD.en.md), [BUILD.hu.md](BUILD.hu.md)
- **with a board of our own** with 16 outputs, which also notices torn wires and short circuits and fits a waterproof box with a clear
  lid: [board/](board/README.md)

With our own board it can hold the amount for a hectare, too:

- the litres of a sprayer, with a pressure sensor: [DOSE.en.md](DOSE.en.md), [DOSE.hu.md](DOSE.hu.md)
- the kilograms of seed or fertiliser, with a metering shaft or a gate: [KILOS.en.md](KILOS.en.md), [KILOS.hu.md](KILOS.hu.md)

And three ways from the tablet to it, an ISOBUS plug, a network cable or a CAN adapter: [CONNECT.en.md](CONNECT.en.md), [CONNECT.hu.md](CONNECT.hu.md)

**It is an experiment.** It has been tried in a virtual machine only: not on a board, not on a factory terminal, not on an implement.

## Three sizes of it

It is the same board and the same program every time. A larger box has more of them, side by side in one case or far apart, all on the
same ISOBUS cable. A small one becomes a larger one later: the first board finds the others by itself, and nothing else has to be set.

With the bought board (one of our own counts for two of these, or for one if it has 8 outputs):

| | Boards | Relays | Valves with one relay | Valves with a motor (two relays) |
|---|---|---|---|---|
| small | 1 | 8 | 8 sections | 4 sections |
| medium | 2 | 16 | 16 sections | 8 sections |
| large | 3 or 4 | 24 or 32 | 16 sections | 12 or 16 sections |

A main valve needs one relay more. The relays are counted on from board to board: with one relay for a valve, section 9 is the first
relay of the second board.

Which board it is a bridge says, between an input and DGND. It is read once, when the board begins:

| | Input 7 | Input 8 |
|---|---|---|
| first: the box itself, with the switch for "lowered" at its input 1 | open | open |
| second | bridge | open |
| third | open | bridge |
| fourth | bridge | bridge |

The first board tells the others ten times a second what to do (`src/panels.hpp`). One that hears nothing for half a second shuts its
valves by itself, those with motors too. An order that waited somewhere because the cable was out is not obeyed any more. When one
does not answer, or two have the same bridges, the box shuts everything and says so.

## What is where

- `src/` the box itself, the same everywhere: what it is on the bus, its pages, its settings, its valves
- `pages/` its pages, in 33 languages
- `src/crossing.cpp`, `src/guests.cpp` the way over a network cable: what is on the CAN cable goes to the tablet and back. If the network
  cable is out, the box hears nothing any more and shuts its valves like with a CAN cable that is out
- `src/main_linux.cpp` it on Linux, with files in place of relays: for the trials
- `src/dose.cpp` the litres for a hectare: what the motor of the regulating valve has to do. `tests/dose_tests.cpp` has the made-up sprayers
- `src/grains.cpp`, `src/shaft.cpp` the kilograms for a hectare: how fast the metering shaft has to turn, or how far the gate has to be open.
  `tests/grains_tests.cpp` has the made-up seeders and spreaders. `src/turning.cpp` turns a motor to and fro, for both
- `src/helper.cpp` what the second, third and fourth board of a box do
- `src/switches.cpp` the outputs of our own board: which transistor, and what its current says
- `drawings/` the wires to the bought board, and the ways to the tablet
- `firmware/` it on a board, built with ESP-IDF 5.4. `bought.cpp` drives the Waveshare ESP32-S3-ETH-8DI-8RO-**C** (the one with a CAN bus), `own.cpp`
  our own; `imitated.cpp` takes their place in the trials, where the same firmware runs in an imitation of the processor

It shuts all valves by itself when the terminal, the bus or the relays do not answer, when somebody presses STOP or the button that
stops all implements, when the implement is lifted (if it has a switch for that), and whenever it begins. It never opens one before
somebody starts it on its page.

It stands on [AgIsoStack++](https://github.com/Open-Agriculture/AgIsoStack-plus-plus) and
[AgIsoImplementBase](https://github.com/gunicsba/AgIsoImplementBase), both MIT. The numbers of the board's pins come from
[AgIsoRelayBlock](https://github.com/gunicsba/AgIsoRelayBlock). How frames of the CAN cable travel over the network is that of the gateway of
[SharpIsoTerm](https://github.com/chriskinal/SharpIsoTerm) (MIT).
