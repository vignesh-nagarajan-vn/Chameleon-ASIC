#!/usr/bin/env python3
"""Every single gate of the chip stuck at 0 and at 1: which of them does the longer test notice?

    python3 board/gates/coverage.py CIRCUIT [--count 2000] [--part 3/16] [--out part.json]
    python3 board/gates/coverage.py merge coverage.json part-*.json

The test is board/examples/deeptest.py with its blocks. A fault is noticed if an answer at the
pins differs from that of the good chip, at one fixed speed of the host. Without --count: all.
"""
import argparse
import collections
import json
import os
import sys
import tempfile

import check_cover
import choose
import faults


def report(rows):
    seen, blocks = rows['seen'], len(rows['blocks'])
    print('%d of %d stuck gates noticed: %.1f %%' % (len(seen), rows['count'], 100 * len(seen) / rows['count']))
    first = collections.Counter(seen.values())
    total, line = 0, []
    for k in range(blocks):
        total += first[k]
        line.append('%.1f' % (100 * total / rows['count']))
    print('after each of the %d blocks, in %%: %s' % (blocks, ' '.join(line)))
    print('for results.json: ' + json.dumps({'faults': rows['count'], 'noticed': [first[k] for k in range(blocks)]}))


def main():
    a = argparse.ArgumentParser()
    a.add_argument('circuit')
    a.add_argument('files', nargs='*')
    a.add_argument('--count', type=int)
    a.add_argument('--part', default='1/1')
    a.add_argument('--out')
    o = a.parse_args()
    if o.circuit == 'merge':
        parts = [json.load(open(f, encoding='utf-8')) for f in o.files[1:]]
        whole = dict(parts[0], count=sum(p['count'] for p in parts), seen={k: v for p in parts for k, v in p['seen'].items()})
        assert whole['count'] == whole['of'], 'a part is missing'
        assert all(p['good'] == parts[0]['good'] for p in parts), 'the good chip did not always answer the same'
        json.dump(whole, open(o.files[0], 'w', encoding='utf-8'))
        return report(whole)
    of, _ = faults.draw(o.circuit, 1, 'coverage')
    _, every = faults.draw(o.circuit, o.count or of, 'coverage')
    part, parts = map(int, o.part.split('/'))
    mine = [(f['net'], f['value']) for f in every[part - 1::parts]]
    with tempfile.TemporaryDirectory() as folder:
        files = []
        for seed, _ in choose.deeptest.SEEDS:
            files.append(os.path.join(folder, str(seed)))
            with open(files[-1], 'wb') as f:
                f.write(choose.script(choose.deeptest.block(seed))[0].tobytes())
        seen, good = check_cover.cover(o.circuit, mine, files)
    # The good chip in cover.cpp has to give the checksums that the script expects.
    answers = []
    for k, (seed, _) in enumerate(choose.deeptest.SEEDS):
        words = choose.script(choose.deeptest.block(seed))[1]
        answers.append(choose.checksum(choose.collect(good[k], words), words))
    assert answers == [right for _, right in choose.deeptest.SEEDS], 'the good chip gives another checksum'
    rows = dict(circuit=os.path.basename(o.circuit), of=of, count=len(mine), blocks=[s for s, _ in choose.deeptest.SEEDS],
                good=answers, seen={'%d %d' % c: k for c, k in seen.items()})
    if o.out:
        json.dump(rows, open(o.out, 'w', encoding='utf-8'))
    report(rows)


if __name__ == '__main__':
    sys.exit(main())
