"""Run a .cham program on the golden model and write a VCD of engine pins.

Example (from the tools/ directory):

    python -m chameleon.sim ../programs/uart_tx/uart_tx.cham \\
        --clocks 4000 --set div=0x400 --set pull_bits=8 --tx 0x55,0xA3 \\
        --vcd uart_tx.vcd

The VCD holds, per traced engine, one wire per pin for the pad value and
the output enable (`e0_pin0`, `e0_oe0`, ...) and the engine PC, sampled
every clock. Pad values include the 2-clock output latency of
architecture.md section 5. The timescale is 1 ps; one clock lasts
round(1e12 / clock_hz) ps.
"""

import argparse
import sys

from . import asm, model


class Trace:
    """Per-clock record of pad outputs and PCs for some engines."""

    def __init__(self, engines):
        self.engines = list(engines)
        self.out = {e: [] for e in self.engines}
        self.oe = {e: [] for e in self.engines}
        self.pc = {e: [] for e in self.engines}

    def record(self, m):
        for e in self.engines:
            o, oe = m.pad_out(e)
            self.out[e].append(o)
            self.oe[e].append(oe)
            self.pc[e].append(m.engines[e].pc)

    def pin(self, engine, k):
        """Pad value of one engine pin, one entry per clock."""
        return [(v >> k) & 1 for v in self.out[engine]]

    def __len__(self):
        return len(self.out[self.engines[0]]) if self.engines else 0


def run(m, clocks, engines=(0,), on_clock=None):
    """Step the model, recording pads before each clock. Returns a Trace."""
    tr = Trace(engines)
    for _ in range(clocks):
        if on_clock is not None:
            on_clock(m)
        tr.record(m)
        m.step()
    return tr


def _vcd_id(n):
    chars = ''.join(chr(c) for c in range(33, 127))
    s = ''
    n += 1
    while n:
        n -= 1
        s += chars[n % len(chars)]
        n //= len(chars)
    return s


def write_vcd(f, trace, clock_hz=60e6, module='chameleon'):
    period = int(round(1e12 / clock_hz))
    sigs = []  # (id, name, width, values)
    for e in trace.engines:
        for k in range(8):
            sigs.append(('e%d_pin%d' % (e, k), 1,
                         [(v >> k) & 1 for v in trace.out[e]]))
        for k in range(8):
            sigs.append(('e%d_oe%d' % (e, k), 1,
                         [(v >> k) & 1 for v in trace.oe[e]]))
        sigs.append(('e%d_pc' % e, 10, trace.pc[e]))
    f.write('$date chameleon golden model $end\n')
    f.write('$version chameleon.sim $end\n')
    f.write('$timescale 1 ps $end\n')
    f.write('$scope module %s $end\n' % module)
    ids = []
    for i, (name, width, _) in enumerate(sigs):
        ids.append(_vcd_id(i))
        f.write('$var wire %d %s %s $end\n' % (width, ids[i], name))
    f.write('$upscope $end\n$enddefinitions $end\n')
    last = [None] * len(sigs)
    for t in range(len(trace)):
        changes = []
        for i, (name, width, vals) in enumerate(sigs):
            v = vals[t]
            if v != last[i]:
                last[i] = v
                if width == 1:
                    changes.append('%d%s' % (v, ids[i]))
                else:
                    changes.append('b%s %s' % (format(v, 'b'), ids[i]))
        if changes or t == 0:
            f.write('#%d\n' % (t * period))
            for ch in changes:
                f.write(ch + '\n')
    f.write('#%d\n' % (len(trace) * period))


def _parse_int(text):
    return int(text, 0)


def main(argv=None):
    p = argparse.ArgumentParser(prog='python -m chameleon.sim',
                                description=__doc__.split('\n\n')[0])
    p.add_argument('source', help='.cham file')
    p.add_argument('--program', help='program name (default: the first)')
    p.add_argument('--engine', type=int, default=0, help='engine 0..3')
    p.add_argument('--clocks', type=int, default=1000)
    p.add_argument('--set', action='append', default=[], metavar='KEY=VAL',
                   help='engine config, e.g. div=0x400 (repeatable)')
    p.add_argument('--tx', default='', help='comma-separated TX FIFO words; '
                   'refilled as the engine drains the FIFO')
    p.add_argument('--vcd', help='output VCD path')
    p.add_argument('--clock-hz', type=float, default=60e6)
    a = p.parse_args(argv)

    try:
        progs = asm.assemble_file(a.source)
    except (OSError, asm.AsmError) as e:
        p.error('%s: %s' % (a.source, e))
    prog = progs[0]
    if a.program:
        named = [q for q in progs if q.name == a.program]
        if not named:
            p.error('no program %r' % a.program)
        prog = named[0]
    cfg = {}
    for kv in a.set:
        k, _, v = kv.partition('=')
        if k.strip() not in model.EngineConfig.FIELDS:
            p.error('--set %s: the settings are %s'
                    % (kv, ', '.join(model.EngineConfig.FIELDS)))
        try:
            cfg[k.strip()] = _parse_int(v)
        except ValueError:
            p.error('--set %s: the value must be a number, such as 8 or 0x400' % kv)

    m = model.Model()
    for q in progs:
        m.load(q.words, q.base)
    m.load_program(a.engine, prog, start=True, **cfg)
    pending = [_parse_int(w) for w in a.tx.split(',') if w.strip()]

    def feed(mm):
        while pending and mm.host_push(a.engine, pending[0]):
            pending.pop(0)

    tr = run(m, a.clocks, engines=(a.engine,), on_clock=feed)
    eng = m.engines[a.engine]
    print('%s: %d clocks, engine %d %s at pc 0x%03x, %d instructions issued'
          % (prog.name, a.clocks, a.engine, eng.status, eng.pc, eng.issues))
    if a.vcd:
        with open(a.vcd, 'w') as f:
            write_vcd(f, tr, a.clock_hz)
        print('wrote %s' % a.vcd)
    return 0


if __name__ == '__main__':
    sys.exit(main())
