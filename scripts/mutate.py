"""Mutation testing of the engine block against the golden model.

Injects one bug at a time into the generated engine block Verilog and runs
the lockstep tests (test/lockstep) on it, with a shortened random test. A
mutant is killed when any lockstep test fails or the run times out; it
survives when every test still passes. Mutants that do not compile are
discarded.

Run inside WSL from ~/chameleon after scripts/lockstep.sh has generated
test/lockstep/gen/engine_block.v:

    python scripts/mutate.py [count] [seed]

Mutants run in a copy of test/lockstep (test/mutate_work), so the real
harness is never touched. Prints a Markdown report and writes it to
docs/mutation.md.
"""

import os
import random
import re
import shutil
import subprocess
import sys
import time

# Use the shell's logical path (~/chameleon): the real path has spaces, which
# break make (CLAUDE.md, Gotchas).
ROOT = os.environ.get('PWD', '')
if not os.path.exists(os.path.join(ROOT, 'scripts', 'mutate.py')):
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCKSTEP = os.path.join(ROOT, 'test', 'lockstep')
# A private copy of the lockstep folder, so check.sh can run at the same time.
LOCK = os.path.join(ROOT, 'test', 'mutate_work')
SRC = os.path.join(LOCK, 'gen', 'engine_block.v')
REPORT = os.path.join(ROOT, 'docs', 'mutation.md')
TIMEOUT_S = 600

ASSIGN = re.compile(r'^(\s*assign (_\d+) = )(.+);$')

# (name, pattern, replacement): applied to the right-hand side of one assign.
OPERATORS = [
    ('and->or', r' & ', ' | '),
    ('or->and', r' \| ', ' & '),
    ('xor->and', r' \^ ', ' & '),
    ('add->sub', r' \+ ', ' - '),
    ('sub->add', r' - ', ' + '),
    ('eq->ne', r' == ', ' != '),
    ('lt->ge', r' < ', ' >= '),
    ('swap mux', r'^(\S+) \? (\S+) : (\S+)$', r'\1 ? \3 : \2'),
    ('invert', r'^~(\S+)$', r'\1'),
]


def candidates(lines):
    out = []
    for i, line in enumerate(lines):
        m = ASSIGN.match(line.rstrip('\n'))
        if not m:
            continue
        rhs = m.group(3)
        for name, pat, rep in OPERATORS:
            if re.search(pat, rhs):
                out.append((i, name, pat, rep))
        if re.fullmatch(r"1'b[01]", rhs) and m.group(2) not in ('gnd', 'vdd'):
            out.append((i, 'flip const', r"1'b([01])", None))
    return out


def apply(lines, cand):
    i, name, pat, rep = cand
    m = ASSIGN.match(lines[i].rstrip('\n'))
    rhs = m.group(3)
    if name == 'flip const':
        new = "1'b0" if rhs == "1'b1" else "1'b1"
    else:
        new = re.sub(pat, rep, rhs, count=1)
    mutated = list(lines)
    mutated[i] = '%s%s;\n' % (m.group(1), new)
    return mutated, '%s: `%s` -> `%s`' % (m.group(2), rhs, new)


def run_lockstep():
    """Return 'killed', 'survived' or 'invalid'."""
    for f in ('results.xml',):
        p = os.path.join(LOCK, f)
        if os.path.exists(p):
            os.remove(p)
    shutil.rmtree(os.path.join(LOCK, 'sim_build'), ignore_errors=True)
    # Every lockstep test, with a shorter random test (make passes a test
    # filter to a shell, so the knobs are simpler than a filter regex).
    env = dict(os.environ, PWD=LOCK, LOCKSTEP_PROGRAMS='8', LOCKSTEP_CLOCKS='2000')
    try:
        r = subprocess.run(['make', '-s'], cwd=LOCK, env=env, timeout=TIMEOUT_S,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except subprocess.TimeoutExpired:
        return 'killed', 'timeout'
    log = r.stdout
    m = re.search(r'TESTS=(\d+) PASS=(\d+) FAIL=(\d+)', log)
    if not m:
        with open(os.path.join(ROOT, 'test', 'mutate_last.log'), 'w') as f:
            f.write(log)
        return 'invalid', 'did not compile or run'
    tests, passed, failed = map(int, m.groups())
    if failed:
        return 'killed', '%d of %d tests failed' % (failed, tests)
    return 'survived', '%d tests passed' % tests


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    shutil.rmtree(LOCK, ignore_errors=True)
    shutil.copytree(LOCKSTEP, LOCK, ignore=shutil.ignore_patterns(
        'sim_build', 'results.xml', '__pycache__', '*.log'))
    lines = open(SRC).readlines()
    cands = candidates(lines)
    rng = random.Random(seed)
    rng.shuffle(cands)
    rows, killed, survived = [], 0, 0
    try:
        base, why = run_lockstep()
        assert base == 'survived', 'unmutated run must pass: ' + why
        for cand in cands:
            if killed + survived >= count:
                break
            mutated, desc = apply(lines, cand)
            open(SRC, 'w').writelines(mutated)
            t = time.time()
            verdict, why = run_lockstep()
            if verdict == 'invalid':
                continue
            killed += verdict == 'killed'
            survived += verdict == 'survived'
            rows.append('| %d | %s | %s | %s | %s | %.0f s |' % (
                killed + survived, cand[1], desc, verdict, why, time.time() - t))
            print(rows[-1], flush=True)
    finally:
        shutil.rmtree(LOCK, ignore_errors=True)
    total = killed + survived
    report = [
        '# Mutation run: engine block against the golden model', '',
        'Generated by `scripts/mutate.py %d %d`. Each mutant changes one '
        'operator in the generated engine block Verilog (%d candidate sites) '
        'and runs the 11 lockstep tests against the golden model (the random test with 8 programs of 2,000 clocks). '
        'Killed: a test failed or the run timed out. Survived: every test '
        'passed.' % (count, seed, len(cands)), '',
        '**Killed %d of %d (%.0f%%).**' % (killed, total, 100.0 * killed / max(total, 1)), '',
        '| # | Operator | Change | Verdict | Detail | Time |',
        '|---|---|---|---|---|---|',
    ] + rows
    text = '\n'.join(report) + '\n'
    open(REPORT, 'w').write(text)
    print(text)


if __name__ == '__main__':
    main()
