"""Lockstep harness (PLAN section 7, L2): RTL engine block against the model.

Each clock the harness drives the same host actions into the RTL and the
golden model (`tools/chameleon/model.py`) and compares:

- every clock: pins and output enables, run states, FIFO full/empty, the RX
  FIFO head, sticky RX_OVERFLOW and IRQ, IRQ codes, event flags, the trace
  port (tick, issue, retire, and engine and pc where they are defined),
  and pm_ack while loading;
- every DEBUG_EVERY clocks and at the end: debug registers 0 to 7 of all
  four engines.

Behavior comes from docs/architecture.md 3.1 and docs/isa.md only. The RTL
was seen as a port list (names and widths), nothing more (docs/ai-log.md).

Clock alignment: clock 0 is the first clock with `clear` low. Host actions
for clock c are driven just after rising edge c and given to the model before
`Model.step()`. Registered outputs seen in clock c show state after clock
c - 1, which is the model's state before step c. The trace port shows what
happens in clock c, which the model reports after step c.

Pins: the block samples `pins_in` in the slot clock and the crossbar adds 3
clocks, so the RTL gets pad(c - 3) while the model gets pad(c) in `pad_in`.

Environment: LOCKSTEP_SEED (default 1), LOCKSTEP_PROGRAMS (default 20),
LOCKSTEP_CLOCKS (default 2000).
"""

import collections
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

from chameleon import asm, isa, model

PERIOD_NS = 200
DEBUG_EVERY = 97
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
UART = os.path.join(ROOT, 'programs', 'uart_tx', 'uart_tx.cham')
UART_RX = os.path.join(ROOT, 'programs', 'uart_rx', 'uart_rx.cham')
SPI_CONTROLLER = os.path.join(ROOT, 'programs', 'spi_controller', 'spi_controller.cham')
SPI_STREAM = os.path.join(ROOT, 'programs', 'spi_controller', 'spi_stream.cham')
SPI_TARGET = os.path.join(ROOT, 'programs', 'spi_target', 'spi_target.cham')
I2C_CONTROLLER = os.path.join(ROOT, 'programs', 'i2c_controller', 'i2c_controller.cham')
I2C_TARGET = os.path.join(ROOT, 'programs', 'i2c_target', 'i2c_target.cham')
PULSES = ('start', 'stop', 'resume', 'tx_push', 'rx_pop', 'cfg_we', 'pm_we')


class Mismatch(AssertionError):
    pass


def rd(sig):
    v = sig.value
    try:
        return v.to_unsigned()
    except AttributeError:
        return int(v)


def cfg_words(cfg):
    """Config register words per architecture.md 3.1."""
    code = {32: 0, 8: 1, 16: 2}
    w3 = (cfg.out_right | cfg.in_right << 1 | cfg.autopull << 2
          | cfg.autopush << 3 | code[cfg.pull_bits] << 4
          | code[cfg.push_bits] << 6 | cfg.side_base << 8
          | cfg.side_count << 12 | cfg.out_base << 16 | cfg.in_base << 20)
    return [cfg.entry, cfg.wrap_bottom | cfg.wrap_top << 16, cfg.div, w3]


class Harness:
    def __init__(self, dut, label):
        self.dut = dut
        self.label = label
        self.m = model.Model()
        self.pads = []              # pad values per clock, per engine
        self.log = collections.deque(maxlen=8)
        self.pins_seen = [[] for _ in range(4)]
        self.ops = collections.Counter()   # opcodes issued (coverage)
        self.compared = 0                  # clocks compared

    # ---------------------------------------------------------------- setup
    async def reset(self):
        d = self.dut
        await RisingEdge(d.clock)   # leave any ReadOnly phase first
        await Timer(1, unit='ns')
        d.clear.value = 1
        for name in PULSES + ('fifo_clear', 'sticky_clear'):
            getattr(d, name).value = 0
        for e in range(4):
            getattr(d, 'pins_in%d' % e).value = 0
        for _ in range(3):
            await RisingEdge(d.clock)
        await Timer(1, unit='ns')
        d.clear.value = 0           # now in clock 0

    async def load(self, words, base):
        """Write program words through the host port, one per clock."""
        for i, w in enumerate(words):
            for _ in range(16):
                acked = await self.cycle(pm=(base + i, w))
                if acked:
                    break
            else:
                self.fail('pm_ack', None, 'no ack for address %d' % (base + i),
                          'ack')

    async def configure(self, e, cfg):
        self.m.engines[e].cfg = cfg
        for addr, w in enumerate(cfg_words(cfg)):
            await self.cycle(cfg=(e, addr, w))

    # ---------------------------------------------------------------- clock
    def fail(self, signal, engine, rtl, exp):
        lines = ['lockstep mismatch [%s] at clock %d, engine %s, %s: '
                 'RTL %s, model %s' % (self.label, self.m.cycle, engine,
                                        signal, rtl, exp),
                 'last trace entries (clock: RTL tick issue retire engine pc'
                 ' | model):']
        for entry in self.log:
            lines.append('  %d: %s | %s' % entry)
        raise Mismatch('\n'.join(lines))

    def check(self, signal, engine, rtl, exp):
        if rtl != exp:
            self.fail(signal, engine, hex(rtl) if isinstance(rtl, int)
                      else rtl, hex(exp) if isinstance(exp, int) else exp)

    def expected_registered(self):
        m = self.m
        out = []
        for e in range(4):
            eng = m.engines[e]
            out.append({
                'pins_out': eng.out, 'pins_oe': eng.oe,
                'state': model.RUN_STATE_CODE[eng.status],
                'tx_full': int(len(eng.tx) >= model.FIFO_DEPTH),
                'rx_empty': int(not eng.rx),
                'rx_data': eng.rx[0] if eng.rx else None,
                'rx_overflow': int(eng.rx_overflow), 'irq': int(eng.irq),
                'irq_code': eng.irq_code,
            })
        return out, m.flags

    async def cycle(self, cmds=None, cfg=None, pm=None, push=None, pop=None,
                    pads=None, debug=False):
        """One clock. cmds: {engine: 'start'|'stop'|'resume'}; cfg:
        (engine, addr, word); pm: (addr, word); push: (engine, word);
        pop: engine; pads: 4 pad values. Returns pm_ack."""
        d, m = self.dut, self.m
        c = m.cycle
        exp, exp_flags = self.expected_registered()
        for name in PULSES:
            getattr(d, name).value = 0

        if cmds:
            masks = {'start': 0, 'stop': 0, 'resume': 0}
            for e, name in cmds.items():
                masks[name] |= 1 << e
                m.command(e, name)
            for name, mask in masks.items():
                getattr(d, name).value = mask
        if cfg:
            e, addr, w = cfg
            d.cfg_engine.value = e
            d.cfg_addr.value = addr
            d.cfg_data.value = w
            d.cfg_we.value = 1
        if pm:
            d.pm_addr.value = pm[0]
            d.pm_data.value = pm[1]
            d.pm_we.value = 1
        if push:
            e, w = push
            d.tx_data.value = w
            d.tx_push.value = 1 << e
            m.host_push(e, w)
        popped = None
        if pop is not None:
            d.rx_pop.value = 1 << pop
            popped = m.host_pop(pop)
        if pads is None:
            pads = self.pads[-1] if self.pads else [0, 0, 0, 0]
        self.pads.append(list(pads))
        for e in range(4):
            m.pad_in[e] = pads[e]
            old = self.pads[c - 3][e] if c >= 3 else 0
            getattr(d, 'pins_in%d' % e).value = old

        if debug:
            await self.compare_debug()
        await ReadOnly()

        # Registered outputs: state after clock c - 1.
        for e in range(4):
            x = exp[e]
            self.check('pins_out', e, rd(getattr(d, 'pins_out%d' % e)),
                       x['pins_out'])
            self.check('pins_oe', e, rd(getattr(d, 'pins_oe%d' % e)),
                       x['pins_oe'])
            self.check('state', e, rd(getattr(d, 'state%d' % e)), x['state'])
            self.check('tx_full', e, (rd(d.tx_full) >> e) & 1, x['tx_full'])
            self.check('rx_empty', e, (rd(d.rx_empty) >> e) & 1,
                       x['rx_empty'])
            if x['rx_data'] is not None:
                self.check('rx_data', e, rd(getattr(d, 'rx_data%d' % e)),
                           x['rx_data'])
            self.check('rx_overflow', e, (rd(d.rx_overflow) >> e) & 1,
                       x['rx_overflow'])
            self.check('irq', e, (rd(d.irq) >> e) & 1, x['irq'])
            self.check('irq_code', e, rd(getattr(d, 'irq_code%d' % e)),
                       x['irq_code'])
            self.pins_seen[e].append(rd(getattr(d, 'pins_out%d' % e)))
        self.check('flags', None, rd(d.flags), exp_flags)
        if pop is not None and popped is not None:
            self.check('rx_data (popped)', pop,
                       rd(getattr(d, 'rx_data%d' % pop)), popped)
        ack = rd(d.pm_ack) if pm else 0
        if pm:
            # Only written while every engine is stopped: always accepted.
            self.check('pm_ack', None, ack, 1)
            m.mem[pm[0]] = pm[1]

        # Combinational trace: what happens in clock c.
        m.step()
        t = m.trace
        rt = (rd(d.trace_tick), rd(d.trace_issue), rd(d.trace_retire),
              rd(d.trace_engine), rd(d.trace_pc))
        mt = (t['tick'], t['issue'], t['retire'], t['engine'], t['pc'])
        self.log.append((c, rt, mt))
        self.compared += 1
        if mt[1]:
            self.ops[isa.decode(m.mem[mt[4]])['name'] or 'reserved'] += 1
        for k, name in enumerate(('trace_tick', 'trace_issue',
                                  'trace_retire')):
            self.check(name, c & 3, rt[k], mt[k])
        if mt[0]:
            self.check('trace_engine', c & 3, rt[3], mt[3])
        if mt[1] or mt[2]:
            self.check('trace_pc', c & 3, rt[4], mt[4])

        await RisingEdge(d.clock)
        await Timer(1, unit='ns')
        return ack

    async def compare_debug(self):
        d = self.dut
        for e in range(4):
            eng = self.m.engines[e]
            for reg in range(8):
                d.dbg_engine.value = e
                d.dbg_reg.value = reg
                await Timer(1, unit='ns')
                self.check('debug register %d' % reg, e, rd(d.dbg_data),
                           eng.debug_read(reg))

    async def run(self, clocks, traffic=None):
        """Run `clocks` clocks; traffic(h, i) returns cycle() kwargs."""
        for i in range(clocks):
            kw = traffic(self, i) if traffic else {}
            kw.setdefault('debug', i % DEBUG_EVERY == DEBUG_EVERY - 1)
            await self.cycle(**kw)
        await self.cycle(debug=True)


def start_clock(dut):
    cocotb.start_soon(Clock(dut.clock, PERIOD_NS, unit='ns').start())


def decode_8n1(line, period):
    out, i, n = [], 0, len(line)
    while i < n and line[i] == 0:
        i += 1
    while True:
        while i < n and line[i] == 1:
            i += 1
        if i >= n or i + 9.5 * period >= n:
            return out
        s = i
        byte = 0
        for b in range(8):
            byte |= line[int(s + (b + 1.5) * period)] << b
        out.append(byte)
        i = int(s + 9.5 * period)


# -------------------------------------------------------------------- tests

@cocotb.test()
async def lockstep_uart_tx(dut):
    """programs/uart_tx on engine 0, a few bytes, RTL pins decoded as 8N1."""
    start_clock(dut)
    h = Harness(dut, 'uart_tx')
    await h.reset()
    (p,) = asm.assemble_file(UART)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x300, pull_bits=8)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'})
    data = [0x55, 0xA3, 0x00, 0xFF, 0x42]

    def traffic(hh, i):
        eng = hh.m.engines[0]
        if data and len(eng.tx) < model.FIFO_DEPTH and i % 3 == 0:
            return {'push': (0, data.pop(0))}
        return {}
    await h.run(2400, traffic)
    line = [v & 1 for v in h.pins_seen[0]]
    got = decode_8n1(line, 8 * 3)
    assert got == [0x55, 0xA3, 0x00, 0xFF, 0x42], got
    dut._log.info('lockstep uart_tx: %d clocks clean, RTL sent %s',
                  h.m.cycle, [hex(b) for b in got])


@cocotb.test()
async def lockstep_uart_rx(dut):
    """Receive consecutive externally driven frames in RTL and the model."""
    start_clock(dut)
    h = Harness(dut, 'uart_rx')
    await h.reset()
    (p,) = asm.assemble_file(UART_RX)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x300, in_right=1, autopush=1, push_bits=32)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'}, pads=[1, 0, 0, 0])
    data = [0x00, 0xff, 0xa5, 0x5a, 0x01, 0x80]
    received = []
    period = 48
    start = 100

    def traffic(hh, i):
        bit = (i - start) // period
        line = 1
        if 0 <= bit < 10 * len(data):
            byte, offset = divmod(bit, 10)
            line = 0 if offset == 0 else (1 if offset == 9 else
                                           (data[byte] >> (offset - 1)) & 1)
        kw = {'pads': [line, 0, 0, 0]}
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(start + (len(data) * 10 + 3) * period, traffic)
    assert received == data
    dut._log.info('lockstep uart_rx: %d clocks clean, received %s',
                  h.m.cycle, [hex(b) for b in received])


@cocotb.test()
async def lockstep_spi_controller(dut):
    """Run the SPI controller with a full-duplex target in lockstep."""
    start_clock(dut)
    h = Harness(dut, 'spi_controller')
    await h.reset()
    (p,) = asm.assemble_file(SPI_CONTROLLER)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x300, side_base=0, out_base=1, in_base=2,
                             out_right=0, in_right=0, pull_bits=8,
                             autopush=1, push_bits=8)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'})
    outgoing, incoming = [0xa5, 0x00, 0xff], [0x3c, 0x81, 0x55]
    pending, received, transfers = list(outgoing), [], []
    state = {'cs': 1, 'clk': 0, 'bits': [], 'index': -1}

    def traffic(hh, i):
        out, oe = hh.m.pad_out(0)
        cs = ((out >> 3) & 1) if oe & 8 else 1
        clk, mosi = out & 1, (out >> 1) & 1
        if state['cs'] and not cs:
            state['index'] += 1
            state['bits'] = []
        if not cs and not state['clk'] and clk:
            state['bits'].append(mosi)
        if not state['cs'] and cs:
            assert len(state['bits']) == 8
            transfers.append(sum(b << (7 - j) for j, b in enumerate(state['bits'])))
        n = len(state['bits'])
        miso = ((incoming[state['index']] >> (7 - n)) & 1
                if not cs and state['index'] < len(incoming) and n < 8 else 0)
        state['cs'], state['clk'] = cs, clk
        kw = {'pads': [miso << 2, 0, 0, 0]}
        if pending and len(hh.m.engines[0].tx) < model.FIFO_DEPTH:
            kw['push'] = (0, pending.pop(0))
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(1600, traffic)
    assert transfers == outgoing
    assert received == incoming
    dut._log.info('lockstep spi_controller: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_spi_stream(dut):
    """Keep chip select asserted across a multi-byte SPI exchange."""
    start_clock(dut)
    h = Harness(dut, 'spi_stream')
    await h.reset()
    (p,) = asm.assemble_file(SPI_STREAM)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x300, side_base=0, out_base=1, in_base=2,
                             out_right=0, in_right=0, pull_bits=32,
                             autopush=1, push_bits=8)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'})
    outgoing, incoming = [0x9f, 0, 0], [0, 0xab, 0xcd]
    pending = [(len(outgoing) - 1) << 16] + [b << 24 for b in outgoing]
    received, bits, selections = [], [], []
    state = {'cs': 1, 'clk': 0, 'miso': 0, 'stalled': False}

    def traffic(hh, i):
        out, oe = hh.m.pad_out(0)
        cs = ((out >> 3) & 1) if oe & 8 else 1
        clk, mosi = out & 1, (out >> 1) & 1
        if state['cs'] and not cs:
            selections.append('start')
            state['miso'] = (incoming[0] >> 7) & 1
        if not cs and not state['clk'] and clk:
            bits.append(mosi)
        if not cs and state['clk'] and not clk and len(bits) < 8 * len(incoming):
            byte, bit = divmod(len(bits), 8)
            state['miso'] = (incoming[byte] >> (7 - bit)) & 1
        if not state['cs'] and cs:
            selections.append('stop')
        if not cs and hh.m.engines[0].stalled:
            state['stalled'] = True
            assert not clk
        state['cs'], state['clk'] = cs, clk
        kw = {'pads': [state['miso'] << 2, 0, 0, 0]}
        if pending and i % 137 == 0 and len(hh.m.engines[0].tx) < model.FIFO_DEPTH:
            kw['push'] = (0, pending.pop(0))
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(3000, traffic)
    assert selections == ['start', 'stop'] and state['stalled']
    assert len(bits) == 8 * len(outgoing)
    assert [sum(bits[8 * i + j] << (7 - j) for j in range(8))
            for i in range(len(outgoing))] == outgoing
    assert received == incoming
    dut._log.info('lockstep spi_stream: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_spi_target(dut):
    """Run a full-duplex SPI target against external controller signals."""
    start_clock(dut)
    h = Harness(dut, 'spi_target')
    await h.reset()
    (p,) = asm.assemble_file(SPI_TARGET)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x100, out_base=2, in_base=1,
                             out_right=0, in_right=0, pull_bits=8,
                             autopush=1, push_bits=8)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'}, pads=[8, 0, 0, 0])
    sent, replies = [0x96, 0x35], [0x69, 0xca]
    pending, received, decoded, bits = list(replies), [], [], []
    half, setup, gap, start = 80, 80, 80, 100
    frame = setup + 16 * half + gap
    prev = {'clk': 0, 'cs': 1}

    def traffic(hh, i):
        t = i - start
        index = t // frame if t >= 0 else -1
        within = t % frame if t >= 0 else frame - 1
        active = 0 <= index < len(sent) and within < frame - gap
        cs, clk, mosi = int(not active), 0, 0
        if active:
            bit = min(7, max(0, (within - setup) // (2 * half)))
            mosi = (sent[index] >> (7 - bit)) & 1
            if within >= setup:
                clk = ((within - setup) // half) & 1
        out, oe = hh.m.pad_out(0)
        if active and not prev['clk'] and clk:
            assert oe & 4
            bits.append((out >> 2) & 1)
        if not prev['cs'] and cs:
            assert len(bits) == 8
            decoded.append(sum(b << (7 - j) for j, b in enumerate(bits)))
            bits.clear()
        prev['clk'], prev['cs'] = clk, cs
        kw = {'pads': [clk | (mosi << 1) | (cs << 3), 0, 0, 0]}
        if pending and len(hh.m.engines[0].tx) < model.FIFO_DEPTH:
            kw['push'] = (0, pending.pop(0))
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(start + len(sent) * frame + 100, traffic)
    assert received == sent
    assert decoded == replies
    dut._log.info('lockstep spi_target: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_i2c_controller(dut):
    """Check open-drain I2C, ACKs and clock stretching in engine lockstep."""
    start_clock(dut)
    h = Harness(dut, 'i2c_controller')
    await h.reset()
    (p,) = asm.assemble_file(I2C_CONTROLLER)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x100, out_base=1, in_base=1,
                             out_right=0, in_right=1, pull_bits=16,
                             autopush=1, push_bits=32)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'}, pads=[3, 0, 0, 0])
    pending = [(~0xa05a) & 0xffff]
    received = []
    ack_bits = [0, 1]
    state = {'scl': 1, 'sda': 1, 'active': False, 'count': 0,
             'byte': 0, 'target_low': False, 'starts': 0, 'stops': 0,
             'drive_scl': False, 'stretch_left': 0, 'stretches': 0}

    def traffic(hh, i):
        out, oe = hh.m.pad_out(0)
        assert not (out & oe & 3)
        drive_scl = bool(oe & 1)
        if (state['active'] and state['drive_scl'] and not drive_scl
                and not state['stretches']):
            state['stretch_left'] = 64
            state['stretches'] += 1
        scl = int(not (drive_scl or state['stretch_left']))
        if state['stretch_left']:
            state['stretch_left'] -= 1
        state['drive_scl'] = drive_scl
        sda = int(not ((oe & 2) or state['target_low']))
        if state['sda'] and not sda and scl:
            state['active'] = True
            state['starts'] += 1
        if not state['sda'] and sda and scl:
            state['active'] = False
            state['stops'] += 1
        if state['active'] and not state['scl'] and scl:
            state['count'] += 1
        if state['active'] and state['scl'] and not scl:
            if state['count'] == 8:
                state['target_low'] = not ack_bits[state['byte']]
            elif state['count'] == 9:
                state['target_low'] = False
                state['count'] = 0
                state['byte'] += 1
        state['scl'], state['sda'] = scl, sda
        kw = {'pads': [scl | (sda << 1), 0, 0, 0]}
        if pending and len(hh.m.engines[0].tx) < model.FIFO_DEPTH:
            kw['push'] = (0, pending.pop(0))
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(3000, traffic)
    assert received == [2]
    assert state['starts'] == state['stops'] == state['stretches'] == 1
    dut._log.info('lockstep i2c_controller: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_i2c_target(dut):
    """Match an I2C write address and acknowledge a received byte."""
    start_clock(dut)
    h = Harness(dut, 'i2c_target')
    await h.reset()
    (p,) = asm.assemble_file(I2C_TARGET)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x100, in_base=1, in_right=0, autopush=0,
                             out_base=1, out_right=0, pull_bits=8)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'}, pads=[3, 0, 0, 0])
    half = 80
    phases = [(1, 0, 120), (1, 1, half)]
    for byte in (0xa0, 0x5a):
        for bit in range(7, -1, -1):
            low = 1 - ((byte >> bit) & 1)
            phases.extend([(0, low, half), (1, low, half)])
        phases.extend([(0, 0, half), (1, 0, half)])
    phases.extend([(0, 1, half), (1, 1, half), (1, 0, half), (1, 0, 120)])
    waveform = [(scl, low) for scl, low, duration in phases
                for _ in range(duration)]
    received, rising = [], []
    prev_scl = [1]

    def traffic(hh, i):
        scl, controller_low = waveform[i]
        out, oe = hh.m.pad_out(0)
        assert not (out & oe & 2)
        assert not (oe & 1)
        sda = int(not (controller_low or (oe & 2)))
        if not prev_scl[0] and scl:
            rising.append(sda)
        prev_scl[0] = scl
        kw = {'pads': [scl | (sda << 1), 0, 0, 0]}
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(len(waveform), traffic)
    assert received == [0x15a]   # bit 8: first byte after the address
    assert len(rising) == 19 and rising[8] == rising[17] == 0
    assert not (h.m.pad_out(0)[1] & 2)
    dut._log.info('lockstep i2c_target: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_irq_code_restart(dut):
    """R22 (V-24): starting an engine clears IRQ_CODE."""
    start_clock(dut)
    h = Harness(dut, 'V-24 irq code after restart')
    await h.reset()
    (p,) = asm.assemble('.program irq_restart\n    evt irq 0xac\n    halt\n')
    await h.load(p.words, p.base)
    cfg = model.EngineConfig()
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'})
    await h.run(40)
    assert h.m.engines[0].irq and h.m.engines[0].irq_code == 0xac
    await h.cycle(cmds={0: 'start'})
    await h.run(4)          # past the start slot, before the next `evt irq`
    assert h.m.engines[0].irq_code == 0
    await h.run(12)



FLAGS_AND_OVERFLOW = '''.program flags_and_overflow
    evt sig 0xff                ; set every flag at once
    evt clr 0x0f
    jmp flag 3, bad             ; flags 0 to 3 are clear, 4 to 7 set
    jmp !flag 7, bad
    wait 1 flag 6 consume       ; consume clears only flag 6
    jmp flag 6, bad
    jmp !flag 5, bad
    evt sig 0x0c                ; flags 2 and 3
    wait 1 flag 2 consume
    wait 1 flag 3
    evt clr 0xff
    wait 0 flag 4
    set x, 0x5a
    mov isr, x
    push noblock                ; the RX FIFO holds 2 words; the host never pops
    mov isr, x
    push noblock
    mov isr, x
    push noblock                ; dropped: sets the sticky RX_OVERFLOW
    evt irq 0x01
    halt
bad:
    evt irq 0xee
    halt
'''


@cocotb.test()
async def lockstep_flags_and_overflow(dut):
    """Every event flag through sig, clr, consume and jmp; a non-blocking
    push into a full RX FIFO. Added after mutation testing found these
    paths unchecked (docs/mutation.md)."""
    start_clock(dut)
    h = Harness(dut, 'flags and overflow')
    await h.reset()
    (p,) = asm.assemble(FLAGS_AND_OVERFLOW)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig()
    cfg.apply_program(p)
    await h.configure(1, cfg)
    await h.cycle(cmds={1: 'start'})
    await h.run(200)
    e = h.m.engines[1]
    assert e.irq and e.irq_code == 0x01, hex(e.irq_code)
    assert e.rx_overflow

FOUR = [
    # engine 0: UART transmitter (the library program)
    None,
    # engine 1: counter on the pins, signals flag 0 each round
    '''.program counter
    set pindirs, 0xFF, 0xFF
    set y, 0
l:  add y, 1
    mov pins, y
    evt sig 0x01 [2]
    jmp l
''',
    # engine 2: waits for flag 0, samples its pins, autopushes bytes
    '''.program sampler
l:  wait 1 flag 0 consume
    in pins, 8
    wait 1 edge 3 timeout
    jmp t, l
    in x, 8
    jmp l
''',
    # engine 3: calls, shifts and side-set until X runs out
    '''.program shifter
.side_set 2
    set x, 0x1234
    set y, 0
l:  call f
    shl x, 1        side 1
    jmp !z, l       side 2
    evt irq 0x5a
    halt            side 3
f:  xor y, 0x55
    ret
''',
]


@cocotb.test()
async def lockstep_four_engines(dut):
    """Four different programs at once, with host and pin traffic."""
    start_clock(dut)
    h = Harness(dut, 'four engines')
    await h.reset()
    bases = [0, 64, 128, 192]
    progs = []
    for e in range(4):
        if FOUR[e] is None:
            with open(UART) as f:
                src = f.read()
        else:
            src = FOUR[e]
        (p,) = asm.assemble(src, base=bases[e])
        progs.append(p)
        await h.load(p.words, p.base)
    cfgs = [model.EngineConfig(div=0x200, pull_bits=8),
            model.EngineConfig(div=0x180),
            model.EngineConfig(div=0x100, autopush=1, push_bits=8,
                               in_right=0),
            model.EngineConfig(div=0x2C0)]
    for e in range(4):
        cfgs[e].apply_program(progs[e])
        await h.configure(e, cfgs[e])
    await h.cycle(cmds={0: 'start', 1: 'start', 2: 'start', 3: 'start'})
    rng = random.Random(4)

    def traffic(hh, i):
        kw = {}
        if i % 7 == 0:
            kw['push'] = (0, rng.randrange(256))
        elif i % 5 == 0:
            kw['pop'] = 2
        if i % 11 == 0:
            p = list(hh.pads[-1])
            p[2] = rng.randrange(256)
            kw['pads'] = p
        return kw
    await h.run(3000, traffic)
    dut._log.info('lockstep four engines: %d clocks clean', h.m.cycle)


# Constrained-random programs -------------------------------------------------

# Lane instructions need a lane model on both sides; excluded for now.
NO_LANE_CONDS = [c for c in range(len(isa.CONDS)) if c not in (18, 19)]
NO_LANE_WAIT = [0, 1, 2, 3, 5]
NO_LANE_OUT = [0, 1, 2, 3, 4, 6, 7]
NO_LANE_IN = [0, 1, 2, 3, 6, 7]
NO_LANE_MOV_SRC = list(range(8))
OPS = (['nop', 'jmp', 'jmp', 'call', 'ret', 'wait', 'set', 'set', 'out',
        'out', 'in', 'in', 'mov', 'pull', 'push', 'lane', 'evt', 'halt']
       + list(isa.ALU_OPS))


def random_word(rng, base, size, side_count):
    name = rng.choice(OPS)
    target = base + rng.randrange(size)
    f = {}
    if name in ('jmp', 'call', 'ret'):
        cond = rng.choice(NO_LANE_CONDS)
        f = {'cond': cond, 'idx': rng.randrange(8)
             if cond in isa.COND_USES_IDX else 0}
        if name != 'ret':
            f['addr'] = target
    elif name == 'wait':
        src = rng.choice(NO_LANE_WAIT)
        arg = rng.randrange(8) if src in isa.WAIT_SRC_USES_IDX else 0
        if src == 3 and rng.random() < 0.5:
            arg |= 8
        f = {'tmo_en': int(rng.random() < 0.6), 'pol': rng.randrange(2),
             'src': src, 'arg': arg}
    elif name == 'set':
        dst = rng.randrange(4)
        imm = rng.randrange(0x10000)
        if dst >= 2 and rng.random() < 0.7:
            imm = rng.randrange(16)          # small loop counts and TMO
        f = {'dst': dst, 'imm': imm}
    elif name == 'out':
        f = {'dst': rng.choice(NO_LANE_OUT), 'n': rng.randrange(32)}
        if f['dst'] == 6:
            f['dst'] = rng.choice([0, 1, 2, 3])   # keep PC inside programs
    elif name == 'in':
        f = {'src': rng.choice(NO_LANE_IN), 'n': rng.randrange(32)}
    elif name == 'mov':
        dst = rng.randrange(len(isa.MOV_DSTS))
        if dst == 6:
            dst = 2
        f = {'dst': dst, 'src': rng.choice(NO_LANE_MOV_SRC),
             'op': rng.randrange(3)}
    elif name in ('pull', 'push'):
        f = {'block': rng.randrange(2)}
    elif name == 'lane':
        f = {'sub': 0, 'arg': rng.randrange(2)}   # only `lane sel`
    elif name == 'evt':
        f = {'action': rng.randrange(3), 'mask': rng.randrange(256)}
    elif name in isa.ALU_OPS:
        kind = rng.randrange(2)
        f = {'dst': rng.randrange(2), 'src_kind': kind,
             'imm': rng.randrange(2) if kind else rng.choice(
                 [rng.randrange(0x10000), rng.randrange(20)])}
    delay = rng.choice([0, 0, 0, 1, 2, 3, rng.randrange(32)])
    ss_en = int(side_count > 0 and rng.random() < 0.4)
    ss = rng.randrange(1 << side_count) if ss_en else 0
    return isa.encode(name, f, delay=delay, ss_en=ss_en, ss=ss)


def random_scenario(rng):
    progs = []
    for e in range(4):
        base = e * 256 + rng.randrange(16)
        size = rng.randrange(3, 14)
        side_count = rng.randrange(4)
        words = [random_word(rng, base, size, side_count)
                 for _ in range(size)]
        bottom = base + rng.randrange(size)
        top = bottom + rng.randrange(base + size - bottom)
        cfg = model.EngineConfig(
            entry=base, wrap_bottom=bottom, wrap_top=top,
            div=rng.choice([0x100, 0x100, 0x180, 0x200, 0x2C0, 0x80]),
            out_right=rng.randrange(2), in_right=rng.randrange(2),
            autopull=rng.randrange(2), autopush=rng.randrange(2),
            pull_bits=rng.choice([8, 16, 32]),
            push_bits=rng.choice([8, 16, 32]),
            side_base=rng.randrange(8), side_count=side_count,
            out_base=rng.randrange(8), in_base=rng.randrange(8))
        progs.append((base, words, cfg))
    return progs


@cocotb.test()
async def lockstep_random(dut):
    """Constrained-random programs, config, pins and host traffic."""
    seed = int(os.environ.get('LOCKSTEP_SEED', '1'))
    n_progs = int(os.environ.get('LOCKSTEP_PROGRAMS', '20'))
    clocks = int(os.environ.get('LOCKSTEP_CLOCKS', '2000'))
    start_clock(dut)
    dut._log.info('lockstep random: seed %d, %d scenarios x %d clocks',
                  seed, n_progs, clocks)
    total_ops = collections.Counter()
    final_states = collections.Counter()
    for k in range(n_progs):
        rng = random.Random(seed * 1000003 + k)
        h = Harness(dut, 'random seed %d scenario %d' % (seed, k))
        await h.reset()
        scen = random_scenario(rng)
        for base, words, _ in scen:
            await h.load(words, base)
        for e, (_, _, cfg) in enumerate(scen):
            await h.configure(e, cfg)
        await h.cycle(cmds={0: 'start', 1: 'start', 2: 'start', 3: 'start'})

        def traffic(hh, i):
            kw = {}
            r = rng.random()
            if r < 0.15:
                kw['push'] = (rng.randrange(4), rng.randrange(1 << 32))
            elif r < 0.30:
                kw['pop'] = rng.randrange(4)
            if rng.random() < 0.05:
                p = list(hh.pads[-1])
                p[rng.randrange(4)] = rng.randrange(256)
                kw['pads'] = p
            if rng.random() < 0.0015:
                kw['cmds'] = {rng.randrange(4): rng.choice(
                    ['start', 'resume', 'resume', 'stop'])}
            return kw
        try:
            await h.run(clocks, traffic)
        except Mismatch as exc:
            raise Mismatch('%s\n(reproduce: LOCKSTEP_SEED=%d, scenario %d)'
                           % (exc, seed, k))
        total_ops.update(h.ops)
        states = [h.m.engines[e].status for e in range(4)]
        issued = [h.m.engines[e].issues for e in range(4)]
        for st in states:
            final_states[st] += 1
        dut._log.info('scenario %d clean: %d clocks, issues per engine %s, '
                      'final states %s', k, h.compared, issued, states)
    dut._log.info('lockstep random: seed %d, %d scenarios x %d clocks clean',
                  seed, n_progs, clocks)
    dut._log.info('opcodes issued: %s', dict(total_ops.most_common()))
    dut._log.info('final run states: %s', dict(final_states))
    missing = set(isa.OPCODES) - set(total_ops)
    if n_progs * clocks >= 40000:
        # The default run must reach every opcode; shorter runs only warn.
        assert not missing, 'opcodes never issued: %s' % sorted(missing)
    elif missing:
        dut._log.warning('opcodes never issued: %s', sorted(missing))


# Harness self-check -----------------------------------------------------------

async def _expect_mismatch(dut, label, sabotage, signal):
    """Run uart_tx with a deliberately broken model; a mismatch on `signal`
    must be reported, or the harness is not really comparing."""
    h = Harness(dut, 'self-check: ' + label)
    await h.reset()
    (p,) = asm.assemble_file(UART)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x100, pull_bits=8)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    sabotage(h.m)
    await h.cycle(cmds={0: 'start'})
    try:
        await h.run(400, lambda hh, i: {'push': (0, 0x5A)}
                    if i % 40 == 0 else {})
    except Mismatch as exc:
        assert signal in str(exc), str(exc)
        dut._log.info('self-check %s: caught as expected (%s)', label,
                      str(exc).split('\n')[0])
        return
    raise AssertionError('self-check %s: no mismatch reported' % label)


@cocotb.test()
async def lockstep_self_check(dut):
    """Broken models must be caught: pins, trace and debug comparisons."""
    start_clock(dut)

    def no_side_set(m):
        m.engines[0]._side_set = lambda d: None

    def x_off_by_one(m):
        eng = m.engines[0]
        real = eng.debug_read
        eng.debug_read = lambda reg: real(reg) + (reg == 1)

    def late_retire(m):
        real = m.step

        def step():
            real()
            if m.trace['retire'] and m.cycle > 40:
                m.trace['retire'] = 0
        m.step = step

    await _expect_mismatch(dut, 'no side-set', no_side_set, 'pins_out')
    await _expect_mismatch(dut, 'debug X', x_off_by_one, 'debug register 1')
    await _expect_mismatch(dut, 'trace retire', late_retire, 'trace_retire')


# Sprint 2 protocol additions (programs/README files) ------------------------

I2C_TRANSFER = os.path.join(ROOT, 'programs', 'i2c_controller', 'i2c_transfer.cham')


def _i2c_bus():
    import sys
    sys.path.insert(0, os.path.join(ROOT, 'test'))
    import i2c_bus
    return i2c_bus


@cocotb.test()
async def lockstep_uart_rx_framing(dut):
    """A low stop bit sets bit 8; a break gives one framing-error word."""
    start_clock(dut)
    h = Harness(dut, 'uart_rx framing')
    await h.reset()
    (p,) = asm.assemble_file(UART_RX)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x300, in_right=1, autopush=1, push_bits=32)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'}, pads=[1, 0, 0, 0])

    def frame(byte, stop=1):
        return [0] + [(byte >> k) & 1 for k in range(8)] + [stop]

    bits = (frame(0xa5) + frame(0x3c, stop=0) + [1] + frame(0x5a)
            + [0] * 14 + [1, 1] + frame(0x7e))
    received = []
    period, start = 48, 100

    def traffic(hh, i):
        bit = (i - start) // period
        line = bits[bit] if 0 <= bit < len(bits) else 1
        kw = {'pads': [line, 0, 0, 0]}
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(start + (len(bits) + 3) * period, traffic)
    assert received == [0xa5, 0x13c, 0x5a, 0x100, 0x7e], received
    dut._log.info('lockstep uart_rx framing: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_spi_target_multi_byte(dut):
    """Multi-byte selections, a reply kept across selections, 0xFF filler."""
    start_clock(dut)
    h = Harness(dut, 'spi_target multi-byte')
    await h.reset()
    (p,) = asm.assemble_file(SPI_TARGET)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x100, out_base=2, in_base=1,
                             out_right=0, in_right=0, pull_bits=8,
                             autopush=1, push_bits=8)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'}, pads=[8, 0, 0, 0])
    selections = [[0x9f, 0x01, 0x02], [0x03], [0x04, 0x05]]
    replies = [0xc2, 0x20, 0x17, 0x5a]
    half, setup, gap = 64, 80, 80
    phases = [(1, 0, 0, 100)]
    for sel in selections:
        phases.append((0, 0, 0, setup))
        for byte in sel:
            for k in range(8):
                mosi = (byte >> (7 - k)) & 1
                phases += [(0, 0, mosi, half), (0, 1, mosi, half)]
        phases += [(0, 0, 0, half), (1, 0, 0, gap)]
    wave = [(cs, clk, mosi) for cs, clk, mosi, n in phases for _ in range(n)]
    pending, received, decoded, bits = list(replies), [], [], []
    prev = [0]

    def traffic(hh, i):
        cs, clk, mosi = wave[i] if i < len(wave) else (1, 0, 0)
        out, oe = hh.m.pad_out(0)
        if not cs and not prev[0] and clk:
            assert oe & 4
            bits.append((out >> 2) & 1)
            if len(bits) == 8:
                decoded.append(sum(b << (7 - j) for j, b in enumerate(bits)))
                bits.clear()
        prev[0] = clk
        kw = {'pads': [clk | (mosi << 1) | (cs << 3), 0, 0, 0]}
        if pending and len(hh.m.engines[0].tx) < model.FIFO_DEPTH:
            kw['push'] = (0, pending.pop(0))
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(len(wave) + 50, traffic)
    assert received == sum(selections, [])
    assert decoded == replies + [0xff, 0xff], decoded
    dut._log.info('lockstep spi_target multi-byte: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_i2c_target_read(dut):
    """Register pointer write, repeated START, read with clock stretching."""
    bus = _i2c_bus()
    start_clock(dut)
    h = Harness(dut, 'i2c_target read')
    await h.reset()
    (p,) = asm.assemble_file(I2C_TARGET)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x100, in_base=1, in_right=0, autopush=0,
                             out_base=1, out_right=0, pull_bits=8)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'}, pads=[3, 0, 0, 0])
    ctrl = bus.Controller([('start',), ('write', 0xa0), ('write', 0x20),
                           ('start',), ('write', 0xa1), ('read', True),
                           ('read', False), ('stop',)], half=80)
    received, to_send = [], []
    drive = [(False, False)]
    feed_at = [None]

    def traffic(hh, i):
        out, oe = hh.m.pad_out(0)
        assert not (out & oe & 3)
        scl = int(not (drive[0][0] or oe & 1))
        sda = int(not (drive[0][1] or oe & 2))
        drive[0] = ctrl.step((scl, sda))
        kw = {'pads': [scl | (sda << 1), 0, 0, 0]}
        if hh.m.engines[0].rx:
            word = hh.m.engines[0].rx[0]
            received.append(word)
            kw['pop'] = 0
            if word == 0x200:
                feed_at[0] = i + 600    # a slow host: SCL is held meanwhile
        if feed_at[0] is not None and i >= feed_at[0]:
            to_send.extend([0x9c, 0x3e])
            feed_at[0] = None
        if to_send and len(hh.m.engines[0].tx) < model.FIFO_DEPTH:
            kw['push'] = (0, to_send.pop(0))
        return kw

    await h.run(9000, traffic)
    assert ctrl.done
    assert received == [0x120, 0x200]
    assert ctrl.log[-2:] == [('read', 0x9c), ('read', 0x3e)]
    dut._log.info('lockstep i2c_target read: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_i2c_transfer(dut):
    """i2c_transfer: pointer write, repeated START, reads from a stretching
    target model, NACK on the last byte, STOP."""
    bus = _i2c_bus()
    start_clock(dut)
    h = Harness(dut, 'i2c_transfer')
    await h.reset()
    (p,) = asm.assemble_file(I2C_TRANSFER)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig(div=0x100, out_base=1, in_base=1, out_right=0,
                             in_right=0, pull_bits=16, autopush=0)
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'}, pads=[3, 0, 0, 0])
    regs = [(5 * k + 1) & 0xFF for k in range(256)]
    target = bus.Target(0x50, regs, stretch=40)

    def wr(byte, start=False, stop=False):
        return (start << 15) | (((~byte & 0xFF) << 1) << 6) | (stop << 5)

    def rd_(ack, start=False, stop=False):
        return (start << 15) | (int(ack) << 6) | (stop << 5)

    pending = [wr(0xa0, True), wr(0x30), wr(0xa1, True), rd_(True),
               rd_(False, stop=True)]
    received = []
    drive = [(False, False)]

    def traffic(hh, i):
        out, oe = hh.m.pad_out(0)
        assert not (out & oe & 3)
        scl = int(not (drive[0][0] or oe & 1))
        sda = int(not (drive[0][1] or oe & 2))
        drive[0] = target.step((scl, sda))
        kw = {'pads': [scl | (sda << 1), 0, 0, 0]}
        if pending and len(hh.m.engines[0].tx) < model.FIFO_DEPTH:
            kw['push'] = (0, pending.pop(0))
        if hh.m.engines[0].rx:
            received.append(hh.m.engines[0].rx[0])
            kw['pop'] = 0
        return kw

    await h.run(2500, traffic)
    assert received == [0xa0 << 1, 0x30 << 1, 0xa1 << 1, regs[0x30] << 1,
                        (regs[0x31] << 1) | 1], received
    assert target.starts == 2 and target.stops == 1
    dut._log.info('lockstep i2c_transfer: %d clocks clean', h.m.cycle)
