#!/usr/bin/env python3
"""Writes the tables of docs/slow-wires.md: the list from wires.py, the results from docs/evidence/slow-wires.jsonl.

    python3 test/slow/page.py          writes the page
    python3 test/slow/page.py --check  fails if the page is stale, or if a test has no result or not all its runs
    python3 test/slow/page.py --fetch FILE  adds a run (a file of the branch slow-wires-data). A test that has a result keeps it
    python3 test/slow/page.py --fetch-fixed FILE   the same for a run after a fix, which goes into a table of its own
    python3 test/slow/page.py --fetch-noise FILE   the run with noise"""
import json
import re
import subprocess
import sys

import bench
import run
import wires

PAGE, DATA = bench.ROOT / 'docs/slow-wires.md', bench.ROOT / 'docs/evidence/slow-wires.jsonl'
FIXED, NOISY = DATA.with_name('slow-wires-fixed.jsonl'), DATA.with_name('slow-wires-noise.jsonl')
REPO = 'https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC'
# Written after the first run, with a repair. They are only in the table after the fixes.
LATER = {('test_cross_i2c_break_chip', 'cross_i2c_break_slow_data_line')}
# All tests of these ran again with the repaired programs
REPAIRED = [m for m in wires.MODULES if re.fullmatch('test_(cross_|indep_)?(i2c_break|lin|cec|am230x|ps2|sle44xx)_chip', m)]
PARTS = ['0', '0.25', '0.5', '1', '1.5', '2', '3', '4', '6', '8']


def pins(wire):
    name = lambda n: f'uio[{n - 8}]' if n > 7 else f'ui_in[{n}]'
    out = lambda n: f'uio[{n - 8}]' if n > 7 else f'uo_out[{n}]'
    return ' and '.join(map(name, wire[0])) + ' read, ' + ' and '.join(map(out, wire[1])) + ' pull' + 's' * (len(wire[1]) == 1)


def limits():
    lines = ['| Line | Late by | From |', '|---|---:|---|']
    source = {
        'I2C 100 kHz': 'rise time 1000 ns from 30 to 70 % (UM10204, and SMBus)', 'I2C 400 kHz': 'rise time 300 ns, the same',
        'I2C 1 MHz': 'rise time 120 ns, the same', 'HDMI-CEC': 'rise time 250 us from 10 to 90 % (HDMI 1.3a, CEC electrical table)',
        'LIN': 'time constant of the bus 5 us (LIN 2.2A, line characteristics)',
        'SWIM': 'rise time under 100 ns (ST UM0470), taken as the whole delay',
        'DALI': 'rise time 25 us, as a patent quotes the standard'}
    for name, (late, real) in wires.LATE.items():
        if name != 'DALI':
            lines.append(f"| {name} | {late:.3g} us | {source[name] if real else 'no limit found, so this is my choice'} |")
    return lines


def programs():
    lines = ['| Test module | Line | Pins | Limit | Faster than life |', '|---|---|---|---|---:|']
    for module, todo in wires.MODULES.items():
        for name, wire in todo['wires'].items():
            limit = 'I2C, by its rate' if todo['limit'] == 'I2C' else todo['limit']
            lines.append(f"| `{module[5:-5]}` | {name} | {pins(wire)} | {limit} | {todo['scale']} |")
    return lines


def breaks(runs):
    """(largest part from 1 on up to which every run passed, smallest that failed)"""
    good = '-'
    for part in PARTS[1:]:
        if part in runs:
            if runs[part]:
                return good, part
            good = part
    return good, ''


def missing(rows, modules=wires.MODULES, later=LATER):
    """What the rules ask for and the rows do not have. A crash or a job that ran out of time shows here."""
    have, bad = {(r['module'], r['test']): r for r in rows}, []
    for module in modules:
        todo = wires.MODULES[module]
        for test in run.tests_of(module):
            if (module, test) in later:
                continue
            r = have.pop((module, test), None)
            if r is None:
                bad.append(f'{module}.{test}: no result')
                continue
            runs = r['runs']
            want = {('all', '0')} if runs.get('all', {}).get('0') != '' else {
                *(('all', p) for p in PARTS[:4]), ('chip', '1'), ('test', '1'),
                *((n, p) for n in todo['wires'] for p in PARTS[1:4] if len(todo['wires']) > 1)}
            bad += [f'{module}.{test}: no run {k} {p}' for k, p in sorted(want) if p not in runs.get(k, {})]
            high = [runs['all'].get(p) for p in PARTS[4:]] if len(want) > 1 else []
            if high and None in high and sum(bool(x) for x in high) < 2:
                bad.append(f'{module}.{test}: the search for its end stopped early')
    return bad + [f'{m}.{t}: not on the list' for m, t in have]


def fetch(file, again, name):
    """Rows of the newest run, each with the number of that run. The first result of a test stays."""
    subprocess.run(['git', 'fetch', '-q', 'origin', 'slow-wires-data'], cwd=bench.ROOT, check=True)
    show = lambda name: subprocess.run(['git', 'show', 'FETCH_HEAD:' + name], cwd=bench.ROOT, check=True, capture_output=True, text=True).stdout
    number = show(name + '.txt').split()[1].rstrip(',')
    old = [json.loads(x) for x in file.read_text().splitlines()] if file.exists() else []
    have = {(r['module'], r['test']) for r in old if not again}
    new = [dict(json.loads(x), run=number) for x in show(name).splitlines()]
    new = [r for r in new if (r['module'], r['test']) not in have]
    gone = {(r['module'], r['test']) for r in new}
    rows = sorted([r for r in old if (r['module'], r['test']) not in gone] + new, key=lambda r: (list(wires.MODULES).index(r['module']), r['test']))
    file.write_text(''.join(json.dumps(r) + '\n' for r in rows))
    print(f'{len(new)} results of run {number}')


def results(rows):
    ok = lambda why: 'ok' if why == '' else '**fails**' if why is not None else ''
    at = lambda r, kind, part='1': r['runs'].get(kind, {}).get(part)
    tests = [r for r in rows if at(r, 'all', '0') == '']
    skipped = [r for r in rows if at(r, 'all', '0') != '']
    good = [r for r in tests if not any(why for kind, runs in r['runs'].items() for part, why in runs.items() if float(part) <= 1)]
    lines = [f'**{len(good)} of {len(tests)} tests pass every run up to the limit.** {len(tests) - len(good)} fail in at least one of them.'
             + (f' {len(skipped)} more do not run or do not pass without any delay, and count as neither.' if skipped else ''), '',
             '| Test | Rate or speed | Late at the limit | 1/4 | 1/2 | limit | one line alone, at the limit | late for the chip only | for the test only | passes up to | first fails at |',
             '|---|---|---:|---|---|---|---|---|---|---|---|']
    for r in tests:
        rate = f"{r['rate'] / 1000:.0f} kHz" if 'rate' in r else f"{r['scale']} times life"
        single = ', '.join(f'{n} {ok(at(r, n))}' for n in r['wires'] if n in r['runs'])
        low, high = breaks(r['runs']['all'])
        lines.append(f"| `{r['test']}` | {rate} | {r['late_us']:.3g} us, {r['clocks']} clocks | {ok(at(r, 'all', '0.25'))} | {ok(at(r, 'all', '0.5'))} | {ok(at(r, 'all'))} | {single} | {ok(at(r, 'chip'))} | {ok(at(r, 'test'))} | {low} | {high or 'not up to 8'} |")
    where = sorted({r['run'] for r in rows})
    lines += ['', 'From ' + ', '.join(f"run [{n}]({REPO}/actions/runs/{n}) ({sum(r['run'] == n for r in rows)} tests)" for n in where) + '.']
    for r in skipped:
        lines.append(f"\n`{r['module']}.{r['test']}` without any delay: {str(at(r, 'all', '0'))[:160]}")
    return lines


def noise(rows):
    names = [n for n, *_ in run.NOISE]
    want = {k for k in run.ROWS if not run.quiet(k[0])}
    have = {(r['module'], r['test']) for r in rows}
    if want != have or any(len(r['runs'].get(n, [])) != len(seeds) for r in rows for n, _, _, seeds in run.NOISE):
        sys.exit(f'noise: {sorted(want ^ have)[:5]} have no result or are too many, or a row is not complete')
    good = {n: sum(not any(r['runs'][n]) for r in rows) for n in names}
    title = {'no noise, filter': 'no noise, filter of 8 clocks', '1 %, filter': '1 %, filter of 8', '3 %, filter': '3 %, filter of 8'}
    lines = [f'Of {len(rows)} tests pass: ' + ', '.join(f'{good[n]} with {title.get(n, n)}' for n in names) + '.', '',
             '| Test | Late | ' + ' | '.join(title.get(n, n) for n in names) + ' |', '|---|---:' + '|---' * len(names) + '|']
    for r in rows:
        cells = [f"{'**' if any(r['runs'][n]) else ''}{sum(not x for x in r['runs'][n])} of {len(r['runs'][n])}{'**' if any(r['runs'][n]) else ''}" for n in names]
        lines.append(f"| `{r['test']}` | {r['clocks']} clocks | " + ' | '.join(cells) + ' |')
    runs = sorted({r['run'] for r in rows})
    return lines + ['', 'From ' + ', '.join(f'run [{n}]({REPO}/actions/runs/{n})' for n in runs) + '.']


def main():
    for flag, file, again in ('--fetch', DATA, False), ('--fetch-fixed', FIXED, True), ('--fetch-noise', NOISY, True):
        if flag in sys.argv:
            fetch(file, again, sys.argv[sys.argv.index(flag) + 1])
    text = old = PAGE.read_text()
    load = lambda f: [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
    rows, fixed = load(DATA), load(FIXED)
    lost = missing(rows) if rows else []
    if fixed:
        lost += ['after the fixes: ' + x for x in missing(fixed, REPAIRED, ())]
    if lost and '--check' in sys.argv:
        sys.exit('\n'.join(lost))
    for name, lines in ('limits', limits()), ('list', programs()), ('results', results(rows) + ([f'\n**{len(lost)} results are still missing:**', '', *(f'- `{x}`' for x in lost)] if lost else []) if rows else ['Not run yet.']), ('fixed', results(fixed) if fixed else ['Nothing yet.']), ('noise', noise(load(NOISY)) if NOISY.exists() else ['Not run yet.']):
        text = re.sub(rf'(<!-- {name}: begin -->\n).*?(<!-- {name}: end -->)', lambda m: m[1] + '\n'.join(lines) + '\n' + m[2], text, flags=re.S)
    if '--check' in sys.argv:
        sys.exit('docs/slow-wires.md is stale: run test/slow/page.py' if text != old else 0)
    PAGE.write_text(text)


if __name__ == '__main__':
    main()
