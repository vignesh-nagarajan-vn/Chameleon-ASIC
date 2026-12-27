#!/usr/bin/env python3
"""The recordings of 20 programs with edges that are a little off.

A receiver may read a recording and still be close to missing it. So this
changes the edges (BEND in capture.py) and counts what the chip and sigrok
still read of what the recording says when nothing is changed.

    python3 test/recordings/bent.py                  # prints, about 30 minutes
    python3 test/recordings/bent.py --save           # and writes bent.json
    python3 test/recordings/bent.py fall:0.2 ir_nec  # one change, one program

Setup as for run.py."""

import difflib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SAVED = os.path.join(HERE, 'bent.json')
# One wire, on which only the other side talks.
PROGRAMS = ['cec', 'usb_power_delivery', 'qi', 'can', 'sae_j1850_vpw', 'dmx512', 'dali', 'dsi',
            'em4100', 'miller', 'ir_nec', 'ir_rc5', 'ir_rc6', 'ir_sirc', 'am230x', 'ook_oregon',
            'uart', 'pjdl', 'rc_encode', 'flexray']
CHANGES = ['rate:0.98', 'rate:1.02', 'rise:0.15', 'fall:0.15', 'noise:0.1', 'first:0.2', 'first:-0.2']


def chosen():
    """The shortest recordings of each program that both read the same: one, or
    two if the second is shorter than 0.4 s."""
    with open(os.path.join(HERE, 'results.json')) as f:
        results = json.load(f)
    out = {}
    for p in PROGRAMS:
        good = sorted((r[2] < 3, r[0], n) for n, r in results[p].items() if r[2] and r[1] == r[2])
        out[p] = [n for few, ms, n in good[:2] if n == good[0][2] or ms < 400]
    return out


def play(change, names):
    """{(program, recording): (what the chip read, what sigrok read)}"""
    with tempfile.NamedTemporaryFile(suffix='.json') as f:
        env = dict(os.environ, RESULT=f.name, BEND=change)
        files = [n.split('#')[0] for p in names for n in names[p]]
        subprocess.run([sys.executable, os.path.join(HERE, 'run.py'), *names, *files], env=env,
                       stdout=subprocess.DEVNULL)
        rows = json.load(f)
    return {(p, n): (chip, sigrok) for p, n, _, chip, sigrok in rows if n in names[p]}


def same(a, b):
    return sum(m.size for m in difflib.SequenceMatcher(None, a, b, False).get_matching_blocks())


def main():
    words = [a for a in sys.argv[1:] if a[0] != '-']
    names = {p: n for p, n in chosen().items() if p in words or not set(words) & set(PROGRAMS)}
    true = play('', names)
    out = {}
    for change in [w for w in words if ':' in w] or CHANGES:
        now = play(change, names)
        for (p, n), (_, truth) in true.items():
            chip, sigrok = now.get((p, n), ([], []))
            row = [len(truth), same(chip, truth), same(sigrok, truth)]
            out.setdefault(change, {}).setdefault(p, {})[n] = row
            if row[1] < row[0]:
                print(f'{change:10s} {p:20s} {row[1]} of {row[0]}, sigrok {row[2]}  {n}', flush=True)
        rows = [r for x in out[change].values() for r in x.values()]
        print(f'{change:10s} all: chip %d and sigrok %d of %d'
              % (sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[0] for r in rows)), flush=True)
    if '--save' in sys.argv:
        with open(SAVED, 'w', newline='\n') as f:
            json.dump(out, f, indent=1)
            f.write('\n')


if __name__ == '__main__':
    main()
