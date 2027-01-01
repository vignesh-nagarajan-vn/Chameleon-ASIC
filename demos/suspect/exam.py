"""The exam of rules.md: bugs that others had already fixed, with nothing known but the symptom.

    python3 exam.py record [NAME...]        the runs on the simulated board, one after the other
    python3 exam.py live [NAME...]          the same bugs in GDB: the chip holds the suspicious byte
    python3 exam.py score                   compares, and writes results/LIST.json
    python3 exam.py page [--check]          writes the tables of README.md from results/

    --list FILE --build DIR     another list, in the format of ../real-bugs/bugs.toml, with its
                                programs DIR/NAME-before.elf and -after.elf and its sources in DIR/src.
                                Without it: the list of ../real-bugs
    --bus                       the bugs of bus.toml and the faults of planted.c
    --readings                  false stops only: the drivers of ../wrong-bytes, which read sensors
"""

import importlib.util
import json
import os
import pathlib
import re
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import busrules     # noqa: E402
import goodrun      # noqa: E402
import runs         # noqa: E402
import sheet        # noqa: E402
import suspect      # noqa: E402

GOOD, BUG, AGAIN, WARM = (1, 2), 4, (3, 5, 6), 7        # the seeds of the runs
SHEETS = {'lp5562': 'lp5562', 'tmag5273': 'tmag5273', 'bq274xx': 'bq27441', 'bq274xx_energy': 'bq27441'}
READINGS = ('ina219', 'bmp180', 'th02', 'dht20', 'ens210', 'max17262', 'pmsa003i', 'bq27z746')
TRIED = READINGS[:4]                                    # the tool was written with these
READING_SEEDS = range(3, 11)
PORT = int(os.environ.get('PORT', 9600))
JOBS = int(os.environ.get('JOBS', 2))


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


class List:
    def __init__(self, file, build):
        self.bugs = tomllib.loads(pathlib.Path(file).read_text())['bug']
        self.build = pathlib.Path(build)
        self.name = 'first' if 'author' not in pathlib.Path(file).resolve().parts else 'second'
        self.place = runs.BUILD / 'exam' / self.name

    def elf(self, bug, side):
        return self.build / ('%s-%s.elf' % (bug['name'], side))

    def trace(self, bug, run):
        return runs.load(self.place / bug['name'] / run / 'trace.json')


def jobs(work, rows):
    """All rows, JOBS at once. One that fails does not end the others."""
    def safe(row):
        began = time.monotonic()
        try:
            work(row)
            print('exam.py: %s, %.0f s' % (row['name'], time.monotonic() - began), flush=True)
            return True
        except Exception as problem:
            print('exam.py: %s: %r' % (row['name'], problem), flush=True)
            return False
    with ThreadPoolExecutor(JOBS) as pool:
        return all(list(pool.map(safe, rows)))


# The runs -------------------------------------------------------------------------
def record(rows, names):
    def one(bug):
        place, device = rows.place / bug['name'], bug['name']
        before, after = rows.elf(bug, 'before'), rows.elf(bug, 'after')
        for seed in GOOD:
            last = runs.run(device, after, place / ('good%d' % seed), seed)
        learn(place)
        runs.run(device, before, place / 'bug', BUG)
        for seed in AGAIN:
            runs.run(device, after, place / ('again%d' % seed), seed)
        runs.run(device, after, place / 'warm', WARM, runs.kept(last))
    return jobs(one, [b for b in rows.bugs if not names or b['name'] in names])


def learn(place):
    (place / 'good.json').write_text(json.dumps({'kind': 'good runs', 'runs': [
        runs.load(place / ('good%d' % seed) / 'trace.json') for seed in GOOD]}) + '\n')


def record_readings(names=()):
    def one(row):
        for seed in (*GOOD, *READING_SEEDS):
            runs.run(row['name'], runs.BUILD / 'readings' / (row['name'] + '.elf'), runs.BUILD / 'exam/readings' / row['name'] / str(seed), seed)
    return jobs(one, [dict(name=name) for name in READINGS if not names or name in names])


def bus_rows():
    bugs = tomllib.loads((HERE / 'bus.toml').read_text())['bug']
    return bugs, [dict(name='planted-%d' % n, rule=rule, device='tcs37727') for n, rule in enumerate(('', 'bus busy', 'data', 'low', 'setup'))]


def record_bus():
    bugs, planted = bus_rows()

    def one(row):
        if 'device' in row:
            runs.run(row['device'], runs.BUILD / (row['name'] + '.elf'), runs.BUILD / 'exam/bus' / row['name'], BUG)
        else:
            for side in 'before', 'after':
                runs.run(row['name'].removesuffix('-time'), runs.BUILD / ('%s-%s.elf' % (row['name'], side)), runs.BUILD / 'exam/bus' / (row['name'] + '-' + side), BUG)
    return jobs(one, bugs + planted)


# In GDB ---------------------------------------------------------------------------
def live(rows, names):
    sys.path.insert(0, str(HERE.parent / 'real-bugs'))
    session = module('first_run', HERE.parent / 'real-bugs' / 'run.py')
    session.B = runs.BUILD
    os.environ['SEED'], os.environ['KEEP'] = str(BUG), ''

    def one(row):
        bug, n = row['bug'], row['n']
        place = rows.place / bug['name']
        script = ['set pagination off', 'set confirm off', 'set remotetimeout 120', 'set trust-readonly-sections on',
                  'source %s' % (HERE.parent / 'real-bugs' / 'stop.py'), 'load', 'monitor suspect %s' % (place / 'good.json'),
                  'tbreak finished', 'echo @stop\\n', 'continue', 'report', 'echo @chain\\n', 'monitor author', 'echo @state\\n', 'monitor suspect', 'echo @end\\n']
        session.session(place / 'live', rows.elf(bug, 'before'), bug['name'], script, PORT + 3 * n)
        said = (place / 'live' / 'gdb.txt').read_text()
        found = json.loads(re.search(r'^@@(.*)$', said, re.M)[1])
        words = re.search(r'^(Suspicious: .*)$', said, re.M)
        chain = re.search(r'^@chain\n(.*?)^@state', said, re.M | re.S)[1]
        (place / 'live.json').write_text(json.dumps(dict(
            byte=found['byte'] if words else None, said=words and words[1], state=re.search(r'^@state\n(.*?)^@end', said, re.M | re.S)[1].strip(),
            stack=[[file, line] for _, file, line, _ in found['stack'] if file != '?'] if words else [],
            chain=[[file, int(line)] for file, line in re.findall(r' at ([^ ]+):(\d+), in ', chain)]), indent=1) + '\n')
    todo = [dict(name=b['name'], bug=b, n=n) for n, b in enumerate(rows.bugs) if not names or b['name'] in names]
    return jobs(one, todo)


# The score ------------------------------------------------------------------------
def target(bug, events, known=()):
    """The number of the wrong byte in this run, or None if the program does not send it (rules.md).

    known: the number where GDB stopped in ../real-bugs, for the list that has no `nth`, or None if
    the program sends no wrong byte. A place can rightly get
    the same value earlier, as in lp5562, where the light goes on before it goes off."""
    if known is None:
        return None
    if known:
        device, read, *place, value = events[known - 1]
        assert [device, *place] == bug['at'] and not read and value == bug['wrong'], bug['name']
        return known
    device, register, index = bug['at']
    here = [(n, e[4]) for n, e in enumerate(events, 1) if not e[1] and [e[0], *e[2:4]] == [device, register, index]]
    if 'nth' in bug:
        here = here[bug['nth'] - 1:bug['nth']]
    return next((n for n, value in here if value == bug['wrong']), None)


def names_it(found, bug):
    """Does this message say that the byte of the bug is missing?"""
    return any(e and [e[0], e[2]] == bug['at'][:2] and not e[1] for e in found.expected)


def verdict(found, bug, number):
    """Where the first stop is."""
    if not found:
        return 'never'
    first = found[0]
    if number is None:
        return 'missing byte named' if first.kind in ('missing', 'end', 'message', 'value') and names_it(first, bug) else 'somewhere else'
    return 'at the byte' if first.byte == number else 'earlier' if first.byte < number else 'later'


def in_fix(bug, rows, places):
    """Is one of these lines in code that the fix changed? By the rules of ../real-bugs/score.py."""
    score = module('fix_score', HERE.parent / 'real-bugs' / 'score.py')
    import difflib
    root = rows.build / 'src' / bug['name']
    texts = [{str(p.relative_to(root / side)): p.read_text() for p in sorted((root / side).rglob('*.[ch]'))} for side in ('before', 'after')]
    old, new = texts
    changes = score.read_diff(''.join('\n'.join(difflib.unified_diff(
        old.get(p, '').split('\n'), new.get(p, '').split('\n'), 'a/' + p, 'b/' + p, lineterm='', n=3)) + '\n'
        for p in sorted(old.keys() | new.keys()) if old.get(p) != new.get(p)))
    for named, line in places:
        fits = [p for p in old if p == named or p.endswith('/' + named) or named.endswith('/' + p)]
        if len(fits) == 1 and 1 <= line <= old[fits[0]].count('\n') + 1 and score.score(fits[0], line, old, changes) != 'Elsewhere':
            return True
    return False


def short(found):
    return [str(s) for s in found[:5]]


def score(rows):
    out = {}
    known = {b['name']: b.get('byte') for b in json.loads((HERE.parent / 'real-bugs/results.json').read_text()).values()} if rows.name == 'first' else {}
    for bug in rows.bugs:
        name = bug['name']
        place = rows.place / name
        if not (place / 'warm' / 'trace.json').exists():
            continue
        events = rows.trace(bug, 'bug')
        number = target(bug, events, known.get(name, ()))
        picture = goodrun.Picture([rows.trace(bug, 'good%d' % seed) for seed in GOOD])

        def against(run):
            return suspect.look(goodrun.Watch(picture), rows.trace(bug, run))
        found = against('bug')
        fixed = [against('again%d' % seed) for seed in AGAIN]
        warm = against('warm')
        pushed = target(bug, events)                # as the score was before the run. The page says where it differs
        row = out[name] = dict(target=number, pushed=verdict(found, bug, pushed), good=dict(
            verdict=verdict(found, bug, number), first=found[0].byte if found else None, said=short(found), suspicious=len(found),
            unchecked=picture.unchecked(), vary=varying(picture), differ=rows.trace(bug, 'good1') != rows.trace(bug, 'good2'), fixed=sum(map(bool, fixed)), of=len(fixed),
            fixed_said=short(sum(fixed, [])), warm=short(warm)))
        if (place / 'live.json').exists():
            live = json.loads((place / 'live.json').read_text())
            last = found[0].kind == 'end' if found else True         # nothing to stop at: `monitor suspect` at the end says it
            row['live'] = dict(byte=live['byte'], said=live['said'], same=live['byte'] == (None if last else found[0].byte) and (
                not last or not found or found[0].text in live['state']), stack=in_fix(bug, rows, live['stack']), chain=in_fix(bug, rows, live['chain']))
        if name in SHEETS:
            rules = sheet.Sheet((HERE / 'sheets' / (SHEETS[name] + '.txt')).read_text())
            found = suspect.look(sheet.Watch(rules), events)
            runs_ = [suspect.look(sheet.Watch(rules), rows.trace(bug, 'again%d' % seed)) for seed in AGAIN]
            row['sheet'] = dict(file=SHEETS[name], verdict=verdict(found, bug, number), said=short(found), fixed=sum(map(bool, runs_)), of=len(runs_),
                                fixed_said=short(runs_[0]), planted=planted(rules, rows.trace(bug, 'again%d' % AGAIN[0])))
        row['bus'] = {side: [str(f) for f in busrules.look(place / run / 'lines.txt', rows.elf(bug, elf))]
                      for side, run, elf in (('before', 'bug', 'before'), ('after', 'again%d' % AGAIN[0], 'after'))}
        print('exam.py: %-18s %-12s %s' % (name, row['good']['verdict'], found[0] if found else ''), flush=True)
    save(rows.name, out)


def varying(picture):
    """How many places differ between the good runs: [bytes from a device, bytes to a device]."""
    out = [0, 0]
    for node in picture.nodes:
        out[not node.key[1]] += sum(len({m.values[k] for m in node.seen}) > 1 for k in range(node.key[3]))
    return out


def planted(rules, events):
    """Every byte to the device becomes each of the 255 other values, one at a time: (noticed at this byte, tried)."""
    noticed = tried = 0
    watcher = sheet.Watch(rules)
    for event in events:
        if not event[1] and event[0] == rules.device:
            for value in range(256):
                if value != event[4]:
                    again = sheet.Watch(rules)
                    again.now = dict(watcher.now)
                    noticed += again.feed((*event[:4], value)) is not None
                    tried += 1
        watcher.feed(event)
    return noticed, tried


def score_readings(names=()):
    out = {}
    for name in names or READINGS:
        place = runs.BUILD / 'exam/readings' / name
        good = [runs.load(place / str(seed) / 'trace.json') for seed in GOOD]
        picture = goodrun.Picture(good)
        found = [suspect.look(goodrun.Watch(picture), runs.load(place / str(seed) / 'trace.json')) for seed in READING_SEEDS]
        out[name] = dict(tried=name in TRIED, stops=sum(map(bool, found)), runs=len(found), said=short(sum(found, [])), unchecked=picture.unchecked(),
                         lengths=sorted({len(runs.load(place / str(seed) / 'trace.json')) for seed in (*GOOD, *READING_SEEDS)}))
    save('readings', out)


def score_bus():
    bugs, faults = bus_rows()
    out = {}

    def look(row, name):
        lines = runs.BUILD / 'exam/bus' / name / 'lines.txt'
        found = busrules.look(lines, runs.BUILD / (name + '.elf'))
        if row['rule'] == 'bus free':
            limit = sheet.Sheet((HERE / 'sheets/bq27441.txt').read_text())
            found += limit.times(lines)
        return dict(hit=any(f.kind == row['rule'] for f in found), places=len(found), said=short(found))
    for bug in bugs:
        out[bug['name']] = dict(rule=bug['rule'], planted=False, before=look(bug, bug['name'] + '-before'), after=look(bug, bug['name'] + '-after'))
    for fault in faults:
        out[fault['name']] = dict(rule=fault['rule'], planted=True, before=look(fault, fault['name']))
    save('bus', out)


def save(name, out):
    (HERE / 'results').mkdir(exist_ok=True)
    (HERE / 'results' / (name + '.json')).write_text(json.dumps(out, indent=1) + '\n')


if __name__ == '__main__':
    import page
    args = sys.argv[1:]
    options = {}
    for word in '--list', '--build':
        if word in args:
            n = args.index(word)
            options[word] = args[n + 1]
            del args[n:n + 2]
    flags = [a for a in args if a.startswith('--')]
    what, *names = [a for a in args if not a.startswith('--')] or ['']
    if what == 'page':
        sys.exit(page.main('--check' in flags))
    if '--bus' in flags:
        sys.exit(not {'record': record_bus, 'score': lambda: score_bus() or True}[what]())
    if '--readings' in flags:
        sys.exit(not {'record': record_readings, 'score': lambda names: score_readings(names) or True}[what](names))
    rows = List(options.get('--list', HERE.parent / 'real-bugs/bugs.toml'), options.get('--build', runs.BUGS))
    if what not in ('record', 'live', 'score'):
        sys.exit(__doc__)
    sys.exit(not {'record': record, 'live': live, 'score': lambda rows, names: score(rows) or True}[what](rows, names))
