#!/usr/bin/env python3
"""The tests of every program with a pull-up line, again with slow wires. Rules: docs/slow-wires.md.

    python3 test/slow/run.py OUT MODULE...       runs the modules and adds one line of JSON for each test to OUT
    python3 test/slow/run.py --modules           prints all modules
    python3 test/slow/run.py --faults            the check of the model: it has to find FV-84, and pass after the fix

Each test runs alone, with this many of its limit of wires.py:

    all     every line, late for the chip and for the test, at 0, 1/4, 1/2 and 1, then 1.5, 2, 3, 4, 6 and 8 until
            it fails twice
    <name>  only this line, at 1/4, 1/2 and 1 (if the test has more than one)
    chip    all lines, late only for the chip, at 1
    test    all lines, late only for the test, at 1

A run is good if the test passes. The reason of a bad one is kept as the test gives it."""
import json
import re
import statistics
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import bench
import wires

CLOCK = 60.0                                                            # MHz
LOW, HIGH = (0.25, 0.5, 1), (1.5, 2, 3, 4, 6, 8)


def tests_of(module):
    """The names of the tests that run, in the order of the file."""
    text = (bench.ROOT / 'test' / f'{module}.py').read_text()
    return re.findall(r'^@cocotb\.test[^\n]*\n(?:@[^\n]*\n)*async def (\w+)\(', text, re.M)


def rate(file, line):
    """The middle one of the rates of a clock line, from its falling edges."""
    at = [int(b) for a, b in (r.split() for r in Path(file).read_text().splitlines()) if int(a) == line]
    gaps = [b - a for a, b in zip(at, at[1:])]
    return CLOCK * 1e6 / statistics.median(gaps) if gaps else 0


def one(module, test, limit=1500):
    todo, tag = wires.MODULES[module], f'{module}.{test}'
    todo = dict(todo, **dict(zip(('limit', 'scale'), todo.get('tests', {}).get(test, ()))))
    names, runs = list(todo['wires']), {}
    row = {'module': module, 'test': test, 'scale': todo['scale'], 'wires': names, 'runs': runs}

    def run(kind, part, which, into=(1, 1)):
        clocks = round(late * CLOCK / todo['scale'] * part) if part else 0
        lines = [(*todo['wires'][n], clocks * into[0], clocks * into[1]) for n in which]
        try:
            got = bench.run(module, tag, lines=lines if part else None, tests=[test], limit=limit)
        except SystemExit as e:
            got = {test: f'no result: {e}'}
        why = got.get(test, got.get('', 'no result'))
        runs.setdefault(kind, {})[str(part)] = why
        print(module, test, kind, part, f'{clocks} clocks', why[:90] or 'ok', flush=True)
        return not why

    late, falls = 0, bench.WORK / f'{tag}.falls'
    bench.run(module, tag, tests=[test], limit=limit, falls=falls)
    if todo['limit'] == 'I2C':
        row['rate'] = round(rate(falls, todo['wires'][names[0]][0][0]))
        todo['limit'] = wires.i2c_limit(row['rate'])
    falls.unlink()
    late, _ = wires.LATE[todo['limit']]
    row.update(limit=todo['limit'], late_us=round(late, 4), clocks=round(late * CLOCK / todo['scale']))
    if run('all', 0, names):
        for part in LOW:
            run('all', part, names)
        bad = 0
        for part in HIGH:
            bad += not run('all', part, names)
            if bad == 2:
                break
        for name in names if len(names) > 1 else ():
            for part in LOW:
                run(name, part, [name])
        run('chip', 1, names, (1, 0))
        run('test', 1, names, (0, 1))
    return row


def faults():
    """`i2c_target` before the fix of FV-84 has to fail with a slow SDA, and the one of today has to pass."""
    module, test, path = 'test_i2c_target_chip', 'chip_i2c_target_register_read', 'programs/i2c_target/i2c_target.cham'
    now, seen = (bench.ROOT / path).read_text(), []
    old = subprocess.run(['git', 'show', '4d8d53b0^:' + path], cwd=bench.ROOT, capture_output=True, text=True, check=True).stdout
    try:
        for text in old, now:
            (bench.ROOT / path).write_text(text)
            for late in 0, 60:
                seen.append(bench.run(module, 'faults', lines=[([1], [9], late, late)], tests=[test])[test])
                print('before' if text is old else 'after', f'SDA {late} clocks late:', seen[-1] or 'ok', flush=True)
    finally:
        (bench.ROOT / path).write_text(now)
    sys.exit(0 if [not s for s in seen] == [True, False, True, True] else 'the model does not find FV-84')


def main():
    if sys.argv[1] == '--modules':
        print(json.dumps(sorted(wires.MODULES)))
        return
    if sys.argv[1] == '--faults':
        faults()
    jobs = [(m, t) for m in sys.argv[2:] for t in tests_of(m)]
    first = jobs[:1]                                                    # it builds the simulation
    with open(sys.argv[1], 'a') as out, ThreadPoolExecutor(4) as pool:
        for part in first, jobs[1:]:
            for row in pool.map(lambda j: one(*j), part):
                out.write(json.dumps(row) + '\n')
                out.flush()


if __name__ == '__main__':
    main()
