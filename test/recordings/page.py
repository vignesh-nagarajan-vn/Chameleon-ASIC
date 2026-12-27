#!/usr/bin/env python3
"""Writes the tables of docs/recordings.md from results.json and bent.json.

    python3 test/recordings/page.py            # writes it
    python3 test/recordings/page.py --check    # fails if it is stale

Needs the standard library only."""

import ast
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, '..', '..', 'docs', 'recordings.md')


def devices():
    """The third entry of each row of RUNS in run.py, without importing it: that
    needs sigrok and the simulator."""
    with open(os.path.join(HERE, 'run.py')) as f:
        tree = ast.parse(f.read())
    runs = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                and getattr(n.targets[0], 'id', '') == 'RUNS')
    return {k.value: v.elts[2].value for k, v in zip(runs.keys, runs.values)}


def span(ms):
    return f'{ms / 1000:.1f} s' if ms < 100_000 else f'{ms / 60_000:.0f} min'


def counts():
    """(recordings with a message in them, those where the chip has every message
    of sigrok, those where the two lists are the same)."""
    with open(os.path.join(HERE, 'results.json')) as f:
        results = json.load(f)
    rows = [r for found in results.values() for n, r in found.items() if not n.endswith('#straight')]
    rows = [r for r in rows if r[2]]                 # sigrok reads something in them
    return len(rows), sum(r[1] == r[2] for r in rows), sum(r[1] == r[2] == r[3] for r in rows)


def table():
    with open(os.path.join(HERE, 'results.json')) as f:
        results = json.load(f)
    rows = ['| Program | Recorded from | Recordings | Length | Messages in sigrok | The same from the chip |',
            '|---|---|---|---|---|---|']
    total = [0, 0, 0, 0]
    for protocol, what in devices().items():
        # The J1850 recording counts as it is. Its repaired copy (#straight) does not count.
        found = [r for n, r in results.get(protocol, {}).items() if not n.endswith('#straight')]
        sums = [len(found)] + [sum(r[k] for r in found) for k in (0, 2, 1)]
        total = [a + b for a, b in zip(total, sums)]
        folder = protocol if protocol != 'uart' else 'uart_rx'
        rows.append(f'| [{protocol}](../programs/{folder}/README.md) | {what} | {sums[0]} | '
                    f'{span(sums[1])} | {sums[2]:,} | {sums[3]:,} |')
    rows.append(f'| **{len(devices())} programs** | | **{total[0]}** | **{span(total[1])}** | '
                f'**{total[2]:,}** | **{total[3]:,}** |')
    count, whole, same = counts()
    rows += ['', f'**sigrok hears a message in {count} of the {total[0]}. In {whole} of these the chip hears every one that sigrok hears.** '
             f'In {same} the two lists are the same, and in the other {whole - same} the chip hears more.']
    return '\n'.join(rows)


def bent():
    """What is still read when the edges are moved (bent.py)."""
    with open(os.path.join(HERE, 'bent.json')) as f:
        saved = json.load(f)
    words = {'rate': lambda v: f'The sender is {abs(1 - v):.0%} {"fast" if v < 1 else "slow"}',
             'rise': lambda v: f'Every rising edge comes late by {v:g} of the shortest pulse',
             'fall': lambda v: f'Every falling edge comes late by {v:g}',
             'noise': lambda v: f'Every edge moves by up to {v:g}, at random',
             'first': lambda v: f'The first edge after a pause comes {"late" if v > 0 else "early"} by {abs(v):g}'}
    rows = ['| Change | Messages | Read by the chip | Read by sigrok | Programs that lose one |', '|---|---|---|---|---|']
    for change, programs in saved.items():
        kind, part = change.split(':')
        sums = [sum(r[k] for found in programs.values() for r in found.values()) for k in range(3)]
        lost = [p for p, found in programs.items() if any(r[1] < r[0] for r in found.values())]
        rows.append(f'| {words[kind](float(part))} | {sums[0]} | {sums[1]} | {sums[2]} | {", ".join(lost)} |')
    return '\n'.join(rows)


def main():
    with open(PAGE, encoding='utf-8') as f:
        old = f.read()
    new = re.sub(r'(<!-- table -->\n).*?(\n<!-- end -->)',
                 lambda m: m[1] + table() + m[2], old, flags=re.S)
    new = re.sub(r'(<!-- bent -->\n).*?(<!-- end of bent -->)',
                 lambda m: m[1] + bent() + '\n' + m[2], new, flags=re.S)
    if '--check' in sys.argv:
        if new != old:
            sys.exit('docs/recordings.md is stale: run python3 test/recordings/page.py')
        return
    with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)


if __name__ == '__main__':
    main()
