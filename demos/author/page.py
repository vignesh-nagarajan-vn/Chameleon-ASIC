"""Writes the tables of README.md from the saved results. Nobody types a number.

    python3 demos/author/page.py            write
    python3 demos/author/page.py --check    fail if the page is stale
"""

import json
import pathlib
import re
import sys
import tomllib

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
    for title, name in (('I2C, a second build with `-O0`', 'results-second.json'), ('SPI, only listening, first run', 'results-spi.json'),
                        ('SPI, only listening, new seeds after a repair', 'results-spi-2.json'),
                        ('UART, only listening', 'results-uart.json')):
        if results(name):
            rows.append(short(title, results(name)))
    return '\n'.join(rows)


def bug_table():
    """From exam/results.json, which exam/score.py wrote out of exam/answers/."""
    found = json.loads((HERE / 'exam/results.json').read_text())
    sums, total, bugs = found['sums'], found['total'], found['bugs']
    fixes = {bug['name']: bug for bug in tomllib.loads((HERE / 'exam/bugs.toml').read_text())['bug']}
    home = {'zephyr': 'zephyrproject-rtos/zephyr', 'nuttx': 'apache/nuttx', 'esp-idf-lib': 'UncleRus/esp-idf-lib'}
    steps = sorted(r['sizes']['steps'] for r in bugs.values())
    rows = ['| Where the repaired code is | Bugs | Of these, a changed line or the definition of a changed constant |', '|---|---|---|']
    for key, title in (('sender', 'The line that sent the byte'), ('stack', 'Anywhere on the call stack'), ('chain', '**In the chain**')):
        rows.append('| %s | %d of %d | %d |' % (title, sums[key], total, sums[key + '_strict']))
    rows += ['', 'In %d bugs the chain has the repaired code and the call stack does not. The other way round: %d. "I do not know": %d.' % (
        sums['chain_but_not_stack'], sums['stack_but_not_chain'], sums['unknown']),
        'A chain has %d to %d steps, half of them up to %d, and it names more lines than a call stack does. In %d of the %d the step that the fix changed is in a function that is nowhere on the call stack.' % (
            steps[0], steps[-1], steps[(len(steps) - 1) // 2], sums['apart'], sums['chain']), '',
        '| Bug | Sent by | Call stack | Chain |', '|---|---|---|---|']
    best = lambda kinds: next((k for k in ('Line', 'Definition', 'Function') if k in kinds), 'Elsewhere')   # noqa: E731
    for name, r in bugs.items():
        bug = fixes[name]
        where = next((n for n, k in enumerate(r['chain'], 1) if k == best(r['chain'])), 0)
        rows.append('| [`%s`](https://github.com/%s/commit/%s) | %s | %s | %s |' % (
            name, home[bug['project']], bug['commit'], r['sender'], best(r['stack']),
            best(r['chain']) + (', step %d of %d' % (where, len(r['chain'])) if best(r['chain']) != 'Elsewhere' else '')))
    return '\n'.join(rows)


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
