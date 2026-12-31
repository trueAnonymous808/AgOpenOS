"""Whether the program and the board mean the same wires: python check.py"""
import pathlib
import re

import design

HERE = pathlib.Path(__file__).resolve().parent
high, low, ask = [0] * 16, [0] * 16, [0] * 8
for (cell, wire), (chip, output) in design.BITS.items():
    bit, (a, b) = chip * 8 + output, design.numbers(cell)
    if wire == "DE":
        ask[cell] = bit
    else:
        (high if wire[0] == "I" else low)[(a if wire[1] == "A" else b) - 1] = bit
text = (HERE.parent / "src/switches.cpp").read_text("utf-8")
table = re.search(r"Switches::WIRES = \{(.*?)\};", text, re.S)[1]
said = [[int(n) for n in row.split(",")] for row in re.findall(r"\{([^{}]+)\}", table)]
assert said == [high, low, ask], ("switches.cpp has to say", high, low, ask)

# The pins of the processor: what own.cpp and board.cpp call them, and what is joined to them
program = (HERE.parent / "firmware/main/own.cpp").read_text("utf-8") + (HERE.parent / "firmware/main/board.cpp").read_text("utf-8")
pins = {name: int(n) for name, n in re.findall(r"\b([A-Z_]+) = GPIO_NUM_(\d+)", program)}
wires = {"LATCH": "LATCH", "DATA": "DATA", "CLOCK": "CLOCK", "BACK": "BACK", "ALIVE": "ALIVE", "ENABLE": "ENABLE", "SEL": "SEL", "EIGHT": "EIGHT",
         "STATUS": "STATUS", "ONE_MORE": "NUMBER1", "TWO_MORE": "NUMBER2", "MUCH": "AMPS", "LITTLE": "AMPS", "LOWERED": "IN1"}
for name, net in wires.items():
    assert design.CPU[f"IO{pins[name]}"] == net, (name, pins[name], net)
for name in ("SCL", "SDA"):
    assert f"IO{pins[name]}" not in design.CPU, name
can = re.search(r"TWAI_GENERAL_CONFIG_DEFAULT\(GPIO_NUM_(\d+), GPIO_NUM_(\d+)", program)
assert (design.CPU["IO" + can[1]], design.CPU["IO" + can[2]]) == ("CANTX", "CANRX")
print("The program and the board mean the same wires")
