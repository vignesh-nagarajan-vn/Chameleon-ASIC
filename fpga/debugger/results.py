"""What happened on the board, and the tables of README.md. Nobody types a result.

    python3 results.py step RUN STEP    one word for pi/all.sh: ok or FAIL. The checks go to standard error
    python3 results.py read FILE...     judges debugger-HOST.tar.xz of pi/all.sh again, from its raw logs: every check,
                                        and whether each bug ended as the simulation predicts. --all: fails also if
                                        a step is in none of the files
    python3 results.py predict          writes what the simulation predicts into README.md, before any run
    python3 results.py page             writes the results into README.md, from every file in results/
    python3 results.py check            fails if one of these tables is stale

The judges are the ones of the demos, as they are: demos/wire-to-code/judge.py and demos/real-bugs/judge.py. This
file adds one check to each run: the recording on the wires is complete, and only one side drove each wire.
"""

import contextlib
import importlib.util
import json
import os
import pathlib
import re
import sys
import tarfile
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
README = HERE / 'README.md'
SCENES = {'session': 'Thermostat, GDB goes back to the earlier write', 'fixed': 'The repaired thermostat, a control',
          'zephyr': "The same on Zephyr's I2C driver", 'zephyr-fixed': 'Its repaired program, a control',
          'live': 'GDB connects while the program runs', 'letgo': 'The debugger lets go of the bus',
          'zephyr-letgo': "The same on Zephyr's I2C driver"}
WITNESS = 'the Raspberry Pi recorded every edge that the FPGA counted'
ALONE = 'the FPGA saw no fight on the wires'


def module(folder, name):
    sys.path.insert(0, str(ROOT / 'demos' / folder))
    spec = importlib.util.spec_from_file_location(folder.replace('-', '_') + '_' + name, ROOT / 'demos' / folder / (name + '.py'))
    out = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(out)
    return out


def witness(folder):
    try:
        w = json.loads((folder / 'witness.json').read_text())
    except (OSError, ValueError):
        return {WITNESS: False, ALONE: False}
    return {WITNESS: w['complete'], ALONE: not w['clash']}


def scene(run, name, folder='w2c'):
    """The checks of one scene: {text: bool}. Judging needs files that a run which was cut off does not have."""
    w2c = module('wire-to-code', 'judge')
    found = {}
    w2c.verdict = lambda checks: found.update(checks) or not all(checks.values())
    kind = 'session' if name == 'planted-device' else name
    where = run / folder
    if name != kind:                            # the judge looks for a folder with the name of the scene
        where = pathlib.Path(tempfile.mkdtemp())
        (where / kind).symlink_to((run / folder / name).resolve())
    try:
        with contextlib.redirect_stdout(sys.stderr):
            w2c.main(str(where), kind)
    except Exception as problem:
        return {'the run left something to judge (%s)' % type(problem).__name__: False}
    return {**{k: bool(v) for k, v in found.items()}, **witness(run / folder / name)}


def bug(run, name):
    os.environ['B'] = str(run / 'rb')
    judge = module('real-bugs', 'judge')
    entry = next(b for b in judge.bugs() if b['name'] == name)
    try:
        out = judge.judge(entry)
    except Exception as problem:
        return dict(name=name, checks={'the run left something to judge (%s)' % type(problem).__name__: False})
    for side in 'before', 'after':
        for text, ok in witness(run / 'rb' / ('%s-%s' % (name, side))).items():
            out['checks']['%s, %s the fix' % (text, side)] = ok
    out['silent'] = name in judge.SILENT
    return out


def planted(run, name):
    if name == 'planted-list':
        log = (run / 'log' / 'planted-list.txt')
        text = log.read_text() if log.exists() else ''
        return {'GDB ran past the bug and stopped after the fix, as the wrong list says': 'swapped in the list: as expected' in text}
    checks = scene(run, name, 'planted')
    return {'the recording is complete': all(checks.pop(k, False) for k in (WITNESS, ALONE)),
            'the judge noticed the wrong device': len(checks) > 1 and not all(checks.values())}


def judged(run, name):
    if name == 'check':
        log = run / 'log' / 'check.txt'
        return {'words and wires': log.exists() and '"check": "pass"' in log.read_text()}
    if name in SCENES:
        return scene(run, name)
    return planted(run, name) if name.startswith('planted') else bug(run, name)['checks']


def listed():
    return module('real-bugs', 'fetch').bugs('zephyr')     # the 20 of list.md. The other two came later, by another list


def everything(run):
    """All of one board, from the raw files."""
    names = [b['name'] for b in listed()]
    steps = {}
    for row in (run / 'steps.tsv').read_text().splitlines():
        at, name, seconds, code = row.split('\t')
        if seconds == 'put aside':
            steps.setdefault('aside', []).append((name, code))
        else:
            steps[name] = (at, int(seconds), int(code))
    setup = (run / 'setup.txt').read_text()
    out = dict(steps=steps, started=re.search(r'^started (.*)$', setup, re.M)[1], host=re.search(r'^host (.*)$', setup, re.M)[1],
               simulated='simulated: no' not in setup, bugs={}, scenes={}, planted={}, check=judged(run, 'check'))
    for name in names:
        if name in steps:
            out['bugs'][name] = bug(run, name)
    for name in SCENES:
        if name in steps:
            out['scenes'][name] = scene(run, name)
    for name in 'planted-device', 'planted-list':
        if name in steps:
            out['planted'][name] = planted(run, name)
    out['complete'] = all(n in steps for n in ['check', *SCENES, 'planted-device', 'planted-list', *names])
    out['edges'] = out['seconds'] = out['repeats'] = 0
    for f in [*run.glob('w2c/*/witness.json'), *run.glob('rb/*/witness.json')]:
        w = json.loads(f.read_text())
        out['edges'] += sum(w['recorded'])
        out['repeats'] += w['repeats']
    out['seconds'] = sum(v[1] for k, v in steps.items() if k != 'aside')
    return out


def opened(file):
    """The raw files of pi/all.sh, together with the programs and sources that the judges read."""
    folder = pathlib.Path(tempfile.mkdtemp())
    with tarfile.open(file) as t:
        t.extractall(folder, filter='data')
    run = next(folder.iterdir())
    with tarfile.open(HERE / 'pi' / 'programs.tar.xz') as t:
        t.extractall(folder / 'kit', filter='data')
    for kind in 'rb', 'w2c':
        for f in (folder / 'kit' / 'programs' / kind).iterdir():
            (run / kind).mkdir(exist_ok=True)
            f.rename(run / kind / f.name)
    return run


# --- the tables ---

def predicted():
    return json.loads((ROOT / 'demos' / 'real-bugs' / 'results.json').read_text())


def words(r):
    """(byte, innermost line, call stack) as the tables say it"""
    if 'score' not in r:
        return None
    return '`0x%02X`' % r['value'], '%s:%d' % (r['named'][0][1].rpartition('/')[2], r['named'][0][2]), r['score'], r['best']


def prediction():
    rows = ['| Bug | Wrong byte | Line of the driver | Innermost line | Call stack | After the fix |', '|---|---|---|---|---|---|']
    kept, near, stack = predicted(), 0, 0
    for b in listed():
        w = words(kept[b['name']])
        if not w:
            rows.append('| `%s` | none | GDB does not stop | | | GDB does not stop |' % b['name'])
            continue
        near += w[2] != 'Elsewhere'
        stack += w[3] != 'Elsewhere'
        rows.append('| `%s` | %s | `%s` | %s | %s | GDB does not stop, `0x%02X` |' % (b['name'], *w, b['right']))
    n = sum('score' in kept[b['name']] for b in listed())
    return '\n'.join([*rows, '', 'So on the board I expect %d stops, %d of them with the changed code on the call stack and %d with '
                      'the innermost line of the driver in it.' % (n, stack, near)])


def results():
    files = sorted((HERE / 'results').glob('*.tar.xz'))
    runs = sorted((everything(opened(f)) for f in files), key=lambda r: r['started'])
    if not runs:
        return 'No run on a board yet.'
    first = next((r for r in runs if r['complete']), None)
    out, kept = [], predicted()
    out += ['| Run | Started (UTC) | Steps | Self-test | Scenes | Bugs as judged | Planted faults noticed | Edges recorded | Put aside | Minutes |',
            '|---|---|---|---|---|---|---|---|---|---|']
    for r in runs:
        out.append('| %s%s | %s | %s | %s | %d of %d | %d of %d | %d of %d | %s | %d | %d |' % (
            '`%s`' % r['host'], ' (**simulated**)' if r['simulated'] else '', r['started'], 'all' if r['complete'] else 'not all',
            'not run' if 'check' not in r['steps'] else 'pass' if all(r['check'].values()) else '**fail**',
            sum(all(c.values()) for c in r['scenes'].values()), len(r['scenes']),
            sum(all(b['checks'].values()) for b in r['bugs'].values()), len(r['bugs']),
            sum(all(c.values()) for c in r['planted'].values()), len(r['planted']),
            '{:,}'.format(r['edges']), len(r['steps'].get('aside', [])), round(r['seconds'] / 60)))
    for r in runs:
        for name, why in r['steps'].get('aside', []):
            out.append('\nPut aside on `%s`: `%s`, because %s.' % (r['host'], name, why))
    shown = first or runs[0]
    out += ['', '%s, on `%s`:' % ('The first complete run' if first else 'No run was complete. This is what the first one has', shown['host']), '',
            '| Bug | Wrong byte | Line of the driver | Innermost line | Call stack | As the simulation | Checks |', '|---|---|---|---|---|---|---|']
    stops = near = stack = same = 0
    for name, r in shown['bugs'].items():
        failed = [text for text, ok in r['checks'].items() if not ok]
        w, p = words(r), words(kept[name])
        fine = not failed and w == p
        same += fine
        if w and not failed:
            stops, near, stack = stops + 1, near + (w[2] != 'Elsewhere'), stack + (w[3] != 'Elsewhere')
        cells = '%s | `%s` | %s | %s' % w if w else 'none | GDB did not stop | | ' if r.get('silent') and not failed else '? | | | '
        out.append('| `%s` | %s | %s | %s |' % (name, cells, 'yes' if fine else '**no**', 'all %d' % len(r['checks']) if not failed
                                                else '**failed**: ' + '; '.join(failed)))
    out += ['', '%d wrong bytes stopped with every check passed. The changed code was on the call stack in **%d** and held the innermost line of '
            'the driver in **%d**. %d of %d bugs ended as the simulation predicts.' % (stops, stack, near, same, len(shown['bugs'])), '',
            '| Scene | Checks |', '|---|---|']
    for name, checks in [*shown['scenes'].items(), *shown['planted'].items()]:
        failed = [text for text, ok in checks.items() if not ok]
        title = SCENES.get(name) or {'planted-device': 'Planted: the sensor holds a wrong value', 'planted-list': 'Planted: right and wrong byte swapped in the list'}[name]
        out.append('| %s | %s |' % (title, 'all %d' % len(checks) if not failed else '**failed**: ' + '; '.join(failed)))
    return '\n'.join(out)


def paged(text, name, table):
    start, end = '<!-- %s: results.py -->\n' % name, '\n<!-- end of %s -->' % name
    head, _, rest = text.partition(start)
    _, _, tail = rest.partition(end)
    assert tail, 'README.md has no place for ' + name
    return head + start + table + end + tail


def main(command, *arguments):
    if command == 'step':
        checks = judged(pathlib.Path(arguments[0]), arguments[1])
        print('\n' + arguments[1], file=sys.stderr)
        for text, ok in checks.items():
            print('  %-4s %s' % ('ok' if ok else 'FAIL', text), file=sys.stderr)
        print('ok' if all(checks.values()) else 'FAIL')
        return False
    if command == 'read':
        bad, seen, kept = False, set(), predicted()
        for file in arguments:
            if file == '--all':
                continue
            r = everything(opened(file))
            seen |= set(r['steps']) - {'aside'}
            for name, b in r['bugs'].items():
                b['checks']['it ended as the simulation predicts'] = words(b) == words(kept[name])
            for name, checks in [*([('check', r['check'])] if 'check' in r['steps'] else []), *r['scenes'].items(), *r['planted'].items(), *((n, b['checks']) for n, b in r['bugs'].items())]:
                bad |= not all(checks.values())
                print('\n' + name)
                for text, ok in checks.items():
                    print('  %-4s %s' % ('ok' if ok else 'FAIL', text))
        missing = {'check', *SCENES, 'planted-device', 'planted-list', *(b['name'] for b in listed())} - seen
        print('\n%s' % ('Something failed' if bad else 'Every check passed'), 'in %d steps%s' % (len(seen), ', and these were not run: ' + ' '.join(sorted(missing)) if missing else ''))
        return bad or '--all' in arguments and bool(missing)
    text = README.read_text()
    fresh = text
    if command in ('predict', 'check'):
        fresh = paged(fresh, 'prediction', prediction())
    if command in ('page', 'check'):
        fresh = paged(fresh, 'results', results())
    if command == 'check':
        print('results.py: the tables of README.md are', 'up to date' if fresh == text else 'STALE')
        return fresh != text
    README.write_text(fresh)
    return False


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in ('step', 'read', 'predict', 'page', 'check'):
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
