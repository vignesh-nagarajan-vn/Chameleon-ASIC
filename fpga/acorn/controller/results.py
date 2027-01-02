"""Writes RESULTS.md from the raw files in results/. Nobody types a number.

    python3 results.py            writes the page
    python3 results.py --check    fails if the page is stale, or if a run does not agree with its own raw file

Each number is counted again from the lines of exam.jsonl and so on, not taken from result.json."""

import json
import os
import sys

import count

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, 'RESULTS.md')
MARK = '<!-- from here on: results.py -->\n'


def rows(run, name):
    with open(os.path.join(HERE, 'results', run, name)) as f:
        return [json.loads(line) for line in f if line.startswith('{')]


def facts(run):
    with open(os.path.join(HERE, 'results', run, 'result.json')) as f:
        return json.load(f)


def table(head, body):
    out = ['| ' + ' | '.join(head) + ' |', '|' + ' --- |' * len(head)]
    return out + ['| ' + ' | '.join(str(c) for c in row) + ' |' for row in body] + ['']


def n(number):
    return '{:,}'.format(number)


def agree(run, step, counted):
    """The result that the board printed has to be the one in its raw file."""
    said = facts(run)['steps'][step]
    for key, value in counted.items():
        assert said[key] == value, '%s, %s: %s is %s in result.json and %s in the raw file' % (run, step, key, said[key], value)


def first():
    """Part 1: the kit, by rules.md."""
    f, exam, free = facts('p47'), rows('p47', 'exam.jsonl'), rows('p47', 'free.jsonl')
    agree('p47', 'exam', count.score(exam))
    agree('p47', 'free', count.score(free))
    e, c, m = count.score(exam), count.score(free), f['steps']['measure']
    assert len(exam) == 200 and sorted(r['seed'] for r in exam) == list(range(3001, 3201))
    assert len(free) == 40 and sorted(r['seed'] for r in free) == list(range(3001, 3041))
    out = ['## The Kit: One Board, 1,000 Bytes', '',
           'Board `pi-sw2-p47`, %s to %s UTC, kernel %s.' % (f['started'][:16].replace('T', ' '), f['finished'][11:16], f['steps']['look']['kernel'].split()[0]), '']
    out += table(('', 'Expected', 'Result'), [
        ('The right process', '1,000 of 1,000', '**%s of %s**' % (n(e['pid']), n(e['bytes']))),
        ('The right line of C', '990 to 1,000', '**%s of %s**' % (n(e['line']), n(e['bytes']))),
        ('The whole call stack', '970 to 995', '**%s of %s**' % (n(e['stack']), n(e['bytes']))),
        ('Control, the chip does not hold the wire: the right line', 'at most 10 of 200', '**%d of %d**' % (c['line'], c['bytes'])),
        ('The story of the thermostat', 'pass', f['steps']['thermostat']['result']),
    ])
    out += ['The bytes whose stack is not whole: %s.' % ', '.join('%d, %s' % (v, k) for k, v in e['misses'].items()), '',
            '## How Long the Controller Waits', '', 'The chip held the clock line at one byte. The driver is `%s`, as it comes with Linux.' % f['steps']['bus']['driver'], '']
    words = {'as the driver sets it': 'as the driver sets it, 1 s', '0.1': '0.1 s', '10': '10 s', '10.0': '10 s'}
    body = []
    for timeout in dict.fromkeys(str(r['timeout']) for r in m['rows']):
        mine = [r for r in m['rows'] if str(r['timeout']) == timeout]
        waited = [r['hold'] for r in mine if r['result'] == 'waited']
        gave = [r['after_stop'] for r in mine if r['result'] == 'gave up']
        after = [r['next'] for r in mine if 'next' in r]
        assert set(r['result'] for r in mine) <= {'waited', 'gave up'}
        body.append((words[timeout], len(mine), '%g s' % max(waited), '%.2f to %.2f s' % (min(gave), max(gave)) if gave else 'never', '%d of %d' % (after.count('right'), len(after))))
    out += table(('Timeout', 'Holds', 'Longest hold that it waited for', 'It gave up after', 'The next transfer was right'), body)
    r = f['steps']['rise']['ns']
    out += ['So the hardware waits for a held clock, and the driver ends the wait. When it does, the program gets `ETIMEDOUT`.',
            'The wires need %d ns (SDA) and %d ns (SCL) to get high, with the pull-ups inside the two chips only.' % (r['sda']['middle'], r['scl']['middle']), '']
    return out


SECTIONS = [first]


def main(check):
    with open(PAGE) as f:
        text = f.read()
    head = text.split(MARK)[0]
    fresh = head + MARK + '\n' + '\n'.join(line for part in SECTIONS for line in part()).rstrip() + '\n'
    if check:
        print('RESULTS.md is', 'up to date' if fresh == text else 'STALE')
        return fresh != text
    with open(PAGE, 'w') as f:
        f.write(fresh)


if __name__ == '__main__':
    sys.exit(main('--check' in sys.argv[1:]))
