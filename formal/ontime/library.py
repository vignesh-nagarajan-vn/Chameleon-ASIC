"""Certificates of all programs in programs/, each with the settings of chosen.json.

    python3 formal/ontime/library.py            # explore all, write certificates/ and library.json
    python3 formal/ontime/library.py --check    # do the same, write nothing, fail if something differs
    python3 formal/ontime/library.py --only can # the programs whose name holds this text
"""

import argparse
import gzip
import hashlib
import json
import multiprocessing
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools')]

import explorer  # noqa: E402
from chameleon import asm, isa  # noqa: E402

CERTS = os.path.join(HERE, 'certificates')
WHO = {'pin': 'device', 'edge': 'device', 'pattern': 'device', 'flag': 'engine', 'lane': 'lane', 'ticks': 'data',
       'txe': 'host', 'rxf': 'host', 'memory': 'memory', 'data': 'data'}


def read(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as f:
        return json.load(f)


def write(name, data):
    with open(os.path.join(HERE, name), 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write('\n')


def program(key, base=0):
    """The assembled program of a key 'folder/file.cham#name'. `base` is where its file starts."""
    path, name = key.split('#')
    for p in asm.assemble_file(os.path.join(ROOT, 'programs', path), base):
        if p.name == name:
            return p
    raise KeyError(key)


def image(key, setup):
    """(program, words, lines): the words as this setup has them in memory."""
    p = program(key)
    if p.base != setup['base']:
        p = program(key, setup['base'] - p.base)
    words = list(p.words)
    for a, w in setup.get('patched', {}).items():
        words[int(a, 0) - p.base] = w
    return p, words, {p.base + i: n for i, n in enumerate(p.src_lines)}


def config(setup):
    return {k: int(v) for k, v in setup['config'].items()}


def pads(setup):
    return [{'pad': p['pad'], 'src': p['src'], 'oe': p['oe'], 'od': bool(p['od'])} for p in setup['pads']]


def path(key):
    folder, name = key.split('/')
    return os.path.join(CERTS, name.replace('.cham#', '.') + '.json.gz')


def load(key):
    with gzip.open(path(key), 'rt') as f:
        return json.load(f)


def explore(key, setup, shared=()):
    p, words, lines = image(key, setup)
    return explorer.certificate(key, words, p.base, config(setup), pads(setup), setup['filters'], shared=shared)


def store_targets(ex):
    """Every address a store of this program can hit, or None if one is not bounded."""
    hit = set()
    for s in ex.states:
        d = ex.ins[s[0]]
        if d['name'] == 'st' and not d['illegal']:
            a = ex.reads(s, d)
            if not a:
                return None
            hit |= a
    return hit


def partners(key, chosen, setups):
    """The other programs that run in the same setup."""
    s = chosen[key]
    return [(o['program'], dict(o, filters=[0] * 8, pads=[]))
            for o in setups.get(s['source'], {}).get('engines', []) if o['engine'] != s['engine']]


def stores_of(others):
    """(words that these programs can store to, programs whose stores have no bound)."""
    shared, loose = set(), []
    for other, setup in others:
        try:
            hit = store_targets(explore(other, setup)[1])
        except explorer.Open:
            hit = None
        if hit is None:
            loose.append(other)
        else:
            shared |= hit
    return shared, loose


def build(job):
    key, setup, others, write_it = job
    t = time.time()
    shared, loose = stores_of(others)
    shared |= set(setup.get('rewritten', ()))       # words that the host writes again while the program runs
    try:
        cert, ex, g = explore(key, setup, shared)
    except explorer.Open as e:
        return key, {'open': str(e), 'seconds': round(time.time() - t, 1)}
    size, digest = explorer.save(cert, path(key) if write_it else os.devnull)
    return key, {'states': len(cert['states']), 'widened': {str(a): sorted(r) for a, r in ex.widened.items()},
                 'loose_stores': cert['loose_stores'], 'constants': len(cert['constants']), 'cells': len(cert['cells']),
                 'shared': sorted(shared), 'partner_stores_not_bounded': loose, 'bytes': size, 'sha256': digest,
                 'seconds': round(time.time() - t, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--jobs', type=int, default=os.cpu_count())
    ap.add_argument('--check', action='store_true', help='write nothing, fail if a certificate or library.json differs')
    a = ap.parse_args()
    chosen = read('chosen.json')
    setups = {s['test']: s for s in read('settings.json')}
    os.makedirs(CERTS, exist_ok=True)
    jobs = [(k, chosen[k], partners(k, chosen, setups), not a.check) for k in sorted(chosen) if a.only in k]
    result = {}
    with multiprocessing.Pool(a.jobs) as pool:
        for key, r in pool.imap_unordered(build, jobs):
            result[key] = r
            print(key, r.get('open') or '%d states, %.1f s' % (r['states'], r['seconds']), flush=True)
    if a.only and os.path.exists(os.path.join(HERE, 'library.json')):
        old = {k: v for k, v in read('library.json').items() if k in chosen}
        old.update(result)
        result = old
    for r in result.values():
        r.pop('seconds', None)
    if a.check:
        old = read('library.json')
        bad = [k for k in result if result[k] != old.get(k)]
        for k in result:
            if 'open' not in result[k]:
                with gzip.open(path(k)) as f:
                    if hashlib.sha256(f.read()).hexdigest() != result[k]['sha256']:
                        bad.append(k)
        if bad or not a.only and set(result) != set(old):
            sys.exit('stale: ' + ' '.join(sorted(set(bad)) or ['library.json']))
    else:
        write('library.json', result)
    closed = [r for r in result.values() if 'open' not in r]
    print('%d of %d followed completely, %d states' % (len(closed), len(result), sum(r['states'] for r in closed)))


if __name__ == '__main__':
    main()
