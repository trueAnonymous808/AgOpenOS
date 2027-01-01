"""Whether the program and the board mean the same wires: python check.py"""
import pathlib
import re

import design

HERE = pathlib.Path(__file__).resolve().parent
high, low, ask, second = [0] * 16, [0] * 16, [0] * 8, 0
for (cell, wire), (chip, output) in design.BITS.items():
    bit, (a, b) = chip * 8 + output, design.numbers(cell)
    switch = next(p.nets for p in design.parts if p.ref == f"U{11 + cell}")
    assert (switch["2"], switch["6"], switch["12"], switch["8"]) == (f"CON{a}", f"CON{b}", f"OUT{a}", f"OUT{b}"), cell
    second |= 1 << (b - 1)  # the pins 6 and 8 belong to the channel that a high level on pin 5 asks
    if wire == "DE":
        ask[cell] = bit
    else:
        (high if wire[0] == "I" else low)[(a if wire[1] == "A" else b) - 1] = bit
text = (HERE.parent / "src/switches.cpp").read_text("utf-8")
table = re.search(r"Switches::WIRES = \{(.*?)\};", text, re.S)[1]
said = [[int(n) for n in row.split(",")] for row in re.findall(r"\{([^{}]+)\}", table)]
assert said == [high, low, ask], ("switches.cpp has to say", high, low, ask)
assert int(re.search(r"0x([0-9A-F]+)", table)[1], 16) == second, ("switches.cpp has to say", hex(second))

# The pins of the processor: what own.cpp and board.cpp call them, and what is joined to them
program = (HERE.parent / "firmware/main/own.cpp").read_text("utf-8") + (HERE.parent / "firmware/main/board.cpp").read_text("utf-8")
pins = {name: int(n) for name, n in re.findall(r"\b([A-Z_]+) = GPIO_NUM_(\d+)", program)}
wires = {"LATCH": "LATCH", "DATA": "DATA", "CLOCK": "CLOCK", "BACK": "BACK", "ALIVE": "ALIVE", "ENABLE": "ENABLE", "SEL": "SEL", "EIGHT": "EIGHT",
         "STATUS": "STATUS", "ONE_MORE": "NUMBER1", "TWO_MORE": "NUMBER2", "MUCH": "AMPS", "LITTLE": "AMPS", "LOWERED": "IN1", "PRESSURE": "BAR", "PULSES": "IN2",
         "SHAFT": "SHAFT_IN", "GATE": "GATE_IN", "GATE_FED": "FED_IN"}
for name, net in wires.items():
    assert design.CPU[f"IO{pins[name]}"] == net, (name, pins[name], net)
for name in ("SCL", "SDA"):
    assert f"IO{pins[name]}" not in design.CPU, name
can = re.search(r"TWAI_GENERAL_CONFIG_DEFAULT\(GPIO_NUM_(\d+), GPIO_NUM_(\d+)", program)
assert (design.CPU["IO" + can[1]], design.CPU["IO" + can[2]]) == ("CANTX", "CANRX")
net = re.search(r"network::Chip network\(\) const override \{ return \{ (.*?) \}", program)[1].split(", ")
assert [design.CPU["IO" + n] for n in net] == ["NET_MOSI", "NET_MISO", "NET_CLOCK", "NET_CS", "NET_INT", "NET_RESET"], net
assert float(re.search(r"SHUNT_OHM = (\d+)", program)[1]) == float(design.KINDS[next(p.kind for p in design.parts if p.ref == "R49")][0].split()[0])
halves = {p.ref: p for p in design.parts if p.ref in ("R72", "R73", "R74", "R75")}  # own.cpp takes both for halves
assert len({p.kind for p in halves.values()}) == 1 and [p.nets["2"] for p in halves.values()] == ["GATE", "GND", "SENSOR5V", "GND"]
print("The program and the board mean the same wires")
