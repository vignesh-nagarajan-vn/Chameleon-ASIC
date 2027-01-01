"""The settings that each program is really used with, from its own chip test.

    python3 formal/ontime/capture.py run [MODULE...]   # the chip tests, recorded: half an hour
    python3 formal/ontime/capture.py settings [MODULE...]   # settings.json and chosen.json from the records.
                                                       # With modules: the setups of the others stay

`run` copies the repository to $ONTIME_WORK (default: a folder in the temporary
directory) and runs the chip tests there at RTL, each one only until its
engines run. ontime_hook.py records every frame the host sends. Nothing is
written to test/.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), 'tools'))
from chameleon import asm, host, isa  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WORK = os.environ.get('ONTIME_WORK') or os.path.join(tempfile.gettempdir(), 'ontime_capture')
TREE, LOGS = os.path.join(WORK, 'tree'), os.path.join(WORK, 'log')
WIRES = {'test_demoboard_chip', 'test_morse_chip'}     # modules with an SPI of their own

# Modules that send their first words later than the others, in clocks.
LONGER = {'test_pjdl_chip': 120000}


def modules():
    out = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'chip_modules.py')],
                         check=True, capture_output=True, text=True).stdout
    return out.strip().split(',')


def second_modules():
    """The tests of a second author that are the only chip test of a program."""
    out, first = [], set(modules())
    for key in program_keys():
        own = [m for m in own_tests(key) if os.path.exists(os.path.join(ROOT, 'test', m + '.py'))]
        if not first & set(own):
            out += [m for m in own if m not in out]
    return out


# Running.

def prepare():
    os.makedirs(TREE, exist_ok=True)
    os.makedirs(LOGS, exist_ok=True)
    files = subprocess.run(['git', 'ls-files', '-z', '--cached', '--', '.', ':!docs'], cwd=ROOT,
                           check=True, capture_output=True).stdout
    subprocess.run(['tar', 'cf', os.path.join(WORK, 'tree.tar'), '--null', '-T', '-'],
                   cwd=ROOT, input=files, check=True)
    subprocess.run(['tar', 'xf', os.path.join(WORK, 'tree.tar')], cwd=TREE, check=True)
    test = os.path.join(TREE, 'test')
    os.makedirs(os.path.join(test, 'sim_build', 'rtl'), exist_ok=True)
    subprocess.run(['make', '-s', 'FST=-none', 'sim_build/rtl/sim.vvp'], cwd=test, check=True,
                   env=dict(os.environ, PWD=test))     # the Makefile reads PWD


def record(module, after=None):
    """Run one module. Returns its name and whether the record is complete."""
    env = dict(os.environ, PWD=os.path.join(TREE, 'test'), PYTHONPATH=HERE, PYTHONDONTWRITEBYTECODE='1', COCOTB_RANDOM_SEED='1',
               ONTIME_LOG=os.path.join(LOGS, module + '.part'), ONTIME_WIRES=str(int(module in WIRES)))
    if module in WIRES:
        env.update(ONTIME_IDLE='4000000')
    after = after or LONGER.get(module)
    if after:
        env.update(ONTIME_AFTER=str(after), ONTIME_LONGEST=str(2 * after))
    with open(os.path.join(LOGS, module + '.txt'), 'w') as out:
        code = subprocess.run(
            ['make', '-s', 'FST=-none', 'COCOTB_TEST_MODULES=ontime_hook,' + module,
             'COCOTB_RESULTS_FILE=' + os.path.join(LOGS, module + '.xml')],
            cwd=os.path.join(TREE, 'test'), env=env, stdout=out, stderr=subprocess.STDOUT).returncode
    if os.path.exists(env['ONTIME_LOG']):
        os.replace(env['ONTIME_LOG'], os.path.join(LOGS, module + '.jsonl'))
    return module, code


def run(names, jobs, after):
    prepare()
    with ThreadPoolExecutor(jobs) as pool:
        for k, (module, code) in enumerate(pool.map(lambda m: record(m, after), names), 1):
            print('%d/%d %s%s' % (k, len(names), module, '' if code == 0 else ': make %d' % code),
                  flush=True)


# From records to setups.

PROGRAMS = os.path.join(ROOT, 'programs')
PROGRAM_SIZES = {1: 8, 2: 16, 0: 32, 3: 32}
FILTERS = {0: 0, 1: 1, 2: 2, 3: 4, 4: 8, 5: 0, 6: 0, 7: 0}
XBAR_RESET = {**{'XO%d' % n: n for n in range(6)},
              **{'XB%d' % n: 0x101 * (8 + n) for n in range(8)},
              **{'XI%d' % e: 0x76543210 for e in range(4)},
              'XF_UI': 0, 'XF_UIO': 0, 'XL': 0xFFFF}
XBAR_NAMES = {**{n: 'XO%d' % n for n in range(6)}, **{8 + n: 'XB%d' % n for n in range(8)},
              **{0x10 + e: 'XI%d' % e for e in range(4)},
              0x14: 'XL', 0x18: 'XF_UI', 0x19: 'XF_UIO'}
CFG_RESET = [0, 1023 << 16, 0x100, 3]
IN_PADS = ['ui%d' % n for n in range(5)] + ['uio%d' % n for n in range(8)]
SOURCES = {**{8 * e + k: 'engine %d pin %d' % (e, k) for e in range(4) for k in range(8)},
           32: 'lane 0 p', 33: 'lane 0 n', 34: 'lane 1 p', 35: 'lane 1 n', 63: 'one', 62: 'zero'}
TX_WORDS = 12
PER_TEST = 4


def cham_files():
    out = []
    for folder, _, files in sorted(os.walk(PROGRAMS)):
        out += [os.path.relpath(os.path.join(folder, f), PROGRAMS).replace(os.sep, '/')
                for f in sorted(files) if f.endswith('.cham')]
    return [f for f in out if not f.startswith('_template/')]


_built = {}


def built(path, base):
    """The programs of a file at `base`, or none if they do not fit."""
    if (path, base) not in _built:
        try:
            _built[path, base] = asm.assemble_file(os.path.join(PROGRAMS, path), base)
        except (asm.AsmError, isa.IsaError):
            _built[path, base] = []
    return _built[path, base]


def program_keys():
    return ['%s#%s' % (f, p.name) for f in cham_files() for p in built(f, 0)]


def identify(mem, entry, wrap, named):
    """The program an engine runs: (key, Program) or None. `mem` is what the
    host wrote, `named` the files the test assembled. At least four of five
    words have to be the same: tests patch constants."""
    best = None
    starts = [a for a in mem if a - 1 not in mem and a <= entry]
    for f in cham_files():
        for k, p0 in enumerate(built(f, 0)):
            bases = {entry - p0.base} | {a for a in starts if a + p0.base <= entry
                                         < a + p0.base + len(p0.words)}
            for base in bases:
                if base < 0 or not built(f, base):
                    continue
                p = built(f, base)[k]
                same = sum(mem.get(p.base + i) == w for i, w in enumerate(p.words))
                if same < 0.8 * len(p.words) or len(p.words) < 5 and same < len(p.words):
                    continue
                rank = (same == len(p.words), (p.wrap_bottom, p.wrap_top) == wrap,
                        f in named, same)
                if best is None or rank > best[0]:
                    best = rank, '%s#%s' % (f, p.name), p
    return best and best[1:]


def config(cfg):
    return {'entry': cfg[0] & 0x3FF, 'wrap_bottom': cfg[1] & 0x3FF, 'wrap_top': cfg[1] >> 16 & 0x3FF,
            'div': cfg[2] & 0xFFFFFF, 'out_right': bool(cfg[3] & 1), 'in_right': bool(cfg[3] >> 1 & 1),
            'pull_bits': PROGRAM_SIZES[cfg[3] >> 4 & 3], 'push_bits': PROGRAM_SIZES[cfg[3] >> 6 & 3],
            'autopull': bool(cfg[3] >> 2 & 1), 'autopush': bool(cfg[3] >> 3 & 1),
            'side_base': cfg[3] >> 8 & 7, 'side_count': cfg[3] >> 12 & 3,
            'out_base': cfg[3] >> 16 & 7, 'in_base': cfg[3] >> 20 & 7}


ODD = {}            # what `settings` prints at the end: {remark: [tests]}


def odd(remark, test):
    if test not in ODD.setdefault(remark, []):
        ODD[remark].append(test)


class Chip:
    """What the host's writes of one test add up to."""

    def __init__(self, name):
        self.name = name
        self.setups, self.named, self.bench_scale = [], set(), None
        self.mem = {}
        self.reset()

    def reset(self):
        self.close(True)
        self.old = dict(self.mem)
        self.mem, self.cfg = {}, [list(CFG_RESET) for _ in range(4)]
        self.xbar, self.routed = dict(XBAR_RESET), set()
        self.lanes = [None, None]
        self.flags = False
        self.tx = {e: [] for e in range(4)}
        self.fresh = set()          # configured since the last setup, not started

    open = None

    def engine(self, e, started):
        cfg = config(self.cfg[e])
        mem = self.mem
        found = identify(mem, cfg['entry'], (cfg['wrap_bottom'], cfg['wrap_top']), self.named)
        if not found and self.old:      # a reset leaves the SRAM as it was
            mem = {**self.old, **self.mem}
            found = identify(mem, cfg['entry'], (cfg['wrap_bottom'], cfg['wrap_top']), self.named)
        key, p = found or (None, None)
        if key and key.split('#')[0] not in self.named:
            odd('found by its words alone: ' + key, self.name)
        if started and not key:
            odd('an engine runs a program that is not in programs/', self.name.split('.')[0])
        out = {'engine': e, 'program': key, 'base': p.base if p else cfg['entry'], 'config': cfg,
               'patched': {str(p.base + i): mem[p.base + i] for i, w in enumerate(p.words)
                           if p.base + i in mem and mem[p.base + i] != w} if p else {},
               'tx': [], 'started': started}
        return out

    def start(self, e):
        new = self.engine(e, True)
        now = self.open
        if now and e in now['engines']:
            old = now['engines'][e]
            if all(old[k] == new[k] for k in ('program', 'config', 'patched')):
                now['stopped'].discard(e)
                return
        if now and (e in now['engines'] or now['stopped']):
            going = {k: v for k, v in now['engines'].items() if k not in now['stopped'] and k != e}
            self.close()
            self.open = now = {'engines': going, 'stopped': set()}
        elif not now:
            self.open = now = {'engines': {}, 'stopped': set()}
        now['engines'][e] = new
        now.update(xbar=dict(self.xbar), routed=set(self.routed), mem=dict(self.mem),
                   lanes=[None if x is None else list(x) for x in self.lanes],
                   late={}, rewritten=now.get('rewritten', set()))
        new['tx'] = self.tx[e] = self.tx[e][:]
        self.fresh.discard(e)

    def close(self, last=False):
        now, self.open = self.open, None
        if not now:
            return
        engines = [now['engines'][e] for e in sorted(now['engines'])]
        if last:
            engines += [self.engine(e, False) for e in sorted(self.fresh)
                        if e not in now['engines']]
        inside = set()
        for x in engines:
            x = dict(x)
            if x['program']:
                p = program(x)
                inside.update(range(p.base, p.base + len(p.words)))
        memory = {**now['late'], **now['mem']}
        setup = {
            'test': self.name,
            'engines': [{**x, 'tx': x['tx'][:TX_WORDS]} for x in engines],
            'memory': {str(a): memory[a] for a in sorted(memory) if a not in inside},
            'xbar': now['xbar'], 'routed': sorted(now['routed']),
            'lanes': {str(k): v for k, v in enumerate(now['lanes'])}, 'flags_set': self.flags}
        again = sorted(a for a in now['rewritten'] if a in inside)
        if again:
            setup['rewritten'] = again      # program words the host wrote while it ran
        if self.bench_scale:
            setup['bench_scale'] = self.bench_scale
        if any(x['program'] for x in engines):
            self.setups.append(setup)
        for e in range(4):
            self.tx[e] = []

    def write(self, addr, words):
        for k, w in enumerate(words):
            self.word(addr if 0x1000 <= addr < 0x1100 and addr % 0x40 == host.TX_FIFO else addr + k, w)

    def word(self, a, w):
        now = self.open
        if a < 0x400:
            self.mem[a] = w
            if now:
                now['late'].setdefault(a, w)
                if now['mem'].get(a, w) != w:
                    now['rewritten'].add(a)
        elif 0x1000 <= a < 0x1100:
            e, off = divmod(a - 0x1000, 0x40)
            if off < 4:
                self.cfg[e][off] = w
                self.fresh.add(e)
            elif off == host.TX_FIFO:
                self.tx[e].append(w)
            elif off == host.CONTROL:
                if w & host.CTRL_FIFO_CLEAR and not (now and e in now['engines']):
                    self.tx[e].clear()
                if w & host.CTRL_START:
                    self.start(e)
                elif w & host.CTRL_STOP and now and e in now['engines']:
                    now['stopped'].add(e)
        elif a - host.XBAR in XBAR_NAMES:
            name = XBAR_NAMES[a - host.XBAR]
            self.xbar[name] = w
            self.routed.add(name)
        elif host.LANE <= a < host.LANE + 0x100 and (a - host.LANE) % 0x80 < host.LANE_REGS:
            lane, off = divmod(a - host.LANE, 0x80)
            if self.lanes[lane] is None:
                self.lanes[lane] = [0x200] + [0] * (host.LANE_REGS - 1)
            self.lanes[lane][off] = w
        elif a == host.global_addr(host.G_FLAGS_SET) and w:
            self.flags = True


def program(engine):
    """The assembled Program of an engine entry."""
    f, name = engine['program'].split('#')
    k = [p.name for p in built(f, 0)].index(name)
    return built(f, engine['base'] - built(f, 0)[k].base)[k]


def setups_of(module):
    """The setups of one module, at most PER_TEST for a test function. More
    only if a program appears in none of the first ones."""
    path = os.path.join(LOGS, module + '.jsonl')
    chips = []
    with open(path) as f:
        for line in f:
            ev = json.loads(line)
            if ev['ev'] == 'test':
                chips.append(Chip(ev['name']))
            elif ev['ev'] == 'reset':
                chips[-1].reset()
            elif ev['ev'] == 'asm':
                _, _, rest = ev['path'].replace(os.sep, '/').rpartition('/programs/')
                chips[-1].named.add(rest)
            elif ev['ev'] == 'bench':
                chips[-1].bench_scale = ev['scale']
            elif ev['ev'] == 'w':
                chips[-1].write(ev['addr'], ev['words'])
    out = []
    for c in chips:
        c.close(True)
        seen, programs, n = set(), set(), 0
        for s in c.setups:
            what = {(x['program'], json.dumps(x['config'], sort_keys=True))
                    for x in s['engines'] if x['program']}
            names = {k for k, _ in what}
            if what <= seen or n >= PER_TEST and names <= programs:
                continue
            seen |= what
            programs |= names
            n += 1
            out.append({**s, 'test': c.name + ('' if n == 1 else '#%d' % n)})
    return out


# The choice for each program.

def own_tests(key):
    """The modules that test a program, by name or because its header or its
    README names them. Those of a second author come last."""
    path, name = key.split('#')
    folder, file = path.split('/')
    out = ['test_%s_chip' % file[:-5], 'test_%s_chip' % folder]
    named = []
    for f in (path, folder + '/README.md'):
        with open(os.path.join(PROGRAMS, f)) as text:
            named += re.findall(r'\btest_\w+_chip\b', text.read())
    out += named + OWN.get(folder, [])
    out = [m for m in dict.fromkeys(out) if 'mutants' not in m and '_template' not in m]
    second = [m for m in out if re.match(r'test_(cross|indep)_', m)]
    return [m for m in out if m not in second] + second


OWN = {'uart_tx': ['test']}         # test/test.py has no name of a protocol


def switches(engine, k):
    """Whether the program of an engine can switch the output enable of pin k
    (on, off)."""
    if not engine['program']:
        return True, True
    on = off = False
    for w in program(engine).words:
        d = isa.decode(w)
        if d['illegal']:
            continue
        if d['name'] == 'set' and isa.SET_DSTS[d['dst']] == 'pindirs' and d['imm'] >> 8 >> k & 1:
            on, off = on or bool(d['imm'] >> k & 1), off or not d['imm'] >> k & 1
        elif d['name'] == 'out' and isa.OUT_DSTS[d['dst']] == 'pindirs':
            if (k - engine['config']['out_base']) % 8 < (d['n'] or 32):
                on = off = True
        elif d['name'] == 'mov' and isa.MOV_DSTS[d['dst']] == 'pindirs':
            on = off = True
    return on, off


def route(setup, pad):
    """(source, enable source, od, inv, whether the host wrote it) of a pad."""
    bidir = pad.startswith('uio')
    name = ('XB' if bidir else 'XO') + pad[-1]
    w = setup['xbar'][name]
    return (w & 63, w >> 8 & 63 if bidir else None, bool(bidir and w >> 16 & 1), bool(w >> 17 & 1),
            name in setup['routed'])


def pins(setup, e):
    """pads, inputs, filters and input_from of engine e in a setup."""
    mine = range(8 * e, 8 * e + 8)
    engines = {x['engine']: x for x in setup['engines']}
    pads = []
    for pad in ['uo%d' % n for n in range(6)] + ['uio%d' % n for n in range(8)]:
        src, oe, od, inv, written = route(setup, pad)
        if src in mine or oe in mine:
            pads.append({'pad': pad, 'src': src - 8 * e if src in mine else None,
                         'oe': oe - 8 * e if oe in mine else None, 'od': od,
                         **({'inv': True} if inv else {}), **({} if written else {'reset': True})})

    lane_pads = []
    for pad in ['uo%d' % n for n in range(6)] + ['uio%d' % n for n in range(8)]:
        src, oe, _, _, _ = route(setup, pad)
        if 32 <= src < 36 or oe is not None and 32 <= oe < 36:
            lane_pads.append({'pad': pad, 'src': SOURCES.get(src), 'oe': SOURCES.get(oe)})

    def drivers(pad):
        """Who can drive an input pad: what the enable allows, with the
        device outside if no one holds the pad all the time."""
        if not pad.startswith('uio'):
            return ['device']
        src, oe, od, _, _ = route(setup, pad)
        device = od
        if oe < 32:
            x = engines.get(oe // 8)
            on, off = switches(x, oe % 8) if x else (False, False)
            if not on:
                return ['device']
            device = device or off
        elif oe in range(32, 36):
            device = True
        elif oe in range(40, 53):
            device = True
        elif oe != 63:
            return ['device']
        out = []
        for code in (src,) if src < 32 else (src, oe):
            if code < 32:
                out.append('self' if code // 8 == e else 'engine %d' % (code // 8))
            elif code < 36:
                out.append('lane %d' % ((code - 32) // 2))
            elif 40 <= code < 53:
                out.append('pass ' + IN_PADS[code - 40])
        return list(dict.fromkeys(out)) + ['device'] * device or ['device']

    select = setup['xbar']['XI%d' % e]
    inputs, filters, origin = [], [], []
    for k in range(8):
        n = select >> 4 * k & 15
        if n > 12:
            inputs.append(None), filters.append(0), origin.append(None)
            continue
        word = setup['xbar']['XF_UI'] if n < 5 else setup['xbar']['XF_UIO']
        inputs.append(IN_PADS[n])
        filters.append(FILTERS[word >> 3 * (n if n < 5 else n - 5) & 7])
        who = drivers(IN_PADS[n])
        origin.append(who[0] if len(who) == 1 else who)
    return {'pads': pads, 'inputs': inputs, 'filters': filters, 'input_from': origin,
            **({'lane_pads': lane_pads} if lane_pads else {})}


_speed = {}


def module_speed(module):
    """How a test module says that it runs faster than the protocol: SPEED or
    SCALE as a plain number, or '784 times faster' in its first comment when
    that speaks of all its tests. None if it does not say so."""
    if module not in _speed:
        _speed[module] = None
        with open(os.path.join(ROOT, 'test', module + '.py')) as f:
            text = f.read()
        m = re.search(r'^(?:SPEED|SCALE) = ([\d_.]+)[ \t]*(?:#.*)?$', text, re.M)
        if m and float(m[1].replace('_', '')) > 1:
            _speed[module] = 'test/%s.py:%d: %s' % (
                module, text[:m.start()].count('\n') + 1, m[0].split('#')[0].strip())
        elif not m:
            doc = ' '.join(text.split('"""')[1].split())
            m = re.search(r'\b\d[\d ]* times (?:faster|the nominal|that rate)', doc)
            if m and not re.search(r'[Oo]ne (?:test|message)', doc):
                _speed[module] = 'test/%s.py, first comment: %s' % (module, m[0])
    return _speed[module]


def choose(setups):
    """{program: its setup}."""
    chosen = {}
    for key in program_keys():
        own = own_tests(key)
        found = None
        for kind, pool in [('own', [[s for s in setups if s['test'].split('.')[0] == m]
                                    for m in own if not re.match('test_(cross|indep)_', m)]),
                           ('other', [setups])]:
            for group in pool:
                for s in group:
                    hit = [x for x in s['engines'] if x['program'] == key and x['started']]
                    if hit and not found:
                        found = kind, s, hit[0]
        if not found:
            if key in BY_HAND:
                chosen[key] = BY_HAND[key]
            continue
        kind, s, x = found
        module = s['test'].split('.')[0]
        out = {'source': s['test'], 'kind': kind, **{k: v for k, v in x.items() if k != 'program'},
               'with': {str(y['engine']): y['program'] for y in s['engines'] if y is not x},
               'memory': s['memory'], 'xbar': s['xbar'], 'lanes': s['lanes'],
               'flags_set': s['flags_set'], **pins(s, x['engine'])}
        if 'rewritten' in s:
            p = program(x)
            mine = [a for a in s['rewritten'] if p.base <= a < p.base + len(p.words)]
            if mine:
                out['rewritten'] = mine
        speed = module_speed(module)
        if s.get('bench_scale', 1) > 1:
            out.update(fast=True, fast_source='Bench scale %g' % s['bench_scale'])
        elif speed:
            out.update(fast=True, fast_source=speed)
        chosen[key] = out
    return chosen


BY_HAND = {}        # {program: entry} for programs that no chip test uses: none today


def dump(name, value):
    """JSON with one setup or program on a line."""
    def line(v):
        return json.dumps(v, separators=(',', ':'))
    with open(os.path.join(HERE, name), 'w', newline='\n') as f:
        if isinstance(value, list):
            f.write('[\n' + ',\n'.join(map(line, value)) + '\n]\n')
        else:
            f.write('{\n' + ',\n'.join('%s: %s' % (line(k), line(v)) for k, v in value.items())
                    + '\n}\n')


def settings(only=()):
    setups, missing, old = [], [], []
    if only:
        with open(os.path.join(HERE, 'settings.json')) as f:
            old = json.load(f)
    for m in modules() + second_modules():
        if only and m not in only:
            setups += [s for s in old if s['test'].split('.')[0] == m]
        elif os.path.exists(os.path.join(LOGS, m + '.jsonl')):
            setups += setups_of(m)
        else:
            missing.append(m)
    chosen = choose(setups)
    dump('settings.json', setups)
    dump('chosen.json', chosen)
    keys = program_keys()
    print('%d setups, %d of %d programs' % (len(setups), len(chosen), len(keys)))
    for kind in ('own', 'other', 'hand'):
        names = [k for k, v in chosen.items() if v['kind'] == kind]
        print('%s: %d' % (kind, len(names)) + ('' if kind == 'own' else ' ' + ' '.join(
            '%s (%s)' % (k, chosen[k]['source']) for k in names)))
    for remark, tests in ODD.items():
        print('%s: %d, %s' % (remark, len(tests), ' '.join(tests[:12])))
    print('none: ' + ' '.join(k for k in keys if k not in chosen))
    if missing:
        print('no record: ' + ' '.join(missing))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('command', choices=['run', 'settings'])
    parser.add_argument('module', nargs='*', help='default: all of scripts/chip_modules.py, and the '
                        'tests of programs that have none there')
    parser.add_argument('--jobs', type=int, default=3)
    parser.add_argument('--after', type=int, help='clocks a test may go on after its last new start')
    args = parser.parse_args()
    if args.command == 'run':
        run(args.module or modules() + second_modules(), args.jobs, args.after)
    else:
        settings(args.module)
