"""Mutation testing of the engine block against the golden model.

Injects one bug at a time into the generated engine block Verilog and runs
the lockstep tests (test/lockstep) on it, with a shortened random test. A
mutant is killed when any lockstep test fails or the run times out; it
survives when every test still passes. Mutants that do not compile are
discarded.

Run inside WSL from ~/chameleon after scripts/lockstep.sh has generated
test/lockstep/gen/engine_block.v:

    python scripts/mutate.py [count] [seed]

MUTATE_TOP=core mutates the engine core (engine block plus both lanes) and
runs the core lockstep tests instead; its report goes to
docs/mutation-core.md. MUTATE_JOBS=n runs n mutants at a time, each in its
own copy of the harness.

    python scripts/mutate.py --recheck

reruns the survivors listed in the report with a longer random test
(MUTATE_PROGRAMS programs of MUTATE_CLOCKS clocks, default 8 of 20,000)
and appends the verdicts to the report.

    python scripts/mutate.py --survivors

reruns the same survivors at the report's own length with the tests as they
are now, and prints a table with the names of the tests that fail. It does
not change the report: the traced table there is written by hand.

    python scripts/mutate.py --equiv 25 48

proves with Yosys that these mutants of the report cannot be told from the
original: with every register matched by name, each register input and
output is equal for all states and inputs (no bound on time).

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
CORE = os.environ.get('MUTATE_TOP') == 'core'
JOBS = int(os.environ.get('MUTATE_JOBS', '1'))
PROGRAMS = '8'
CLOCKS = '2000'
LOCK = os.path.join(ROOT, 'test', 'mutate_work')
GEN = 'engine_core.v' if CORE else 'engine_block.v'
SRC = os.path.join(LOCK, 'gen', GEN)
REPORT = os.path.join(ROOT, 'docs', 'mutation-core.md' if CORE else 'mutation.md')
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


def run_lockstep(lock=LOCK, names=False):
    """Return 'killed', 'survived' or 'invalid', and the count of failed
    tests or, with names, which ones."""
    for f in ('results.xml',):
        p = os.path.join(lock, f)
        if os.path.exists(p):
            os.remove(p)
    shutil.rmtree(os.path.join(lock, 'sim_build'), ignore_errors=True)
    shutil.rmtree(os.path.join(lock, 'sim_build_core'), ignore_errors=True)
    # Every lockstep test, with a shorter random test (make passes a test
    # filter to a shell, so the knobs are simpler than a filter regex).
    env = dict(os.environ, PWD=lock, LOCKSTEP_PROGRAMS=PROGRAMS, LOCKSTEP_CLOCKS=CLOCKS)
    if CORE:
        env['LOCKSTEP_TOP'] = 'core'
    try:
        r = subprocess.run(['make', '-s'], cwd=lock, env=env, timeout=TIMEOUT_S,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except subprocess.TimeoutExpired:
        return 'killed', 'timeout'
    log = r.stdout
    m = re.search(r'TESTS=(\d+) PASS=(\d+) FAIL=(\d+)', log)
    if not m:
        with open(os.path.join(lock, '..', os.path.basename(lock) + '_last.log'), 'w') as f:
            f.write(log)
        return 'invalid', 'did not compile or run'
    tests, passed, failed = map(int, m.groups())
    if failed and names:
        # A result line reads '** test_lockstep.<name> FAIL ...'.
        return 'killed', ', '.join(re.findall(r'test_lockstep\.lockstep_(\S+)\s+FAIL', log))
    if failed:
        return 'killed', '%d of %d tests failed' % (failed, tests)
    return 'survived', '%d tests passed' % tests


def worker(k, jobs, lines, cands, count, results, lock_all):
    """Run every jobs-th candidate from k in a private copy of the harness."""
    lock = LOCK + '_%d' % k
    shutil.rmtree(lock, ignore_errors=True)
    shutil.copytree(LOCKSTEP, lock, ignore=shutil.ignore_patterns(
        'sim_build*', 'results.xml', '__pycache__', '*.log'))
    src = os.path.join(lock, 'gen', GEN)
    try:
        for idx in range(k, len(cands), jobs):
            with lock_all:
                if sum(1 for r in results if r) >= count:
                    return
            mutated, desc = apply(lines, cands[idx])
            open(src, 'w').writelines(mutated)
            t = time.time()
            verdict, why = run_lockstep(lock)
            if verdict == 'invalid':
                continue
            with lock_all:
                if sum(1 for r in results if r) >= count:
                    return
                results[idx] = (cands[idx][1], desc, verdict, why, time.time() - t)
                print('| %s | %s | %s | %s |' % results[idx][:4], flush=True)
                write_report(results, count, SEED, len(cands))
    finally:
        shutil.rmtree(lock, ignore_errors=True)


def survivors(lines):
    """(number, candidate) of each survivor in the report's first table."""
    report = open(REPORT).read().split('\n## ')[0]
    rows = re.findall(r'^\| (\d+) \| [^|]+ \| (.+?) \| survived \|', report, re.M)
    by_desc = {}
    for c in candidates(lines):
        by_desc[apply(lines, c)[1].replace('\\|', '|')] = c
    return [(n, by_desc[d.replace('\\|', '|')]) for n, d in rows]


EQUIV = '''read_verilog {gold}
prep -top {top}
rename {top} gold
design -stash gold
read_verilog {gate}
prep -top {top}
rename {top} gate
design -stash gate
design -copy-from gold gold
design -copy-from gate gate
equiv_make gold gate equiv
hierarchy -top equiv
opt -full
equiv_simple
equiv_status -assert
'''


def equiv(numbers):
    import tempfile
    gold = os.path.join(LOCKSTEP, 'gen', GEN)
    lines = open(gold).readlines()
    todo = dict(survivors(lines))
    bad = 0
    for n in numbers:
        with tempfile.TemporaryDirectory() as tmp:
            gate, script = os.path.join(tmp, 'mutant.v'), os.path.join(tmp, 'equiv.ys')
            mutated, desc = apply(lines, todo[n])
            open(gate, 'w').writelines(mutated)
            open(script, 'w').write(EQUIV.format(
                gold=gold, gate=gate, top='chameleon_' + GEN[:-2]))
            r = subprocess.run(['yosys', '-q', script], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
        print('%s %s: %s' % (n, desc, 'equivalent' if r.returncode == 0
                             else 'NOT proven: ' + r.stdout.strip()[-200:]))
        bad += r.returncode != 0
    return bad


def recheck(directed=False):
    """Rerun the report's survivors with a longer random test, or (directed)
    at the same length with the tests as they are now."""
    import threading
    global PROGRAMS, CLOCKS, TIMEOUT_S
    if not directed:
        PROGRAMS = os.environ.get('MUTATE_PROGRAMS', '8')
        CLOCKS = os.environ.get('MUTATE_CLOCKS', '20000')
        TIMEOUT_S = TIMEOUT_S * 20
    report = open(REPORT).read().split('\n## Recheck')[0].rstrip('\n') + '\n'
    lines = open(os.path.join(LOCKSTEP, 'gen', GEN)).readlines()
    todo = survivors(lines)
    shutil.rmtree(LOCK, ignore_errors=True)
    shutil.copytree(LOCKSTEP, LOCK, ignore=shutil.ignore_patterns(
        'sim_build*', 'results.xml', '__pycache__', '*.log'))
    try:
        base, why = run_lockstep()
        assert base == 'survived', 'unmutated run must pass at this length: ' + why
    finally:
        shutil.rmtree(LOCK, ignore_errors=True)
    out = {}
    lock_all = threading.Lock()

    def work(k):
        lock = LOCK + '_r%d' % k
        shutil.rmtree(lock, ignore_errors=True)
        shutil.copytree(LOCKSTEP, lock, ignore=shutil.ignore_patterns(
            'sim_build*', 'results.xml', '__pycache__', '*.log'))
        try:
            for n, c in todo[k::JOBS]:
                open(os.path.join(lock, 'gen', GEN), 'w').writelines(apply(lines, c)[0])
                t = time.time()
                verdict, why = run_lockstep(lock, names=directed)
                with lock_all:
                    out[n] = (verdict, why, time.time() - t)
                    print('| %s | %s | %s |' % (n, verdict, why), flush=True)
        finally:
            shutil.rmtree(lock, ignore_errors=True)
    threads = [threading.Thread(target=work, args=(k,)) for k in range(JOBS)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    killed = sum(v[0] == 'killed' for v in out.values())
    if directed:
        print('\nKilled %d of %d\n' % (killed, len(todo)))
        for n, _ in todo:
            print('| %s | %s | %s |' % ((n,) + out[n][:2]))
        return
    sec = ['', '## Recheck with a longer random test', '',
           'Generated by `%sscripts/mutate.py --recheck`: the %d survivors above, '
           'with the random test at %s programs of %s clocks.' % (
               'MUTATE_TOP=core ' if CORE else '', len(todo), PROGRAMS, CLOCKS), '',
           '**Killed %d of %d.**' % (killed, len(todo)), '',
           '| # | Verdict | Detail | Time |', '|---|---|---|---|']
    sec += ['| %s | %s | %s | %.0f s |' % ((n,) + out[n]) for n, _ in todo if n in out]
    open(REPORT, 'w').write(report + '\n'.join(sec) + '\n')


def main():
    import threading
    if sys.argv[1:] == ['--recheck']:
        return recheck()
    if sys.argv[1:] == ['--survivors']:
        return recheck(directed=True)
    if sys.argv[1:2] == ['--equiv']:
        sys.exit(equiv(sys.argv[2:]))
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    global SEED
    SEED = seed
    lines = open(os.path.join(LOCKSTEP, 'gen', GEN)).readlines()
    cands = candidates(lines)
    rng = random.Random(seed)
    rng.shuffle(cands)
    shutil.rmtree(LOCK, ignore_errors=True)
    shutil.copytree(LOCKSTEP, LOCK, ignore=shutil.ignore_patterns(
        'sim_build*', 'results.xml', '__pycache__', '*.log'))
    try:
        base, why = run_lockstep()
        assert base == 'survived', 'unmutated run must pass: ' + why
    finally:
        shutil.rmtree(LOCK, ignore_errors=True)
    results = [None] * len(cands)
    lock_all = threading.Lock()
    threads = [threading.Thread(target=worker, args=(k, JOBS, lines, cands, count, results, lock_all))
               for k in range(JOBS)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    write_report(results, count, seed, len(cands), final=True)


def write_report(results, count, seed, ncands, final=False):
    done = [r for r in results if r]
    killed = sum(r[2] == 'killed' for r in done)
    total = len(done)
    rows = ['| %d | %s | %s | %s | %s | %.0f s |' % ((n + 1,) + r) for n, r in enumerate(done)]
    what = 'engine core (engine block and both lanes)' if CORE else 'engine block'
    tests = 'core lockstep tests' if CORE else 'lockstep tests'
    report = [
        '# Mutation run: %s against the golden model' % what, '',
        'Generated by `%sscripts/mutate.py %d %d`. Each mutant changes one '
        'operator in the generated %s Verilog (%d candidate sites) '
        'and runs the %s against the golden model (the random test with 8 programs of 2,000 clocks). '
        'Killed: a test failed or the run timed out. Survived: every test '
        'passed.' % ('MUTATE_TOP=core ' if CORE else '', count, seed, what, ncands, tests)
        + ('' if final else ' **Run in progress.**'), '',
        '**Killed %d of %d (%.0f%%).**' % (killed, total, 100.0 * killed / max(total, 1)), '',
        '| # | Operator | Change | Verdict | Detail | Time |',
        '|---|---|---|---|---|---|',
    ] + rows
    text = '\n'.join(report) + '\n'
    open(REPORT, 'w').write(text)
    if final:
        print(text)


if __name__ == '__main__':
    main()
