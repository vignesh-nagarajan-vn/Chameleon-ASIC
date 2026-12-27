"""The second public random number, judged by the circuits only. The rules are in README.md.

    python3 judge/second-number/number.py --wait      # for CI: show that the round does not
                                                      # exist yet, wait, save beacon.json
    python3 judge/second-number/number.py             # write section 6 of README.md
    python3 judge/second-number/number.py --check     # fail if it is stale

The rows come from the log of the run: judge/run.py from-log LOG judge/second-number
"""
import collections
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
spec = importlib.util.spec_from_file_location('draw_beacon', os.path.join(ROOT, 'docs', 'draw', 'draw.py'))
beacon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(beacon)

ROUND = beacon.ROUND = 35182212
SAVED = os.path.join(HERE, 'beacon.json')
PAGE = os.path.join(HERE, 'README.md')
START, END = '<!-- results: written by number.py -->', '<!-- end of results -->'


def wait():
    print('now %s UTC, round %d is due at %s UTC' % (
        beacon.now().strftime('%F %T'), ROUND, beacon.when(ROUND).strftime('%F %T')), flush=True)
    if beacon.fetch() is None:
        print('the round does not exist yet', flush=True)
    while (left := (beacon.when(ROUND) - beacon.now()).total_seconds() + 10) > 0:
        beacon.time.sleep(min(left, 60))
    print('now %s UTC' % beacon.now().strftime('%F %T'))
    for _ in range(20):
        number = beacon.fetch()
        if number:
            break
        beacon.time.sleep(30)
    with open(SAVED, 'w', newline='\n') as f:
        json.dump(number, f, indent=1)
        f.write('\n')


def load(name):
    with open(os.path.join(HERE, name + '.json'), encoding='utf-8') as f:
        return json.load(f)


def results():
    number, run = beacon.valid(load('beacon')), load('run')
    out = [START, '', 'Randomness of round %d: `%s`. Commit `%s`, [run %s](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/%s).' % (
        ROUND, number['randomness'], run['commit'][:7], run['run'], run['run']), '',
        '| | Pass | Fail | Refused |', '|---|---|---|---|']
    for name, title, key in ('protocols', '1,000 protocols', ''), ('pairs', '500 pairs', '/pairs'):
        d = load(name)
        assert d['key'] == number['randomness'] + key, 'other protocols'
        assert [r['index'] for r in d['rows']] == list(range(1, (500 if key else 1000) + 1)), 'not every one once'
        c = collections.Counter(r['result'] for r in d['rows'])
        out.append('| %s | **%d** | %d | %d |' % (title, c['pass'], c['fail'], c['refused']))
    d = load('faults')
    ran = [r for r in d['rows'] if 'fault' in r]
    out += ['', 'Wrong details noticed: %d of %d, and %d in both directions.' % (sum(r['result'] == 'pass' for r in ran), len(ran), sum(bool(r.get('both')) for r in ran))]
    different = [r['index'] for r in load('protocols')['rows'] if 'disagree' in r]
    out += ['', 'Afterwards I compared with the first judge. It reads %s differently.' % (
        'no frame' if not different else 'a frame of protocol %s' % ', '.join(map(str, different))), '', END]
    return '\n'.join(out)


def main(arg):
    if arg == '--wait':
        return wait()
    with open(PAGE, encoding='utf-8') as f:
        old = f.read()
    new = old[:old.index(START)] + results() + old[old.index(END) + len(END):]
    if arg == '--check':
        return old != new and 'README.md is stale. Run judge/second-number/number.py'
    with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else ''))
