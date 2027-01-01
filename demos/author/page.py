"""Writes the tables of README.md from the saved results. Nobody types a number.

    python3 demos/author/page.py            write
    python3 demos/author/page.py --check    fail if the page is stale
"""

import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / 'random')]
import exam     # noqa: E402


def results(name):
    path = HERE / 'random' / name
    return json.loads(path.read_text()) if path.exists() else []


def short(title, some):
    t = {k: sum(r[k] for r in some) for k in ('bytes', 'right', 'unknown')}
    return '| %s | %d | **%d of %d** | %d | %d | %d of %d |' % (
        title, len(some), t['right'], t['bytes'], t['unknown'], t['bytes'] - t['right'] - t['unknown'],
        sum(r.get('noticed', False) for r in some), len(some))


def random_table():
    rows = ['| Programs | How many | The line that computed the byte | I do not know | Wrong line | One changed byte noticed |', '|---|---|---|---|---|---|']
    first = results('results.json')
    rows.append(short('I2C, the file that ran', first))
    for level in exam.LEVELS:
        rows.append(short('of these, built with `%s`' % level, [r for r in first if r['level'] == level]).replace('**', ''))
    for title, name in (('I2C, a second build with `-O0`', 'results-second.json'), ('SPI, only listening', 'results-spi.json'),
                        ('UART, only listening', 'results-uart.json')):
        if results(name):
            rows.append(short(title, results(name)))
    return '\n'.join(rows)


def bug_table():
    path = HERE / 'exam' / 'table.md'
    return path.read_text().strip() if path.exists() else 'Not run yet.'


def main():
    page, text = HERE / 'README.md', (HERE / 'README.md').read_text()
    new = text
    for name, table in (('random', random_table()), ('bugs', bug_table())):
        new, n = re.subn(r'(<!-- %s -->\n).*?(<!-- end -->)' % name, lambda m: m[1] + table + '\n' + m[2], new, flags=re.S)
        assert n == 1, name
    if '--check' in sys.argv:
        if new != text:
            sys.exit('demos/author/README.md is stale: run demos/author/page.py')
        return
    page.write_text(new)


if __name__ == '__main__':
    main()
