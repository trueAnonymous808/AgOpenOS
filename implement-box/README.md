# The implement box

One program that makes an ISOBUS implement of a plain one: a sprayer, a spreader, a seeder, a slurry tanker. It switches the valves
of up to 8 sections and has its own pages on the terminal in the cab, where all of it is set up. It works with AgOpenWeb and with any
other terminal and task controller of the standard.

**It is an experiment.** It has been tried in a virtual machine only: not on a board, not on a factory terminal, not on an implement.

- `src/` the box itself, the same everywhere: what it is on the bus, its pages, its settings, its valves
- `pages/` its pages, in 32 languages
- `src/main_linux.cpp` it on Linux, with files in place of relays: for the trials
- `firmware/` it on the board Waveshare ESP32-S3-ETH-8DI-8RO-**C** (the one with a CAN bus), built with ESP-IDF 5.4. `board.cpp` drives the board;
  `imitated.cpp` takes its place in the trials, where the same firmware runs in an imitation of the processor

It shuts all valves by itself when the terminal, the bus or the relays do not answer, when somebody presses STOP or the button that
stops all implements, when the implement is lifted (if it has a switch for that), and whenever it begins. It never opens one before
somebody starts it on its page.

It stands on [AgIsoStack++](https://github.com/Open-Agriculture/AgIsoStack-plus-plus) and
[AgIsoImplementBase](https://github.com/gunicsba/AgIsoImplementBase), both MIT. The numbers of the board's pins come from
[AgIsoRelayBlock](https://github.com/gunicsba/AgIsoRelayBlock).
