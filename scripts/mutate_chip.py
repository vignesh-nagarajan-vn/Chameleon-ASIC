"""Mutation testing of the chip outside the engine core: the host SPI, the
register map, the crossbar and the wiring between them. scripts/mutate.py
covers the engine core against the golden model. Here the judges are the
chip tests, which see only the pins.

    python scripts/mutate_chip.py split DIR            # needs OCaml
    python scripts/mutate_chip.py run DIR OUT 0/16     # shard 0 of 16, no OCaml
    python scripts/mutate_chip.py run DIR OUT 0/1 12 40    # these sites only
    python scripts/mutate_chip.py report OUT...        # writes docs/mutation-chip.md

`split` builds the chip from a copy of hw/ in which the engine core is an
instance instead of flat logic, so that every operator left in shell.v is
outside the core. The core itself is the module lockstep uses. hw/ is not
changed.

`run` changes one operator of shell.v at a time and runs every chip test
module, several at once, until one fails. Killed: a test failed or timed
out. Survived: all passed. There is no sampling: the shards together cover
every site. The first shard starts with all tests on the unmutated split
chip, which must pass.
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
import mutate
from check_jobs import count

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST = os.path.join(ROOT, 'test')
REPORT = os.path.join(ROOT, 'docs', 'mutation-chip.md')
REASONS = os.path.join(ROOT, 'docs', 'mutation-chip.json')   # why each survivor lives
TIMEOUT_S = 1500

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
        for name, args in (('shell.v', []), ('core.v', ['engine_core'])):
            r = subprocess.run(['dune', 'exec', '--no-print-directory', './bin/generate.exe',
                                '--', *args], cwd=hw, env=env, check=True, capture_output=True)
            open(os.path.join(out, name), 'wb').write(r.stdout)
    print(f'{len(sites(out)[1])} sites outside the engine core')


def sites(folder):
    lines = open(os.path.join(folder, 'shell.v')).readlines()
    return lines, mutate.candidates(lines)


def test_jobs():
    """(module, filter) of every chip test module; the sweeps one by one."""
    mods = chip_modules.base(open(os.path.join(TEST, 'Makefile')).read())
    mods.sort(key=lambda m: FIRST.index(m) if m in FIRST else len(FIRST))
    out = []
    for m in mods:
        text = open(os.path.join(TEST, m + '.py')).read()
        names = re.findall(r'^@cocotb\.test.*\nasync def (\w+)\(', text, re.M)
        out += [(m, n) for n in names] if m.startswith(('test_crossbar_sweep', 'test_eth10', 'test_can_', 'test_ping')) \
            else [(m, '')]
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
                'invalid' if why == 'does not compile' else 'killed'
            rows.append(dict(site=i, sites=len(cands), op=cands[i][1], change=desc,
                             verdict=verdict, by=why, seconds=round(time.time() - t)))
            print(f"{i} {verdict} {why} | {desc}", flush=True)
            with open(out, 'w') as f:
                json.dump(rows, f, indent=1)


def report(*outs):
    rows = sorted((r for f in outs for r in json.load(open(f))), key=lambda r: r['site'])
    reasons = {}
    if os.path.exists(REASONS):
        reasons = {r['change']: r for r in json.load(open(REASONS))}
    total = rows[0]['sites']
    valid = [r for r in rows if r['verdict'] != 'invalid']
    live = [r for r in valid if r['verdict'] == 'survived']
    killed = len(valid) - len(live)
    by = {}
    for r in valid:
        if r['by']:
            name = r['by'].split(' ')[0].split('.')[0]
            by[name] = by.get(name, 0) + 1
    out = ['# Mutation run: the chip outside the engine core', '',
           'Generated by `scripts/mutate_chip.py report` from the `mutation` workflow. '
           'Each mutant changes one operator in the Verilog of the host SPI, the register '
           'map, the crossbar or their wiring, and every chip test runs until one fails. '
           f'There is no sampling: {len(rows)} of {total} sites were run. The engine core has '
           'its own reports, [mutation.md](mutation.md) and '
           '[mutation-core.md](mutation-core.md).', '',
           f'**Killed {killed} of {len(valid)} ({100 * killed / len(valid):.1f}%).** '
           f'{len(live)} survived.', '',
           '| First test file to notice | Mutants |', '|---|---:|']
    out += [f'| `{k}` | {v} |' for k, v in sorted(by.items(), key=lambda x: (-x[1], x[0]))]
    if live:
        out += ['', '## Survivors', '', '| Site | Operator | Change | Class | Reason |',
                '|---:|---|---|---|---|']
        for r in live:
            why = reasons.get(r['change'], {'class': 'open', 'reason': ''})
            out.append(f"| {r['site']} | {r['op']} | `{cell(r['change'])}` | "
                       f"{why['class']} | {cell(why['reason'])} |")
    with open(REPORT, 'w', newline='\n') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{killed} of {len(valid)} killed, {len(live)} survived, {len(rows)} of {total} run')


def cell(text):
    return text.replace('|', '\\|').replace('`', '')


def main():
    cmd, *args = sys.argv[1:]
    if cmd == 'split':
        split(args[0])
    elif cmd == 'run':
        run(*args)
    elif cmd == 'report':
        report(*args)


if __name__ == '__main__':
    main()
