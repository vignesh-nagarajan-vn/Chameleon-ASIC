"""The random number of docs/learning, the results of its run, and the page.

    python3 docs/learning/round.py --wait            # for CI: show that the round does not
                                                     # exist yet, wait, save beacon.json
    python3 docs/learning/round.py --collect DIR     # results.json from the parts of a run
    python3 docs/learning/round.py --real DIR        # real.json: known protocols, remote control
    python3 docs/learning/round.py --pack            # print these files as text for the log
    python3 docs/learning/round.py --unpack FILE     # and read them back from a log
    python3 docs/learning/round.py                   # write the results into README.md
    python3 docs/learning/round.py --check           # fail if anything saved is stale

Standard library only. The beacon code is that of docs/draw/draw.py.
"""
import base64
import collections
import glob
import importlib.util
import json
import lzma
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
spec = importlib.util.spec_from_file_location('draw_beacon', os.path.join(ROOT, 'docs', 'draw', 'draw.py'))
beacon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(beacon)

ROUND = beacon.ROUND = 35208672
COUNT = 1000
REPO = 'https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC'
SAVED = os.path.join(HERE, 'beacon.json')
RESULTS = os.path.join(HERE, 'results.json')
REAL = os.path.join(HERE, 'real.json')
PAGE = os.path.join(HERE, 'README.md')
START, END = '<!-- results: written by round.py -->', '<!-- end of the results -->'
REAL_START, REAL_END = '<!-- real protocols: written by round.py -->', '<!-- end of the real protocols -->'
STEPS = 'learned', 'gave up', 'wrong', 'refused'


def key():
    if os.environ.get('KEY'):                       # a rehearsal
        return os.environ['KEY']
    with open(SAVED) as f:
        return beacon.valid(json.load(f))['randomness']


def wait():
    print(f'now {beacon.now():%Y-%m-%d %H:%M:%S} UTC, round {ROUND} is due at '
          f'{beacon.when(ROUND):%Y-%m-%d %H:%M:%S} UTC', flush=True)
    if beacon.fetch() is None:
        print('the round does not exist yet', flush=True)
    while (left := (beacon.when(ROUND) - beacon.now()).total_seconds() + 10) > 0:
        beacon.time.sleep(min(left, 60))
    print(f'now {beacon.now():%Y-%m-%d %H:%M:%S} UTC')
    found = beacon.fetch()
    if found is None:
        sys.exit('no relay has the round')
    with open(SAVED, 'w', newline='\n') as f:
        json.dump(found, f, indent=1)
        f.write('\n')
    print('randomness', found['randomness'])


def collect(folder):
    """One file from the parts, with every protocol exactly once."""
    kinds = collections.defaultdict(list)
    for path in sorted(glob.glob(os.path.join(folder, '**', '*.json'), recursive=True)):
        with open(path) as f:
            kinds[os.path.basename(path).split('-')[0].split('.')[0]] += json.load(f)
    rows = sorted(kinds['part'], key=lambda r: r['index'])
    assert [r['index'] for r in rows] == list(range(1, COUNT + 1)), 'not every protocol once'
    about = dict(key=key(), run=os.environ.get('GITHUB_RUN_ID', ''), commit=os.environ.get('GITHUB_SHA', ''))
    with open(RESULTS, 'w', newline='\n') as f:
        f.write('{"about": %s,\n' % json.dumps(about))
        f.write('"control": [\n%s\n],\n' % ',\n'.join(json.dumps(r) for r in kinds['control']))
        f.write('"rows": [\n%s\n]}\n' % ',\n'.join(json.dumps(r) for r in rows))


def real(folder):
    """The protocols that exist, in a file of their own: they add nothing to the count."""
    out = dict(run=os.environ.get('GITHUB_RUN_ID', ''), commit=os.environ.get('GITHUB_SHA', ''))
    for name in 'known', 'remote':
        with open(os.path.join(folder, name + '.json')) as f:
            out[name] = json.load(f)
    with open(REAL, 'w', newline='\n') as f:
        json.dump(out, f, indent=1)
        f.write('\n')


def pack():
    for path in filter(os.path.exists, (SAVED, RESULTS, REAL)):
        with open(path, 'rb') as f:
            text = base64.b64encode(lzma.compress(f.read())).decode()
        for n in range(0, len(text), 2000):
            print('PACK %s %d %s' % (os.path.basename(path), n // 2000, text[n:n + 2000]))


def unpack(log):
    parts = collections.defaultdict(dict)
    with open(log, encoding='utf-8') as f:
        for name, n, text in re.findall(r'PACK (\S+) (\d+) (\S+)', f.read()):
            if name in ('beacon.json', 'results.json', 'real.json'):
                parts[name][int(n)] = text
    for name, p in parts.items():
        with open(os.path.join(HERE, name), 'wb') as f:
            f.write(lzma.decompress(base64.b64decode(''.join(p[n] for n in range(len(p))))))


def saved():
    with open(RESULTS) as f:
        s = json.load(f)
    assert s['about']['key'] == key(), 'results of another number'
    return s


def table(name, groups, rows):
    out = ['| %s | Learned | Gave up | Wrong | Refused | Of |' % name, '|---|---|---|---|---|---|']
    for label, wanted in groups:
        c = collections.Counter(r['result'] for r in rows if wanted(r))
        if c:
            out.append('| %s | %s | %d |' % (label, ' | '.join(str(c[s]) for s in STEPS), sum(c.values())))
    return out


def section():
    from chameleon.learn import bench
    s = saved()
    about, rows, control = s['about'], s['rows'], s['control']
    c = collections.Counter(r['result'] for r in rows)
    learned = [r for r in rows if r['result'] == 'learned']
    out = ['**%d of %s learned. The learner gave up on %d. %d are wrong. The compiler refuses %d even with the '
           'inventor\'s data sheet.**' % (c['learned'], format(COUNT, ',d'), c['gave up'], c['wrong'], c['refused']), '',
           'Randomness of round %d: `%s`. Commit `%s`, [run %s](%s/actions/runs/%s). All rows, each with its learned '
           'data sheet: [results.json](results.json).' % (
               ROUND, about['key'], about['commit'][:7], about['run'], REPO, about['run']), '']
    out += table('Line code', [(n, lambda r, n=n: bench.family(r['code']) == n) for n in bench.NAMES] +
                 [('**All**', lambda r: True)], rows) + ['']
    marks = [10e3, 100e3, 500e3, 1e6, 2e6, 3e6, 4.1e6]
    out += table('Chips a second', [
        ('%s to %s' % (format(int(a), ',d'), format(min(int(b), 4000000), ',d')),
         lambda r, a=a, b=b: a <= r['chip_rate'] < b) for a, b in zip(marks, marks[1:])], rows) + ['']
    checked = [r for r in learned if r['check']]
    out += ['- **Damaged frames.** Of the %s damaged frames that the learned protocols heard, the inventor\'s receiver '
            'refused %s, and the chip refused the same ones. In the others no check covers the damage.' % (
                format(sum(r['damaged'] for r in learned), ',d'), format(sum(r['refuses'] for r in learned), ',d')),
            '- **Memory.** The two programs of a learned sheet take %d to %d of 1,024 words.' % (
                min(r['words'] for r in learned), max(r['words'] for r in learned))]
    one = lambda name, what: sum(r.get(name) == what for r in control)
    out += ['- **Control: a wrong sheet.** One detail of a learned sheet was changed, %d times. The exam noticed %d.' % (
                one('changed', 'caught') + one('changed', 'missed'), one('changed', 'caught')),
            '- **Control: a wrong recording.** The exam got the sheet learned from another protocol, %d times. It noticed %d.' % (
                one('other', 'caught') + one('other', 'missed'), one('other', 'caught')),
            '- **Control: a damaged answer.** One payload bit was inverted in each of the %s frames that the chip sent for '
            'a protocol with a check. The inventor\'s receiver refused %s. In the others the check does not notice that '
            'bit.' % (format(sum(r['inverted'][1] for r in checked), ',d'), format(sum(r['inverted'][0] for r in checked), ',d')),
            '']
    out += ['Why the learner gave up, or was wrong:', '', '| Number | What happened |', '|---|---|']
    why = collections.defaultdict(list)
    for r in rows:
        if r['result'] in ('gave up', 'wrong'):
            what = r.get('why') or '; '.join('%s: %s' % (k, r[k]) for k in ('speaks', 'listens') if k in r)
            what = re.sub(r'accepts \d+ frames, the inventor \d+', 'the chip accepts other frames than the inventor', what)
            why[r['result'], what.replace('speaks: ', '').replace('listens: ', '')].append(r['index'])
    for (result, what), who in sorted(why.items(), key=lambda w: (w[0][0], -len(w[1]))):
        out.append('| %d | %s: %s. Protocols %s |' % (len(who), result[0].upper() + result[1:], what, ', '.join(map(str, who))))
    return '\n'.join(out)


def others():
    """The table of the protocols that exist, and the remote control."""
    with open(REAL) as f:
        s = json.load(f)
    out = ['From [run %s](%s/actions/runs/%s), commit `%s`:' % (s['run'], REPO, s['run'], s['commit'][:7]), '',
           '| Real protocol | Result | What sigrok or the exam has against it |', '|---|---|---|']
    for r in sorted(s['known'], key=lambda r: r['name']):
        out.append('| `%s` | %s | %s |' % (r['name'], r['result'].capitalize(), '; '.join(
            r[k] if len(r[k]) < 90 else r[k][:90] + ' ...' for k in ('why', 'speaks', 'listens') if k in r) or 'Nothing'))
    for r in s['remote']:
        pairs = list(dict.fromkeys(zip(r['recorded'], (' '.join('%X' % w for w in m) for m in r['received']))))
        out += ['', 'The remote control: %s edges, %d frames, %d of them different. What sigrok reads in the recording, and the '
                'values that the chip reads with the learned sheet, once for each message:' % (
                    format(r['edges'], ',d'), r['frames'], r['different']), '', '```text']
        out += ['%-58s %s' % p for p in pairs] + ['```', '', 'What the host told the chip to send, and what sigrok reads on the wire:', '', '```text']
        out += ['%-16s %s' % (' '.join('%X' % v for v in m[0] + m[1]), t) for m, t in zip(r['new'], r['said'])] + ['```']
    return '\n'.join(out)


def page():
    with open(PAGE, encoding='utf-8') as f:
        text = f.read()
    new = text
    for start, end, what in (START, END, section), (REAL_START, REAL_END, others):
        if start in new and os.path.exists(RESULTS if what is section else REAL):
            before, rest = new.split(start)
            new = before + start + '\n\n' + what() + '\n\n' + end + rest.split(end)[1]
    return text, new


def main(args):
    if args[:1] == ['--wait']:
        wait()
    elif args[:1] == ['--collect']:
        collect(args[1])
    elif args[:1] == ['--real']:
        real(args[1])
    elif args == ['--pack']:
        pack()
    elif args[:1] == ['--unpack']:
        unpack(args[1])
    else:
        old, new = page()
        if args == ['--check']:
            if old != new:
                sys.exit('docs/learning/README.md is stale: run round.py')
        elif old != new:
            with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
                f.write(new)


if __name__ == '__main__':
    main(sys.argv[1:])
