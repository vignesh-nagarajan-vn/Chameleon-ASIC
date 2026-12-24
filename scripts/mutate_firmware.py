#!/usr/bin/env python3
"""Mutation testing of the firmware: change one instruction word of a program,
run its chip tests, and see if one fails.

    python3 scripts/mutate_firmware.py baseline [--jobs N]   # unchanged programs: times, loads
    python3 scripts/mutate_firmware.py control               # the wrapper works: no change, self-jump
    python3 scripts/mutate_firmware.py sample --per-file N   # draws the mutants, once
    python3 scripts/mutate_firmware.py run [--jobs N] [--limit N]    # goes on after a stop
    python3 scripts/mutate_firmware.py rerun MODULE ID...    # one more test module on some mutants
    python3 scripts/mutate_firmware.py seeds 101 110         # unchanged programs, other seeds
    python3 scripts/mutate_firmware.py show ID...            # a mutant and the lines around it
    python3 scripts/mutate_firmware.py report                # writes docs/mutation-firmware.md

The tests load programs with chameleon.asm.assemble_file. A module on
PYTHONPATH wraps that function, so no program file changes. The sample is in
docs/mutation-firmware.json, drawn with a fixed seed before the first result.
Each result is saved at once in test/mutate_work_fw/results.jsonl; `report`
copies them into the JSON file. A judge stops at its first failed test.

A test that hangs is stopped by a limit on simulated time, twice what the
unchanged program needs plus 0.2 ms, so a busy machine cannot cause a false
kill. A second limit, on processor time, catches a simulation that stands
still: 3 times the unchanged module, plus 30 s. Both give `time limit`.
"""
import argparse
import json
import os
import random
import re
import resource
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from chameleon import asm, isa  # noqa: E402

WORK = os.path.join(ROOT, 'test', 'mutate_work_fw')
DATA = os.path.join(ROOT, 'docs', 'mutation-firmware.json')
PAGE = os.path.join(ROOT, 'docs', 'mutation-firmware.md')
RESULTS = os.path.join(WORK, 'results.jsonl')
RERUNS = os.path.join(WORK, 'reruns.jsonl')
BASELINE_2 = os.path.join(WORK, 'baseline2.json')
BASELINE = os.path.join(WORK, 'baseline.json')
SEED = 20261224

SEALED = ('sda2506 qi rc_encode morse em4305 microwire tlc5620 ir_nec i2s mdio dmx512 '
          'cjtag modbus lin sdq ir_rc5 wiegand am230x swim dcf77 t55xx ir_sirc pjdl '
          'sle44xx sae_j1850_vpw dali avr_pdi usb_power_delivery ir_rc6 aud em4100').split()
SECOND = {'usb_power_delivery': 'test_cross_usb_pd_chip'}
# (module, test filter or None) of the older programs: first test, second test.
OLDER = {
    'uart_tx': [('test', 'chip_uart_tx_sigrok'), ('test_indep_uart_chip', 'chip_indep_uart_tx')],
    'uart_rx': [('test_uart_rx_chip', None), ('test_indep_uart_chip', 'chip_indep_uart_rx')],
    'i2c_controller': [('test_i2c_controller_chip', None),
                       ('test_indep_i2c_controller_chip', None)],
    'i2c_target': [('test_i2c_target_chip', None), ('test_indep_i2c_target_chip', None)],
    'spi_controller': [('test_spi_controller_chip', None),
                       ('test_indep_spi_controller_chip', None)],
    'spi_target': [('test_spi_target_chip', None), ('test_indep_spi_target_chip', None)],
}

HOOK = '''"""Written by scripts/mutate_firmware.py. Wraps chameleon.asm.assemble_file."""
import os
if os.environ.get('FWMUT_ROOT') and os.environ.get('COCOTB_TEST_MODULES'):
    import json, sys
    root = os.environ['FWMUT_ROOT']
    sys.path.insert(0, os.path.join(root, 'tools'))
    from chameleon import asm
    change = json.loads(os.environ.get('FWMUT_CHANGE') or 'null')
    log = os.environ['FWMUT_LOG']
    original = asm.assemble_file
    sim_limits = json.loads(os.environ.get('FWMUT_SIM') or '{}')
    guarded = set()

    def guard():
        """Called inside a test: fail it when it takes too long."""
        import cocotb
        import cocotb.regression
        from cocotb.triggers import Timer
        test = getattr(cocotb.regression._manager_inst, '_test', None)
        name = test.name if test else ''        # none while a module is imported
        if name in guarded or name not in sim_limits:
            return
        guarded.add(name)

        async def limit():
            await Timer(sim_limits[name], unit='ns')
            raise TimeoutError('simulated time limit of the mutation run')
        cocotb.start_soon(limit())

    def assemble_file(path, base=0):
        progs = original(path, base)
        guard()
        name = os.path.relpath(os.path.realpath(path), os.path.realpath(root))
        note = 'load'
        if change and name == change['file']:
            words = progs[change['program']].words
            field, old = change['field'], words[change['word']]
            if 'add' in change:
                value = (old + change['add']) & field
            else:
                value = change['set']
            if change.get('self'):          # a jump to its own address
                value += progs[change['program']].base + change['word']
            words[change['word']] = old & ~field & 0xFFFFFFFF | value
            assert words[change['word']] != old
            note = 'changed'
        with open(log, 'a') as f:
            f.write(note + ' ' + name + '\\n')
        return progs
    asm.assemble_file = assemble_file
'''


def judges(folder):
    if folder in OLDER:
        return OLDER[folder]
    return [(f'test_{folder}_chip', None),
            (SECOND.get(folder, f'test_cross_{folder}_chip'), None)]


def later_judges(file):
    """The tests written because of the first sample that load this program."""
    base = json.load(open(BASELINE_2))
    return [(m, None) for m, r in base.items() if any(x.endswith(' ' + file) for x in r['loads'])]


def key(module, only):
    return module + (':' + only if only else '')


# One run of one test module.

def setup(slot):
    """The worker's own compiled chip."""
    build = os.path.join(WORK, f'sim{slot}')
    env = {**os.environ, 'PWD': os.path.join(ROOT, 'test')}
    if not os.path.exists(build + '/sim.vvp'):
        subprocess.run(['make', '-s', 'FST=-none', 'SIM_BUILD=' + build, build + '/sim.vvp'],
                       cwd=os.path.join(ROOT, 'test'), env=env, check=True,
                       stdout=subprocess.DEVNULL)
    return build


SIM = re.compile(r'\*\* \S+?\.(\w+) +PASS +([\d.]+) ')
RECORD = re.compile(r'\s*[\d.]+ns [A-Z]+ ')
ERROR = re.compile(r'([\w.]+(Error|Exception|Timeout)|[A-Z]\w+Error)\b')
FAILED = re.compile(r'cocotb\.regression\s+(\S+) failed')
PASSED = re.compile(r'\*\* TESTS=(\d+) PASS=(\d+) FAIL=(\d+) SKIP=(\d+)')


def judge(slot, module, only, change=None, cpu=None, sim=None, seed=None):
    """Run one module. Returns outcome, first failed test, loads, cpu, wall."""
    build = setup(slot)
    log = os.path.join(WORK, f'loads{slot}.txt')
    open(log, 'w').close()
    env = {**os.environ, 'PWD': os.path.join(ROOT, 'test'), 'FWMUT_ROOT': ROOT,
           'FWMUT_LOG': log, 'FWMUT_CHANGE': json.dumps(change) if change else '',
           'FWMUT_SIM': json.dumps({k: round(2 * v + 2e5) for k, v in (sim or {}).items()}),
           'PYTHONPATH': os.path.join(WORK, 'hook'), 'COCOTB_RANDOM_SEED': '1',
           'COCOTB_ANSI_OUTPUT': '0', 'PYTHONDONTWRITEBYTECODE': '1'}
    cmd = ['make', '-s', 'FST=-none', 'SIM_BUILD=' + build,
           'COCOTB_RESULTS_FILE=' + os.path.join(WORK, f'results{slot}.xml'),
           'COCOTB_TEST_MODULES=' + module]
    if seed is not None:
        env['BLIND_SEED'] = str(seed)
    if only:
        cmd.append('COCOTB_TEST_FILTER=' + only)

    def limit():
        if cpu:
            resource.setrlimit(resource.RLIMIT_CPU, (int(cpu), int(cpu) + 5))
    start = time.time()
    p = subprocess.Popen(cmd, cwd=os.path.join(ROOT, 'test'), env=env, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         errors='replace', start_new_session=True, preexec_fn=limit)
    failed, reason, counts, tail, times = None, '', None, [], {}
    for line in p.stdout:
        if failed:          # the traceback, up to the next record of the log
            if RECORD.match(line):
                os.killpg(p.pid, signal.SIGKILL)
                break
            tail.append(line.strip())
            continue
        tail = tail[-14:] + [line.rstrip()]
        m = FAILED.search(line)
        if m:
            failed, tail = m[1], []
            continue
        m = SIM.search(line)
        if m:
            times[m[1]] = float(m[2])
        m = PASSED.search(line)
        if m:
            counts = [int(v) for v in m.groups()]
    _, _, use = os.wait4(p.pid, 0)
    p.returncode = 0
    p.stdout.close()
    used = use.ru_utime + use.ru_stime
    if failed:              # killed, so the time of the simulator is not known
        used = time.time() - start
        reason = next((t for t in reversed(tail) if ERROR.match(t)), '')
    loads = sorted(set(open(log).read().splitlines()))
    if failed:
        outcome = 'limit' if any('simulated time limit' in t for t in tail) else 'fail'
    elif counts and counts[2] == 0 and counts[1] > 0:
        outcome = 'pass'
    elif cpu and used >= cpu - 1:
        outcome = 'limit'
    else:
        outcome = 'broken'
    return dict(judge=key(module, only), outcome=outcome, test=failed,
                reason=reason[:200] if failed else '\n'.join(tail) if outcome == 'broken' else '',
                loads=loads, sim=times, cpu=round(used, 1), wall=round(time.time() - start, 1))


def prepare():
    os.makedirs(os.path.join(WORK, 'hook'), exist_ok=True)
    with open(os.path.join(WORK, 'hook', 'sitecustomize.py'), 'w') as f:
        f.write(HOOK)


def pool(jobs, todo, work, first=0):
    """work(slot, item) for every item, on `jobs` threads with a slot each."""
    slots, lock = list(range(first, first + jobs)), threading.Lock()

    def one(item):
        with lock:
            slot = slots.pop()
        try:
            return work(slot, item)
        finally:
            with lock:
                slots.append(slot)
    with ThreadPoolExecutor(jobs) as ex:
        return list(ex.map(one, todo))


# The unchanged programs.

def baseline(args):
    prepare()
    todo = sorted({j for f in SEALED + list(OLDER) for j in judges(f)}, key=str)
    seen = {}
    if os.path.exists(BASELINE):
        seen = json.load(open(BASELINE))
    todo = [j for j in todo if key(*j) not in seen]
    lock = threading.Lock()

    def work(slot, j):
        r = judge(slot, *j)
        with lock:
            seen[key(*j)] = r
            with open(BASELINE, 'w') as f:
                json.dump(seen, f, indent=1)
            print(r['outcome'], r['judge'], r['cpu'], r['test'] or '', flush=True)
    pool(args.jobs, todo, work)
    bad = [k for k, r in seen.items() if r['outcome'] != 'pass']
    print(f'{len(seen) - len(bad)} of {len(seen)} pass unchanged,',
          f"{sum(r['cpu'] for r in seen.values()):.0f} s of processor time", *bad)
    return bool(bad)


# The changes.

def field(hi, lo):
    return (1 << hi + 1) - (1 << lo)


def changes(prog):
    """{kind: [(word, field, dict(set=) or dict(add=), text)]} of a program."""
    out = {k: [] for k in KINDS}
    is_data = data_words(prog)

    def put(kind, k, mask, value, text):
        """A new value of a field. Drops a change that gives the same word."""
        w = prog.words[k]
        if w & mask != value & mask:
            out[kind].append((k, mask, dict(set=value & mask), text))

    for k, w in enumerate(prog.words):
        if is_data[k]:
            continue
        op, delay = w >> 27, w >> 22 & 31
        arg = w & 0x3FFFF
        name = isa.OP_NAMES[op].upper()
        if op in (1, 2, 3):                                     # JMP CALL RET
            cond = arg >> 13
            if 6 <= cond <= 19:
                put('condition', k, field(17, 13), (cond ^ 1) << 13,
                    f'{name} {isa.CONDS[cond]} -> {isa.CONDS[cond ^ 1]}')
            put('no jump', k, field(31, 27) | field(17, 0), 0, f'{name} -> NOP')
        if op == 4 and arg >> 12 & 15 != 5:                     # WAIT
            put('condition', k, 1 << 16, ~w, 'WAIT for the other level')
        for d in (delay - 1, delay + 1):
            if 0 <= d <= 31:
                put('delay', k, field(26, 22), d << 22, f'{name} delay {delay} -> {d}')
        if op == 5 and arg >> 16 >= 2 or 16 <= op <= 23 and not arg >> 16 & 1:
            v = arg & 0xFFFF                                    # SET x|y, ALU
            shift = op in (21, 22)
            for n in (v - 1, v + 1):
                if 0 <= n <= (31 if shift else 0xFFFF):
                    put('count', k, field(15, 0), n, f'{name} immediate {v} -> {n}')
        if op in (6, 7):                                        # OUT IN
            v = arg & 31 or 32
            for n in (v - 1, v + 1):
                if 1 <= n <= 32:
                    put('count', k, field(4, 0), n & 31, f'{name} {v} -> {n} bits')
        if op in (13, 14):                                      # LD ST
            for d in (-1, 1):
                out['count'].append((k, field(9, 0), dict(add=d & 0x3FF),
                                     f'{name} address {d:+d}'))
        if op == 5 and arg >> 16 < 2:                           # SET pins|pindirs
            for b in range(8):
                if arg >> 8 + b & 1:
                    put('level', k, 1 << b, ~w,
                        f"SET {'pindirs' if arg >> 16 else 'pins'} bit {b} flipped")
        if w >> 21 & 1:
            for b in range(prog.side_count):
                put('level', k, 1 << 18 + b, ~w, f'{name} side-set bit {b} flipped')
        if op not in (0, 1, 2, 3):
            put('no-op', k, field(31, 27) | field(17, 0), 0, f'{name} -> NOP')
    return out


NOTICED = ('killed', 'time limit')
KINDS = ('condition', 'no jump', 'delay', 'count', 'level', 'no-op')


def data_words(prog):
    """Which words come from .word."""
    return [getattr(prog, 'cham_lines')[n - 1].split(';')[0].split(':')[-1].strip()
            .startswith('.word') for n in prog.src_lines]


def programs(file):
    path = os.path.join(ROOT, file)
    progs = asm.assemble_file(path)
    lines = open(path).read().splitlines()
    for p in progs:
        p.cham_lines = lines
    return progs


def files():
    out = []
    for folder in SEALED + list(OLDER):
        d = os.path.join(ROOT, 'programs', folder)
        out += [(folder, f'programs/{folder}/{f}')
                for f in sorted(os.listdir(d)) if f.endswith('.cham')]
    return out


def sample(args):
    seed, first = SEED, {}
    if args.again:
        first, seed = load(), SEED + 1
    elif os.path.exists(DATA):
        sys.exit('the sample is drawn already: ' + DATA)
    if 'again' in first:
        sys.exit('the second sample is drawn already')
    taken = {(m['file'], m['kind'], m['program'], m['word']) for m in first.get('mutants', [])}
    loaded = {}
    for r in json.load(open(BASELINE)).values():
        for line in r['loads']:
            loaded.setdefault(line.split()[1], set()).add(r['judge'])
    out, sites, skipped = [], Counter(), []
    for folder, file in files():
        if not loaded.get(file, set()) & {key(*j) for j in judges(folder)}:
            skipped.append(file)
            continue
        rng = random.Random(f'{seed}/{file}')
        pools = {k: [] for k in KINDS}
        for n, prog in enumerate(programs(file)):
            for kind, items in changes(prog).items():
                pools[kind] += [(n, *i) for i in items]
                sites[kind] += len(items)
        for items in pools.values():
            rng.shuffle(items)
        # A random kind for each draw, so that the rare kinds are seen too.
        # A site is a kind and a word: one change of it at most.
        drawn, used = [], set()
        while len(drawn) < args.per_file and any(pools.values()):
            kind = rng.choice([k for k in KINDS if pools[k]])
            n, word, mask, how, text = pools[kind].pop()
            if (kind, n, word) in used or (file, kind, n, word) in taken:
                continue
            used.add((kind, n, word))
            drawn.append(dict(id='', file=file, folder=folder, kind=kind, program=n,
                              word=word, field=mask, **how, text=text))
        out += drawn
    for k, m in enumerate(out):
        m['id'] = f"{'a' if args.again else 'm'}{k:03d}"
    order = [m['id'] for m in out]
    random.Random(seed).shuffle(order)
    drawn = dict(seed=seed, per_file=args.per_file, sites=dict(sites), not_loaded=skipped,
                 order=order, mutants=out)
    with open(DATA, 'w') as f:
        json.dump(dict(first, again=drawn) if args.again else drawn, f, indent=1)
        f.write('\n')
    print(len(out), 'mutants of', len({m['file'] for m in out}), 'programs,',
          sum(sites.values()), 'possible changes', dict(Counter(m['kind'] for m in out)),
          'not loaded by a judge:', skipped)


def load():
    return json.load(open(DATA))


def both(data):
    """The changes of both samples."""
    return data['mutants'] + data.get('again', {}).get('mutants', [])


def results():
    out = {}
    if os.path.exists(RESULTS):
        for line in open(RESULTS):
            r = json.loads(line)
            out[r['id']] = r
    return out


CHANGE_KEYS = ('file', 'program', 'word', 'field', 'set', 'add', 'self')


def try_mutant(slot, m, base, more=()):
    """The judges in turn until one fails."""
    runs = []
    for j in judges(m['folder']) + list(more):
        b = base[key(*j)]
        if not any(line.endswith(' ' + m['file']) for line in b['loads']):
            continue
        r = judge(slot, *j, change={k: m[k] for k in CHANGE_KEYS if k in m},
                  cpu=3 * b['cpu'] + 30, sim=b['sim'])
        assert f"changed {m['file']}" in r['loads'], (m, r)
        r.pop('loads')
        r.pop('sim')
        runs.append(r)
        if r['outcome'] != 'pass':
            break
    end = runs[-1]['outcome']
    return dict(id=m['id'], result={'fail': 'killed', 'limit': 'time limit',
                                    'pass': 'survived'}.get(end, end), runs=runs)


def run(args):
    prepare()
    data, base, done = load(), json.load(open(BASELINE)), results()
    if args.again:
        data = data['again']
        modules = sorted(f[:-3] for f in os.listdir(os.path.join(ROOT, 'test'))
                         if f.startswith('test_cross_') and f.endswith('_mutants_chip.py'))
        new = json.load(open(BASELINE_2)) if os.path.exists(BASELINE_2) else {}
        for module in modules:
            if module not in new:
                new[module] = judge(30, module, None)
                assert new[module]['outcome'] == 'pass', new[module]
                json.dump(new, open(BASELINE_2, 'w'), indent=1)
        base.update(new)
    by_id = {m['id']: m for m in data['mutants']}
    todo = [by_id[i] for i in data['order'] if i not in done]
    if args.limit:
        todo = todo[:args.limit]
    lock, start, n = threading.Lock(), time.time(), [0]

    def work(slot, m):
        r = try_mutant(slot, m, base, later_judges(m['file']) if args.again else ())
        with lock:
            with open(RESULTS, 'a') as f:
                f.write(json.dumps(r) + '\n')
            n[0] += 1
            print(f"{n[0]}/{len(todo)} {time.time() - start:.0f}s {r['result']:10} {m['id']} "
                  f"{m['file'].split('/')[-1]} w{m['word']} {m['text']} "
                  f"{sum(x['cpu'] for x in r['runs']):.0f}s", flush=True)
    pool(args.jobs, todo, work, first=30 if args.again else 0)
    done = results()
    print(Counter(done[i]['result'] for i in data['order'] if i in done))


def control(args):
    """No change: the tests pass (see baseline). A word that jumps to itself:
    a test fails, for the first word of the loop of every program file."""
    prepare()
    base = json.load(open(BASELINE))
    path, todo = os.path.join(WORK, 'control.jsonl'), []
    done = [json.loads(line) for line in open(path)] if os.path.exists(path) else []
    for folder, file in files():
        if any(r['file'] == file for r in done):
            continue
        if any(line.endswith(' ' + file) for r in base.values() for line in r['loads']):
            prog = programs(file)[0]
            todo.append(dict(id=file, folder=folder, file=file, program=0,
                             word=prog.wrap_bottom, field=0xFFFFFFFF,
                             set=1 << 27, self=True))      # JMP always

    def work(slot, m):
        r = try_mutant(slot, m, base)
        print(r['result'], m['file'], r['runs'][-1]['test'] or '', flush=True)
        r = dict(file=m['file'], result=r['result'])
        with open(path, 'a') as f:
            f.write(json.dumps(r) + '\n')
        return r
    got = done + pool(args.jobs, todo, work)
    bad = [r['file'] for r in got if r['result'] not in NOTICED]
    print(f'{len(got) - len(bad)} of {len(got)} programs with a self-jump are noticed', *bad)
    return bool(bad)


def pilot(args):
    """Times 10 changes that are not in the sample, to choose its size."""
    prepare()
    base, r, todo = json.load(open(BASELINE)), random.Random('pilot'), []
    for folder, file in r.sample(files(), 10):
        found = [(kind, *c) for kind, cs in changes(programs(file)[0]).items() for c in cs]
        kind, word, mask, how, text = r.choice(found)
        todo.append(dict(id='pilot', folder=folder, file=file, program=0, word=word,
                         field=mask, **how))
    cost = [sum(x['cpu'] for x in r['runs']) for r in pool(
        args.jobs, todo, lambda slot, m: try_mutant(slot, m, base))]
    print('processor time of each:', *cost, 'mean', round(sum(cost) / 10))


def show(args):
    """A mutant and the source lines around it."""
    data = load()
    for m in both(data):
        if m['id'] not in args.ids:
            continue
        prog = programs(m['file'])[m['program']]
        old, line = prog.words[m['word']], prog.src_lines[m['word']]
        value = old + m['add'] if 'add' in m else m['set']
        new = old & ~m['field'] & 0xFFFFFFFF | value & m['field']
        print(f"--- {m['id']} {m['file']}:{line} word {m['word']} {m['kind']}: {m['text']}"
              f'  {old:08x} -> {new:08x}', m.get('result', ''))
        for n in range(max(1, line - args.around), min(len(prog.cham_lines), line + args.around) + 1):
            print('>' if n == line else ' ', n, prog.cham_lines[n - 1])


def rerun(args):
    """One more test module on some mutants, for the tests written later."""
    prepare()
    data = load()
    chosen = [m for m in both(data) if m['id'] in args.ids]
    plain = judge(10, args.module, None)        # not the folders of `run`
    if plain['outcome'] != 'pass':
        sys.exit(f"{args.module} fails on the unchanged programs: {plain['test']}")

    def work(slot, m):
        r = judge(slot, args.module, None, change={k: m[k] for k in CHANGE_KEYS if k in m},
                  cpu=3 * plain['cpu'] + 30, sim=plain['sim'])
        assert f"changed {m['file']}" in r['loads'], (m, r)
        end = {'fail': 'killed', 'limit': 'time limit', 'pass': 'survived'}.get(r['outcome'],
                                                                                r['outcome'])
        with open(RERUNS, 'a') as f:
            f.write(json.dumps(dict(id=m['id'], judge=args.module, result=end,
                                    test=r['test'], reason=r['reason'])) + '\n')
        print(end, m['id'], m['file'], m['text'], '|', r['test'], r['reason'], flush=True)
    pool(args.jobs, chosen, work, first=10)


# More seeds, for docs/seed-runs.md. No program is changed.

def seeds(args):
    """Whole rounds of the tests of the sealed programs that draw from
    BLIND_SEED: every second test and a few first tests."""
    prepare()
    path = os.path.join(WORK, 'seeds.jsonl')
    done = [json.loads(line) for line in open(path)] if os.path.exists(path) else []
    have = {(r['judge'], r['seed']) for r in done}

    def draws(module):
        text = open(os.path.join(ROOT, 'test', module + '.py')).read()
        return 'rng(' in text or 'SEED' in text
    modules = [m for f in SEALED for m, _ in judges(f) if draws(m)]
    todo = [(m, n) for n in range(args.first, args.last + 1) for m in modules
            if (m, n) not in have]
    lock, end = threading.Lock(), time.time() + args.minutes * 60

    def work(slot, item):
        if time.time() > end:
            return
        module, seed = item
        r = judge(slot, module, None, seed=seed)
        with lock, open(path, 'a') as f:
            f.write(json.dumps(dict(r, seed=seed, loads=None)) + '\n')
        if r['outcome'] != 'pass':
            print(r['outcome'], module, 'seed', seed, r['test'], r['reason'], flush=True)
    pool(args.jobs, todo, work, first=20)
    done = [json.loads(line) for line in open(path)]
    count = Counter(r['seed'] for r in done)
    print(len(modules), 'modules a round;', sum(n == len(modules) for n in count.values()),
          'whole rounds,', len(done), 'module runs,', sum(len(r['sim']) for r in done),
          'tests passed,', sum(r['outcome'] != 'pass' for r in done), 'runs failed,',
          round(sum(sum(r['sim'].values()) for r in done) / 1e6), 'ms of chip time')


# The page.

TEMPLATE = """# Mutation testing of the firmware

Generated by `python3 scripts/mutate_firmware.py report`. Do not edit. The data
is in [mutation-firmware.json](mutation-firmware.json).

Do the chip tests notice a wrong program? This page changes one instruction of
a protocol program at a time and runs the tests of that protocol. A test that
fails has noticed the change. [mutation.md](mutation.md) and
[mutation-chip.md](mutation-chip.md) ask the same about the hardware. All of
this is simulation.

**The tests as they were noticed {{first}} of {{done}} changes ({{first_share}}).** A verdict on
each of the {{survived}} survivors says that {{same}} change nothing that the README or the
protocol fixes. Most of those shift an uncritical time by one tick. Of the other
{{relevant}} changes the tests noticed {{first}} ({{effective_first}}).

New tests now notice {{closed}} more, so {{after}} of {{done}} ({{after_share}}). That
second number is no estimate for other changes: each new test was written for a
change that was known.

The changes were made on 2026-12-24 in the programs of that morning. Three of them,
`modbus_tx`, `dali_controller` and `tlc5620_dac`, were fixed afterwards (FV-52 to
FV-54 in [firmware-verification.md](firmware-verification.md)), so a line number in
them can be a few lines off.

## Method

- **Programs.** {{files}} program files of {{folders}} protocols: 31 of the 37 sealed ones, and
  the UART, I2C and SPI pairs. Six sealed protocols are left out, because
  another session worked on them at the same time: `onewire_link`, `sdcard_sd`,
  `dsi`, `tdm_audio`, `cec` and `caliper`.
- **Changes.** One word of the assembled program. There are {{sites}} possible
  changes of the six kinds below. `.word` data is not changed.
- **Sample.** {{per_file}} changes for every program file, drawn with the seed {{seed}}.
  Each draw picks a kind first and then a place, so rare kinds are seen too. The
  sample was committed before the first result.
- **Judges.** The first chip test of the protocol, then the second one, which
  a session wrote that had not read the program. Each run stops at the first
  failure.
- **How a program is changed.** The tests load programs with
  `chameleon.asm.assemble_file`. The script wraps that function from outside. No
  file changes. Each run logs that the change was applied.
- **Hanging programs.** A test fails when its simulated time is over twice that
  of the unchanged program plus 0.2 ms. A slow computer cannot cause that. {{hang}}
  changes were noticed only by this limit. They are counted as noticed and
  shown apart.
- **Checks of the wrapper.** Without a change all test modules pass. With a
  jump to itself at the start of the main loop, every one of the program files
  is noticed ({{control}}).

The kinds: **condition**, a jump or a wait on the opposite condition; **no jump**,
a jump, call or return that is never taken; **delay**, one tick more or
less; **count**, a constant, a number of bits or an address one more or one
less; **level**, one pin of a `set` or a side-set inverted; **no-op**, an
instruction replaced by `nop`.

## By kind

{{kinds}}

## By program

{{programs}}

The second test noticed {{second}} changes that the first one had not.

## The survivors

{{survived}} changes passed both tests: {{classes}}.

- **no effect**: nothing that the README or the protocol fixes is different.
  The reason is in the table.
- **hole in the tests**: the program is wrong and no test looked. The last
  column says if a new test notices it now.
- **not decided**: a difference exists, and it is not clear if it matters.

| Id | Place | Change | Verdict | Why | New test |
|---|---|---|---|---|---|
{{survivors}}

{{again}}## What it does not show

- The sample is {{done}} of {{sites}} possible changes. The share for one program
  rests on {{per_file}} changes and says little about that program.
- A noticed change is not a proof that the program is right. The tests could
  share a wrong reading of the standard with it.
- One wrong word is not the only kind of fault. Missing code, two faults at once
  and a wrong table are not tried.
- The verdicts on the survivors come from one reader, the session that wrote
  the script. It had not written the programs. The reasons come from reading the
  program, not from a measurement.
- Programs that no judge loads: {{not_loaded}}. Changes without a clear result:
  {{odd}}.
"""


AGAIN = """## A second sample

The second number at the top is too good, because the new tests were written
for the changes they notice. So a second sample asks how much they help with
changes nobody had seen: {per_file} for every program file, drawn with the seed {seed}
after the tests were committed, none of them in the first sample.

**The first two tests noticed {old} of {done} ({old_share}), and the tests written for the
first sample {new} more.** {survived} survived: {classes}.
Without the changes that have no effect, all tests together noticed {noticed} of {relevant}.
{hang} of the {done} were noticed only by the time limit.

{later}

| Id | Place | Change | Verdict | Why | New test |
|---|---|---|---|---|---|
{survivors}

"""


def again(data):
    """The section on the second sample."""
    done = [m for m in data.get('again', {}).get('mutants', []) if 'result' in m]
    if not done:
        return ''
    notes = data['verdicts']
    alive = [m for m in done if m['result'] == 'survived']
    noticed = [m for m in done if m['result'] in NOTICED]
    new = [m for m in noticed if m['judges'][-1].endswith('_mutants_chip')]
    classes = Counter(notes[m['id']][0] if m['id'] in notes else 'not looked at' for m in alive)
    closed = sum(map(noticed_later, alive))
    return AGAIN.format(
        per_file=data['again']['per_file'], seed=data['again']['seed'], done=len(done),
        old=len(noticed) - len(new), old_share=share(len(noticed) - len(new), len(done)),
        new=len(new), survived=len(alive), noticed=len(noticed),
        relevant=len(done) - classes['no effect'],
        hang=sum(m['result'] == 'time limit' for m in done),
        classes=', '.join(f'{n} {k}' for k, n in classes.most_common()),
        later=f'Tests written after this run notice {closed} of the survivors. They are in no '
              'share on this page.' if closed else '',
        survivors=rows_of(alive, notes))


def rows_of(alive, notes):
    out = []
    for m in alive:
        line = programs(m['file'])[m['program']].src_lines[m['word']]
        verdict, why = notes.get(m['id'], ('not looked at', ''))
        late = '; '.join(f"{r['result']} by `{r['test']}`" if r['test'] else r['result']
                         for r in m.get('later', {}).values())
        name = m['file'].split('programs/')[1]
        out.append(f"| {m['id']} | [{name}:{line}](../{m['file']}#L{line}) | {cell(m['text'])} | "
                   f'{verdict} | {cell(why)} | {late} |')
    return '\n'.join(out)


def cell(text):
    return str(text).replace('|', '\\|')


def share(part, whole):
    return f'{100 * part / whole:.0f} %' if whole else '-'


def collect(data):
    """Copy the saved results into the data of the page."""
    done = results()
    for m in both(data):
        r = done.get(m['id'])
        if r:
            last = r['runs'][-1]
            m['result'] = r['result']
            m['judges'] = [x['judge'] for x in r['runs']]
            if r['result'] != 'survived':
                m['test'] = last['test']
                m['reason'] = last['reason'].replace(ROOT, '')
    if os.path.exists(RERUNS):
        for line in open(RERUNS):
            r = json.loads(line)
            m = next(x for x in both(data) if x['id'] == r['id'])
            m.setdefault('later', {})[r['judge']] = dict(result=r['result'], test=r['test'])
    control = os.path.join(WORK, 'control.jsonl')
    if os.path.exists(control):
        data['control'] = Counter(json.loads(line)['result'] for line in open(control))


def noticed_later(m):
    return any(r['result'] in NOTICED for r in m.get('later', {}).values())


def report(args):
    data = load()
    collect(data)
    with open(DATA, 'w') as f:
        json.dump(data, f, indent=1)
        f.write('\n')
    done = [m for m in data['mutants'] if 'result' in m]
    notes = data.get('verdicts', {})
    first = sum(m['result'] in NOTICED for m in done)
    after = sum(m['result'] in NOTICED or noticed_later(m) for m in done)
    alive = [m for m in done if m['result'] == 'survived']
    classes = Counter(notes[m['id']][0] if m['id'] in notes else 'not looked at' for m in alive)
    same = classes['no effect']
    hang = sum(m['result'] == 'time limit' for m in done)
    second = sum(m['result'] in NOTICED and len(m['judges']) == 2 for m in done)
    odd = [m for m in done if m['result'] not in NOTICED + ('survived',)]
    out = []

    def table(title, group):
        rows = {}
        for m in done:
            rows.setdefault(group(m), []).append(m)
        out.extend([f'| {title} | Changes | Test failed | Time limit | Survived | '
                    'Noticed at first | After the new tests |', '|---|---|---|---|---|---|---|'])
        for name, ms in rows.items():
            r = Counter(m['result'] for m in ms)
            late = sum(m['result'] in NOTICED or noticed_later(m) for m in ms)
            out.append(f"| {name} | {len(ms)} | {r['killed']} | {r['time limit']} | "
                       f"{r['survived']} | {share(r['killed'] + r['time limit'], len(ms))} | "
                       f'{share(late, len(ms))} |')
        out.append('')

    text = TEMPLATE
    table('Kind', lambda m: m['kind'])
    kinds, out = '\n'.join(out).strip(), []
    table('Program', lambda m: m['file'].split('programs/')[1].replace('.cham', ''))
    files_table = '\n'.join(out).strip()
    values = dict(
        done=len(done), sampled=len(data['mutants']), files=len({m['file'] for m in done}),
        folders=len({m['folder'] for m in done}), sites=sum(data['sites'].values()),
        per_file=data['per_file'], seed=data['seed'], first=first, first_share=share(first, len(done)),
        after=after, after_share=share(after, len(done)), hang=hang, second=second,
        survived=len(alive), same=same,
        relevant=len(done) - same, closed=after - first, effective_first=share(first, len(done) - same),
        classes=', '.join(f'{n} {k}' for k, n in classes.most_common()),
        control=', '.join(f'{n} {k}' for k, n in data.get('control', {}).items()),
        not_loaded=', '.join(f'`{x}`' for x in data['not_loaded']) or 'none',
        odd=', '.join(m['id'] for m in odd) or 'none', kinds=kinds, programs=files_table,
        survivors=rows_of(alive, notes), again=again(data))
    for name, value in values.items():
        text = text.replace('{{' + name + '}}', str(value))
    assert '{{' not in text, text[text.index('{{'):][:40]
    with open(PAGE, 'w') as f:
        f.write(text)
    print({k: v for k, v in values.items() if k not in ('kinds', 'programs', 'survivors', 'again')})


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name in ('baseline', 'control', 'pilot', 'run'):
        p = sub.add_parser(name)
        p.add_argument('--jobs', type=int, default=3)
        p.add_argument('--limit', type=int)
        p.add_argument('--again', action='store_true')
    p = sub.add_parser('sample')
    p.add_argument('--per-file', type=int, required=True)
    p.add_argument('--again', action='store_true')
    p = sub.add_parser('rerun')
    p.add_argument('module')
    p.add_argument('ids', nargs='+')
    p.add_argument('--jobs', type=int, default=3)
    p = sub.add_parser('seeds')
    p.add_argument('first', type=int)
    p.add_argument('last', type=int)
    p.add_argument('--jobs', type=int, default=3)
    p.add_argument('--minutes', type=float, default=600)
    p = sub.add_parser('show')
    p.add_argument('ids', nargs='+')
    p.add_argument('--around', type=int, default=6)
    sub.add_parser('report')
    args = ap.parse_args()
    os.makedirs(WORK, exist_ok=True)
    return globals()[args.cmd](args)


if __name__ == '__main__':
    sys.exit(main())
