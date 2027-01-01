"""Mutation testing of the chip outside the engine core: the host SPI, the
register map, the crossbar and the wiring between them. scripts/mutate.py
covers the engine core against the golden model. Here the judges are the
chip tests, which see only the pins.

    python scripts/mutate_chip.py split DIR            # needs OCaml
    python scripts/mutate_chip.py run DIR OUT 0/16     # shard 0 of 16, no OCaml
    python scripts/mutate_chip.py run DIR OUT 0/1 12 40    # these sites only
    python scripts/mutate_chip.py prove DIR OUT 0/16   # the proof as the judge
    python scripts/mutate_chip.py report OUT...        # writes docs/mutation-chip.md

`split` builds the chip from a copy of hw/ in which the engine core is an
instance instead of flat logic, so that every operator left in shell.v is
outside the core. The core itself is the module lockstep uses. hw/ is not
changed.

`run` changes one operator of shell.v at a time and runs every chip test
module, several at once, until one fails. Killed: a test failed. Survived:
all passed. A test that ran out of time is reported as such: it can be a chip
that hangs or a slow machine, so it counts as missed. There is no sampling:
the shards together cover every site. The first shard starts with all tests
on the unmutated split chip, which must pass. `report FIRST... then RERUN...`
adds a rerun of the missed sites with the tests written because of them.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chip_modules
import formal_shell
import mutate
from check_jobs import SPLIT, count

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST = os.path.join(ROOT, 'test')
REPORT = os.path.join(ROOT, 'docs', 'mutation-chip.md')
REASONS = os.path.join(ROOT, 'docs', 'mutation-chip.json')   # why each survivor lives
# A limit for one job of test_jobs(). With the core as an instance Icarus takes about five times as long as with
# src/chameleon.v (runs 53072172110 and 53107749447), so a slow module has to run test by test.
TIMEOUT_S = 3000
PROVE_S = 600

CALL = 'Engine_core.create_full'
INSTANCE = '''
let core_instance ~pmem_dout (core : _ Engine_core.I.t) =
  let module S = Engine_core.Synth in
  let module Inst = Instantiation.With_interface (S.I) (S.O) in
  Inst.create ~name:S.module_name { S.I.core; pmem_dout }, (), ()
;;

let create ?(memory'''

# Most likely to notice a fault outside the core, first.
FIRST = ('test_host_chip', 'test_crossbar_chip', 'test', 'test_lane_chip', 'test_mem_chip',
         'test_spi_target_chip', 'test_i2c_target_chip', 'test_usb_chip',
         'test_crossbar_sweep_chip', 'test_tables_chip')


def split(out):
    out = os.path.abspath(out)
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        hw = os.path.join(tmp, 'hw')
        shutil.copytree(os.path.join(ROOT, 'hw'), hw, ignore=shutil.ignore_patterns('_build'))
        path = os.path.join(hw, 'src', 'chip.ml')
        text = open(path).read()
        assert text.count(CALL) == 1 and text.count('\nlet create ?(memory') == 1
        text = text.replace(CALL, 'core_instance').replace('\nlet create ?(memory', INSTANCE)
        open(path, 'w').write(text)
        env = {**os.environ, 'DUNE_BUILD_DIR': os.path.join(tmp, '_build')}
        for name, args in (('shell.v', []), ('core.v', ['engine_core']),
                           ('host_spi.v', ['host_spi']), ('crossbar.v', ['crossbar'])):
            r = subprocess.run(['dune', 'exec', '--no-print-directory', './bin/generate.exe',
                                '--', *args], cwd=hw, env=env, check=True, capture_output=True)
            open(os.path.join(out, name), 'wb').write(r.stdout)
    print(f'{len(sites(out)[1])} sites outside the engine core')


def sites(folder):
    lines = open(os.path.join(folder, 'shell.v')).readlines()
    return lines, mutate.candidates(lines)


def test_jobs():
    """(module, filter) of every chip test module; the slow ones test by test, as in check_jobs.py."""
    mods = chip_modules.base(open(os.path.join(TEST, 'Makefile')).read())
    mods.sort(key=lambda m: FIRST.index(m) if m in FIRST else len(FIRST))
    out = []
    for m in mods:
        text = open(os.path.join(TEST, m + '.py')).read()
        names = re.findall(r'^@cocotb\.test.*\nasync def (\w+)\(', text, re.M)
        out += [(m, n) for n in names] if m in SPLIT else [(m, '')]
    return out


def simulate(shell, core, work, workers):
    """'' if every chip test passes, else the first test that did not."""
    os.makedirs(work, exist_ok=True)
    model = os.path.join(TEST, 'sram_model')
    sources = [os.path.join(model, f) for f in (
        'RM_IHPSG13_1P_1024x32_c2_bm_bist.v', 'RM_IHPSG13_1P_core_behavioral_bm_bist.v')]
    sources += [shell, core, os.path.join(ROOT, 'src', 'sram_bb.v'), os.path.join(TEST, 'tb.v')]
    build = os.path.join(work, 'build')
    base = ['make', '-s', 'FST=-none', 'SIM_BUILD=' + build,
            'VERILOG_SOURCES=' + ' '.join(sources)]
    env = {**os.environ, 'PWD': TEST}
    r = subprocess.run(base + [build + '/sim.vvp'], cwd=TEST, env=env, capture_output=True,
                       text=True)
    if r.returncode:
        return 'does not compile'
    failed, running = [], []

    def one(job):
        if failed:
            return
        module, test = job
        results = os.path.join(work, f'{module}_{test}.xml')
        cmd = base + ['COCOTB_TEST_MODULES=' + module, 'COCOTB_RESULTS_FILE=' + results]
        if test:
            cmd.append(f'COCOTB_TEST_FILTER={test}$$')
        with open(results + '.log', 'w') as log:
            p = subprocess.Popen(cmd, cwd=TEST, env=env, stdout=log, stderr=log,
                                 start_new_session=True)
            running.append(p)
            end = time.time() + TIMEOUT_S
            while p.poll() is None and not failed and time.time() < end:
                time.sleep(0.2)
            late = p.poll() is None
            if late:
                os.killpg(p.pid, 9)
                p.wait()
        if failed:
            return
        tests, bad = (0, 1) if late else count(results)
        if bad or not tests:
            failed.append(f"{module}{test and '.' + test}{' (timeout)' if late else ''}")

    with ThreadPoolExecutor(workers) as pool:
        for f in as_completed([pool.submit(one, j) for j in test_jobs()]):
            f.result()
    return failed[0] if failed else ''


def run(folder, out, shard, *only):
    folder = os.path.abspath(folder)
    k, n = map(int, shard.split('/'))
    lines, cands = sites(folder)
    core = os.path.join(folder, 'core.v')
    workers = int(os.environ.get('MUTATE_JOBS', os.cpu_count()))
    todo = ([int(i) for i in only] or list(range(len(cands))))[k::n]
    rows = []
    with open(out, 'w') as f:
        json.dump(rows, f)
    if not todo:
        return
    with tempfile.TemporaryDirectory() as tmp:
        if k == 0:
            why = simulate(os.path.join(folder, 'shell.v'), core, os.path.join(tmp, 'base'),
                           workers)
            assert not why, 'the unmutated chip fails ' + why
            print('unmutated chip passes', flush=True)
        for i in todo:
            mutated, desc = mutate.apply(lines, cands[i])
            work = os.path.join(tmp, str(i))
            os.makedirs(work)
            shell = os.path.join(work, 'shell.v')
            open(shell, 'w').writelines(mutated)
            t = time.time()
            why = simulate(shell, core, work, workers)
            shutil.rmtree(work)
            verdict = 'survived' if not why else \
                'invalid' if why == 'does not compile' else \
                'timeout' if why.endswith('(timeout)') else 'killed'
            rows.append(dict(site=i, sites=len(cands), op=cands[i][1], change=desc,
                             verdict=verdict, by=why, seconds=round(time.time() - t)))
            print(f"{i} {verdict} {why} | {desc}", flush=True)
            with open(out, 'w') as f:
                json.dump(rows, f, indent=1)


def prove(folder, out, shard, *only):
    """The proof in formal/shell as the judge, instead of the chip tests. A
    mutant that every task still proves equal to the spec changes nothing."""
    folder = os.path.abspath(folder)
    k, n = map(int, shard.split('/'))
    lines, cands = sites(folder)
    todo = ([int(i) for i in only] or list(range(len(cands))))[k::n]
    with tempfile.TemporaryDirectory() as tmp, \
            ThreadPoolExecutor(int(os.environ.get('MUTATE_JOBS', os.cpu_count()))) as pool:
        rows = []
        if k == 0:                      # control: a proof that rejects everything is no judge
            control = prove_one(folder, tmp, len(cands), -1, lines, None)
            print('control', control['verdict'], control['by'], flush=True)
            if control['verdict'] != 'survived':
                raise SystemExit('the proof rejects the chip without a change')
        for f in as_completed([pool.submit(prove_one, folder, tmp, len(cands), i, lines,
                                           cands[i]) for i in todo]):
            rows.append(f.result())
            print(rows[-1]['site'], rows[-1]['verdict'], rows[-1]['by'], '|', rows[-1]['change'],
                  flush=True)
            with open(out, 'w') as f:
                json.dump(rows, f, indent=1)


def prove_one(folder, tmp, total, i, lines, cand):
    mutated, desc = mutate.apply(lines, cand) if cand else (lines, 'none')
    work = os.path.join(tmp, str(i))
    formal = os.path.join(ROOT, 'formal')
    shutil.copytree(os.path.join(formal, 'shell'), os.path.join(work, 'shell'),
                    ignore=shutil.ignore_patterns('shell_*[!v]'))
    os.makedirs(os.path.join(work, 'build'))
    for f in ('host_spi.v', 'crossbar.v'):
        shutil.copy(os.path.join(folder, f), os.path.join(work, 'build'))
    with open(os.path.join(work, 'build', 'chip_shell.v'), 'w') as f:
        f.write(formal_shell.open_core(''.join(mutated)))
    t = time.time()
    by, verdict = '', 'survived'
    for task in ('commands', 'memory', 'pops', 'pins', 'host'):
        try:
            code = subprocess.run(['timeout', str(PROVE_S), 'sby', '-f', 'shell.sby', task],
                                  cwd=os.path.join(work, 'shell'), capture_output=True).returncode
        except OSError as e:
            raise SystemExit(f'sby: {e}')
        if code:                        # 2: a counterexample, 124: no answer in time
            by, verdict = task, {2: 'killed', 124: 'timeout'}.get(code, f'error {code}')
            break
    shutil.rmtree(work)
    return dict(site=i, sites=total, op=cand[1] if cand else 'none', change=desc, verdict=verdict, by=by,
                seconds=round(time.time() - t))


def load(files):
    return {r['site']: r for f in files for r in json.load(open(f))}


def report(*outs):
    """report FILE... [then FILE...] [proof FILE...]: the files after "then"
    are a rerun of the first pass's survivors with the tests written because
    of them, and those after "proof" come from `prove`."""
    parts = {'first': [], 'then': [], 'proof': []}
    where = 'first'
    for o in outs:
        if o in parts:
            where = o
        else:
            parts[where].append(o)
    first, again, proof = (load(parts[p]) for p in parts)
    reasons = {}
    if os.path.exists(REASONS):
        reasons = {r['change']: r for r in json.load(open(REASONS))}
    rows = [r for _, r in sorted(first.items()) if r['verdict'] != 'invalid']
    total = next(iter(first.values()))['sites']
    missed = [r for r in rows if not caught(r)]
    live = [r for r in missed if not caught(again.get(r['site'], r))]
    done = len(rows) - len(live)
    harmless = sum(reasons.get(r['change'], {}).get('class') == 'harmless' for r in live)
    by = {}
    for r in rows:
        if caught(r):
            name = r['by'].split('.')[0]
            by[name] = by.get(name, 0) + 1
    out = ['# Mutation run: the chip outside the engine core', '',
           'Generated by `scripts/mutate_chip.py report` from the `mutation` workflow. '
           'Each mutant changes one operator in the Verilog of the host SPI, the register '
           'map, the crossbar or their wiring, and every chip test runs until one fails. '
           f'There is no sampling: {len(first)} of {total} sites were run. The engine core has '
           'its own reports, [mutation.md](mutation.md) and '
           '[mutation-core.md](mutation-core.md).', '',
           f'**Killed {done} of {len(rows)} ({100 * done / len(rows):.1f}%).** '
           f'The first pass killed {len(rows) - len(missed)}. The {len(missed)} it missed were '
           'traced to the signal they drive and got new tests; the rerun with those tests '
           f'killed {len(missed) - len(live)}. {len(live)} still survive'
           + (f'. In {harmless} of them, a host that keeps to the spec cannot see the '
              'difference: proven for the one that names a proof below, argued for the others'
              if harmless else '')
           + '.', '',
           'A test that ran out of time counts as missed, not as killed: the machine may just '
           'have been slow.', '',
           '| First test file to notice, first pass | Mutants |', '|---|---:|']
    out += [f'| `{k}` | {v} |' for k, v in sorted(by.items(), key=lambda x: (-x[1], x[0]))]
    if proof:
        out += proof_section(rows, proof, again)
    if missed:
        out += ['', '## Missed by the first pass', '',
                '| Site | Change | What it breaks | Now |', '|---:|---|---|---|']
        for r in missed:
            why = reasons.get(r['change'], {'class': 'open', 'reason': 'open'})
            new = again.get(r['site'], r)
            who = f"killed by `{new['by'].split('.')[-1]}`" if caught(new) else why['class']
            out.append(f"| {r['site']} | `{cell(r['change'])}` | {cell(why['reason'])} | {who} |")
    with open(REPORT, 'w', newline='\n') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{done} of {len(rows)} killed, {len(missed)} missed at first, {len(live)} still '
          f'survive, {len(first)} of {total} run')


def proof_section(rows, proof, again):
    """The same mutants with the proof in formal/shell as the judge."""
    judged = [(r, proof[r['site']]) for r in rows if r['site'] in proof]
    bad = [p for _, p in judged if caught(p)]
    same = [(r, p) for r, p in judged if p['verdict'] == 'survived']
    late = [p for _, p in judged if not caught(p) and p['verdict'] != 'survived']
    by = {}
    for p in bad:
        by[p['by']] = by.get(p['by'], 0) + 1
    seen = [r['site'] for r, _ in same if caught(again.get(r['site'], r))]
    out = ['', '## The proof as the judge', '',
           'The proof in [formal/shell](../formal/shell) compares the same Verilog with '
           '[host-interface.md](host-interface.md), without the tests. It ran on '
           f'{len(judged)} of the {len(rows)} mutants and rejects {len(bad)}: '
           + ', '.join(f'{n} in `{t}`' for t, n in sorted(by.items(), key=lambda x: -x[1])) + '. '
           'It accepts the chip without a change, which is the control.', '',
           'A rejected mutant is not always a fault that a user could see. The proof lets every '
           'core output take any value in any clock, sets no limit on the host clock, and wants '
           'each answer in the same clock as the reference. One mutant marked `harmless` below '
           '(`_1279`) is rejected here, while `formal/split` proves the whole chip with that '
           'change equal to the committed one at every pin. So the count says that the proof '
           'leaves no operator unchecked, not that every mutant is a real bug.']
    if same:
        out += ['', f'It accepts {len(same)}, so these changes make no difference that the spec '
                f"knows of: sites {', '.join(str(r['site']) for r, _ in same)}."
                + (f" The tests do fail on {', '.join(map(str, seen))}." if seen else '')]
    if late:
        out += ['', 'No answer in the time limit: sites '
                + ', '.join(str(p['site']) for p in late) + '.']
    return out


def caught(row):
    return row['verdict'] == 'killed' and not row['by'].endswith('(timeout)')


def cell(text):
    return text.replace('|', '\\|').replace('`', '')


def main():
    cmd, *args = sys.argv[1:]
    if cmd == 'split':
        split(args[0])
    elif cmd == 'run':
        run(*args)
    elif cmd == 'prove':
        prove(*args)
    elif cmd == 'report':
        report(*args)


if __name__ == '__main__':
    main()
