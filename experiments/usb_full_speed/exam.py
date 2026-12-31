"""The run that counts, by the rules in README.md. python3 exam.py [FIRST_SEED]"""
import json
import sys

from rx import *

LIMIT = dict(edge=4.5, pull=4.75, skew=14)
PARTS = {}


def part(name, function, count, jobs, first, **args):
    PARTS[name] = [(function, dict(args, count=count, seed=first + k)) for k in range(jobs)]


def call(job):
    return job[0](**job[1])


if __name__ == '__main__':
    s = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    for rate in (-2500, 0, 2500):
        part(f'R1 good packets at the limit, sender {rate:+} ppm', run, 1000, 7, s, **LIMIT, rate=rate)
    part('R1 good packets, SE0 of 82 ns', run, 1000, 4, s + 100, **{**LIMIT, 'se0': (82, 82)})
    part('R2 packets with one wrong bit', broken, 500, 8, s + 200, **LIMIT)
    part('R3 control, LDIV 5.0', run, 1000, 2, s + 300, ldiv=0x500, **LIMIT)
    for k in (1.5, 1.75, 2):
        part(f'R4 margin, jitter x{k}', run, 1000, 2, s + 400, edge=4.5 * k, pull=4.75 * k, skew=14)
    for gap in (2, 3, 4, 6, 8):
        part(f'R5 pairs {gap} bits apart', pairs, 250, 2, s + 500, gap=gap, **LIMIT)
    part('R6 data packets of FF', run, 1000, 1, s + 600, only=(255,), **LIMIT)
    part('R6 data packets of FF and 00', run, 1000, 1, s + 600, only=(255, 0), **LIMIT)
    part('R7 pairs 2 bits apart, a stuff bit last', pairs, 700, 2, s + 700, gap=2, first=stuffed, **LIMIT)
    part('R8 pairs 2 bits apart, CRC right in the middle', pairs, 1000, 4, s + 800, gap=2, first=early, **LIMIT)
    build()
    jobs = [(name, job) for name, js in PARTS.items() for job in js]
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        got = list(pool.map(call, [job for _, job in jobs]))
    out = {}
    for name, js in PARTS.items():
        mine = [g for (n, _), g in zip(jobs, got) if n == name]
        total = sum(j[1]['count'] for j in js)
        failed = [sum(x) for x in zip(*mine)] if isinstance(mine[0], tuple) else sum(mine)
        out[name] = dict(packets=total, failed=failed)
        print(f'{name:48} {failed} of {total}', flush=True)
    (HERE / 'results-rx.json').write_text(json.dumps(out, indent=1) + '\n')
