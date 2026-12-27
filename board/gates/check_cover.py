#!/usr/bin/env python3
"""cover.cpp breaks 511 chips at a time. Does it say the same as sim.cpp, which breaks one?

    python3 board/gates/check_cover.py CIRCUIT [--count 40] [--seed 3]

Both play the first part of one block of board/examples/deeptest.py. For each random fault,
"seen" has to be the same: does an answer at the pins differ from that of the good chip?
Half of the faults are drawn from those that cover.cpp sees, half from the others.
"""
import argparse
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import choose                                                                              # noqa: E402
import faults                                                                              # noqa: E402
import pins                                                                                # noqa: E402


def cover(circuit, chosen, stims):
    """{fault: the test that saw it first}, and the answers of the good chip for each test"""
    with tempfile.NamedTemporaryFile('w', suffix='.faults') as f:
        f.writelines('%d %d\n' % c for c in chosen)
        f.flush()
        out = subprocess.run([os.path.join(HERE, '..', 'build', 'cover'), circuit, f.name, *stims],
                             capture_output=True, text=True, check=True).stdout
    seen, good = {}, {}
    for line in out.splitlines():
        kind, test, *rest = line.split()
        if kind == 'seen':
            seen.setdefault(chosen[int(rest[0])], int(test))
        else:
            good[int(test)] = [int(w, 16) for w in rest]
    return seen, good


def alone(circuit, records, fault):
    p = pins.Pins(circuit, stuck=fault)
    for clocks, level, look in records:
        p.ui, p.uio, p.rst = level & 255, level >> 8 & 255, level >> 16
        p.run(clocks, look)
    p.close()
    return p.answers


def main():
    a = argparse.ArgumentParser()
    a.add_argument('circuit')
    a.add_argument('--count', type=int, default=40)
    a.add_argument('--seed', type=int, default=3)
    o = a.parse_args()
    raw = choose.script(choose.deeptest.block(o.seed))[0]
    records = [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]
    records = records[:-len(records) // 5]                  # the last answers tell the least
    _, chosen = faults.draw(o.circuit, 1000, 'check_cover')
    chosen = [(f['net'], f['value']) for f in chosen]
    with tempfile.TemporaryDirectory() as folder:
        stim = os.path.join(folder, 'stim')
        with open(stim, 'wb') as f:
            f.write(raw[:3 * len(records)].tobytes())
        seen, good = cover(o.circuit, chosen, [stim])
    rng = random.Random(1)
    yes, no = [c for c in chosen if c in seen], [c for c in chosen if c not in seen]
    some = rng.sample(yes, o.count // 2) + rng.sample(no, o.count - o.count // 2)
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        whole = alone(o.circuit, records, None)
        each = list(pool.map(lambda c: alone(o.circuit, records, c), some))
    bad = int(whole != good[0])
    if bad:
        print('WRONG the good chip answers something else')
    for c, answers in zip(some, each):
        if (answers != whole) != (c in seen):
            bad += 1
            print('WRONG net %d at %d: cover.cpp says %s' % (*c, 'seen' if c in seen else 'not seen'))
    print('%d of 1000 random faults seen by a part of block %d. %d of %d checked one at a time agree, %d answers of the good chip'
          % (len(seen), o.seed, len(some) - bad, len(some), len(whole)))
    return bad > 0


if __name__ == '__main__':
    sys.exit(main())
