#!/usr/bin/env python3
"""Writes the tables of docs/slow-wires.md: the list from wires.py, the results from docs/evidence/slow-wires.jsonl.

    python3 test/slow/page.py          writes the page
    python3 test/slow/page.py --check  fails if the page is stale"""
import json
import re
import sys

import bench
import wires

PAGE, DATA = bench.ROOT / 'docs/slow-wires.md', bench.ROOT / 'docs/evidence/slow-wires.jsonl'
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
    for r in skipped:
        lines.append(f"\n`{r['module']}.{r['test']}` without any delay: {str(at(r, 'all', '0'))[:160]}")
    return lines


def main():
    text = old = PAGE.read_text()
    rows = [json.loads(x) for x in DATA.read_text().splitlines()] if DATA.exists() else []
    for name, lines in ('limits', limits()), ('list', programs()), ('results', results(rows) if rows else ['Not run yet.']):
        text = re.sub(rf'(<!-- {name}: begin -->\n).*?(<!-- {name}: end -->)', lambda m: m[1] + '\n'.join(lines) + '\n' + m[2], text, flags=re.S)
    if '--check' in sys.argv:
        sys.exit('docs/slow-wires.md is stale: run test/slow/page.py' if text != old else 0)
    PAGE.write_text(text)


if __name__ == '__main__':
    main()
