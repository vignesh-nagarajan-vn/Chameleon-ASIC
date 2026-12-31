"""Writes the results of README.md from what the boards said (results/).

    results.py            write the tables
    results.py --check    fail if the page is stale
    results.py --simulation FOLDER RUN COMMIT
                          write results/learn/simulation.json from the parts of a run of `learning`

results/replay/BOARD.json     what replay.py found, one file for each board: [clocks, clocks that differ,
                              times the memory was late], and the first difference if there is one
results/live/RUN/BOARD.jsonl  what pi/drivers.py and pi/debug.py printed, one line for each test
results/live/RUN/pins.txt     there if the Linux of a board did not hand over the pins during that run
results/lines/BOARD.jsonl     what pi/who.py printed, one line for each program
results/lines-2/BOARD.jsonl   the same for the second run, with a register position for each device
results/others/BOARD.jsonl    what pi/sealed.py printed, one line for each test
results/card/BOARD.jsonl      what pi/flash.py printed, one line for each speed
results/learn/BOARD.jsonl     what pi/learn.py wrote, one line for each invented protocol
results/learn/simulation.json the same protocols in the simulation (workflow `learning`), without its sheets
results/learn/beacon.json     the public random number
again/results/BOARD/          the repaired programs on a board: a.txt from pi/all.sh, b.jsonl, and c.jsonl from pi/who.py
again/results/BOARD-keep/     c.jsonl of the second run there, whose programs keep every call
No number is typed here."""
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
PAGE = os.path.join(HERE, 'README.md')
BEGIN, END = '<!-- results -->', '<!-- end of results -->'
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import chip_modules  # noqa: E402

LEARN, NUMBER = ('learned', 'gave up', 'wrong', 'refused'), 1000
GROUPS = ('Sealed', 'Draw', 'Base', 'Random', 'Recordings')


def lists():
    makefile = open(os.path.join(ROOT, 'test', 'Makefile'), encoding='utf-8').read()
    return dict(Sealed=chip_modules.blind(makefile), Draw=chip_modules.draw(makefile), Base=chip_modules.base(makefile))


def group(name, modules):
    kind, rest = name.split('-', 1)
    if kind == 'random':
        return 'Random'
    if kind == 'recording':
        return 'Recordings'
    return next(g for g, names in modules.items() if rest in names)


def read(*path):
    return {re.sub(r'\..*', '', os.path.basename(p)): p for p in sorted(glob.glob(os.path.join(HERE, 'results', *path)))}


def rows(path):
    return [json.loads(line) for line in open(path, encoding='utf-8')]


def repaired():
    """The runs of again/, with the programs that were repaired on 2026-12-30."""
    tests, lines, kept = {}, {}, {}
    for folder in sorted(glob.glob(os.path.join(HERE, 'again', 'results', '*'))):
        name = os.path.basename(folder)
        path = os.path.join(folder, 'c.jsonl')
        if name.endswith('-keep'):
            kept[name[:-5]] = rows(path)
        elif not name.endswith('-broken'):
            said = open(os.path.join(folder, 'a.txt'), encoding='utf-8').read().splitlines()
            self_test = [dict(test='selftest', result='pass' if s == 'SELF-TEST PASS' else 'FAIL') for s in said if s.startswith('SELF-TEST')]
            tests[name] = self_test + [json.loads(s) for s in said if s.startswith('{')], rows(os.path.join(folder, 'b.jsonl'))
            lines[name] = rows(path)
    return dict(tests=tests, lines=lines, kept=kept)


def totals():
    """For scripts/evidence.py too."""
    replay = {b: json.load(open(p)) for b, p in read('replay', '*.json').items()}
    modules, on = lists(), collections.defaultdict(lambda: collections.defaultdict(dict))
    for b, part in replay.items():
        assert all(c[3] for c in part['control']), '%s missed a planted error, so its replay does not count' % b
        for name, row in part['rows'].items():
            on[group(name, modules)][name][b] = row
    every = [row for g in on.values() for name in g.values() for row in name.values()]
    # One long file is in two parts (name, name-1), and one is there again with repaired pulses (straight)
    names = on['Recordings']
    device = {n for n in names if not n.endswith('_straight') and not (n.endswith('-1') and n[:-2] in names)}
    runs = {k: {b: rows(p) for b, p in read('live', k, '*.jsonl').items()} for k in sorted(os.listdir(os.path.join(HERE, 'results', 'live')))}
    last = max((k for k in runs if not read('live', k, 'pins.txt')), key=int)
    lines = {run: {b: rows(p) for b, p in read(run, '*.jsonl').items()} for run in ('lines', 'lines-2')}
    others = {b: rows(p) for b, p in read('others', '*.jsonl').items()}
    card = {b: rows(p) for b, p in read('card', '*.jsonl').items()}
    return dict(
        all={g: len(on[g]) for g in GROUPS}, good={g: sum(all(r[1] == 0 for r in by.values()) for by in on[g].values()) for g in GROUPS},
        by={b: {g: sum(b in by for by in on[g].values()) for g in GROUPS} for b in replay},
        devices=len(device), clocks=sum(r[0] for r in every), wrong=sum(r[1] for r in every), played=len(every),
        control=sum(len(p['control']) for p in replay.values()), live=runs, last=last, lines=lines, others=others, card=card, again=repaired())


def learned():
    """The invented protocols on real wires, for scripts/evidence.py too. None before the run."""
    folder = os.path.join(HERE, 'results', 'learn')
    if not os.path.exists(os.path.join(folder, 'simulation.json')):
        return None
    row = {r['index']: dict(r, board=b) for b, p in read('learn', '*.jsonl').items() for r in rows(p)}
    assert set(row) <= set(range(1, NUMBER + 1))
    with open(os.path.join(folder, 'simulation.json')) as f:
        about, simulated = (lambda d: (d['about'], {r['index']: r for r in d['rows']}))(json.load(f))
    with open(os.path.join(folder, 'beacon.json')) as f:
        number = json.load(f)
    assert number['randomness'] == about['key'], 'the simulation had another number'
    for index in set(simulated) - set(row):
        row[index] = dict(index=index, result='wrong', why='not finished', board='', again=0, code=simulated[index]['code'])
    return dict(row=row, simulated=simulated, about=about, number=number)


def learning(t):
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    from chameleon.learn.bench import NAMES, family
    row, simulated, number = t['row'], t['simulated'], t['number']
    count = lambda some: [sum(r['result'] == k for r in some) for k in LEARN]
    every = count(row.values())
    lines = ['### Learning from a real wire', '', '**Learning %s invented protocols from a real wire.** Learned: **%d**. The learner gave up on %d, %d are wrong, and the compiler refuses %d. '
             'The simulation learned %d of the same ones ([run %s](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/%s)). Randomness of round %d: `%s`.' % (
                 format(NUMBER, ','), *every, count(simulated.values())[0], t['about']['run'], t['about']['run'], number['round'], number['randomness']), '',
             '| Board | Learned | Gave up | Wrong | Refused | Of |', '| --- | --- | --- | --- | --- | --- |']
    for b in sorted({r['board'] for r in row.values()}):
        some = [r for r in row.values() if r['board'] == b]
        lines.append('| %s | %s | %d |' % (b or 'not finished', ' | '.join(map(str, count(some))), len(some)))
    lines += ['| **Together** | %s | **%s** |' % (' | '.join('**%d**' % n for n in every), format(len(row), ',')), '',
              '| Line code | Of | Learned on the boards | Learned in the simulation |', '| --- | --- | --- | --- |']
    for name in NAMES:
        some = [k for k in row if family(simulated[k]['code']) == name]
        lines.append('| %s | %d | %d | %d |' % (name, len(some), count(row[k] for k in some)[0], count(simulated[k] for k in some)[0]))
    differ = sorted(k for k in row if row[k]['result'] != simulated[k]['result'])
    lines += ['', 'The boards and the simulation end the same way for **%d of %s** protocols.%s' % (
        len(row) - len(differ), format(len(row), ','), ' The others:' if differ else '')]
    if differ:
        lines += ['', '| Protocol | On the board | In the simulation |', '| --- | --- | --- |']
        for k in differ:
            say = lambda r: r['result'] + ''.join(': ' + r[n] for n in ('why', 'speaks', 'listens') if n in r)
            lines.append('| %d, %s | %s | %s |' % (k, row[k]['board'], say(row[k]), say(simulated[k])))
    control = [r['control'] for r in row.values() if 'control' in r]
    tried = {n: [c[n] for c in control if n in c and c[n] != 'does not fit'] for n in ('changed', 'other')}
    good = [r for r in row.values() if r['result'] == 'learned']
    refused, sent = (sum(r['inverted'][n] for r in good if r['check']) for n in (0, 1))
    lines += ['', '- **Controls.** With one detail of the learned sheet changed the exam failed %d of %d times, and with the sheet of another protocol %d of %d times.' % (
        tried['changed'].count('caught'), len(tried['changed']), tried['other'].count('caught'), len(tried['other'])),
        '- **Damaged frames of the chip.** One payload bit was inverted in each frame that it had sent. Of the %s frames with a check, the inventor refused %s. In the others the check does not notice that bit.' % (
            format(sent, ','), format(refused, ',')),
        '- **No check.** For %d of the %d learned protocols no check covers the damage in the frames that the chip heard, so the inventor accepts them too. That half of the exam shows nothing there.' % (
            sum(r['refuses'] == 0 for r in good), len(good)),
        '- **Done again because of the Pi:** %d times, and never more than %s for one protocol.' % (sum(r['again'] for r in row.values()), max(r['again'] for r in row.values())),
        '- **Edges** that the chip timed on the real wire: %s.' % format(sum(r.get('edges', 0) for r in row.values()), ',')]
    return lines


def runs(t):
    """Every run on a board that this page keeps a line for, also the bad ones. For scripts/evidence.py too."""
    size = lambda by: sum(map(len, by.values()))
    learn = learned()
    return {
        'Recordings played, %s on each board' % format(sum(t['all'].values()), ','): t['played'],
        'Recordings with one planted error, to see that a board notices': t['control'],
        'Tests with Linux, GDB and the self-test': sum(size(by) for by in t['live'].values()) + sum(len(a) + len(b) for a, b in t['again']['tests'].values()),
        'Random C programs, traced from the wire to a line': sum(size(by) for by in t['lines'].values()) + size(t['again']['lines']) + size(t['again']['kept']),
        'Invented protocols to learn from the wire': sum(bool(r['board']) for r in learn['row'].values()) if learn else 0,
        'Tests with the flash memory, `pymodbus` and `ir-ctl`': size(t['card']) + size(t['others'])}


def numbers(t, boards):
    every = runs(t)
    return ['**In numbers:** %d boards, and %s recorded runs on them.' % (len(boards), format(sum(every.values()), ',')), '',
            '| Kind of run | Runs |', '| --- | --- |'] + ['| %s | %s |' % (k, format(n, ',')) for k, n in every.items()] + [
            '| **Together** | **%s** |' % format(sum(every.values()), ','), '',
            'Rehearsals and the first build are not in it. The kinds are very different, so the sum says how much was run and not how well it went. The results follow.', '']


def render():
    t = totals()
    boards = sorted(set(t['by']) | {b for run in t['live'].values() for b in run})
    lines = numbers(t, boards) + ['**Linux and GDB**, run %s of %d, the last one in which Linux had the pins of every board, at 60 MHz:' % (t['last'], len(t['live'])), '',
             '| Test | ' + ' | '.join(boards) + ' |', '| --- |' + ' --- |' * len(boards)]
    now = t['live'][t['last']]
    for test in dict.fromkeys(r['test'] for by in now.values() for r in by):
        said = [next((r['result'] for r in now.get(b, []) if r['test'] == test), 'not run') for b in boards]
        lines.append('| %s | %s |' % (test, ' | '.join(w if w in ('pass', 'not run') else '**fail**' for w in said)))
    lines += ['', 'All runs, with the tests that failed:', '', '| Run | Passed | Failed |', '| --- | --- | --- |']
    for k, by in t['live'].items():
        every = [(b, r) for b in by for r in by[b]]
        bad = ['%s on %s' % (r['test'], b) for b, r in every if r['result'] != 'pass']
        note = ' (Linux did not get the pins there, [below](#what-went-wrong-on-the-way))' if read('live', k, 'pins.txt') else ''
        lines.append('| %s | %d of %d on %d boards | %s%s |' % (k, len(every) - len(bad), len(every), len(by), ', '.join(bad) or 'none', note))
    lines += ['', '**Replay.** Every clock of a recording is compared, on all 24 output bits:', '',
              '| Group | Recordings | No difference | ' + ' | '.join(t['by']) + ' |', '| --- | --- | --- |' + ' --- |' * len(t['by'])]
    for g in GROUPS:
        lines.append('| %s | %d | %d | %s |' % (g, t['all'][g], t['good'][g], ' | '.join(str(by[g]) for by in t['by'].values())))
    lines += ['| **Together** | **%d** | **%d** | %s |' % (sum(t['all'].values()), sum(t['good'].values()), ' | '.join(
        '**%d**' % sum(by.values()) for by in t['by'].values())), '',
        'The columns of the boards say how many recordings each one played. Together they compared %s clocks, and %s. '
        'The %d recordings of devices come from %d files, because one long file is in two parts and one is there a second time with repaired pulses. The boards also got %s recordings '
        'with one planted error, and reported every one at the right clock.' % (
            format(t['clocks'], ','), '%s differ' % format(t['wrong'], ',') if t['wrong'] else 'none differs', t['all']['Recordings'], t['devices'],
            format(t['control'], ','))]
    if t['card']:
        lines += ['', '**The flash memory of the card**, a real part. Right pieces of 100:', '', '| Speed | Maker and type | ' + ' | '.join(t['card']) + ' |',
                  '| --- | --- |' + ' --- |' * len(t['card'])]
        for k, speed in enumerate(r['speed'] for r in next(iter(t['card'].values()))):
            row = [rs[k] for rs in t['card'].values()]
            lines.append('| %s | `%s` | %s |' % (speed, '`, `'.join(sorted({r['id'] for r in row})), ' | '.join(
                '%d%s' % (r['right'], '' if r['result'] == 'pass' else ', **fail**') for r in row)))
        every = [r for rs in t['card'].values() for r in rs]
        lines += ['', 'Together %d of %d pieces, %s bytes, are what openFPGALoader read.' % (
            sum(r['right'] for r in every), sum(r['reads'] for r in every), format(sum(r['bytes'] for r in every), ','))]
    if t['others']:
        lines += ['', '**Modbus and keys from Linux:**', '', '| Test | What | ' + ' | '.join(t['others']) + ' |', '| --- | --- |' + ' --- |' * len(t['others'])]
        for test, count, what in (('modbus', 'requests', 'requests of `pymodbus` answered'), ('remote', 'keys', 'infrared keys of `ir-ctl` read')):
            row = {b: next(r for r in rs if r['test'] == test) for b, rs in t['others'].items()}
            lines.append('| %s | %d %s | %s |' % (test, sum(sum(r[count].values()) for r in row.values() if r['result'] == 'pass'), what, ' | '.join(
                'pass' if r['result'] == 'pass' else '**fail**' for r in row.values())))
    for run, title in ('lines', 'the first run'), ('lines-2', 'the second run, with a register position for each device'):
        boards = t['lines'][run]
        if not boards:
            continue
        every = [(b, r) for b in boards for r in boards[b]]
        lines += ['', '**From a byte to the line of C, on Linux**, %s:' % title, '', '| Board | Programs | Bytes | Right process | Right line | Whole call stack |',
                  '| --- | --- | --- | --- | --- | --- |']
        for name, some in [(b, [r for b2, r in every if b2 == b]) for b in boards] + [('**Together**', [r for _, r in every])]:
            lines.append('| %s | %d | %s |' % (name, len(some), ' | '.join(str(sum(r[k] for r in some)) for k in ('bytes', 'pid', 'line', 'stack'))))
    new = t['again']
    if new['tests']:
        good = lambda some: '%d of %d' % (sum(r['result'] == 'pass' for r in some), len(some))
        lines += ['', '**The programs that were repaired later**, by [rules of their own](again/README.md):', '',
                  '| Board | The tests of `all.sh` | GDB on I2C and `humidity`, ten times each |', '| --- | --- | --- |'] + [
                  '| %s | %s | %s |' % (b, good(one), good(ten)) for b, (one, ten) in new['tests'].items()]
        lines += ['', '| From a byte to the line of C | Programs | Bytes | Right process | Right line | Whole call stack |', '| --- | --- | --- | --- | --- | --- |']
        for title, by in ('compiled as before', new['lines']), ('compiled so that every call stays', new['kept']):
            some = [r for b in by.values() for r in b]
            if some:
                lines.append('| %s | %d | %s |' % (title, len(some), ' | '.join(str(sum(r[k] for r in some)) for k in ('bytes', 'pid', 'line', 'stack'))))
    learn = learned()
    if learn:
        lines += [''] + learning(learn)
    return '\n'.join(lines)


def simulation(folder, run, commit):
    rows = []
    for path in glob.glob(os.path.join(folder, '**', 'part-*.json'), recursive=True):
        with open(path) as f:
            rows += [{k: v for k, v in r.items() if k != 'sheet'} for r in json.load(f)]
    rows.sort(key=lambda r: r['index'])
    assert [r['index'] for r in rows] == list(range(1, NUMBER + 1)), 'not every protocol once'
    with open(os.path.join(HERE, 'results', 'learn', 'beacon.json')) as f:
        about = dict(key=json.load(f)['randomness'], run=run, commit=commit)
    with open(os.path.join(HERE, 'results', 'learn', 'simulation.json'), 'w', newline='\n') as f:
        f.write('{"about": %s,\n"rows": [\n%s\n]}\n' % (json.dumps(about), ',\n'.join(map(json.dumps, rows))))


def main():
    if '--simulation' in sys.argv:
        return simulation(*sys.argv[2:])
    page = open(PAGE, encoding='utf-8').read()
    a, b = page.index(BEGIN) + len(BEGIN), page.index(END)
    new = page[:a] + '\n' + render() + '\n' + page[b:]
    if '--check' in sys.argv:
        if new != page:
            sys.exit('fpga/acorn/README.md is stale: run fpga/acorn/results.py')
        return
    with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)
    print(render())


if __name__ == '__main__':
    main()
