#!/usr/bin/env python3
"""The tests of every program with a pull-up line, again with slow wires. Rules: docs/slow-wires.md.

    python3 test/slow/run.py OUT MODULE...       runs the modules and adds one line of JSON for each test to OUT
    python3 test/slow/run.py --noise OUT MODULE...   the same tests at the limit, with noise on the edges
    python3 test/slow/run.py --modules [--noise]     prints all modules, or those of the noise
    python3 test/slow/run.py --faults            the check of the model: it has to find FV-84 to FV-90, and pass after the fixes
    python3 test/slow/run.py --fixed             only the programs of today, for scripts/check.sh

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
    try:
        bench.run(module, tag, tests=[test], limit=limit, falls=falls)
    except SystemExit as e:                                             # the simulator died: say where, and stop
        print('::error::' + ' '.join((bench.WORK / f'{tag}.log').read_text()[-600:].split()))
        raise e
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


# With noise: name, sigma in thousandths of the supply, filter in clocks, seeds
NOISE = [('no noise, filter', 0, 8, (1,)), ('1 %, no filter', 10, 0, (1, 2, 3)), ('1 %, filter', 10, 8, (1, 2, 3)), ('3 %, filter', 30, 8, (1, 2, 3))]


def quiet(module):
    """The breakpoints have docs/bad-wires.md, and the test of the CAN node sets the filter itself."""
    return len(wires.MODULES[module]['wires']) == 4 or module == 'test_indep_can_chip'


def noisy(module, test, limit=1500):
    """All lines late at the limit, with noise."""
    row, tag = json.loads(ROWS[module, test]), f'{module}.{test}'
    lines = [(*wires.MODULES[module]['wires'][n], row['clocks'], row['clocks']) for n in row['wires']]
    out = {'module': module, 'test': test, 'clocks': row['clocks'], 'runs': {}}
    for name, noise, filter_clocks, seeds in NOISE:
        for seed in seeds:
            try:
                got = bench.run(module, tag, lines=lines, tests=[test], limit=limit, noise=noise, seed=seed, filter_clocks=filter_clocks)
            except SystemExit as e:
                got = {test: f'no result: {e}'}
            why = got.get(test, got.get('', 'no result'))
            out['runs'].setdefault(name, []).append(why)
            print(module, test, name, seed, why[:90] or 'ok', flush=True)
    return out


DATA = bench.ROOT / 'docs/evidence/slow-wires.jsonl'
ROWS = {(r['module'], r['test']): line for line in (DATA.read_text().splitlines() if DATA.exists() else []) for r in [json.loads(line)]
        if r['runs']['all'].get('1') == ''}                             # those that pass at the limit without noise


# The faults that slow wires showed: the number, the program, the commit that still has the fault, a test that
# notices it with this line late up to the limit, and the lines (None is all of them).
FAULTS = [
    ('FV-84', 'i2c_target/i2c_target.cham', '4d8d53b0^', 'test_i2c_target_chip', 'chip_i2c_target_register_read', 'SDA'),
    ('FV-85', 'i2c_break/i2c_break.cham', '4ace4840', 'test_i2c_break_chip', 'chip_i2c_break_random', 'SDA to the controller'),
    ('FV-86', 'lin/lin_node.cham', '4ace4840', 'test_cross_lin_chip', 'cross_lin_commander_next_header', None),
    ('FV-87', 'cec/cec_rx.cham', '4ace4840', 'test_cec_chip', 'chip_cec_follower', None),
    ('FV-88', 'am230x/am230x_sensor.cham', '4ace4840', 'test_am230x_chip', 'chip_am230x_sensor', None),
    ('FV-89', 'ps2/ps2_device.cham', '4ace4840', 'test_indep_ps2_chip', 'chip_indep_ps2_clock', None),
    ('FV-90', 'sle44xx/sle44xx_reader.cham', '4ace4840', 'test_sle44xx_chip', 'chip_sle44xx_session', None)]
LIMIT = {'FV-84': 60, 'FV-85': 26}      # of a line alone; the others are at the limit of their test


def late(fault):
    number, _, _, module, test, line = fault
    if line:
        return [(*wires.MODULES[module]['wires'][line], *[LIMIT[number]] * 2)]
    row = next(json.loads(x) for x in DATA.read_text().splitlines() if f'"{test}"' in x)
    return [(*w, row['clocks'], row['clocks']) for w in wires.MODULES[module]['wires'].values()]


def fixed():
    """The programs of today pass the seven tests that found a fault."""
    def one(fault):
        why = bench.run(fault[3], 'fixed_' + fault[0], lines=late(fault), tests=[fault[4]])[fault[4]]
        print(fault[0], fault[4], why or 'ok', flush=True)
        return why != ''
    sys.exit(sum([one(FAULTS[0])] + list(ThreadPoolExecutor(2).map(one, FAULTS[1:]))))


def faults():
    """The check of the model: each program as it was before its fix passes on fast wires and fails on slow ones,
    and the one of today passes on both. The programs are replaced for a while, so nothing else may run here."""
    def one(fault):
        number, path, commit, module, test, _ = fault
        path, seen = 'programs/' + path, []
        now = (bench.ROOT / path).read_text()
        old = subprocess.run(['git', 'show', commit + ':' + path], cwd=bench.ROOT, capture_output=True, text=True, check=True).stdout
        try:
            for text in old, now:
                (bench.ROOT / path).write_text(text)
                for lines in [(*w[:2], 0, 0) for w in late(fault)], late(fault):
                    seen.append(bench.run(module, 'faults_' + number, lines=lines, tests=[test])[test])
                    print(number, 'before' if text is old else 'after', f'{lines[0][2]} clocks late:', (seen[-1] or 'ok')[:150], flush=True)
        finally:
            (bench.ROOT / path).write_text(now)
        return [s == '' for s in seen] == [True, False, True, True]
    good = [one(FAULTS[0])] + list(ThreadPoolExecutor(4).map(one, FAULTS[1:]))      # the first one builds the simulation
    bad = [f[0] for f, ok in zip(FAULTS, good) if not ok]
    sys.exit('not as expected: ' + ', '.join(bad) if bad else 0)


def main():
    if sys.argv[1] == '--modules':
        print(json.dumps(sorted(m for m in wires.MODULES if '--noise' not in sys.argv or not quiet(m) and any(k[0] == m for k in ROWS))))
        return
    if sys.argv[1] == '--faults':
        faults()
    if sys.argv[1] == '--fixed':
        fixed()
    work = noisy if sys.argv[1] == '--noise' else one
    if work is noisy:
        del sys.argv[1]
    jobs = [(m, t) for m, _, only in (a.partition('.') for a in sys.argv[2:]) for t in tests_of(m) if only in ('', t) and (work is one or (m, t) in ROWS)]
    lost = []

    def safe(job):
        """A simulator that died takes only its own test with it. The job is still red, and page.py names the test."""
        try:
            return work(*job)
        except (SystemExit, Exception) as e:
            lost.append(f'{job}: {type(e).__name__} {e}')
            print(f'::error::{lost[-1]}', flush=True)
    first = jobs[:1]                                                    # it builds the simulation
    with open(sys.argv[1], 'a') as out, ThreadPoolExecutor(4) as pool:
        for part in first, jobs[1:]:
            for row in pool.map(safe, part):
                if row is None:
                    continue
                out.write(json.dumps(row) + '\n')
                out.flush()
    sys.exit(len(lost) > 0)


if __name__ == '__main__':
    main()
