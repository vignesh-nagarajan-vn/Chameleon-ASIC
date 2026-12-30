"""Run the independent parts of scripts/check.sh side by side.

    python scripts/check_jobs.py [--no-ocaml] [--jobs N] [--only REGEX]

One job per cocotb chip test module (one per test for the slowest modules),
one per lockstep top, one per formal task, and one each for the Python
tests, the H1 tests, the H1 pin tests, the Verilator lint, the evidence page and the sealed-list table. Every job has its own results
file, log and work directory in .check/, so none can read another's result.
The checks are the ones the serial scripts run (scripts/lockstep.sh,
scripts/formal.sh, test/Makefile). Waveform dumps are off here (vvp -none):
the jobs would all write tb.fst.
Rerun one module with `cd test && make COCOTB_TEST_MODULES=<module>` for a
waveform. The generated Verilog must exist: check.sh writes it first.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

import chip_modules

ROOT = os.environ.get('CHAMELEON') or os.getcwd()
OUT = os.path.join(ROOT, '.check')
TOP = 'tt_um_vignesh_nagarajan_vn_chameleon'
# Started first, slowest first, so the run does not end waiting for one of
# them (order measured on a 4-core cloud container). A name covers its tests.
SLOW = ('formal:host_spi:reads', 'formal:host_spi:cover', 'chip:test_crossbar_sweep_chip',
        'chip:test_tables_chip',
        'chip:test_can_node_chip:chip_can_node_arbitration',
        'chip:test_ping_chip:chip_ping_largest',
        'chip:test_eth10_chip', 'chip:test_eth10_rx_chip', 'chip:test_demoboard_chip',
        'formal:host_spi:writes', 'formal:host_spi:pops', 'formal:shell:host',
        'formal:split:same',
        'formal:host_spi:miso', 'chip:test_lane_matrix_chip', 'chip:test_indep_can_chip',
        'lockstep:core', 'chip:test_indep_ping_chip', 'chip:test_indep_eth10_chip')
SPLIT = ('test_crossbar_sweep_chip', 'test_eth10_chip', 'test_eth10_rx_chip',
         'test_can_rx_chip', 'test_can_node_chip', 'test_ping_chip',
         'test_i2c_break_chip', 'test_uart_break_chip', 'test_usb_break_chip',
         'test_cross_usb_keyboard_chip', 'test_cross_usb_break_chip',
         'test_blind_uart_break_chip', 'test_blind_tlc5620_chip')


INSTALL = 'The install lines are in docs/adding-a-protocol.md.'


def need(*tools):
    """Stop with a sentence, not a traceback, when a tool is missing."""
    missing = [t for t in tools if not shutil.which(t)]
    if missing:
        sys.exit(f'check_jobs.py: not installed or not in PATH: {", ".join(missing)}. {INSTALL}')


def modules():
    text = open(os.path.join(ROOT, 'test', 'Makefile')).read()
    return chip_modules.base(text) + chip_modules.blind(text) + chip_modules.draw(text) \
        + chip_modules.cross()


def cocotb_job(name, cwd, build, make_args, env=None):
    results = os.path.join(OUT, name.replace(':', '_') + '.xml')
    return dict(name=name, cwd=cwd, results=results, env=env or {}, cmd=[
        'make', '-s', 'FST=-none', 'SIM_BUILD=' + build,
        'COCOTB_RESULTS_FILE=' + results] + make_args)


def jobs(ocaml):
    out = [dict(name='lint', cmd=[
        'verilator', '--lint-only', '-Wall', '-Wno-DECLFILENAME',
        '-Wno-UNUSEDSIGNAL', '-Wno-COMBDLY', '--top-module', TOP,
        'src/chameleon.v', 'src/sram_bb.v']),
        dict(name='evidence', cmd=[sys.executable, 'scripts/evidence.py', '--check']),
        dict(name='blind', cmd=[sys.executable, 'scripts/blind_score.py', '--check']),
        dict(name='draw', cmd=[sys.executable, 'scripts/draw_score.py', '--check'])]
    for m in modules():
        tests = ['']
        if m in SPLIT:     # each test of a slow module is its own job
            text = open(os.path.join(ROOT, 'test', m + '.py')).read()
            tests = re.findall(r'^@cocotb\.test.*\nasync def (\w+)\(', text, re.M)
            assert len(tests) == text.count('@cocotb.test'), m
        for t in tests:
            only = [f'COCOTB_TEST_FILTER={t}$$'] if t else []
            out.append(cocotb_job('chip:' + m + (t and ':' + t), 'test',
                                  os.path.join(OUT, 'rtl'),
                                  ['COCOTB_TEST_MODULES=' + m] + only))
    out.append(dict(name='slow', cmd=[sys.executable, 'test/slow/run.py', '--fixed']))
    py = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider']
    out.append(dict(name='pytest', cmd=py + ['tools']))
    if os.path.isdir(os.path.join(ROOT, 'demos/usb/tests')):
        out.append(dict(name='h1', cmd=py + ['demos/usb/tests']))
        out.append(cocotb_job('h1_pins', 'demos/usb/sim', os.path.join(OUT, 'h1_pins'),
                              ['COCOTB_TEST_MODULES=test_usb_host_chip']))
    if not ocaml:
        return out
    for top in ('block', 'core'):
        out.append(cocotb_job('lockstep:' + top, 'test/lockstep',
                              os.path.join(OUT, 'lockstep_' + top), [],
                              {'LOCKSTEP_TOP': top}))
    for folder in sorted(os.listdir(os.path.join(ROOT, 'formal'))):
        cwd = os.path.join(ROOT, 'formal', folder)
        for sby in sorted(f for f in os.listdir(cwd) if f.endswith('.sby')) \
                if os.path.isdir(cwd) else []:
            tasks = subprocess.run(['sby', '--dumpdefaults', sby], cwd=cwd,
                                   check=True, capture_output=True, text=True)
            for task in tasks.stdout.split():
                work = os.path.join(OUT, 'formal', sby[:-4], task, 'run')
                os.makedirs(os.path.dirname(work))
                out.append(dict(name=f'formal:{sby[:-4]}:{task}', cwd=cwd,
                                cmd=['sby', '-f', '-d', work, sby, task]))
    return out


def count(results):
    """(tests, failed) of a cocotb results file; a missing file is a failure."""
    try:
        cases = list(ET.parse(results).iter('testcase'))
    except (OSError, ET.ParseError):
        return 0, 1
    bad = sum(c.find('failure') is not None or c.find('error') is not None
              for c in cases)
    # A skipped test has checked nothing, so it is not counted.
    return sum(c.find('skipped') is None for c in cases), bad


def environ(cwd, extra=None):
    # The Makefiles find their sources through $(PWD).
    return {**os.environ, 'PWD': cwd, **(extra or {})}


def run(job):
    start = time.time()
    log = os.path.join(OUT, job['name'].replace(':', '_') + '.log')
    cwd = os.path.join(ROOT, job.get('cwd', '.'))
    with open(log, 'w') as f:
        rc = subprocess.run(job['cmd'], stdout=f, stderr=subprocess.STDOUT,
                            cwd=cwd, env=environ(cwd, job.get('env'))).returncode
    note, ok = '', rc == 0
    if 'results' in job:
        tests, bad = count(job['results'])
        ok = ok and tests > 0 and bad == 0
        note = f'{tests - bad} of {tests} tests'
        job['tests'] = tests
    elif 'pytest' in job['cmd']:
        note = open(log).read().strip().splitlines()[-1]
    return job, ok, note, time.time() - start, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-ocaml', action='store_true')
    ap.add_argument('--jobs', type=int, default=os.cpu_count())
    ap.add_argument('--only', default='')
    args = ap.parse_args()
    if not os.path.exists(os.path.join(ROOT, 'test', 'Makefile')):
        sys.exit(f'check_jobs.py: run it from the top folder of the repository, not from {ROOT}')
    if not args.no_ocaml and not shutil.which('sby'):
        sys.exit('check_jobs.py: sby (SymbiYosys) is not in PATH. '
                 'Without the OCaml and formal tools, add --no-ocaml')
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    # One compile of the chip, shared by every chip test module.
    todo = [j for j in jobs(not args.no_ocaml) if re.search(args.only, j['name'])]
    if not todo:
        sys.exit(f'check_jobs.py: no job matches {args.only!r}. A new chip test '
                 'must be in COCOTB_TEST_MODULES in test/Makefile')
    if any(j['name'] == 'lint' for j in todo):
        need('verilator')
    if any(j['name'].startswith('chip:') for j in todo):
        build = os.path.join(OUT, 'rtl')
        cwd = os.path.join(ROOT, 'test')
        need('make', 'iverilog', 'cocotb-config')
        if subprocess.run(['make', '-s', 'SIM_BUILD=' + build, build + '/sim.vvp'],
                          cwd=cwd, env=environ(cwd)).returncode:
            sys.exit('check_jobs.py: the chip simulation did not build, see the message '
                     f'above. If it names libpython, install python3-dev. {INSTALL}')
    todo.sort(key=lambda j: next((i for i, name in enumerate(SLOW)
                                  if j['name'].startswith(name)), len(SLOW)))
    failed, chip, report = [], 0, []
    start = time.time()
    with ThreadPoolExecutor(args.jobs) as pool:
        for f in as_completed([pool.submit(run, j) for j in todo]):
            job, ok, note, seconds, log = f.result()
            if job['name'].startswith('chip:'):
                chip += job.get('tests', 0)
            report.append(dict(name=job['name'], ok=ok, note=note,
                               seconds=round(seconds)))
            print(f"{'pass' if ok else 'FAIL'}  {job['name']:34} "
                  f"{seconds:6.0f} s  {note}", flush=True)
            if not ok:
                failed.append(job['name'])
                print(''.join(open(log).readlines()[-40:]), flush=True)
    formal = sum(j['name'].startswith('formal:') for j in todo)
    print(f'{len(todo) - len(failed)} of {len(todo)} jobs passed: {chip} chip '
          f'tests, {formal} formal tasks, {time.time() - start:.0f} s')
    with open(os.path.join(OUT, 'summary.json'), 'w') as f:
        json.dump(sorted(report, key=lambda r: r['name']), f, indent=1)
    if failed:
        print('failed: ' + ' '.join(sorted(failed)))
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
