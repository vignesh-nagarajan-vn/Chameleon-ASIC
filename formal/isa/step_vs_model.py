#!/usr/bin/env python3
"""isa_step.sv against the golden model: one random slot from a random state.

The reference and the model were both written from the specification. This
finds slips in either before the reference is used to judge the RTL. It is a
test and not a proof. Needs Verilator and a C++ compiler.

    python3 formal/isa/step_vs_model.py [--slots N] [--seed S]
"""

import argparse
import ctypes
import os
import random
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))

from chameleon import isa, model  # noqa: E402

STATES = ['STOPPED', 'RUNNING', 'HALTED', 'ILLEGAL', 'STACK']
CODE = {32: 0, 8: 1, 16: 2}
LANE_KEYS = ('status', 'room', 'count', 'rx', 'crc', 'emit_ok')


def ports():
    """Input and output names of isa_step, in order."""
    text = re.sub(r'//.*', '', open(os.path.join(HERE, 'isa_step.sv')).read())
    head = text[text.index('('):text.index(');')]
    ins, outs, side = [], [], None
    for item in head.strip('( \n').split(','):
        words = re.sub(r'\[[^]]*\]', ' ', item).split()
        if 'input' in words:
            side = ins
        elif 'output' in words:
            side = outs
        side.append(words[-1])
    return ins, outs


def build(tmp):
    ins, outs = ports()
    with open(os.path.join(tmp, 'wrap.cpp'), 'w') as f:
        f.write('#include "Visa_step.h"\nstatic Visa_step *m;\n'
                'extern "C" void step(const unsigned *i, unsigned *o) {\n'
                '  if (!m) m = new Visa_step;\n')
        for k, name in enumerate(ins):
            f.write('  m->%s = i[%d];\n' % (name, k))
        f.write('  m->eval();\n')
        for k, name in enumerate(outs):
            f.write('  o[%d] = m->%s;\n' % (k, name))
        f.write('}\n')
    subprocess.run(
        ['verilator', '--cc', '-O3', '-Wno-fatal', '-Wno-lint', '--Mdir', tmp,
         os.path.join(HERE, 'isa_step.sv')],
        check=True, stdout=subprocess.DEVNULL)
    lib = os.path.join(tmp, 'libw.so')
    root = subprocess.run(['verilator', '--getenv', 'VERILATOR_ROOT'],
                          check=True, capture_output=True,
                          text=True).stdout.strip()
    subprocess.run(
        ['g++', '-O2', '-fPIC', '-shared', '-o', lib, '-I', tmp, '-I',
         root + '/include', '-I', root + '/include/vltstd',
         os.path.join(tmp, 'wrap.cpp')]
        + [os.path.join(tmp, f) for f in sorted(os.listdir(tmp))
           if f.startswith('Visa_step') and f.endswith('.cpp')
           and 'ALL' not in f]
        + [root + '/include/verilated.cpp',
           root + '/include/verilated_threads.cpp', '-lpthread'], check=True)
    return ctypes.CDLL(lib), ins, outs


class FakeLane:
    """The lane as the engine sees it: values to read, commands to note."""

    def __init__(self, rng):
        self.v = {'status': rng.getrandbits(8), 'room': rng.randint(0, 32),
                  'count': rng.randint(0, 32), 'rx': rng.getrandbits(32),
                  'crc': rng.getrandbits(32), 'emit_ok': rng.getrandbits(1)}
        self.cmds = []
        self.tx_room = self.v['room']
        self.rx_count = self.v['count']
        self.rx_data = self.v['rx']

    def status(self):
        return self.v['status']

    def crc_read(self):
        return self.v['crc']

    def crc_emit_ready(self):
        return bool(self.v['emit_ok'])

    def push_tx(self, b, n):
        self.cmds.append(('send', n, b & ((1 << n) - 1)))

    def take_rx(self, n):
        self.cmds.append(('take', n))

    def write_mode(self, m):
        self.cmds.append(('mode', m & 0x7FFF))

    def crc_reset(self, a):
        if a & 3:
            self.cmds.append(('crc', a & 7))

    def crc_emit(self):
        self.cmds.append(('emit',))

    def write_line(self, s):
        self.cmds.append(('line', s & 3))

    def rx_arm(self):
        self.cmds.append(('arm',))


def small(rng, bits):
    """A random value that is often near 0 or all ones."""
    k = rng.random()
    if k < 0.2:
        return rng.randint(0, 3)
    if k < 0.3:
        return (1 << bits) - 1 - rng.randint(0, 2)
    return rng.getrandbits(bits)


def random_word(rng):
    op = rng.choice(list(range(1, 15)) + list(range(16, 24))
                    + [rng.randrange(32), 1, 4, 6, 7, 8, 13, 14])
    w = op << 27 | rng.getrandbits(27)
    if op in (1, 2, 3) and rng.random() < 0.8:
        w = w & ~(31 << 13) | rng.randrange(22) << 13
    if op == 4 and rng.random() < 0.8:
        w = w & ~(15 << 12) | rng.randrange(6) << 12
    if op == 8 and rng.random() < 0.9:
        w = (w & ~(0x3FF << 8) | rng.randrange(9) << 14
             | rng.randrange(9) << 10 | rng.randrange(3) << 8)
    if op in (13, 14) and rng.random() < 0.8:
        w = (w & ~(31 << 13) | rng.randrange(6 if op == 13 else 7) << 15
             | rng.randrange(3) << 13)
    if op in (21, 22) and rng.random() < 0.5:
        w = w & ~0x1001F | rng.randrange(20)
    return w


def scenario(rng):
    """One engine of the model in a random state, before its slot."""
    m = model.Model()
    m.cycle = 4 * rng.getrandbits(30)
    m.flags = rng.getrandbits(8)
    m.lanes = [FakeLane(rng), FakeLane(rng)]
    e = m.engines[0]
    e.cfg.update(
        entry=rng.getrandbits(10), wrap_bottom=rng.getrandbits(10),
        wrap_top=rng.getrandbits(10), div=small(rng, 24),
        out_right=rng.getrandbits(1), in_right=rng.getrandbits(1),
        pull_bits=rng.choice((8, 16, 32)), push_bits=rng.choice((8, 16, 32)),
        autopull=rng.getrandbits(1), autopush=rng.getrandbits(1),
        side_base=rng.randrange(8), side_count=rng.randrange(4),
        out_base=rng.randrange(8), in_base=rng.randrange(8))
    e.status = 'RUNNING' if rng.random() < 0.95 else rng.choice(STATES)
    e.pc = e.cfg.wrap_top if rng.random() < 0.2 else rng.getrandbits(10)
    e.x, e.y = small(rng, 16), small(rng, 16)
    if rng.random() < 0.1:
        e.y = e.x
    e.osr, e.isr = rng.getrandbits(32), rng.getrandbits(32)
    e.osr_bits = rng.choice((0, 0, rng.randint(0, 32)))
    e.isr_bits = rng.randint(0, 32)
    e.z, e.c, e.t, e.lsel = (rng.getrandbits(1) for _ in range(4))
    e.stack = [rng.getrandbits(10) for _ in range(rng.randrange(3))]
    e.tmo = small(rng, 16)
    e.out, e.oe, e.prev_in = (rng.getrandbits(8) for _ in range(3))
    e.acc = rng.randrange(0x100) if rng.random() < 0.95 \
        else rng.randrange(0xFFFFFF)
    e.delay_left = 0 if rng.random() < 0.95 else rng.randrange(32)
    e.tx = [rng.getrandbits(32) for _ in range(rng.randrange(3))]
    e.rx = [rng.getrandbits(32) for _ in range(rng.randrange(3))]
    e.irq, e.rx_overflow = bool(rng.getrandbits(1)), bool(rng.getrandbits(1))
    e.irq_code = rng.getrandbits(8)
    word = m.fetched[0] = random_word(rng)
    e.stalled = rng.random() < 0.3
    hold = 0
    e.wait_tmo, e.wait_cnt = small(rng, 16), small(rng, 16)
    if e.stalled and rng.random() < 0.3:
        while True:                       # an LD or ST that has issued
            hold = (rng.choice((13, 14)) << 27) | rng.getrandbits(27)
            if isa.decode(hold)['illegal'] is None:
                break
        e.mem_busy, e.cur = True, isa.decode(hold)
        e.mem_word = rng.getrandbits(32)
    for name in model.COMMANDS:
        if rng.random() < 0.03:
            e.cmds[name] = [m.cycle - 1]
    return m, e, word, hold


def expect(m, e, word, hold, sample):
    """Inputs for isa_step, then the model's slot, then its outputs."""
    c = e.cfg
    lanes = m.lanes
    stk = e.stack + [0, 0]
    i = dict(
        entry=c.entry, wrap_bottom=c.wrap_bottom, wrap_top=c.wrap_top,
        div=c.div, out_right=c.out_right, in_right=c.in_right,
        autopull=c.autopull, autopush=c.autopush, pull_sel=CODE[c.pull_bits],
        push_sel=CODE[c.push_bits], side_base=c.side_base,
        side_count=c.side_count, out_base=c.out_base, in_base=c.in_base,
        c_start='start' in e.cmds, c_stop='stop' in e.cmds,
        c_resume='resume' in e.cmds, run=STATES.index(e.status), pc=e.pc,
        x=e.x, y=e.y, osr=e.osr, osr_bits=e.osr_bits, isr=e.isr,
        isr_bits=e.isr_bits, z=e.z, c=e.c, t=e.t, depth=len(e.stack),
        stk0=stk[0], stk1=stk[1], tmo=e.tmo, lsel=e.lsel, pins=e.out,
        oes=e.oe, prev=e.prev_in, acc=e.acc, left=e.delay_left,
        stalled=e.stalled, wt=e.wait_tmo, wx=e.wait_cnt, busy=e.mem_busy,
        hold=hold, mword=e.mem_word, word=word, cycles=m.cycle & 0xFFFFFFFF,
        flags=m.flags, tx_empty=not e.tx, tx_word=e.tx[0] if e.tx else 0,
        rx_full=len(e.rx) == 2)
    i['in'] = sample
    for k in range(2):
        for key in LANE_KEYS:
            i['l%d_%s' % (k, key)] = lanes[k].v[key]
    tx, rx, code = len(e.tx), len(e.rx), e.irq_code
    e.irq = e.rx_overflow = False
    lsel = e.lsel
    m.trace = {'tick': 0, 'issue': 0, 'retire': 0}
    e.slot(sample, m.cycle)
    o = dict(
        n_run=STATES.index(e.status), n_pc=e.pc, n_x=e.x, n_y=e.y,
        n_osr=e.osr, n_osr_bits=e.osr_bits, n_isr=e.isr,
        n_isr_bits=e.isr_bits, n_z=e.z, n_c=e.c, n_t=e.t,
        n_depth=len(e.stack), n_tmo=e.tmo, n_lsel=e.lsel, n_pins=e.out,
        n_oes=e.oe, n_prev=e.prev_in, n_acc=e.acc, n_left=e.delay_left,
        n_stalled=e.stalled, n_busy=e.mem_busy,
        fx_pull=len(e.tx) < tx, fx_push=len(e.rx) > rx,
        fx_overflow=e.rx_overflow, fx_set=m._eng_set, fx_clr=m._eng_clr,
        fx_irq=e.irq, fx_mem=e.mem_req is not None,
        tr_tick=m.trace['tick'], tr_issue=m.trace['issue'],
        tr_retire=m.trace['retire'])
    if e.stalled and e.status == 'RUNNING' and word >> 27 == 4 and not e.mem_busy:
        if word >> 17 & 1:                # the counters of a pending WAIT
            o['n_wt'] = e.wait_tmo
        if word >> 12 & 15 == 5:
            o['n_wx'] = e.wait_cnt
    if e.stack:
        o['n_stk0'] = e.stack[0]
    if len(e.stack) == 2:
        o['n_stk1'] = e.stack[1]
    if len(e.rx) > rx:
        o['fx_word'] = e.rx[-1]
    if e.irq:
        o['fx_irq_code'] = e.irq_code
    if e.mem_req is not None:
        o['fx_mem_we'] = e.mem_req[0] == 'st'
        o['fx_mem_addr'] = e.mem_req[1]
        if e.mem_req[0] == 'st':
            o['fx_mem_data'] = e.mem_req[2]
    cmds = lanes[0].cmds + lanes[1].cmds
    kinds = {k[0]: k for k in cmds}
    o.update(fx_l_send='send' in kinds, fx_l_take='take' in kinds,
             fx_l_mode='mode' in kinds, fx_l_emit='emit' in kinds,
             fx_l_line='line' in kinds, fx_l_arm='arm' in kinds)
    arg = kinds.get('crc', (0, 0))[1]
    o.update(fx_l_crc_tx=arg & 1, fx_l_crc_rx=arg >> 1 & 1)
    if arg:
        o['fx_l_preset'] = arg >> 2
    if cmds:
        o['fx_lane'] = 0 if lanes[0].cmds else 1
        assert o['fx_lane'] == lsel
    if 'send' in kinds:
        o['fx_l_n'], o['fx_l_data'] = kinds['send'][1:]
    if 'take' in kinds:
        o['fx_l_n'] = kinds['take'][1]
    if 'mode' in kinds:
        o['fx_l_arg'] = kinds['mode'][1]
    assert code == e.irq_code or e.irq or i['c_start']
    return i, {k: int(v) for k, v in o.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--slots', type=int, default=200000)
    ap.add_argument('--seed', type=int, default=1)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    with tempfile.TemporaryDirectory() as tmp:
        lib, ins, outs = build(tmp)
        buf, res = (ctypes.c_uint * len(ins))(), (ctypes.c_uint * len(outs))()
        bad = {}
        seen = {}
        for n in range(args.slots):
            m, e, word, hold = scenario(rng)
            sample = rng.getrandbits(8)
            i, want = expect(m, e, word, hold, sample)
            for k, name in enumerate(ins):
                buf[k] = int(i[name])
            lib.step(buf, res)
            got = dict(zip(outs, res))
            if got['evald']:
                op = got['ins'] >> 27
                seen[op] = seen.get(op, 0) + 1
            for name in want:
                if got[name] != want[name]:
                    key = (name, got['ins'] >> 27)
                    bad.setdefault(key, []).append((i, got[name], want[name]))
    for (name, op), cases in sorted(bad.items(), key=lambda k: -len(k[1])):
        i, got, want = cases[0]
        print('%s differs for opcode %d in %d slots, first: reference %x, '
              'model %x, word %08x, stalled %d, busy %d'
              % (name, op, len(cases), got, want,
                 i['hold'] if i['busy'] else i['word'], i['stalled'],
                 i['busy']))
    print('%d slots, %d opcodes evaluated, fewest %d times, %d differences'
          % (args.slots, len(seen), min(seen.values()),
             sum(len(v) for v in bad.values())))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
