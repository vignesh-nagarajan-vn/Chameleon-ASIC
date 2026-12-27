#!/usr/bin/env python3
"""How many broken gates does the first power-up test notice?

    python3 board/gates/faults.py CIRCUIT FLASH --count 1000 [--part 3/20] [--out rows.json]
    python3 board/gates/faults.py merge rows.json part-*.json

CIRCUIT is a file of compile.py, FLASH a flash image of check.py --keep. Every fault is the
output of one random gate or flip-flop, or a buffer of the clock tree, that stays at 0 or at
1. The board starts with this chip, and the commands of step 2 of bringup/README.md are
typed. A fault is noticed if the table on the page is not complete or has a FAIL.
"""
import argparse
import collections
import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import check                                                                              # noqa: E402

LIMIT = 250                                             # seconds of the board. Without a fault: 50


def draw(circuit, count, seed):
    nets = {}
    with open(circuit + '.names', encoding='utf-8') as f:
        for line in f:
            net, tree, cell, name = line.split()
            nets[int(net)] = {'net': int(net), 'clock_tree': tree == '1', 'cell': cell, 'name': name}
    every = [dict(nets[n], value=v) for n in sorted(nets) for v in (0, 1)]
    return len(every), random.Random(seed).sample(every, count)


def one(circuit, flash, fault):
    """(noticed, what the person at the board sees)"""
    options = ['--gates', circuit, '--limit', str(LIMIT)]
    if fault:
        options += ['--net', '%d=%d' % (fault['net'], fault['value'])]
    try:
        text, _ = check.step(flash, None, None, options, 20000)
    except RuntimeError:
        return True, ['the board does not come back within %d s' % LIMIT]
    table = check.table(text)
    if set(table) == set(check.ROWS) and all(table.values()) and text.rstrip().endswith('True'):
        return False, []
    wrong = [r for r in check.ROWS if not table.get(r, True)]
    return True, wrong or [([''] + text.strip().split('\n'))[-1][:90]]


def report(rows):
    n, seen = len(rows['faults']), [f for f in rows['faults'] if f['noticed']]
    print('%s: %d random faults out of %d. The self-test notices %d.' % (rows['circuit'], n, rows['of'], len(seen)))
    first = collections.Counter(f['seen'][0] for f in seen)
    print('The first thing that it says:')
    for row, k in first.most_common(12):
        print('%5d  %s' % (k, row))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('circuit')
    p.add_argument('flash')
    p.add_argument('rows', nargs='*')
    p.add_argument('--count', type=int, default=1000)
    p.add_argument('--seed', default='chameleon')
    p.add_argument('--part', default='1/1')
    p.add_argument('--jobs', type=int, default=os.cpu_count())
    p.add_argument('--out')
    o = p.parse_args()
    if o.circuit == 'merge':
        parts = [json.load(open(f, encoding='utf-8')) for f in o.rows]
        whole = dict(parts[0], faults=sorted((f for q in parts for f in q['faults']), key=lambda f: f['number']))
        assert [f['number'] for f in whole['faults']] == list(range(whole['count'])), 'a part is missing'
        json.dump(whole, open(o.flash, 'w', encoding='utf-8'), indent=0)
        return report(whole)
    part, parts = map(int, o.part.split('/'))
    of, faults = draw(o.circuit, o.count, o.seed)
    mine = [dict(f, number=i) for i, f in enumerate(faults) if i % parts == part - 1]

    def run(fault):
        fault['noticed'], fault['seen'] = one(o.circuit, o.flash, fault)
        print(json.dumps(fault), flush=True)
        return fault

    with ThreadPoolExecutor(o.jobs) as pool:
        whole = pool.submit(one, o.circuit, o.flash, None)
        done = list(pool.map(run, mine))
        # a test that finds a fault where there is none is no test
        assert whole.result() == (False, []), whole.result()
    rows = {'circuit': os.path.basename(o.circuit), 'of': of, 'count': o.count, 'seed': o.seed, 'faults': done}
    if o.out:
        json.dump(rows, open(o.out, 'w', encoding='utf-8'), indent=0)
    report(rows)


if __name__ == '__main__':
    sys.exit(main())
