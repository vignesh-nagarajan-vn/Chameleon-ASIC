#!/usr/bin/env python3
"""Which lines of the chip are shared? Taken from the pins, in every chip test there is.

    python3 test/slow/watch.py OUT MODULE...     runs the modules and adds one line of JSON for each to OUT
    python3 test/slow/watch.py --modules K N     prints part K of N of all modules

A line is a driver and an input of the chip: while the driver pulls, the input is low, and it is high at some other
time. `alone` says that somebody else pulled it low too, so the line is shared. `drives` says that the chip also
drove it high, so it does not only have a pull-up. Many of these are only a loop from an output to an input. Which
ones are lines with a pull-up is decided by hand in docs/slow-wires.md, with the reason for each."""
import json
import sys
from pathlib import Path

import bench

sys.path.insert(0, str(bench.ROOT / 'scripts'))
import chip_modules  # noqa: E402

PORT = ['uo'] * 8 + ['uio'] * 8 + ['uo'] * 8


def modules():
    text = (bench.ROOT / 'test/Makefile').read_text()
    return sorted({*chip_modules.base(text), *chip_modules.blind(text), *chip_modules.draw(text), *chip_modules.cross()})


def main():
    if sys.argv[1] == '--modules':
        k, n = map(int, sys.argv[2:4])
        print(' '.join(modules()[k::n]))
        return
    for module in sys.argv[2:]:
        seen = bench.WORK / f'{module}.watch'
        tests = bench.run(module, f'watch_{module}', watch=seen)
        lines = {}
        for row in seen.read_text().splitlines() if seen.exists() else []:
            driver, pin, _, pulls, _, alone, _, drives = row.split()
            driver, pin = int(driver), int(pin)
            key = f"{PORT[driver]}{driver % 8}{'=1' if driver > 15 else ''} {'uio' if pin > 7 else 'ui'}{pin % 8}"
            old = lines.get(key, [0, 0, 0])
            lines[key] = [old[0] + int(pulls), old[1] | int(alone), old[2] + int(drives)]
        with open(sys.argv[1], 'a') as out:
            out.write(json.dumps({'module': module, 'tests': tests, 'lines': lines}) + '\n')
        print(module, sum(not v for v in tests.values()), 'of', len(tests), lines, flush=True)


if __name__ == '__main__':
    main()
