"""The page "Who Computed It?" of the website.

    python3 playground/who.py            after demos/author/exam/run.py and bytes.py

Takes three bugs of the exam in demos/author, where the call stack does not show the
code that was repaired: the levels of the wires, what GDB and the debugger answered, the
driver before the fix and the fix. Writes playground/web/who-NAME.json. Only SAW is
written by hand, from what each fix says. test_code.mjs reads the result again and
compares it with demos/author/exam/answers and results.json.
"""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXAM = ROOT / 'demos/author/exam'
BUILD = EXAM / 'build'
sys.path[:0] = [str(ROOT / 'playground'), str(ROOT / 'demos/real-bugs')]
SAW = {
    'ads1119': ('converter', 'A converter is told to measure with a gain of 4 against its own reference. It gets settings of 0 instead.'),
    'bmi160': ('motion sensor', 'A motion sensor is set to 250 degrees per second. It stays at its widest range, 2000.'),
    'nx_mpu60x0': ('motion sensor', 'A motion sensor should start with a range of 1000 degrees per second. It gets the smallest, 250.'),
}
SOURCE = {'zephyr': ('zephyrproject-rtos/zephyr', 'Zephyr'), 'nuttx': ('apache/nuttx', 'NuttX')}
STEP = re.compile(r'^(.*) at (\S+):(\d+), in (\w+)(?:   \((on the call stack)\))?$')
LONGEST = 36                        # lines of one function, around the line in question


def piece(rows, line):
    """[first line, text]: the function or the table around a line, or a part of it."""
    top = line - 1
    while top and rows[top].strip() and not (rows[top][0] not in ' \t{}' and not rows[top].startswith(('#', '/'))):
        top -= 1
    blank = top
    if not rows[top].strip() or rows[top][0] in ' \t{}':        # an empty line inside: look for the brace
        blank = next((n for n in range(line - 1, -1, -1) if rows[n].startswith('{') or rows[n].rstrip().endswith('{') and rows[n][0] not in ' \t'), top)
    while blank and rows[blank - 1].strip() and not rows[blank - 1].startswith(('}', '#', ' */', '/*')):
        blank -= 1
    end = next((n for n in range(line - 1, len(rows)) if rows[n].startswith('}')), line) + 1
    if end - blank > LONGEST:
        blank = max(blank, line - LONGEST // 2)
        end = min(end, blank + LONGEST)
    return [blank + 1, '\n'.join(rows[blank:end])]


def page(name):
    import tomllib
    from realbugs import short
    import export
    import judge
    bug = next(b for b in tomllib.loads((EXAM / 'bugs.toml').read_text())['bug'] if b['name'] == name)
    answer = json.loads((EXAM / 'answers' / (name + '.json')).read_text())
    score = json.loads((EXAM / 'results.json').read_text())['bugs'][name]
    count = json.loads((EXAM / 'bytes.json').read_text())[name]
    judge.B = BUILD
    old, diff, _ = judge.fix(bug)
    locks = [row.split() for row in (EXAM / 'files.lock').read_text().splitlines() if row.startswith(name + ' ')]
    before = next(row[2] for row in locks if row[1] == 'before')
    repository, project = SOURCE[bug['project']]
    gdb = (BUILD / 'answers' / name / 'gdb.txt').read_text()
    stop = next(json.loads(row[2:]) for row in gdb.splitlines() if row.startswith('@@{'))
    assert stop['byte'] == count['before']['byte'] and stop['value'] == bug['wrong']
    wire = export.sibling('w2c_export', ROOT / 'demos/wire-to-code/export.py').wire

    def held_wire(changes):         # GDB let go in the middle of the message, so its end is missing
        edges, parts = wire(changes)
        return edges, [*parts, [len(edges) - 1, len(edges) - 1, 'stop', None]]

    runs = {'bug': export.window(BUILD / 'answers' / name, held_wire, stop['byte']),
            'fixed': export.window(BUILD / (name + '-after'), wire, count['after']['byte'])}
    held = re.findall(r'held for ([\d.]+) ms', (BUILD / 'answers' / name / 'bench.log').read_text())
    runs['bug']['held'], runs['fixed']['held'] = float(held[-1]), 0
    files, pieces, steps = {}, [], []
    for (path, line, text), result in zip(answer['chain'], score['chain']):
        found = STEP.match(text)
        assert found and (found[2], int(found[3])) == (path, line), text
        rows = files.setdefault(path, (old[path] if path in old else (ROOT / (path if path.startswith('demos') else 'demos/author/exam/' + path)).read_text()).split('\n'))
        part = [path, *piece(rows, line)]
        if part not in pieces:
            pieces.append(part)
        steps.append(dict(did=found[1], line=line, function=found[4], stack=bool(found[5]), result=result, piece=pieces.index(part)))
    return dict(
        name=name, project=project, repository=repository, before=before, saw=SAW[name][1], device=dict(address=bug['at'][0], name=SAW[name][0]),
        register=bug['at'][1], index=bug['at'][2], right=bug['right'], wrong=bug['wrong'],
        pieces=[dict(file=path, first=first, source=source, ours=path not in old) for path, first, source in pieces], steps=steps,
        stack=[[frame[0], frame[1], frame[2], 'driver' if frame[1] in old else 'program' if '/cases/' in frame[1] else 'other'] for frame in stop['stack']],
        fix=dict(url='https://github.com/%s/commit/%s' % (repository, bug['commit']), commit=bug['commit'][:8], diff=diff),
        runs={side: short(run) for side, run in runs.items()})


if __name__ == '__main__':
    for name in SAW:
        out = ROOT / 'playground/web' / f'who-{name}.json'
        out.write_text(json.dumps(page(name), separators=(',', ':'), ensure_ascii=False) + '\n', encoding='utf-8')
        print(out.name, out.stat().st_size, 'bytes')
