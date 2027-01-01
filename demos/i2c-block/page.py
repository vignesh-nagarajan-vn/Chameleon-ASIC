"""Writes the tables of README.md from the result files. Nobody types a number.

    python3 demos/i2c-block/page.py            write them
    python3 demos/i2c-block/page.py --check    fail if the page is stale
"""

import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {'poll': 'polls', 'sleep': 'sleeps until an interrupt', 'dma': 'DMA, sleeps until it is through'}
CHIPS = {'poll': 'OpenCores I2C', 'sleep': 'LiteI2C', 'dma': 'OpenCores I2C and my DMA'}
DRIVERS = {'poll': '`i2c_sifive.c`, behind my lock', 'sleep': '`i2c_litex_litei2c.c`, unchanged', 'dma': 'mine'}


def load(*path):
    path = os.path.join(HERE, *path)
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)


def table(head, rows):
    return '\n'.join('| %s |' % ' | '.join(map(str, row)) for row in [head, ['---'] * len(head)] + rows)


def report(results, only=None):
    keys = 'bytes', 'line', 'stack', 'thread', 'named_wrong', 'refused', 'no_register', 'back'
    groups = [(NAMES[c], [r for r in results if r['case'] == c]) for c in NAMES] + \
        [('`%s`' % level, [r for r in results if r['level'] == level]) for level in ('-O0', '-Og', '-Os', '-O2')] + \
        [('**all**', results)]
    rows = []
    for name, some in groups:
        if some and (not only or name in only):
            t = {key: sum(r[key] for r in some) for key in keys}
            rows.append([name, len(some)] + ['%d of %d' % (t[key], t['bytes']) for key in ('line', 'stack', 'thread')] +
                        [t['named_wrong'], t['bytes'] - t['line'] - t['refused'], t['refused'], t['no_register'], '%d of %d' % (t['back'], len(some))])
    return table(['Case or optimization', 'Programs', 'Right line', 'Right call stack', 'Right thread',
                  'Wrong thread named', 'Wrong line, no warning', 'It said that it cannot tell', 'Register unknown', 'Stops backwards'], rows)


def spoiled(results):
    bad = [r for r in results if 'error' in r]
    return '\n\nRuns that ended with an error: %s.' % (
        ', '.join('seed %d (%s)' % (r['seed'], r['error'].splitlines()[0][:120]) for r in bad) or 'none')


def parts():
    out = {}
    results = load('random', 'results.json')
    if results:
        out['random'] = report(results) + spoiled(results)
    repaired = load('random', 'repaired.json')
    if repaired:
        out['repaired'] = report(repaired, ['**all**']) + spoiled(repaired)
    patience = load('patience', 'results.json')
    if patience:
        out['patience'] = table(['Controller', 'Driver', 'Longest hold that was fine', 'Shortest that was not'], [
            [CHIPS[c], DRIVERS[c], '%.1f ms' % r['good'], '%.1f ms' % r['bad'] if r['bad'] else 'none, I stopped there']
            for c, r in sorted(patience.items(), key=lambda p: list(NAMES).index(p[0]))])
    scenes = load('scenes.json')
    if scenes:
        out['scenes'] = table(['Scene', 'Case', 'What was checked', 'So?'], [
            ['`%s`' % name, scene['case'], text, 'yes' if right else '**no**']
            for name, scene in scenes.items() for text, right in scene['checks'].items()])
    return out


def main(check):
    path = os.path.join(HERE, 'README.md')
    with open(path) as f:
        old = new = f.read()
    for name, text in parts().items():
        new, n = re.subn(r'(<!-- %s -->\n).*?(<!-- end -->)' % name, lambda m: m[1] + '\n' + text + '\n\n' + m[2], new,
                         flags=re.S)
        assert n == 1, 'README.md has no place for ' + name
    if check:
        if old != new:
            sys.exit('README.md is stale: python3 demos/i2c-block/page.py')
    else:
        with open(path, 'w') as f:
            f.write(new)


if __name__ == '__main__':
    main('--check' in sys.argv)
