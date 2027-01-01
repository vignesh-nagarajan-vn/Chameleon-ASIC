"""Writes predictions.json: for every program what can wait, for whom, by when the host must answer, and what
happens one clock later. It reads the certificates, the settings and the verdicts, and measures nothing.

    python3 formal/ontime/predict.py            # all programs
    python3 formal/ontime/predict.py --check    # fail if predictions.json is not what it would write
"""

import argparse
import glob
import json
import multiprocessing
import os
import sys

import library
from library import HERE
from timing import Timing


def verdicts():
    found = {}
    for f in sorted(glob.glob(os.path.join(HERE, 'verdicts', '*.json'))):
        with open(f, encoding='utf-8') as h:
            found.update(json.load(h))
    return found


def timing_of(key, setup, cert=None):
    return Timing(cert or library.load(key), library.image(key, setup)[2], setup['input_from'])


def one(job):
    key, setup, words = job
    if not os.path.exists(library.path(key)):
        return key, None
    tm = timing_of(key, setup)
    line = tm.lines
    edge = lambda e: '%d%s' % (line[int(e[:-1])], e[-1])
    waits = []
    for a, w in tm.waits.items():
        after = tm.after(a)
        row = {'address': a, 'line': line[a], 'text': tm.text(a), 'who': w['who'], 'how': w['how'], 'place': tm.place(a),
               'edges': {edge(e): r for e, r in sorted(after.items())}}
        if w['limit'] is not None:
            row['timeout_ticks'] = w['limit'] if w['limit'] >= 0 else 'set by the host'
        if 'host' in w['who']:
            v = words.get(key, {}).get(str(line[a]))
            row['protocol'] = v['verdict'] if v else 'unknown'
            row['frame'] = v['place'] if v else None
        waits.append(row)
    return key, {
        'div': setup['config']['div'] / 256, 'source': setup['source'], 'waits': waits,
        'deadlines': [dict(d, from_line=line[d['from']], to_line=line[d['to']]) for d in tm.deadlines()],
        'lanes': [dict(x, from_line=line[x['from']], to_line=line[x['to']]) for x in tm.lanes(setup.get('lanes'))],
        'answers': [dict(a, line=line[a['wait']], edge_line=edge(a['edge'])) for a in tm.answers()]}


def build():
    chosen, words = library.read('chosen.json'), verdicts()
    with multiprocessing.Pool() as pool:
        rows = dict(pool.map(one, [(k, chosen[k], words) for k in sorted(chosen)], chunksize=4))
    return rows


def text(rows):
    """One deadline or wait on a line, so that a change is easy to see."""
    dump = lambda v: json.dumps(v, sort_keys=True, separators=(', ', ': '))
    out = []
    for key, r in sorted(rows.items()):
        if r is None:
            out.append('%s: null' % dump(key))
            continue
        part = []
        for k, v in sorted(r.items()):
            if isinstance(v, list) and v:
                part.append('  %s: [\n   %s]' % (dump(k), ',\n   '.join(map(dump, v))))
            else:
                part.append('  %s: %s' % (dump(k), dump(v)))
        out.append('%s: {\n%s}' % (dump(key), ',\n'.join(part)))
    return '{\n%s\n}\n' % ',\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    rows = build()
    t, path = text(rows), os.path.join(HERE, 'predictions.json')
    if a.check:
        with open(path, encoding='utf-8') as f:
            if f.read() != t:
                sys.exit('predictions.json is stale')
        return
    with open(path, 'w', encoding='utf-8') as f:
        f.write(t)
    done = [r for r in rows.values() if r]
    print('%d programs, %d waits, %d of them on the host, %d deadlines, %d answer times' % (
        len(done), sum(len(r['waits']) for r in done), sum('host' in w['who'] for r in done for w in r['waits']),
        sum(len(r['deadlines']) for r in done), sum(len(r['answers']) for r in done)))


if __name__ == '__main__':
    main()
