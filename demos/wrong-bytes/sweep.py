"""Change every byte that a device sends, one in each run.

    python3 sweep.py replay [--short] [NAME...]   all 255 other values, without the chip
                                                  --short: only what the chip has run before
    python3 sweep.py chip [--short] [NAME...]  on the simulated chip: 0x00, 0xFF, one bit
                                               and three random values, for each byte once,
                                               and 0x00, 0xFF and one bit for good.
                                               --short: one value for each byte of the start
                                               and the first reading, once.
                                               The planted mistakes get two

One JSON line for each run lands in $B/replay-NAME.jsonl and $B/chip-NAME.jsonl.
judge.py reads them."""

import json
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from runs import B, HERE, changed_run, clean_run

DRIVERS = ['ina219', 'th02', 'ens210', 'ens210-single', 'bmp180', 'dht20', 'dht20-crc',
           'max17262', 'pmsa003i', 'bq27z746']
PLANTED = ['pmsa003i-sum', 'pmsa003i-length']


def replay(name, short=False):
    program = os.path.join(B, 'replay-' + name, 'replay')
    runs = [[]]
    if short:
        with open(os.path.join(B, 'chip-%s.jsonl' % name)) as f:
            runs = [json.loads(line) for line in f]
        runs = [[str(r['k']), str(r.get('value', 0)), 'always' if r.get('always') else 'once'] for r in runs]
    with open(os.path.join(B, 'replay-%s.jsonl' % name), 'w') as out:
        for run in runs:
            subprocess.run([program, *run], stdout=out, check=True)
            out.flush()
    return name


def values(name, base, asked, count):
    """(byte, value, for good) of the runs on the chip."""
    rng = random.Random(name)
    places = [p for p, _ in base['order']]
    for k, (place, was) in enumerate(base['order'][:asked]):
        some = [0x00, 0xFF, was ^ 1 << rng.randrange(8)] + [rng.randrange(256) for _ in range(3)]
        some = [v for v in dict.fromkeys(some) if v != was]
        for v in rng.sample(some, count) if count else some:
            yield k, v, False
        if not count and places.index(place) == k:
            for v in some[:3]:
                yield k, v, True


def job(task):
    name, base, k, value, always = task
    return name, changed_run(name, base, k, value, always)


def main(kind, *names):
    short = '--short' in names
    names = [n for n in names if n != '--short'] or DRIVERS + PLANTED
    began = time.time()
    with ProcessPoolExecutor(int(os.environ.get('JOBS', os.cpu_count()))) as pool:
        if kind == 'replay':
            for name in pool.map(replay, names, [short] * len(names)):
                print('sweep: replay of %s done, %d s' % (name, time.time() - began), flush=True)
            return
        bases = dict(zip(names, pool.map(clean_run, names)))
        tasks = []
        for n in names:
            bases[n]['asked'] = bases[n]['first' if short else 'bytes']
            count = 1 if short else 2 if n in PLANTED else 0
            tasks += [(n, bases[n], *v) for v in values(n, bases[n], bases[n]['asked'], count)]
        print('sweep: %d runs on the chip' % len(tasks), flush=True)
        files = {n: open(os.path.join(B, 'chip-%s.jsonl' % n), 'w') for n in names}
        for n in names:
            print(json.dumps(dict(bases[n], k=-1)), file=files[n])
        for name, found in pool.map(job, tasks, chunksize=4):
            print(json.dumps(found), file=files[name])
        for f in files.values():
            f.close()
    print('sweep: %d runs on the chip in %d s' % (len(tasks), time.time() - began))


if __name__ == '__main__':
    main(*sys.argv[1:])
