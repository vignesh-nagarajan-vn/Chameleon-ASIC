"""The random number of docs/translator, and the page of its results. Like
docs/random-protocols/round.py, whose code it uses:

    python docs/translator/round.py --wait | --fetch | --collect DIR | --check
    python docs/translator/round.py                      # write section 5 of README.md
"""
import collections
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('protocol_round', os.path.join(HERE, '..', 'random-protocols', 'round.py'))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

base.ROUND = base.beacon.ROUND = 35173492
base.COUNT = 500
base.SAVED, base.RESULTS, base.PAGE = (os.path.join(HERE, n) for n in ('beacon.json', 'results.json', 'README.md'))


def section():
    with open(base.RESULTS) as f:
        saved = json.load(f)
    about, rows = saved['about'], saved['rows']
    assert about['key'] == base.key(), 'results of another number'
    count = collections.Counter(r['result'] for r in rows)
    good = [r for r in rows if r['result'] == 'pass']
    control = about['control']
    why = collections.Counter(r['why'].split(':')[0] for r in rows if r['result'] == 'refused')
    out = ['## 5. Results', '',
           '**%d of 500 pairs pass. %d fail. %d are refused.**' % (count['pass'], count['fail'], count['refused']), '',
           'Randomness of round %d: `%s`. Commit `%s`, [run %s](https://github.com/vignesh-nagarajan-vn/'
           'Chameleon-ASIC/actions/runs/%s). All rows: [results.json](results.json).' % (
               base.ROUND, about['key'], about['commit'][:7], about['run'], about['run']), '',
           '- **Refused:** %s.' % (', '.join('%d for %s' % (n, w) for w, n in why.most_common()) or 'none'),
           '- **Frames:** %s heard, %s spoken.' % tuple(
               format(sum(r[k] for r in good), ',d') for k in ('heard', 'spoken')),
           '- **Memory:** %d to %d of 1,024 words for the three programs and their tables, half of them below %d.' % (
               min(r['words'] for r in good), max(r['words'] for r in good),
               sorted(r['words'] for r in good)[len(good) // 2]),
           '- **Speeds:** the slowest line that passes has %s chips a second, the fastest %s. The largest step '
           'between the two sides of a pair is a factor of %d.' % (
               format(min(min(r['rates']) for r in good), ',d'), format(max(max(r['rates']) for r in good), ',d'),
               max(max(r['rates']) / min(r['rates']) for r in good)),
           '- **Control:** a program for a changed data sheet was noticed %d times of %d.' % (
               control.get('pass', 0), control.get('pass', 0) + control.get('fail', 0))]
    out += ['- **Failed:** pair %d: %s' % (r['index'], r['why']) for r in rows if r['result'] == 'fail']
    return '\n'.join(out + [''])




def page():
    with open(base.PAGE, encoding='utf-8') as f:
        text = f.read()
    before, _, rest = text.partition(base.START)
    after = rest.partition('\n## 6.')
    return text, before.rstrip('\n') + '\n\n' + base.START + '\n' + section() + ''.join(after[1:])


base.page = page

if __name__ == '__main__':
    base.main(sys.argv[1:])
