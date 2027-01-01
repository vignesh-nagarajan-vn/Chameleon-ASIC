#!/usr/bin/env python3
"""Writes the tables of README.md from results.json and second.json. --check fails if they are stale."""
import collections
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
START, END = '<!-- results: page.py -->', '<!-- end of results -->'


def table():
    out = ['| Run | Protocols | Values with the right line | "I do not know" | Another line, or none | A changed bit noticed | Protocols left out |',
           '|---|---|---|---|---|---|---|']
    each = []
    for name, file in (('First', 'results.json'), ('Second', 'second.json')):
        rows = json.loads((HERE / file).read_text())
        done = [r for r in rows if 'out' not in r]
        values, right, unknown = (sum(r[k] for r in done) for k in ('values', 'right', 'unknown'))
        why = collections.Counter(r['out'] for r in rows if 'out' in r)
        out.append('| %s | %d | **%d of %d** (%.0f%%) | %d | %d | %d of %d | %d: %s |' % (
            name, len(done), right, values, 100 * right / values, unknown, values - right - unknown,
            sum(bool(r['noticed']) for r in done), len(done), sum(why.values()), ', '.join('%d %s' % (n, k) for k, n in why.most_common())))
        each += ['| %s | %d | %s | {:,} | `%s` | %d of %d | %d | %s |'.format(r['rate']) % (
            name, r['index'], r['code'], r['level'], r['right'], r['values'], r['unknown'], (r['why'] or '').replace('|', '/')) for r in done]
    return '\n'.join(out + ['', 'Each protocol:', '', '| Run | Number | Line code | Chips each second | Compiled | Right | "I do not know" | Why not |',
                            '|---|---|---|---|---|---|---|---|'] + each)


def main():
    page = HERE / 'README.md'
    text = page.read_text()
    new = text[:text.index(START) + len(START)] + '\n' + table() + '\n' + text[text.index(END):]
    if '--check' in sys.argv:
        sys.exit(0 if new == text else 'page.py: README.md is stale')
    page.write_text(new)


if __name__ == '__main__':
    main()
