"""How good are the learned sheets beyond the exam? 200 more frames for each, without the chip.

    python3 docs/learning/more.py [RESULTS]       # a minute on four cores

The inventor sends 200 fresh frames with the values of the tests, every second one with one
damaged payload bit. The inventor's receiver and a receiver with the learned sheet read each.
Counted are the protocols where one accepts a frame that the other refuses, and among them
those where this happens in a frame of a length that the learner had heard. Then the learned
sheet sends 50 random messages of heard lengths, and the inventor's receiver has to accept
them. It changes no result: the exam on the chip decides.
"""
import json
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
from chameleon.learn import traffic  # noqa: E402
from chameleon.protogen import bench, draw, sheet as sheets, wire  # noqa: E402

FRAMES, SAID = 200, 50


def differ(job):
    """(index, frames read differently, those of them with a length that was heard, messages refused)"""
    key, index, mine = job
    truth, _ = draw.draw(key, index)
    seed = '%s/%d/learn' % (key, index)
    heard = {len(p) for _, p in traffic.traffic(truth, seed)[0]}
    rng, bits, wrong, known = random.Random(seed + '/more'), sheets.payload(truth)['bits'], 0, 0
    for n in range(FRAMES):
        user, payload = bench.values(truth, rng)
        flip = (rng.randrange(len(payload)), rng.randrange(bits)) if n % 2 else None
        chips = wire.send(truth, user, payload, flip)
        if (traffic.reading(truth, chips) is None) != (traffic.reading(mine, chips) is None):
            wrong += 1
            known += len(payload) in heard
    p, refused = sheets.payload(mine), 0
    sizes = sorted({len(r[1]) for r in (traffic.reading(mine, wire.send(truth, *f)) for f in traffic.traffic(truth, seed)[0]) if r})
    for _ in range(SAID):
        user = [rng.randrange(1 << f['bits']) for f in mine['fields'] if f['type'] == 'user']
        payload = [rng.randrange(1 << p['bits']) for _ in range(rng.choice(sizes))]
        refused += traffic.reading(truth, wire.send(mine, user, payload)) is None
    return index, wrong, known, refused


def main(path=os.path.join(HERE, 'results.json')):
    with open(path) as f:
        s = json.load(f)
    jobs = [(s['about']['key'], r['index'], r['sheet']) for r in s['rows'] if r['result'] == 'learned']
    with multiprocessing.Pool() as pool:
        rows = pool.map(differ, jobs, 8)
    bad, mute = [r for r in rows if r[1]], [r for r in rows if r[3]]
    print('%d learned protocols, %d frames each' % (len(rows), FRAMES))
    print('%d read every frame like the inventor' % (len(rows) - len(bad)))
    print('%d differ in some frame, %d of them only in lengths that were not heard' % (len(bad), sum(not r[2] for r in bad)))
    print('%d of %d sent %d messages that the inventor accepts, all of them' % (len(rows) - len(mute), len(rows), SAID))
    print('protocol: frames read differently, of those with a heard length, messages refused')
    for r in sorted(set(bad + mute)):
        print('%d: %d, %d, %d' % r)


if __name__ == '__main__':
    main(*sys.argv[1:])
