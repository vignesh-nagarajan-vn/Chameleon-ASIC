"""Score the sealed-list protocols by the rules of docs/prereg.md section 4.

    python scripts/blind_score.py --fetch   # read CI results, then write the table
    python scripts/blind_score.py           # write the table from saved results
    python scripts/blind_score.py --check   # fail if the table is stale
    python scripts/blind_score.py --fetch --branch NAME   # its runs before main's

This script was committed before the list was opened. It decides "passed";
nobody types that word into the table. A protocol passes when all hold:

1. programs/<id>/ has a .cham program and a README.md.
2. test/test_<id>_chip.py is in BLIND_TEST_MODULES, and every test in it
   passed in CI at RTL (test.yaml) and on the frozen netlist (blind.yaml).
   No test may be skipped. A result counts only while the test, the program
   and the shared test files are the ones it ran on.
3. The test names the listed decoder (SIGROK_ID = '<id>') and calls it
   through chameleon.oracle.
4. At least one test whose name ends in _negative is among the passes.
5. hw/ and src/ are what the tag rtl-freeze-2 holds.

People supply docs/prereg/notes.json: {"<id>": {"roles": "...",
"failed": "reason"}}. "failed" gives up on a protocol. It cannot turn a
pass into anything else, and a protocol without it is never dropped: it
shows as unfinished. Whether a check is a good one is for the reader: the
script sees that a negative control exists and passes, not what it proves.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

import chip_modules
import evidence
import prereg

ROOT = prereg.ROOT
PAGE = prereg.PREREG
LIST = os.path.join(prereg.OPENED, 'list.txt')
NOTES = os.path.join(prereg.OPENED, 'notes.json')
CI = os.path.join(ROOT, 'docs', 'evidence', 'blind.json')
BEGIN = '<!-- blind_score.py: begin -->'
END = '<!-- blind_score.py: end -->'
CLOSED = 'Empty until the opening.'
SHARED = ['test/test.py', 'test/tb.v', 'test/blind_bench.py'] + [f'tools/chameleon/{m}.py' for m in
                                        ('isa', 'asm', 'host', 'oracle')]


def module(ident):
    return 'test_' + re.sub(r'\W', '_', ident) + '_chip'


def judge(ident, facts):
    """(state, missing) of one protocol. facts: program, readme, registered,
    decoder, frozen (bool), rtl and gates ({test: 'pass' | 'fail' | 'skip'})
    and failed (a reason or '')."""
    missing = []
    if not facts['program']:
        missing.append('program')
    if not facts['readme']:
        missing.append('README')
    if not facts['registered']:
        missing.append('chip test')
    elif not facts['decoder']:
        missing.append('listed decoder')
    for name, title in (('rtl', 'RTL'), ('gates', 'gate level')):
        got = facts[name]
        if not got or any(v != 'pass' for v in got.values()):
            missing.append(title)
        elif not any(t.endswith('_negative') for t in got):
            missing.append('negative control at ' + title)
    if facts['rtl'] and facts['gates'] and set(facts['rtl']) != set(facts['gates']):
        missing.append('same tests at both levels')
    if not facts['frozen']:
        missing.append('frozen hardware')
    if not missing:
        return 'passed', []
    if facts['failed']:
        return 'failed', missing
    return ('unfinished' if facts['program'] or facts['registered'] else 'not started'), missing


def git(*args):
    return subprocess.run(['git', '-C', ROOT, *args], capture_output=True, text=True)


def same_since(sha, paths):
    """True if the paths have not changed between sha and the working tree."""
    return git('diff', '--quiet', sha, '--', *paths).returncode == 0


def cases(xml):
    out = {}
    for c in ET.fromstring(xml).iter('testcase'):
        bad = c.find('failure') is not None or c.find('error') is not None
        out.setdefault(c.get('classname'), {})[c.get('name')] = \
            'fail' if bad else 'skip' if c.find('skipped') is not None else 'pass'
    return out


def fetch(branch='main'):
    """The newest CI result of every sealed-list module at both levels. The
    runs of `branch` come first, then those of main."""
    with open(chip_modules.MAKEFILE) as f:
        wanted = set(chip_modules.blind(f.read()))
    out = {'rtl': {}, 'gates': {}}
    for level, workflow, name in (('rtl', 'test.yaml', 'test-results'),
                                  ('gates', 'blind.yaml', 'blind-gates')):
        path = f'repos/{evidence.REPO}/actions/workflows/{workflow}/runs?status=completed&per_page=50&branch='
        for run in [r for b in dict.fromkeys((branch, 'main'))
                    for r in json.loads(evidence.gh(path + b))['workflow_runs']]:
            if wanted <= set(out[level]):
                break
            # A failed run counts too: it holds the failure of its module.
            z = evidence.artifact(run['id'], name)
            for file in z.namelist() if z else []:
                if file.endswith('.xml'):
                    for mod, tests in cases(z.read(file)).items():
                        if mod in wanted:
                            out[level].setdefault(mod, dict(evidence.head(run), tests=tests))
    # A run on another branch is not found again later. Its saved result stays
    # while it is for the present files and the one found now is for older ones.
    for level, saved in load(CI).items():
        for mod, was in saved.items():
            inputs = [f'test/{mod}.py', 'programs/' + mod[5:-5]] + SHARED
            now = out[level].get(mod)
            if mod in wanted and same_since(was['sha'], inputs) and not (
                    now and same_since(now['sha'], inputs)):
                out[level][mod] = was
    with open(CI, 'w', newline='\n') as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write('\n')


def load(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def gather(ident, ci, notes, registered, frozen):
    folder = os.path.join(ROOT, 'programs', ident)
    files = os.listdir(folder) if os.path.isdir(folder) else []
    mod = module(ident)
    path = os.path.join(ROOT, 'test', mod + '.py')
    text = open(path, encoding='utf-8').read() if os.path.exists(path) else ''
    facts = dict(program=any(f.endswith('.cham') for f in files), readme='README.md' in files,
                 registered=mod in registered and bool(text), frozen=frozen,
                 decoder=bool(re.search(rf"^SIGROK_ID = ['\"]{re.escape(ident)}['\"]", text, re.M)
                              and re.search(r'oracle\.decode\w*\(', text)),
                 failed=notes.get(ident, {}).get('failed', ''))
    for level in ('rtl', 'gates'):
        got = ci.get(level, {}).get(mod)
        inputs = [f'test/{mod}.py', f'programs/{ident}'] + SHARED
        facts[level] = got['tests'] if got and same_since(got['sha'], inputs) else {}
    return facts


def cell(ci, level, mod, facts):
    if not facts[level]:
        return ''
    got = ci[level][mod]
    good = sum(v == 'pass' for v in facts[level].values())
    return f"[{good} of {len(facts[level])}]({got['url']})"


def table(rows, ci, notes, facts):
    """The Markdown of section 6. rows: list.txt rows; facts: per id."""
    states = {r[1]: judge(r[1], facts[r[1]]) for r in rows}
    count = lambda s: sum(v[0] == s for v in states.values())
    lines = [f"**{count('passed')} of {len(rows)} passed**, {count('failed')} failed, "
             f"{count('unfinished')} unfinished, {count('not started')} not started. "
             'Written by [blind_score.py](../scripts/blind_score.py) from CI results.', '',
             '| # | Protocol | sigrok id | Roles built | Chip tests, RTL | Chip tests, gate level '
             '| Result |', '|---|---|---|---|---|---|---|']
    for num, ident, proto, *_ in rows:
        state, missing = states[ident]
        f, mod = facts[ident], module(ident)
        result = {'passed': '**passed**', 'not started': 'not started',
                  'failed': 'failed: ' + f['failed'],
                  'unfinished': 'unfinished, missing: ' + ', '.join(missing)}[state]
        name = f'[{ident}](../programs/{ident})' if f['program'] else ident
        lines.append(f"| {num} | {proto} | {name} | {notes.get(ident, {}).get('roles', '')} "
                     f"| {cell(ci, 'rtl', mod, f)} | {cell(ci, 'gates', mod, f)} | {result} |")
    return '\n'.join(lines)


def render(page):
    if not os.path.exists(LIST):
        body = CLOSED
    else:
        with open(LIST, 'rb') as f:
            text = f.read().decode('utf-8')
        prereg.check_text(text, prereg.sealed_hash(page))
        rows = prereg.parse(text)[1]
        notes, ci = load(NOTES), load(CI)
        extra = set(notes) - {r[1] for r in rows}
        if extra:
            raise ValueError(f'notes.json names protocols that are not on the list: {sorted(extra)}')
        with open(chip_modules.MAKEFILE) as f:
            registered = chip_modules.blind(f.read())
        frozen = same_since(prereg.TAG, ['hw', 'src'])
        facts = {r[1]: gather(r[1], ci, notes, registered, frozen) for r in rows}
        body = table(rows, ci, notes, facts)
    head, rest = page.split(BEGIN)
    return head + BEGIN + '\n' + body + '\n' + END + rest.split(END)[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fetch', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--branch', default='main')
    args = ap.parse_args()
    if args.fetch:
        fetch(args.branch)
    with open(PAGE, encoding='utf-8') as f:
        page = f.read()
    new = render(page)
    if args.check:
        if new != page:
            sys.exit('docs/prereg.md section 6 is stale: run python scripts/blind_score.py')
        print('docs/prereg.md section 6 is up to date')
        return
    with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
        f.write(new)
    print('wrote section 6 of docs/prereg.md')


if __name__ == '__main__':
    main()
