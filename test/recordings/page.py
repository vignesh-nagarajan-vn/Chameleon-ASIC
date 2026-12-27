#!/usr/bin/env python3
"""Writes the table of docs/recordings.md from test/recordings/results.json.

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
    """(recordings, those where the chip and sigrok agree in every message)."""
    with open(os.path.join(HERE, 'results.json')) as f:
        results = json.load(f)
    rows = [r for found in results.values() for n, r in found.items() if n + '#straight' not in found]
    return len(rows), sum(r[1] == r[2] == r[3] for r in rows)


def table():
    with open(os.path.join(HERE, 'results.json')) as f:
        results = json.load(f)
    rows = ['| Program | Recorded from | Recordings | Length | Messages in sigrok | The same from the chip |',
            '|---|---|---|---|---|---|']
    total = [0, 0, 0, 0]
    for protocol, what in devices().items():
        # The J1850 recording counts once, repaired (see the page).
        found = [r for n, r in results.get(protocol, {}).items()
                 if n + '#straight' not in results[protocol]]
        sums = [len(found)] + [sum(r[k] for r in found) for k in (0, 2, 1)]
        total = [a + b for a, b in zip(total, sums)]
        folder = protocol if protocol != 'uart' else 'uart_rx'
        rows.append(f'| [{protocol}](../programs/{folder}/README.md) | {what} | {sums[0]} | '
                    f'{span(sums[1])} | {sums[2]:,} | {sums[3]:,} |')
    rows.append(f'| **{len(devices())} programs** | | **{total[0]}** | **{span(total[1])}** | '
                f'**{total[2]:,}** | **{total[3]:,}** |')
    rows += ['', '**In %d of %d recordings the two lists are the same, message for message.**' % counts()[::-1]]
    return '\n'.join(rows)


def main():
    with open(PAGE, encoding='utf-8') as f:
        old = f.read()
    new = re.sub(r'(<!-- table -->\n).*?(\n<!-- end -->)',
                 lambda m: m[1] + table() + m[2], old, flags=re.S)
    if '--check' in sys.argv:
        if new != old:
            sys.exit('docs/recordings.md is stale: run python3 test/recordings/page.py')
        return
    with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)


if __name__ == '__main__':
    main()
