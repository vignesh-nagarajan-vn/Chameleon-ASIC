#!/usr/bin/env python3
"""Compares what the judge read with what each stranger's test used, and writes the table of README.md.

    python3 experiments/strangers/score.py            # write
    python3 experiments/strangers/score.py --check    # fail if the page is stale

results/NAME/ has the program and the test of each stranger, edges.txt and values.txt as handed in,
decoded.txt as the judge wrote it, and results.json has the times and what the judge objected to."""
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
START, END = '<!-- results: score.py -->', '<!-- end of results -->'


def lines(path):
    rows = [row.split('#')[0].strip() for row in path.read_text().splitlines()]
    return [row for row in rows if row]


def values(name, path):
    """The values of a file as numbers, whatever the writer's format was."""
    out = []
    for row in lines(path):
        words = row.replace(',', ' ').split()
        if name == 'pcd8544':           # command or data, and a byte
            kind = {'0': 'command', '1': 'data'}.get(words[0], words[0])
            out.append((kind, int(re.search(r'(?:0x)?([0-9a-fA-F]{2})$', words[-1]).group(1), 16)))
        elif name == 'sent':            # eight nibbles
            base = 10 if path.name == 'values.txt' else 16
            nibbles = words if len(words) == 8 else list(words[-1].lower().replace('0x', '').zfill(8))
            out.append(tuple(int(n, base) for n in nibbles))
        else:                           # one word in hexadecimal at the end of the line
            out.append(int(words[-1], 16))
    return out


def table():
    results = json.loads((HERE / 'results.json').read_text())
    out = ['| Protocol | Minutes | Words | Own test, run again | Planted fault noticed | The judge reads the same values | Rules that the judge found broken | Done |',
           '|---|---|---|---|---|---|---|---|']
    for r in results:
        folder = HERE / 'results' / r['name']
        sent, read = values(r['name'], folder / 'values.txt'), values(r['name'], folder / 'decoded.txt')
        same = sent == read
        done = same and r['test_again'] and not r['broken']
        out.append('| [%s](results/%s) | %d | %d | %s | %s | %s (%d values) | %s | **%s** |' % (
            r['name'], r['name'], r['minutes'], r['words'], r['test_again'] or 'No', r['fault'], 'Yes' if same else 'No', len(sent),
            r['broken'] or 'None', 'Yes' if done else 'No'))
    return '\n'.join(out)


def main():
    page = HERE / 'README.md'
    text = page.read_text()
    new = text[:text.index(START) + len(START)] + '\n' + table() + '\n' + text[text.index(END):]
    if '--check' in sys.argv:
        sys.exit(0 if new == text else 'score.py: README.md is stale')
    page.write_text(new)


if __name__ == '__main__':
    main()
