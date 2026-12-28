"""Ten protocols that exist, heard and learned like the random ones.

    python3 -m chameleon.learn.known [NAME ...] [--out FILE]     # from tools/

The data sheets of protogen/known.py play the inventor, at the real rates. The learner gets the
chip's recording. In addition sigrok reads the wire on which the chip says its new messages.
This adds nothing to the count of random protocols: here the frames are not random, and a
learner that sees only a few kinds of messages cannot know what the others look like.
"""
import argparse
import concurrent.futures
import json
import os

from ..protogen import known, sheet as sheets
from . import bench


def one(name, paths):
    truth, values, _, _ = known.ALL[name]()
    bench.worker(paths)
    recorder = bench.record.Wire(paths[0])

    def look(wave, read):
        try:
            return known.judge(name, known.sampled(wave, truth['chip_rate']), read)
        except Exception as e:                      # a decoder that gives up in its own way
            return 'sigrok: %s' % type(e).__name__

    row = dict(name=name, chip_rate=truth['chip_rate'])
    row.update(bench.trial(recorder, bench.chip(), truth, '%s/learn' % name, lambda s, rng: values(rng), look))
    return row


def main():
    a = argparse.ArgumentParser()
    a.add_argument('names', nargs='*', default=list(known.ALL))
    a.add_argument('--out')
    a.add_argument('--jobs', type=int, default=os.cpu_count())
    a.add_argument('--build', default=os.path.join(bench.HERE, 'build'))
    o = a.parse_args()
    paths = bench.simulators(o.build)
    order = sorted(o.names or known.ALL, key=lambda n: known.ALL[n]()[0]['chip_rate'])
    with concurrent.futures.ProcessPoolExecutor(o.jobs) as pool:
        rows = []
        for job in concurrent.futures.as_completed([pool.submit(one, n, paths) for n in order]):
            r = job.result()
            rows.append(r)
            print('%-12s %-8s %s' % (r['name'], r['result'], '; '.join(
                '%s: %s' % (k, r[k]) for k in ('why', 'speaks', 'listens') if k in r)), flush=True)
    if o.out:
        with open(o.out, 'w', newline='\n') as f:
            f.write('[\n' + ',\n'.join(json.dumps(r) for r in rows) + '\n]\n')
    for r in rows:
        if 'sheet' in r and len(rows) < 3:
            print(sheets.text(r['sheet'], r['name'] + ', as learned'))


if __name__ == '__main__':
    main()
