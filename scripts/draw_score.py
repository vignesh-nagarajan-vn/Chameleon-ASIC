"""Score the public draw by the rules of docs/draw/README.md.

    python scripts/draw_score.py --fetch   # read the runs on GitHub, write the table
    python scripts/draw_score.py           # write the table from the saved results
    python scripts/draw_score.py --check   # fail if the table is stale

This script was committed before the draw. It decides "passed"; nobody types
that word into the table. A protocol passes when all hold:

1. programs/<id>/ has a README.md, and it has a .cham program or the test
   loads a program of the library (found in the test's own text).
2. test/test_<id>_chip.py is in DRAW_TEST_MODULES, and every test in it passed
   in a run of the workflow `draw`, at RTL and on the frozen netlist. No test
   may be skipped. The result counts only while the test, all files in test/
   and tools/chameleon/ that it imports, and the .cham files it loads are the
   ones it ran on. draw.yaml stops if hw/ or src/ differ from rtl-freeze-2.
3. The test names the drawn decoder (SIGROK_ID = '<id>') and uses SIGROK_ID in
   a call of the decoder.
4. At least one test whose name ends in _negative is among the passes.
5. hw/ and src/ are what the tag rtl-freeze-2 holds.

The first scored run of a protocol is the first finished run with a result for
it at both levels. It is saved and never replaced.

People supply docs/draw/notes.json: {"<id>": {"roles": "...", "failed":
"reason", "reduced": "factor and lowest rate of the document", "source":
"document, open or not"}}. "failed" cannot turn a pass into anything else.
"reduced" turns a pass into "reduced rate", which has its own count.
"""
import argparse
import json
import os
import re
import subprocess
import sys

import blind_score
import chip_modules
import evidence

ROOT = evidence.ROOT
DRAW = os.path.join(ROOT, 'docs', 'draw')
PAGE = os.path.join(DRAW, 'README.md')
CI = os.path.join(DRAW, 'results.json')
BEGIN, END = '<!-- draw_score.py: begin -->', '<!-- draw_score.py: end -->'
LEVELS = ('rtl', 'gates')
module = blind_score.module


def drawn():
    """[(n, id, group, class, name)] of order.txt, or [] before the draw."""
    path = os.path.join(DRAW, 'order.txt')
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return [line.strip().split(' | ')[:5] for line in f if line[0] != '#']


def read(*path):
    path = os.path.join(ROOT, *path)
    if not os.path.exists(path):
        return ''
    with open(path, encoding='utf-8') as f:
        return f.read()


def closure(mod):
    """(files, programs) that a test module depends on: what it imports from
    test/ and tools/chameleon/, and the .cham files named in those of test/
    that belong to the draw."""
    files, programs, todo = set(), set(), [f'test/{mod}.py']
    while todo:
        path = todo.pop()
        if path in files or not read(path):
            continue
        files.add(path)
        text = read(path)
        names = re.findall(r'^\s*(?:from|import) (\w+)', text, re.M)
        todo += [f'test/{n}.py' for n in names]
        for group in re.findall(r'^\s*from (?:chameleon|\.) import ([\w, ]+)', text, re.M):
            todo += [f'tools/chameleon/{n.strip()}.py' for n in group.split(',')]
    own = read('test', mod + '.py')
    for path in sorted(f for f in files if f.startswith('test/')):
        text = read(path)
        for m in re.finditer(r"['\"](\w+/\w+\.cham)['\"]", text):
            # A shared bench loads a program inside a class. It counts when
            # the test uses that class.
            owner = re.findall(r'^(?:class|def|async def) (\w+)', text[:m.start()], re.M)
            if path == f'test/{mod}.py' or owner and re.search(rf'\b{owner[-1]}\b', own):
                programs.add('programs/' + m[1])
    # A test can also name its folder apart from the file, and call a script that builds its judge.
    folder = 'programs/' + re.sub(r'^test_|_chip$', '', mod)
    programs |= {f'{folder}/{n}' for n in re.findall(r"['\"](\w+\.cham)['\"]", own)}
    files |= {f'scripts/{n}' for n in re.findall(r"'scripts', '(\w+\.sh)'", own)}
    return sorted(files | {'test/tb.v'}), sorted(p for p in programs if read(p))


def fetch():
    """Every finished run of the workflow, oldest first. The first result of a
    module at both levels stays; the newest one is updated."""
    out = blind_score.load(CI) or {'first': {}, 'latest': {}, 'runs': []}
    listing, page = [], 1
    while True:
        got = json.loads(evidence.gh(
            f'repos/{evidence.REPO}/actions/workflows/draw.yaml/runs?per_page=100&page={page}'))
        listing += got['workflow_runs']
        if len(got['workflow_runs']) < 100:
            break
        page += 1
    seen = {r['run'] for r in out['runs']}
    for run in sorted(listing, key=lambda r: r['id']):
        if run['status'] != 'completed' or run['id'] in seen:
            continue
        z = evidence.artifact(run['id'], 'draw-results')
        got = {}
        for name in z.namelist() if z else []:
            level, _, rest = name.partition('-')
            if name.endswith('.xml') and level in LEVELS:
                for tests in blind_score.cases(z.read(name)).values():
                    got.setdefault(rest[:-4], {}).setdefault(level, {}).update(tests)
        head = dict(evidence.head(run), time=run['created_at'])
        out['runs'].append(dict(head, modules=sorted(got)))
        for mod, levels in got.items():
            if set(levels) == set(LEVELS):
                result = dict(head, **levels)
                out['first'].setdefault(mod, result)
                out['latest'][mod] = result
    with open(CI, 'w', newline='\n') as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write('\n')


def green(result):
    """All tests of a run passed at both levels, and they are the same tests."""
    tests = [result[level] for level in LEVELS]
    return tests[0].keys() == tests[1].keys() and bool(tests[0]) and \
        all(v == 'pass' for t in tests for v in t.values())


def judge(facts, note):
    """(state, missing) of one protocol."""
    missing = [title for key, title in (
        ('readme', 'README'), ('program', 'program'), ('registered', 'chip test'),
        ('decoder', 'drawn decoder'), ('ran', 'scored run of this version'),
        ('green', 'all tests passed'), ('negative', 'negative control'),
        ('frozen', 'frozen hardware')) if not facts[key]]
    if not missing:
        return ('reduced rate' if note.get('reduced') else 'passed'), []
    if note.get('failed'):
        return 'failed', missing
    return ('unfinished' if facts['registered'] or facts['readme'] else 'not started'), missing


def gather(ident, ci, registered, frozen):
    mod = module(ident)
    text = read('test', mod + '.py')
    files, programs = closure(mod)
    folder = os.path.join(ROOT, 'programs', ident)
    own = [f for f in (os.listdir(folder) if os.path.isdir(folder) else []) if f.endswith('.cham')]
    latest = ci.get('latest', {}).get(mod)
    ran = bool(latest) and blind_score.same_since(latest['sha'], files + programs)
    return dict(
        readme=bool(read('programs', ident, 'README.md')), program=bool(own or programs),
        registered=mod in registered and bool(text),
        decoder=bool(re.search(rf"^SIGROK_ID = ['\"]{re.escape(ident)}['\"]", text, re.M)
                     and re.search(r'(?:stack|decode\w*)\([^#]*?\bSIGROK_ID\b', text)),
        ran=ran, green=ran and green(latest), frozen=frozen,
        negative=ran and any(t.endswith('_negative') for t in latest['gates']),
        programs=programs)


def cell(result, level):
    tests = result[level]
    good = sum(v == 'pass' for v in tests.values())
    return f'{good} of {len(tests)}'


def totals(rows, states, group, ci):
    mine = [r for r in rows if r[2] == group]
    n = {s: sum(states[r[1]][0] == s for r in mine)
         for s in ('passed', 'reduced rate', 'failed', 'unfinished', 'not started')}
    first = [ci['first'][module(r[1])] for r in mine if module(r[1]) in ci.get('first', {})]
    text = f"{n['passed']} passed, {n['reduced rate']} at a reduced rate, {n['failed']} failed, " \
           f"{n['unfinished']} unfinished, {n['not started']} not started, of {len(mine)} in " \
           f"the pool. In their first scored run {sum(map(green, first))} of {len(first)} " \
           'had all tests green.'
    if group == 'a':
        lines = [r for r in mine if r[3] == 'X-NOPROTO' and states[r[1]][0] == 'passed']
        text += f" Of the {n['passed']} passed, {len(lines)} are `X-NOPROTO` " \
                '(a line code, a pulse or the state of parallel lines).'
    return text


def table(rows, ci, notes, registered, frozen):
    facts = {r[1]: gather(r[1], ci, registered, frozen) for r in rows}
    states = {i: judge(f, notes.get(i, {})) for i, f in facts.items()}
    lines = [f'- **Group a, new pin-level framing:** {totals(rows, states, "a", ci)}',
             f'- **Group b, message formats and device commands:** {totals(rows, states, "b", ci)}',
             '', 'Written by [draw_score.py](../../scripts/draw_score.py) from the runs of the '
             'workflow `draw`. RTL and gates: tests passed in the newest scored run.', '',
             '| # | Protocol | Group | Roles built | Document | First scored run | RTL | Gates '
             '| Result |', '|---|---|---|---|---|---|---|---|---|']
    idle = 0
    for num, ident, group, _, name in rows:
        state, missing = states[ident]
        note, mod = notes.get(ident, {}), module(ident)
        if state == 'not started':
            idle += 1
            continue
        first, latest = (ci.get(k, {}).get(mod) for k in ('first', 'latest'))
        began = '' if not first else \
            f"[{'all green' if green(first) else 'not green'}]({first['url']})"
        rtl = gates = ''
        if latest:
            rtl, gates = (f"[{cell(latest, level)}]({latest['url']})" for level in LEVELS)
        text = {'passed': '**passed**', 'reduced rate': f"reduced rate: {note.get('reduced')}",
                'failed': f"failed: {note.get('failed')}",
                'unfinished': 'unfinished, missing: ' + ', '.join(missing)
                              + (f" ({note['open']})" if note.get('open') else '')}[state]
        lines.append(f"| {num} | [{ident}](../../programs/{ident}), {name} | {group} "
                     f"| {note.get('roles', '')} | {note.get('source', '')} | {began} | {rtl} "
                     f'| {gates} | {text} |')
    lines += ['', f'{idle} protocols were not started. The full order is in '
              '[order.txt](order.txt).']
    return '\n'.join(lines)


def render(page):
    rows = drawn()
    if not rows:
        body = 'Empty until the draw.'
    else:
        notes = blind_score.load(os.path.join(DRAW, 'notes.json'))
        extra = set(notes) - {r[1] for r in rows}
        if extra:
            raise ValueError(f'notes.json names protocols that were not drawn: {sorted(extra)}')
        with open(chip_modules.MAKEFILE) as f:
            registered = chip_modules.draw(f.read())
        frozen = blind_score.same_since('rtl-freeze-2', ['hw', 'src'])
        body = table(rows, blind_score.load(CI), notes, registered, frozen)
    head, rest = page.split(BEGIN)
    return head + BEGIN + '\n' + body + '\n' + END + rest.split(END)[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fetch', action='store_true')
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    if args.fetch:
        fetch()
    with open(PAGE, encoding='utf-8') as f:
        page = f.read()
    new = render(page)
    if args.check:
        if new != page:
            sys.exit('docs/draw/README.md is stale: run python scripts/draw_score.py')
        if drawn():
            subprocess.run([sys.executable, os.path.join(DRAW, 'draw.py'), '--check'],
                           check=True, stdout=subprocess.DEVNULL)
        print('docs/draw/README.md is up to date')
        return
    with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)
    print('wrote the results of docs/draw/README.md')


if __name__ == '__main__':
    main()
