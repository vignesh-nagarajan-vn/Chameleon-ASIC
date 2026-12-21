"""Check the JS chip's TX pad against the Python model at every clock."""
import json
import subprocess

from chameleon import asm, model, sim
from firmware import SOURCE, HZ

program, = asm.assemble_file(SOURCE)
cases = [
    {"bytes": [0x55, 0xA3], "pin": 4, "baud": 1_000_000},
    {"bytes": [0, 255], "pin": 0, "baud": 500_000},
    {"bytes": [0x4B], "pin": 5, "baud": 115_200},
]
for case in cases:
    js = json.loads(subprocess.check_output(
        ["node", "playground/trace.mjs", json.dumps(case)], text=True))
    div = round(HZ / (8 * case["baud"]) * 256)
    m = model.Model()
    pin = case["pin"]
    m.load_program(0, program, start=True, div=div, pull_bits=8,
                   out_right=1, side_base=pin, out_base=pin)
    for byte in case["bytes"]:
        assert m.host_push(0, byte)
    # Model starts at slot zero. Align at the first driven high (set pindirs)
    # to remove only the SPI setup time. Keep all start, data and stop edges.
    n = round((2 + 10 * len(case["bytes"])) * div / 32)
    line = sim.run(m, n + 32).pin(0, pin)
    offset = line.index(1)
    actual = js["tx"][js["idle"]:js["idle"] + n]
    assert len(actual) == n
    for clock, (a, b) in enumerate(zip(actual, line[offset:offset + n])):
        assert a == b, (case, clock, a, b)
    print(f"PASS {case} · {n} matching pad clocks")
