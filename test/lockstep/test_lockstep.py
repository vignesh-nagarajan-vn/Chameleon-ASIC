"""Lockstep harness (PLAN section 7, L2): RTL engine block against the model.

Each clock the harness drives the same host actions into the RTL and the
golden model (`tools/chameleon/model.py`) and compares:

- every clock: pins and output enables, run states, FIFO full/empty, the RX
  FIFO head, sticky RX_OVERFLOW and IRQ, IRQ codes, event flags, the trace
  port (tick, issue, retire, and engine and pc where they are defined),
  and pm_ack while loading;
- every clock since 2026-12-22: the slot views slot_cfg, slot_dbg and
  slot_rx of the engine that owns the slot;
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

Lanes (2026-12-21): the same harness runs on two tops. On the engine block
(`lockstep_tb`) it drives the block's lane status inputs from the model's
lanes and compares the lane command outputs (`lc_*`) every clock. On the
engine core (`lockstep_core_tb`, the block with the RTL lanes) it drives
the lane line inputs and lane config, and compares every lane register and
line output with the model's lanes every clock.

Also compared every clock since 2026-12-21: `cfg_rdata` for a select the
harness picks, and the event flags under host flag writes.

Environment: LOCKSTEP_SEED (default 1), LOCKSTEP_PROGRAMS (default 20),
LOCKSTEP_CLOCKS (default 2000), LOCKSTEP_V14 (1: use LD, ST and CRC
presets; 0: not; default: probe the RTL for LD).
"""

import collections
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge, Timer

from chameleon import asm, isa, model

CORE = os.environ.get('LOCKSTEP_TOP') == 'core'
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
LANE_STATUS_IN = ('status', 'tx_room', 'rx_count', 'rx_data', 'crc',
                  'crc_emit_ready')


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


def lane_registers(lane):
    """The lane's register outputs as the model has them (lane.py)."""
    return {'status': lane.status(), 'tx_room': lane.tx_room,
            'rx_count': lane.rx_count, 'rx_data': lane.rx_data,
            'crc': lane.crc_read(), 'crc_emit_ready': lane.crc_emit_ready()}


def is_core(dut):
    return hasattr(dut, 'lane_tx_p')


class Harness:
    def __init__(self, dut, label):
        self.dut = dut
        self.label = label
        self.core = is_core(dut)
        self.slots = True                  # compare the slot_* outputs
        self.m = model.Model()
        self.lane_rx = [(0, 0), (0, 0)]   # current lane line inputs
        self.rx_log = []
        self.pads = []              # pad values per clock, per engine
        self.log = collections.deque(
            maxlen=int(os.environ.get('LOCKSTEP_TRACE_LOG', '8')))
        self.pins_seen = [[] for _ in range(4)]
        self.ops = collections.Counter()   # opcodes issued (coverage)
        self.lane_cov = collections.Counter()   # lane events (coverage)
        self.compared = 0                  # clocks compared

    # ---------------------------------------------------------------- setup
    async def reset(self):
        d = self.dut
        await RisingEdge(d.clock)   # leave any ReadOnly phase first
        await Timer(1, unit='ns')
        d.clear.value = 1
        for name in PULSES + ('fifo_clear', 'sticky_clear'):
            getattr(d, name).value = 0
        d.host_flag_set.value = 0
        d.host_flag_clr.value = 0
        for l in range(2):
            for name in LANE_STATUS_IN:
                getattr(d, 'lane%d_%s' % (l, name)).value = 0
        if self.core:
            d.lcfg_we.value = 0
            d.lane_rx_p.value = 0
            d.lane_rx_n.value = 0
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
        """Write the four config words; the model decodes them itself."""
        for addr, w in enumerate(cfg_words(cfg)):
            await self.cycle(cfg=(e, addr, w))

    async def lane_configure(self, lane, words):
        """Lane config writes {addr: word} (core only: the engine block has
        no lane config port, so only the model takes them there)."""
        for addr in sorted(words):
            await self.cycle(lcfg=(lane, addr, words[addr]))

    # ---------------------------------------------------------------- clock
    def fail(self, signal, engine, rtl, exp):
        lines = ['lockstep mismatch [%s] at clock %d, engine %s, %s: '
                 'RTL %s, model %s' % (self.label, self.m.cycle, engine,
                                        signal, rtl, exp),
                 'last trace entries (clock: RTL tick issue retire engine pc'
                 ' | model):']
        for entry in self.log:
            lines.append('  %d: %s | %s' % entry)
        for e, eng in enumerate(self.m.engines):
            lines.append('  model engine %d: pc %d %s | x %x y %x status %s '
                         'tx %d rx %d' % (
                             e, eng.pc, isa.disasm(self.m.mem[eng.pc]),
                             eng.x, eng.y, eng.status, len(eng.tx),
                             len(eng.rx)))
        for k, lane in enumerate(self.m.lanes):
            lines.append('  model lane %d: mode %04x ldiv %x idle_bits %d '
                         'idle_cnt %d acc %x prev_d %d q %d armed %d '
                         'synced %d rx %d line %d' % (
                             k, lane.mode, lane.ldiv, lane.idle_bits,
                             lane.idle_cnt, lane.dp_acc, lane.prev_d,
                             len(lane.txq), lane.armed, lane.synced,
                             lane.rx_count, lane.line))
            lines.append('    tx: stuff_n %d kind %d run %s/%d stuff_due %s '
                         'crc_out %s emit %s preset %d queue head %s' % (
                             lane.stuff_n, lane.stuff_kind, lane.run_val,
                             lane.run_cnt, lane.stuff_due, lane.crc_out,
                             lane.emit_pending, lane.tx_preset,
                             lane.txq[:6]))
        lines.append('  lane commands this clock: %s' % self.m.last_lane_cmds)
        lines.append('  lane inputs, last clocks (clock, (p, n), DPLL acc/idle '
                     'count before the clock, RX line p n (loop: TX)):')
        for entry in self.rx_log[-int(os.environ.get('LOCKSTEP_RX_LOG',
                                                      '12')):]:
            lines.append('    %d: %s %s %s' % entry)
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
                    pads=None, debug=False, cfg_read=None, hflags=None,
                    lcfg=None, lane_rx=None, sticky_clear=0, fifo_clear=0):
        """One clock. cmds: {engine: 'start'|'stop'|'resume'}; cfg:
        (engine, addr, word); pm: (addr, word); push: (engine, word);
        pop: engine; pads: 4 pad values; cfg_read: (engine, addr) to compare
        cfg_rdata on; hflags: (set mask, clear mask); lcfg: (lane, addr,
        word); lane_rx: [(p, n), (p, n)]; sticky_clear, fifo_clear: engine
        masks, for engines that are not running (the model has no such port,
        so the harness clears its state at the end of the clock).
        Returns pm_ack."""
        d, m = self.dut, self.m
        c = m.cycle
        exp, exp_flags = self.expected_registered()
        # Lane line inputs first: SE0 status follows them in this clock
        # (V-34).
        if lane_rx is not None:
            self.lane_rx = [tuple(v) for v in lane_rx]
        m.lane_in = list(self.lane_rx)
        for l, lane in enumerate(m.lanes):
            lane.present(*m.lane_in[l])
        self.rx_log.append((c, m.lane_in, [
            '%x/%d raw %d%d room %d' % ((l.dp_acc, l.idle_cnt) + l.raw
                                          + (l.tx_room,))
            for l in m.lanes],
            (m.last_lane_cmds if m.cycle else []) + (
                [('host', cmds, cfg, hflags)] if cmds or cfg or hflags
                else [])))
        exp_lanes = [lane_registers(l) for l in m.lanes]
        exp_lines = [(l.tx_p, l.tx_n, l.tx_oe) for l in m.lanes]
        for name in PULSES:
            getattr(d, name).value = 0
        d.host_flag_set.value = 0
        d.host_flag_clr.value = 0
        d.sticky_clear.value = sticky_clear
        d.fifo_clear.value = fifo_clear
        d.dbg_reg.value = (c >> 2) & 7
        if self.core:
            d.lcfg_we.value = 0
        else:
            # The block sees the model's lane registers (after clock c - 1).
            for l in range(2):
                for name in LANE_STATUS_IN:
                    getattr(d, 'lane%d_%s' % (l, name)).value = \
                        exp_lanes[l][name]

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
            m.cfg_write(e, addr, w)
        elif cfg_read:
            d.cfg_engine.value = cfg_read[0]
            d.cfg_addr.value = cfg_read[1]
        if hflags:
            d.host_flag_set.value = hflags[0]
            d.host_flag_clr.value = hflags[1]
            m.host_flag_write(hflags[0], hflags[1])
        if lcfg:
            l, addr, w = lcfg
            m.lane_cfg(l, addr, w)
            if self.core:
                d.lcfg_lane.value = l
                d.lcfg_addr.value = addr
                d.lcfg_data.value = w
                d.lcfg_we.value = 1
        if self.core:
            d.lane_rx_p.value = self.lane_rx[0][0] | self.lane_rx[1][0] << 1
            d.lane_rx_n.value = self.lane_rx[0][1] | self.lane_rx[1][1] << 1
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
        if not cfg:
            ce, ca = rd(d.cfg_engine), rd(d.cfg_addr)
            self.check('cfg_rdata %d' % ca, ce, rd(d.cfg_rdata),
                       m.cfg_read_word(ce, ca))
            if self.slots:
                self.check('slot_cfg %d' % ca, c & 3, rd(d.slot_cfg),
                           m.cfg_read_word(c & 3, ca))
        # The slot views show the engine that owns this clock's slot
        # (architecture.md 3.1).
        reg = rd(d.dbg_reg)
        if self.slots:
            self.check('slot_dbg %d' % reg, c & 3, rd(d.slot_dbg),
                       m.engines[c & 3].debug_read(reg))
        if self.slots and exp[c & 3]['rx_data'] is not None:
            self.check('slot_rx', c & 3, rd(d.slot_rx),
                       exp[c & 3]['rx_data'])
        if self.core:
            self.compare_lanes(exp_lanes, exp_lines)
        if pop is not None and popped is not None:
            self.check('rx_data (popped)', pop,
                       rd(getattr(d, 'rx_data%d' % pop)), popped)
        ack = rd(d.pm_ack) if pm else 0
        if pm:
            # The port is free unless the engine whose fetch clock this is
            # runs (architecture.md, host program memory access).
            free = m.engines[(c + 2) & 3].status != model.RUNNING
            self.check('pm_ack', None, ack, int(free))
            if free:
                m.mem[pm[0]] = pm[1]

        # Combinational trace: what happens in clock c.
        m.step()
        for e in range(4):
            if sticky_clear >> e & 1:
                m.engines[e].irq = m.engines[e].rx_overflow = 0
            if fifo_clear >> e & 1:
                m.engines[e].tx.clear()
                m.engines[e].rx.clear()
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
        self.compare_lane_commands()
        self.count_lane_events()

        await RisingEdge(d.clock)
        await Timer(1, unit='ns')
        return ack

    def compare_lanes(self, exp_lanes, exp_lines):
        """Core only: lane registers and line outputs after clock c - 1."""
        d = self.dut
        for l in range(2):
            x = exp_lanes[l]
            for name in LANE_STATUS_IN:
                v = rd(getattr(d, 'ls%d_%s' % (l, name)))
                want = x[name]
                if name == 'rx_data':
                    # Bits above the count are not defined (V-30).
                    mask = (1 << x['rx_count']) - 1
                    v &= mask
                    want &= mask
                self.check('lane %s' % name, l, v, want)
            p, n, oe = exp_lines[l]
            self.check('lane_tx_p', l, (rd(d.lane_tx_p) >> l) & 1, p)
            self.check('lane_tx_n', l, (rd(d.lane_tx_n) >> l) & 1, n)
            self.check('lane_tx_oe', l, (rd(d.lane_tx_oe) >> l) & 1, oe)

    def count_lane_events(self):
        cov = self.lane_cov
        for l, cmd in self.m.last_lane_cmds:
            cov['cmd ' + cmd[0]] += 1
        for lane in self.m.lanes:
            st = lane.status()
            cov['tx symbol clocks'] += lane.tx_oe
            cov['rx bits held'] += lane.rx_count > 0
            for bit, name in ((3, 'SYNC'), (4, 'SE0'), (6, 'STUFF_ERR'),
                              (7, 'CRC_OK')):
                cov[name + ' clocks'] += (st >> bit) & 1
            cov['stuff bits'] += lane.stuff_due is not None
            cov['crc bits'] += len(lane.crc_out) > 0
            cov['codec %d' % lane.codec()] += lane.m(0)

    def compare_lane_commands(self):
        """The lane command outputs of clock c against the model's."""
        d = self.dut
        cmds = self.m.last_lane_cmds   # [(lane, cmd tuple)] of clock c
        want = {'lc_tx_push': 0, 'lc_rx_take': 0, 'lc_mode_we': 0,
                'lc_crc_reset': 0, 'lc_crc_emit': 0, 'lc_line_we': 0,
                'lc_rx_arm': 0}
        extra = {}
        lane = None
        for l, cmd in cmds:
            lane = l
            k = cmd[0]
            if k == 'push':
                want['lc_tx_push'] = 1
                extra['lc_tx_n'] = cmd[2]
                extra['lc_tx_data'] = cmd[1] & ((1 << cmd[2]) - 1)
            elif k == 'take':
                want['lc_rx_take'] = 1
                extra['lc_rx_n'] = cmd[1]
            elif k == 'mode':
                want['lc_mode_we'] = 1
                extra['lc_mode'] = cmd[1]
            elif k == 'crc_reset':
                width = len(d.lc_crc_reset)
                want['lc_crc_reset'] = cmd[1] & ((1 << width) - 1)
            elif k == 'emit':
                want['lc_crc_emit'] = 1
            elif k == 'line':
                want['lc_line_we'] = 1
                extra['lc_line'] = cmd[1]
            elif k == 'arm':
                want['lc_rx_arm'] = 1
        for name, v in want.items():
            self.check(name, self.m.cycle - 1 & 3, rd(getattr(d, name)), v)
        for name, v in extra.items():
            got = rd(getattr(d, name))
            if name == 'lc_tx_data':
                got &= (1 << extra['lc_tx_n']) - 1
            self.check(name, self.m.cycle - 1 & 3, got, v)
        if lane is not None:
            self.check('lc_lane', self.m.cycle - 1 & 3, rd(d.lc_lane), lane)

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

    async def compare_memory(self):
        """The testbench SRAM against the model's program memory."""
        for a in range(1024):
            rtl = int(self.dut.mem[a].value)
            if rtl != self.m.mem[a]:
                self.fail('program memory %d' % a, None, '0x%x' % rtl,
                          '0x%x' % self.m.mem[a])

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

@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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


@cocotb.test(skip=CORE)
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

OPS = (['nop', 'jmp', 'jmp', 'call', 'ret', 'wait', 'set', 'set', 'out',
        'out', 'in', 'in', 'mov', 'pull', 'push', 'lane', 'lane', 'evt',
        'halt'] + list(isa.ALU_OPS))
V14_OPS = ['ld', 'ld', 'st', 'st']
DATA_BASE = 896          # LD and ST data words live in 896 to 1023


def lane_mode(rng):
    """A MODE word: mostly running paths, any codec and option."""
    m = rng.choice([1, 2, 3, 3, 3]) | rng.randrange(4) << 5
    for bit, p in ((2, .5), (3, .5), (4, .4), (7, .3), (8, .4), (9, .4),
                   (10, .15), (11, .15)):
        if rng.random() < p:
            m |= 1 << bit
    return m


LANE_OPS = ['lane', 'lane', 'lane', 'out', 'out', 'in', 'in', 'wait', 'jmp']


def random_word(rng, base, size, side_count, v14=False, lane_heavy=False,
                name=None):
    """One random instruction. lane_heavy: half the words are lane
    operations, OUT and IN on the lane, and WAIT or JMP on lane status.
    name: force the opcode, other fields random."""
    lane_word = lane_heavy and rng.random() < 0.5 and name is None
    if name is None:
        name = rng.choice(LANE_OPS if lane_word else
                          OPS + (V14_OPS if v14 else []))
    target = base + rng.randrange(size)
    f = {}
    if name in ('jmp', 'call', 'ret'):
        cond = rng.randrange(len(isa.CONDS))
        f = {'cond': cond, 'idx': rng.randrange(8)
             if cond in isa.COND_USES_IDX else 0}
        if name != 'ret':
            f['addr'] = target
    elif name == 'wait':
        src = rng.randrange(len(isa.WAIT_SRCS))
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
        f = {'dst': rng.randrange(8), 'n': rng.randrange(32)}
        if f['dst'] == 6:
            f['dst'] = rng.choice([0, 1, 2, 3, 5])  # keep PC inside programs
        if f['dst'] == 5 and rng.random() < 0.7:
            f['n'] = rng.randrange(1, 12)
    elif name == 'in':
        f = {'src': rng.randrange(8), 'n': rng.randrange(32)}
        if f['src'] == 4 and rng.random() < 0.7:
            f['n'] = rng.randrange(1, 12)
    elif name == 'mov':
        dst = rng.randrange(len(isa.MOV_DSTS))
        if dst == 6:
            dst = 2
        f = {'dst': dst, 'src': rng.randrange(len(isa.MOV_SRCS)),
             'op': rng.randrange(3)}
    elif name in ('pull', 'push'):
        f = {'block': rng.randrange(2)}
    elif name == 'lane':
        sub = rng.choice([0, 0, 1, 2, 3, 4, 5])
        arg = {0: rng.randrange(2), 1: lane_mode(rng),
               2: rng.randrange(8 if v14 else 4), 3: 0,
               4: rng.choice([0, 0, 1, 2, 3]), 5: 0}[sub]
        f = {'sub': sub, 'arg': arg}
    elif name == 'evt':
        f = {'action': rng.randrange(3), 'mask': rng.randrange(256)}
    elif name in ('ld', 'st'):
        reg = rng.randrange(6 if name == 'ld' else 7)
        if name == 'ld' and reg == 5 and rng.random() < 0.8:
            reg = rng.randrange(5)          # ld pc: rare, it leaves the program
        b = rng.randrange(3)
        off = DATA_BASE + rng.randrange(128)
        if b and rng.random() < 0.5:
            off = rng.randrange(1024)
        f = {'reg': reg, 'base': b, 'inc': rng.randrange(2) if b else 0,
             'off': off}
        if name == 'st' and b == 0 and off < DATA_BASE:
            f['off'] = DATA_BASE + off % 128
    elif name in isa.ALU_OPS:
        kind = rng.randrange(2)
        f = {'dst': rng.randrange(2), 'src_kind': kind,
             'imm': rng.randrange(2) if kind else rng.choice(
                 [rng.randrange(0x10000), rng.randrange(20)])}
    if lane_word:
        if name == 'out':
            f = {'dst': 5, 'n': rng.randrange(1, 17)}
        elif name == 'in':
            f = {'src': rng.choice([4, 4, 5]), 'n': rng.randrange(1, 17)}
        elif name == 'wait':
            f.update(src=4, arg=rng.randrange(8))
        elif name == 'jmp':
            f.update(cond=rng.choice([18, 19]), idx=rng.randrange(8))
    delay = rng.choice([0, 0, 0, 1, 2, 3, rng.randrange(32)])
    ss_en = int(side_count > 0 and rng.random() < 0.4)
    ss = rng.randrange(1 << side_count) if ss_en else 0
    return isa.encode(name, f, delay=delay, ss_en=ss_en, ss=ss)


def left_aligned(rng, w):
    return (rng.randrange(1 << w) << (32 - w)) & 0xFFFFFFFF


def random_lane_config(rng, v14=False):
    """Lane config words {addr: word}, CRC values left-aligned to their
    width (architecture.md 4.5)."""
    words = {0: rng.choice([0x200, 0x200, 0x280, 0x300, 0x400, 0x5C0,
                            0x800, 0x100])}
    for base, ctrl in ((1, 5), (8, 12)):
        if base == 8 and not v14:
            break
        w = rng.choice([5, 8, 15, 16, 16, 32])
        for k in range(4):
            words[base + k] = left_aligned(rng, w)
        words[ctrl] = (w & 31) | rng.randrange(2) << 5
    words[5] |= (rng.choice([0, 0, 1, 3, 5, 6, 7]) << 8
                 | rng.randrange(4) << 12 | rng.randrange(13) << 16)
    n = rng.randrange(1, 9)
    words[6] = ((1 << n) - 1) << 16 | rng.randrange(1 << n)
    return words


def random_scenario(rng, v14=False):
    progs = []
    for e in range(4):
        base = e * 200 + rng.randrange(16)
        size = rng.randrange(3, 14)
        side_count = rng.randrange(4)
        heavy = rng.random() < 0.5
        words = [random_word(rng, base, size, side_count, v14, heavy)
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


def cover_opcodes(scen, missing, rng, v14):
    """Coverage is enforced, not left to chance: in the last quarter of the
    scenarios, each opcode not yet issued becomes one of the first words of
    an engine's program, where it issues before any jump can skip it.
    Opcodes that can stop or leave the straight line go last."""
    late = ('halt', 'jmp', 'call', 'ret', 'wait', 'pull', 'push', 'in', 'out',
            'ld', 'st')
    missing = sorted(missing, key=lambda n: (n in late, n))
    for i, name in enumerate(missing):
        base, words, cfg = scen[i % 4]
        slot = i // 4
        if slot >= len(words):
            continue
        w = random_word(rng, base, len(words), cfg.side_count, v14,
                        name=name)
        w &= ~(isa.MAX_DELAY << isa.DELAY_LO)
        words[slot] = w


async def probe_v14(dut):
    """True when the RTL runs LD (opcode 13) instead of halting ILLEGAL."""
    env = os.environ.get('LOCKSTEP_V14', 'auto')
    if env in ('0', '1'):
        return env == '1'
    h = Harness(dut, 'v1.4 probe')
    await h.reset()
    d = dut
    words = asm.assemble_one('.program p\nld x, [2]\nhalt\n.word 5\n').words
    for i, w in enumerate(words):
        d.pm_addr.value, d.pm_data.value, d.pm_we.value = i, w, 1
        await RisingEdge(d.clock)
    d.pm_we.value = 0
    d.start.value = 1
    await RisingEdge(d.clock)
    d.start.value = 0
    for _ in range(40):
        await RisingEdge(d.clock)
    await ReadOnly()
    state = rd(d.state0)
    await RisingEdge(d.clock)
    dut._log.info('v1.4 probe: engine 0 state %d (%s)', state,
                  'LD runs' if state == 2 else 'v1.3 RTL')
    return state == 2


@cocotb.test()
async def lockstep_random(dut):
    """Constrained-random programs, config, pins, lanes and host traffic."""
    seed = int(os.environ.get('LOCKSTEP_SEED', '1'))
    n_progs = int(os.environ.get('LOCKSTEP_PROGRAMS', '20'))
    clocks = int(os.environ.get('LOCKSTEP_CLOCKS', '2000'))
    start_clock(dut)
    v14 = await probe_v14(dut)
    dut._log.info('lockstep random: seed %d, %d scenarios x %d clocks, '
                  'v1.4 %s, top %s', seed, n_progs, clocks, v14,
                  'core' if is_core(dut) else 'block')
    total_ops = collections.Counter()
    total_lane = collections.Counter()
    final_states = collections.Counter()
    for k in range(n_progs):
        rng = random.Random(seed * 1000003 + k)
        h = Harness(dut, 'random seed %d scenario %d' % (seed, k))
        await h.reset()
        scen = random_scenario(rng, v14)
        want = set(isa.OPCODES) - (set() if v14 else {'ld', 'st'})
        missing = sorted(want - set(total_ops))
        if missing and 4 * k >= 3 * n_progs:
            cover_opcodes(scen, missing, random.Random(seed * 7 + k), v14)
        for base, words, _ in scen:
            await h.load(words, base)
        if v14:
            await h.load([rng.randrange(1 << 32) for _ in range(128)],
                         DATA_BASE)
        for l in range(2):
            await h.lane_configure(l, random_lane_config(rng, v14))
        for e, (_, _, cfg) in enumerate(scen):
            await h.configure(e, cfg)
        await h.cycle(cmds={0: 'start', 1: 'start', 2: 'start', 3: 'start'})
        hold = [0, 0]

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
            if rng.random() < 0.01:
                kw['hflags'] = (rng.randrange(256) & rng.randrange(256),
                                rng.randrange(256) & rng.randrange(256))
            if rng.random() < 0.002:
                # Mid-run config writes: DIV or the shift and pin word.
                e = rng.randrange(4)
                c = scen[e][2]
                kw['cfg'] = rng.choice([
                    (e, 2, rng.choice([0x100, 0x180, 0x300])),
                    (e, 3, cfg_words(c)[3] ^ (1 << rng.randrange(24)))])
            kw.setdefault('cfg_read', (rng.randrange(4), rng.randrange(4)))
            # Lane line inputs: levels held for 2 to 12 clocks.
            rx = list(hh.lane_rx)
            for l in range(2):
                if hold[l] == 0:
                    v = rng.randrange(4)
                    rx[l] = (v & 1, v >> 1)
                    hold[l] = rng.randrange(2, 13)
                hold[l] -= 1
            kw['lane_rx'] = rx
            return kw
        try:
            await h.run(clocks, traffic)
        except Mismatch as exc:
            raise Mismatch('%s\n(reproduce: LOCKSTEP_SEED=%d, scenario %d)'
                           % (exc, seed, k))
        total_ops.update(h.ops)
        total_lane.update(h.lane_cov)
        for lane in h.m.lanes:
            total_lane.update(lane.stats)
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
    dut._log.info('lane coverage: %s', dict(sorted(total_lane.items())))
    want = set(isa.OPCODES) - (set() if v14 else {'ld', 'st'})
    missing = want - set(total_ops)
    if n_progs * clocks >= 40000:
        # The default run must reach every opcode; shorter runs only warn.
        assert not missing, 'opcodes never issued: %s' % sorted(missing)
    elif missing:
        dut._log.warning('opcodes never issued: %s', sorted(missing))


# Harness self-check -----------------------------------------------------------

async def _expect_mismatch(dut, label, sabotage, signal, slots=True):
    """Run uart_tx with a deliberately broken model; a mismatch on `signal`
    must be reported, or the harness is not really comparing. slots=False
    leaves the slot_* outputs out, so that another port has to catch it."""
    h = Harness(dut, 'self-check: ' + label)
    h.slots = slots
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


@cocotb.test(skip=CORE)
async def lockstep_self_check(dut):
    """Broken models must be caught: pins, trace and debug comparisons."""
    start_clock(dut)

    def no_side_set(m):
        m.engines[0]._side_set = lambda d: None

    def x_off_by_one(m):
        eng = m.engines[0]
        real = eng.debug_read
        eng.debug_read = lambda reg: real(reg) + (reg == 1)

    def engine_1_config(m):
        real = m.cfg_read_word
        m.cfg_read_word = lambda e, addr: real(e, addr) ^ (e == 1)

    def late_retire(m):
        real = m.step

        def step():
            real()
            if m.trace['retire'] and m.cycle > 40:
                m.trace['retire'] = 0
        m.step = step

    await _expect_mismatch(dut, 'no side-set', no_side_set, 'pins_out')
    await _expect_mismatch(dut, 'debug X', x_off_by_one, 'debug register 1',
                           slots=False)
    await _expect_mismatch(dut, 'slot debug X', x_off_by_one, 'slot_dbg 1')
    await _expect_mismatch(dut, 'slot config', engine_1_config, 'slot_cfg')
    await _expect_mismatch(dut, 'trace retire', late_retire, 'trace_retire')


# Lanes -------------------------------------------------------------------------

def ld_st_source(e):
    """ISA v1.4 LD and ST (isa.md 4.7) for engine e: every register and
    address mode, a jump table, and self-modifying code. Data lives at
    896 + 32 e, so the four engines share the port but not the data."""
    data = DATA_BASE + 32 * e
    patch_word = asm.assemble_one(
        '.program q\n    set y, 0x%x\n' % (0x700 + e)).words[0]
    return '\n'.join([
        '.program ld_st_%d' % e,
        '    set x, 3',
        '    set y, 0',
        'loop:',
        '    ld osr, [y++ + table]',       # indexed with increment
        '    st osr, [x + %d]' % (data + 8),
        '    ld xy, [y + table]',
        '    st xy, [%d]' % (data + 1),      # absolute
        '    st cycles, [y++ + %d]' % (data + 16),
        '    st pins, [%d]' % (data + 2),
        '    ld isr, [%d]' % (data + 2),
        '    push noblock',
        '    st isr, [x++ + %d]' % (data + 24),
        '    mov osr, ~null',
        '    st osr, [%d] [3]' % (data + 3),
        '    ld x, [x++ + %d]' % (data + 3),   # loaded value wins over inc
        '    set x, 1',
        '    ld pc, [x + jumps]',
        '    halt',
        'a: halt',
        'b: ld isr, [newword]',
        '    st isr, [patch]',              # the next instruction
        'patch: set y, 1',
        '    st y, [%d]' % (data + 4),
        '    st x, [%d]' % (data + 5),
        '    ld y, [0x3FF]',
        '    st y, [%d]' % (data + 6),
        '    halt',
        'jumps: .word a',
        '    .word b',
        'newword: .word 0x%08x' % patch_word,
        'table: .word 0x12345678',
        '    .word 0x9abcdef0',
        '    .word -1',
        '    .word table',
        ''])


@cocotb.test()
async def lockstep_ld_st(dut):
    """LD and ST on all four engines at once, with host stop and resume
    between the issue and completion ticks; then all program memory."""
    start_clock(dut)
    h = Harness(dut, 'ld_st')
    await h.reset()
    divs = [0x100, 0x180, 0x200, 0x2C0]
    for e in range(4):
        (p,) = asm.assemble(ld_st_source(e), 200 * e)
        await h.load(p.words, p.base)
        cfg = model.EngineConfig()
        cfg.apply_program(p)
        cfg.div = divs[e]
        cfg.in_base = e
        await h.configure(e, cfg)
    await h.load([0x0BAD0000 | i for i in range(4)], 1020)
    await h.cycle(cmds={0: 'start', 1: 'start', 2: 'start', 3: 'start'})
    rng = random.Random(14)

    def traffic(hh, i):
        kw = {'pads': [rng.randrange(256) for _ in range(4)]}
        if i % 37 == 5:
            e = rng.randrange(4)
            kw['cmds'] = {e: 'stop'}
        elif i % 37 == 9:
            kw['cmds'] = {rng.randrange(4): 'resume'}
        if i % 3 == 0:
            kw['pop'] = rng.randrange(4)
        return kw
    await h.run(1500, traffic)
    for e in range(4):
        await h.cycle(cmds={e: 'resume'})
    await h.run(400)
    states = [h.m.engines[e].status for e in range(4)]
    assert states == [model.HALTED] * 4, states
    await h.compare_memory()
    dut._log.info('lockstep ld_st: %d clocks clean, memory equal',
                  h.m.cycle)


@cocotb.test()
async def lockstep_st_over_stalled(dut):
    '''V-44: engine 1 stalls on WAIT; engine 0 writes an ST, a SET and an
    LD over it in turn. The stalled word is re-fetched, so the new word
    runs at engine 1's next tick.'''
    start_clock(dut)
    for new in ('st cycles, [1000]', 'set y, 0x77', 'ld y, [1001]',
                'wait 1 flag 1'):
        neww = asm.assemble_one('.program q\n    %s\n' % new).words[0]
        p0 = asm.assemble_one('''.program p0
    set x, 20
w: jmp x--, w
    ld isr, [word]
    st isr, [100]
    set x, 20
w2: jmp x--, w2
    evt sig 0x03
    halt
word: .word 0x%08x
''' % neww, 0)
        p1 = asm.assemble_one('.program p1\n    wait 1 flag 0 consume\n'
                              '    set x, 0x55\n    halt\n', 100)
        h = Harness(dut, 'st over stalled: %s' % new)
        await h.reset()
        await h.load(p0.words, 0)
        await h.load(p1.words, 100)
        await h.load([0x1234], 1001)
        for e, p in ((0, p0), (1, p1)):
            cfg = model.EngineConfig()
            cfg.apply_program(p)
            await h.configure(e, cfg)
        await h.cycle(cmds={0: 'start', 1: 'start'})
        await h.run(400)
        await h.compare_memory()
        dut._log.info('st over stalled (%s): engine 1 %s, y 0x%x', new,
                      h.m.engines[1].status, h.m.engines[1].y)


@cocotb.test()
async def lockstep_write_over_ld(dut):
    '''V-44: the host stops engine 0 between the ticks of an LD, writes a
    SET over the LD's own address, then resumes. The completion tick
    keeps the LD; the new word runs when the program comes back to it.'''
    start_clock(dut)
    p0 = asm.assemble_one('''.program p0
    set x, 1
top: ld y, [1001]
    in y, 32
    push block
    jmp x--, top
    halt
''', 0)
    neww = asm.assemble_one('.program q\n    set y, 0x17\n').words[0]
    h = Harness(dut, 'write over ld')
    await h.reset()
    await h.load(p0.words, 0)
    await h.load([0x1234], 1001)
    cfg = model.EngineConfig()
    cfg.apply_program(p0)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'})
    e0 = h.m.engines[0]
    for _ in range(200):
        if e0.mem_busy:
            break
        await h.cycle()
    assert e0.mem_busy, 'the LD never issued'
    await h.cycle(cmds={0: 'stop'})
    await h.run(12)
    await h.load([neww], 1)
    await h.run(12)
    await h.cycle(cmds={0: 'resume'})
    await h.run(200, traffic=lambda h, i: {'pop': 0} if i % 9 == 8 else {})
    await h.compare_memory()
    assert e0.status == model.HALTED and e0.y == 0x17, (e0.status, e0.y)
    dut._log.info('write over ld: clean, engine 0 y 0x%x', e0.y)


@cocotb.test()
async def lockstep_wait_flag_consume(dut):
    '''`wait 0 flag k consume` sets F[k] only, for each k with all flags 0
    (isa.md WAIT; kills mutants 8 and 29). Engine k % 4 runs it, so every
    engine's write path is used; the flags are compared every clock.'''
    start_clock(dut)
    h = Harness(dut, 'wait flag consume')
    await h.reset()
    for k in range(8):
        e = k % 4
        p = asm.assemble_one('.program w\n    wait 0 flag %d consume\n'
                             '    halt\n' % k, 64 * e)
        await h.cycle(hflags=(0, 0xFF))
        await h.load(p.words, 64 * e)
        cfg = model.EngineConfig()
        cfg.apply_program(p)
        await h.configure(e, cfg)
        await h.cycle(cmds={e: 'start'})
        await h.run(24)
        assert h.m.flags == 1 << k, (k, h.m.flags)
        assert h.m.engines[e].status == model.HALTED
    dut._log.info('wait flag consume: clean for k = 0 to 7')


@cocotb.test()
async def lockstep_consume_at_timeout(dut):
    '''A timed `wait flag consume` that times out, with a host write to the
    flag in each clock around it (V-54): a set wins over a clear.'''
    start_clock(dut)
    h = Harness(dut, 'consume at a timeout')
    await h.reset()
    seen = set()
    for pol in (0, 1):
        p = asm.assemble_one('.program w\n    set x, 2\n    mov tmo, x\n'
                             '    wait %d flag 0 consume timeout\n    halt\n' % pol)
        await h.load(p.words, p.base)
        cfg = model.EngineConfig()
        cfg.apply_program(p)
        await h.configure(0, cfg)
        for at in range(32):
            await h.cycle(hflags=(0, 1) if pol else (1, 0))
            await h.cycle(cmds={0: 'start'})
            for i in range(40):
                write = (1, 0) if pol else (0, 1)
                await h.cycle(hflags=write if i == at else None)
            seen.add((pol, h.m.engines[0].t, h.m.flags & 1))
    assert {(0, 1, 0), (0, 1, 1), (0, 0, 1)} <= seen, seen
    dut._log.info('consume at a timeout: 64 cases clean')


@cocotb.test()
async def lockstep_nested_call(dut):
    '''Two nested CALLs with different return addresses, then two RETs:
    each RET returns after its own CALL (kills mutant 34). Every engine
    runs it from its own base, with delays to vary the slot timing.'''
    start_clock(dut)
    h = Harness(dut, 'nested call')
    await h.reset()
    for e in range(4):
        p = asm.assemble_one('''.program n
    call outer
    set y, 1
    halt
outer: call inner [%d]
    set x, 2
    in x, 4
    ret
inner: set x, 5
    in x, 4
    ret
''' % e, 100 * e)
        await h.load(p.words, 100 * e)
        cfg = model.EngineConfig()
        cfg.apply_program(p)
        await h.configure(e, cfg)
    await h.cycle(cmds={0: 'start', 1: 'start', 2: 'start', 3: 'start'})
    await h.run(120)
    for e in range(4):
        eng = h.m.engines[e]
        assert eng.status == model.HALTED and eng.y == 1 and eng.x == 2, e
    dut._log.info('nested call: clean on all engines')


PRESETS_LOOP = '''.program presets_loop
    lane sel 0
    lane mode 0x30f             ; tx, rx, crc tx and rx, sync, loop
next:
    lane rx arm
    set x, 0
    mov osr, x
    out lane, 1                 ; the sync bit, not in either CRC
    lane crc reset both preset b
    pull block
    out lane, 8
    lane crc emit
    set y, 12
w1: jmp y--, w1 [7]             ; the packet arrives (8 + 5 bits)
    in lane, 13
    in crc, 5
    mov x, lane
    in x, 8
    push block
    lane rx arm
    mov osr, x
    out lane, 1
    lane crc reset both         ; preset a: CRC16
    pull block
    out lane, 16
    lane crc emit
    set y, 20
w2: jmp y--, w2 [7]
    in lane, 32
    push block
    in crc, 16
    mov x, lane                 ; lane status: CRC_OK is bit 7
    in x, 8
    push block
    set x, 0
    jmp next
'''


@cocotb.test(skip=not CORE)
async def lockstep_lane_presets(dut):
    """CRC presets (isa.md 4.5): one lane in loop mode alternates a CRC5
    packet on preset B and a CRC16 packet on preset A."""
    start_clock(dut)
    h = Harness(dut, 'lane presets')
    await h.reset()
    (p,) = asm.assemble(PRESETS_LOOP)
    await h.load(p.words, p.base)
    left = lambda v, w: (v << (32 - w)) & 0xFFFFFFFF
    await h.lane_configure(0, {
        0: 0x200, 6: (3 << 16) | 2,
        1: left(0x8005, 16), 2: left(0xFFFF, 16), 3: left(0xFFFF, 16),
        4: 0x800D0000, 5: 16 | 1 << 5,
        8: left(0x05, 5), 9: left(0x1F, 5), 10: left(0x1F, 5),
        11: 0x60000000, 12: 5 | 1 << 5})
    cfg = model.EngineConfig()
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'})
    rng = random.Random(45)
    out = []

    def traffic(hh, i):
        kw = {}
        if i % 40 == 0:
            kw['push'] = (0, rng.randrange(1 << 16))
        if i % 7 == 3:
            kw['pop'] = 0
        return kw
    await h.run(3000, traffic)
    lane = h.m.lanes[0]
    assert lane.stats['data bits'] > 300, lane.stats
    dut._log.info('lockstep lane presets: %d clocks clean, %s', h.m.cycle,
                  dict(lane.stats))


LANE_TX_BASIC = '''.program lane_tx_basic
    lane sel 0
    lane mode 0x0001            ; tx_en, NRZ
    set x, 0xA5
    mov osr, x
    out lane, 8
    wait 1 lane 0               ; TX_IDLE
    lane line se0
    out null, 1
    set x, 3
    mov osr, x
    out lane, 2
    lane line normal
    wait 1 lane 0
    halt
'''


@cocotb.test()
async def lockstep_lane_tx_basic(dut):
    """One engine queues bits on lane 0; NRZ and a forced state."""
    start_clock(dut)
    h = Harness(dut, 'lane tx basic')
    await h.reset()
    await h.lane_configure(0, {0: 0x300})
    (p,) = asm.assemble(LANE_TX_BASIC)
    await h.load(p.words, p.base)
    cfg = model.EngineConfig()
    cfg.apply_program(p)
    await h.configure(0, cfg)
    await h.cycle(cmds={0: 'start'})
    await h.run(200)
    assert h.m.engines[0].status == model.HALTED


def read_program(path):
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, '..', '..', 'programs', path)) as f:
        return f.read()


async def lane_link(dut, label, source, cfgs, lane_words, tx_words, clocks,
                    seed):
    """Engine 0 sends on lane 0, engine 1 receives on lane 1. Lane 1's line
    inputs are lane 0's line outputs, delayed by 0 to 2 clocks, the delay
    changing now and then (jitter). Returns the words popped from engine 1's
    RX FIFO. Core only."""
    rng = random.Random(seed)
    start_clock(dut)
    h = Harness(dut, label)
    await h.reset()
    for lane, words in enumerate(lane_words):
        await h.lane_configure(lane, words)
    progs = asm.assemble(source)
    for e, p in enumerate(progs):
        await h.load(p.words, p.base)
        cfg = cfgs[e]
        cfg.apply_program(p)
        await h.configure(e, cfg)
    pending = list(tx_words)
    received = []
    line_hist = []
    st = {'delay': 0}

    def traffic(hh, i):
        l0 = hh.m.lanes[0]
        line_hist.append((l0.tx_p, l0.tx_n))
        if rng.random() < 0.02:
            st['delay'] = rng.randrange(3)
        k = max(0, len(line_hist) - 1 - st['delay'])
        kw = {'lane_rx': [(0, 0), line_hist[k]]}
        if pending and len(hh.m.engines[0].tx) < model.FIFO_DEPTH:
            kw['push'] = (0, pending.pop(0))
        if hh.m.engines[1].rx:
            received.append(hh.m.engines[1].rx[0])
            kw['pop'] = 1
        return kw

    # Idle line (J) before the engines start.
    h.lane_rx = [(0, 0), (1, 0)]
    await h.cycle(cmds={0: 'start', 1: 'start'})
    await h.run(clocks, traffic)
    h.dut._log.info('%s: %d words sent, %d received, lane stats %s', label,
                    len(tx_words), len(received),
                    dict(h.m.lanes[1].stats))
    return received


def crc16_usb(data):
    """CRC-16/USB of bytes, sent low byte first."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc ^ 0xFFFF


USB_LDIV = 0x2840         # 40.25 clocks per bit (40.0 on the chip)
USB_CRC = {1: 0x80050000, 2: 0xFFFF0000, 3: 0xFFFF0000, 4: 0x800D0000,
           5: 0x610}


@cocotb.test(skip=not CORE)
async def lockstep_lane_usb_link(dut):
    """USB low-speed packets from usb_ls_tx on lane 0 into usb_ls_rx on
    lane 1: NRZI, stuffing, CRC16, sync, SE0 and the DPLL under jitter."""
    rng = random.Random(7)
    source = (read_program('usb_ls/usb_ls_tx.cham') + '\n'
              + read_program('usb_ls/usb_ls_rx.cham'))
    tx_cfg = model.EngineConfig(out_right=1, autopull=1, pull_bits=32)
    rx_cfg = model.EngineConfig(in_right=0, autopush=1, push_bits=32)
    lane0 = {**USB_CRC, 0: USB_LDIV}
    lane1 = {**USB_CRC, 0: USB_LDIV, 6: (0xFF << 16) | 0x01}
    packets, words = [], []
    for n in (1, 3, 4, 7):
        data = [rng.choice([0xFF, 0x7F, rng.randrange(256)])
                for _ in range(n)]
        packets.append(data)
        words.append(0x80 | 0xC3 << 8 | (n - 1) << 16)
        for k in range(0, n, 4):
            w = 0
            for j, b in enumerate(data[k:k + 4]):
                w |= b << (8 * j)
            words.append(w)
    got = await lane_link(dut, 'lane usb link', source, [tx_cfg, rx_cfg],
                          [lane0, lane1], words, 15500, seed=3)
    # Decode engine 1's words: data words (PID first, MSB first), then a
    # status word per packet. The received bytes include the CRC16.
    i = 0
    for data in packets:
        count = len(data) + 3
        need = count // 4 + (1 if count % 4 else 0)
        body = got[i:i + need]
        status = got[i + need]
        i += need + 1
        bytes_ = []
        for k, w in enumerate(body):
            left = count - 4 * k
            nb = min(4, left)
            bytes_ += [(w >> (8 * (nb - 1 - j))) & 0xFF for j in range(nb)]
        crc = crc16_usb(data)
        assert bytes_ == [0xC3] + data + [crc & 0xFF, crc >> 8], (bytes_, data)
        assert status & 0xFF == count, ([hex(w) for w in got], i)
        assert (status >> 15) & 1, 'CRC_OK not set: %x' % status
        assert not (status >> 14) & 1, 'STUFF_ERR set: %x' % status
    assert i == len(got)



# usb_ls_packets: preset A is CRC-16/USB (as above), preset B CRC-5/USB.
USB_CRC5_B = {8: 0x2800_0000, 9: 0xF800_0000, 10: 0xF800_0000, 11: 0, 12: 5}


@cocotb.test(skip=not CORE)
async def lockstep_lane_usb_packets(dut):
    """usb_ls_packets on lane 0 picks CRC5 (preset B) for tokens, CRC16
    (preset A) for data and no CRC for a handshake; usb_ls_rx on lane 1
    receives them (it checks CRC16 only, so its CRC_OK is checked for the
    data packet alone)."""
    source = (read_program('usb_ls/usb_ls_packets.cham') + '\n'
              + read_program('usb_ls/usb_ls_rx.cham'))
    tx_cfg = model.EngineConfig(out_right=1, autopull=1, pull_bits=32)
    rx_cfg = model.EngineConfig(in_right=0, autopush=1, push_bits=32)
    lane0 = {**USB_CRC, **USB_CRC5_B, 0: USB_LDIV}
    lane1 = {**USB_CRC, 0: USB_LDIV, 6: (0xFF << 16) | 0x01}
    data = [0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x12, 0x00]
    words = [0x80 | 0x2D << 8 | 1 << 16 | 5 << 18,            # SETUP 5.0
             0x80 | 0xC3 << 8 | (len(data) - 1) << 18,         # DATA0
             0x01000680, 0x00120000,
             0x80 | 0xD2 << 8 | 2 << 16,                       # ACK
             0x80 | 0x69 << 8 | 1 << 16 | (5 | 1 << 7) << 18]  # IN 5.1
    got = await lane_link(dut, 'lane usb packets', source, [tx_cfg, rx_cfg],
                          [lane0, lane1], words, 16000, seed=5)
    # Received bytes per packet: PID, then the 2 token bytes (11 bits and
    # CRC5), the 8 data bytes and CRC16, or nothing for the ACK.
    crc = crc16_usb(data)
    expect = [None, [0xC3] + data + [crc & 0xFF, crc >> 8], [0xD2], None]
    counts = [3, 11, 1, 3]
    i = 0
    for want, count in zip(expect, counts):
        need = (count + 3) // 4
        body, status = got[i:i + need], got[i + need]
        i += need + 1
        assert status & 0xFF == count, ([hex(w) for w in got], i)
        if want is not None:
            bytes_ = []
            for k, w in enumerate(body):
                nb = min(4, count - 4 * k)
                bytes_ += [(w >> (8 * (nb - 1 - j))) & 0xFF for j in range(nb)]
            assert bytes_ == want, [hex(b) for b in bytes_]
        if count == 11:
            assert (status >> 15) & 1, 'CRC_OK not set: %x' % status
    assert i == len(got)

@cocotb.test(skip=not CORE)
async def lockstep_lane_uart_link(dut):
    """UART frames from lane_uart_tx on lane 0 into lane_uart_rx on lane 1
    at a fractional bit period, with jitter. The bit period leaves the
    engine time to re-arm within half a bit, as the program needs."""
    rng = random.Random(11)
    source = (read_program('lane_uart/lane_uart_tx.cham') + '\n'
              + read_program('lane_uart/lane_uart_rx.cham'))
    tx_cfg = model.EngineConfig(out_right=1, pull_bits=32)
    rx_cfg = model.EngineConfig(in_right=0, autopush=1, push_bits=8)
    ldiv = 0x1080
    data = [rng.randrange(256) for _ in range(12)] + [0x00, 0xFF, 0x55]
    words = [(1 << 9) | (b << 1) for b in data]
    got = await lane_link(dut, 'lane uart link', source, [tx_cfg, rx_cfg],
                          [{0: ldiv}, {0: ldiv, 6: (3 << 16) | 2}], words,
                          len(data) * 10 * 17 + 200, seed=5)
    assert [w & 0xFF for w in got] == data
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


# Directed tests for the core mutation survivors (docs/mutation-core.md) ------
# Expected values are the golden model's, plus asserts from docs/isa.md.

STICKY = """.program sticky
    pull noblock                ; nothing or a word: both FIFO pointers move
    mov isr, osr
    push noblock
    set x, %d
    mov isr, x
    push noblock
    mov isr, ~x
    push noblock                ; the third word is dropped: RX_OVERFLOW
    evt irq %d
    halt
"""


@cocotb.test()
async def lockstep_sticky_all_engines(dut):
    """IRQ, IRQ_CODE and RX_OVERFLOW of every engine: set by the program,
    cleared by sticky_clear and by start (isa.md R22), with both words of
    every FIFO used, and FIFO clear with one and with two words inside."""
    start_clock(dut)
    h = Harness(dut, 'sticky, all engines')
    await h.reset()
    for e in range(4):
        (p,) = asm.assemble(STICKY % (0x100 + e, 0xA1 + e), base=32 * e)
        await h.load(p.words, p.base)
        cfg = model.EngineConfig()
        cfg.apply_program(p)
        await h.configure(e, cfg)
    for rounds in range(3):
        for e in range(4):
            eng = h.m.engines[e]
            await h.cycle(push=(e, 0x5A0000 + 16 * rounds + e))
            await h.cycle(cmds={e: 'start'})
            await h.run(8)
            # Start cleared the bits of the last round.
            assert not eng.irq and not eng.rx_overflow and eng.irq_code == 0
            await h.run(50)
            assert eng.status == model.HALTED
            assert eng.irq and eng.irq_code == 0xA1 + e and eng.rx_overflow
            if rounds == 0:
                await h.cycle(sticky_clear=1 << e)
                await h.run(2)
                assert not eng.irq and not eng.rx_overflow
                # The code stays until the next start (R22).
                assert eng.irq_code == 0xA1 + e
            got = []
            for _ in range(2 - (rounds == 1)):
                got.append(eng.rx[0])
                await h.cycle(pop=e)
            assert got == [0x5A0000 + 16 * rounds + e, 0x100 + e][:len(got)]
            await h.cycle(push=(e, 1))
            await h.cycle(fifo_clear=1 << e)
            await h.run(2)
    dut._log.info('sticky, all engines: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_alu_table(dut):
    """Every ALU operation (isa.md 4.4) into X and into Y, with an immediate
    and each register as the source. Both registers go to the host after
    each one, so a write to the wrong register shows."""
    start_clock(dut)
    h = Harness(dut, 'alu table')
    await h.reset()
    pairs = [(0x8421, 0x0004), (0xFFFF, 0x0011), (0x1234, 0x1234)]
    for op in isa.ALU_OPS:
        words = {}
        for e, (a, b) in enumerate(pairs):
            src = ['.program alu%d' % e]
            for dst in 'xy':
                for rhs in ('x', 'y', '0x%x' % b):
                    src += ['    set x, 0x%x' % (a if dst == 'x' else b),
                            '    set y, 0x%x' % (b if dst == 'x' else a),
                            '    %s %s, %s' % (op, dst, rhs),
                            '    in x, 16', '    in y, 16', '    push block']
            (p,) = asm.assemble('\n'.join(src + ['    halt', '']), base=128 * e)
            words[e] = p
        for e, p in words.items():
            await h.load(p.words, p.base)
            cfg = model.EngineConfig()
            cfg.apply_program(p)
            await h.configure(e, cfg)
        await h.cycle(cmds={e: 'start' for e in words})

        def traffic(hh, i):
            return {'pop': i % 3} if hh.m.engines[i % 3].rx else {}
        await h.run(4 * 6 * 6 + 60, traffic)
        assert all(h.m.engines[e].status == model.HALTED for e in words), op
    dut._log.info('alu table: %d clocks clean', h.m.cycle)


@cocotb.test()
async def lockstep_wait_ticks(dut):
    """`wait ticks` passes X further ticks (isa.md 4.3). The trace port shows
    the tick each wait retires on."""
    start_clock(dut)
    h = Harness(dut, 'wait ticks')
    await h.reset()
    for e, div in enumerate((0x100, 0x180, 0x200, 0x100)):
        src = '.program wt\n' + ''.join(
            '    set x, %d\n    wait ticks\n    in x, 4\n' % n
            for n in (0, 1, 2, 3, 5 + e, 17)) + '    halt\n'
        (p,) = asm.assemble(src, base=32 * e)
        await h.load(p.words, p.base)
        cfg = model.EngineConfig(div=div)
        cfg.apply_program(p)
        await h.configure(e, cfg)
    await h.cycle(cmds={0: 'start', 1: 'start', 2: 'start', 3: 'start'})
    await h.run(450)
    for e in range(4):
        assert h.m.engines[e].status == model.HALTED, e
    dut._log.info('wait ticks: %d clocks clean', h.m.cycle)


LANE_SELF = """.program lane_self
    lane sel %(lane)d
    lane mode %(mode)#x         ; tx, rx, both CRCs, loop, codec and options
next:
    lane crc reset both
    lane rx arm
    pull block
    out lane, 32
    lane crc emit               ; preset A
    wait 1 lane 2               ; 8 bits received: take them in small pieces
    in lane, 3
    in lane, 2
    in lane, 1
    push noblock
    out lane, 0x7               ; after the emit: not in the CRC
    lane crc reset both preset b
    pull block
    out lane, 32
    lane crc emit               ; preset B
    in crc, 32
    push noblock
    wait 1 lane 0               ; TX_IDLE
    mov x, lane
    in x, 8
    push noblock
    lane line se0
    out null, 1
    lane line active
    mov osr, ~null
    out lane, 2
    lane line normal
    wait 1 lane 0
    jmp next
"""


@cocotb.test(skip=not CORE)
@cocotb.parametrize(codec=[0, 1, 2, 3], stuffed=[0, 1])
async def lockstep_lane_self(dut, codec, stuffed):
    """Both lanes at once, each sending to itself, on every line code, with
    and without stuffing: CRC emits on preset A and B with different widths
    and final XORs, runs long enough to stuff, idle and forced states, and
    partial takes from the RX buffer. Mutation testing found that lane 1
    never sent a CRC, a stuff bit or a Manchester bit in lockstep."""
    start_clock(dut)
    h = Harness(dut, 'lane self codec %d stuffed %d' % (codec, stuffed))
    await h.reset()
    left = lambda v, w: (v << (32 - w)) & 0xFFFFFFFF
    rng = random.Random(8 * codec + stuffed)
    for l in range(2):
        kind = (codec + l) % 4
        n = 3 + codec + l
        await h.lane_configure(l, {
            0: (0x480, 0x300)[l], 6: 0,
            1: left(0x8005, 16), 2: left(0xFFFF, 16), 3: left(0xFFFF, 16),
            4: 0x800D0000, 5: 16 | 1 << 5 | n << 8 | kind << 12 | 3 << 16,
            8: left(0x05, 5), 9: left(0x1F, 5), 10: left(0x0A, 5),
            11: 0x60000000, 12: 5})
        mode = 0x1 | 0x2 | 0x4 | 0x8 | 0x200 | codec << 5 | stuffed << 4
        mode |= rng.choice([0, 0x80]) | rng.choice([0, 0xC00])
        (p,) = asm.assemble(LANE_SELF % {'lane': l, 'mode': mode}, base=64 * l)
        await h.load(p.words, p.base)
        cfg = model.EngineConfig()
        cfg.apply_program(p)
        await h.configure(l, cfg)
    await h.cycle(cmds={0: 'start', 1: 'start'})
    sent = [collections.Counter(), collections.Counter()]

    def traffic(hh, i):
        for l, lane in enumerate(hh.m.lanes):
            sent[l]['crc'] += len(lane.crc_out) > 0
            sent[l]['stuff'] += lane.stuff_due is not None
        e = i & 1
        if len(hh.m.engines[e].tx) < model.FIFO_DEPTH and i % 8 < 2:
            return {'push': (e, rng.choice([0xFFFF0000, 0x00FFFF07,
                                            rng.randrange(1 << 32)]))}
        if hh.m.engines[e].rx:
            return {'pop': e}
        return {}
    await h.run(1800 if codec >= 2 else 1200, traffic)
    for l in range(2):
        assert sent[l]['crc'] and (sent[l]['stuff'] > 0) == bool(stuffed), (l, sent)
    dut._log.info('lane self codec %d stuffed %d: %d clocks clean, clocks with '
                  'a CRC or a stuff bit due %s', codec, stuffed, h.m.cycle,
                  [dict(c) for c in sent])


# The breakpoint programs --------------------------------------------------
# formal/breakpoints proves i2c_break on the golden model. These runs tie the
# words of that program, and of uart_break, to the RTL: live traffic, stops
# and edits, every output and every register on every clock. LOCKSTEP_SEED
# changes the traffic, LOCKSTEP_BREAK multiplies the length.

SEED = int(os.environ.get('LOCKSTEP_SEED', '1'))
BREAK = int(os.environ.get('LOCKSTEP_BREAK', '1'))

def _stop(hh, engine, at, address, word, done):
    """The host at a stop: writes `word` to `address`, then does `done`."""
    if hh.m.engines[engine].pc not in at:
        return {}
    if hh.m.mem[address] != word:
        return {'pm': (address, word)}
    return done


def _i2c_controller(rng, junk):
    """Endless legal transfers as (scl low, sda low), one per yield; receives
    the lines. With `junk` it also breaks off anywhere and makes glitches."""
    lines = yield (0, 0)

    def hold(scl, sda, clocks):
        nonlocal lines
        for _ in range(clocks):
            lines = yield (scl, sda)

    def bit(low):
        nonlocal lines
        yield from hold(1, low, rng.randrange(80, 200))
        lines = yield (0, low)
        while not lines[0]:                 # the chip holds SCL at a stop
            lines = yield (0, low)
        yield from hold(0, low, rng.randrange(40, 120))
        seen = lines[1]
        yield from hold(1, low, 2)
        return seen

    while True:
        yield from hold(0, 0, rng.randrange(80, 400))
        for _ in range(rng.randrange(1, 4)):            # START or repeated START
            yield from hold(1, 0, 90)
            yield from hold(0, 0, 90)
            while not (lines[0] and lines[1]):
                lines = yield (0, 0)
            yield from hold(0, 1, 60)
            read = rng.random() < 0.5
            sent = [0x90 | read] if rng.random() < 0.8 else [rng.randrange(256)]
            sent += [] if read else [rng.choice([0, 1, 255]) for _ in range(rng.randrange(1, 4))]
            nack = 0
            for byte in sent:
                for k in range(7, -1, -1):
                    yield from bit(not byte >> k & 1)
                    if junk and rng.random() < 0.02:
                        yield from hold(rng.randrange(2), rng.randrange(2), rng.randrange(1, 90))
                nack = yield from bit(0)
                if nack:
                    break
            count = rng.randrange(1, 4) if read and not nack else 0
            for n in range(count):
                for _ in range(8):
                    yield from bit(0)
                yield from bit(n < count - 1)
        yield from hold(1, 1, 90)                       # STOP
        yield from hold(0, 1, 90)


@cocotb.test()
async def lockstep_i2c_break(dut):
    """i2c_break between a random controller and a target that stretches, with
    a register breakpoint, single steps and edits. First legal traffic, then
    traffic that breaks off anywhere."""
    from chameleon import wirebreak
    bus = _i2c_bus()
    start_clock(dut)
    clocks = 45000 * BREAK
    for seed, junk in ((2 * SEED, False), (2 * SEED + 1, True)):
        rng = random.Random(seed)
        h = Harness(dut, 'i2c_break %d' % seed)
        await h.reset()
        (p,) = asm.assemble(read_program('i2c_break/i2c_break.cham'))
        words = list(p.words)
        words[p.labels['halfbit'] - p.base] = 20
        for base, part in (wirebreak.breakpoint(p, 0, 0x48, 0, True),
                           wirebreak.breakpoint(p, 1, 0x48, 1, False, linear=True)):
            words[base - p.base:base - p.base + len(part)] = part
        await h.load(words, p.base)
        cfg = model.EngineConfig(div=0x100, in_base=1, in_right=0, out_base=3, out_right=0)
        cfg.apply_program(p)
        await h.configure(0, cfg)
        await h.cycle(cmds={0: 'start'}, pads=[15, 0, 0, 0])
        target = bus.Target(0x48, [(7 * k + 3) & 0xFF for k in range(256)], stretch=300)
        controller = _i2c_controller(rng, junk)
        next(controller)
        st = {'up': (0, 0), 'down': (False, False), 'edit': None, 'stops': 0, 'words': 0}
        step = wirebreak.writes(*wirebreak.every_byte(p, 2))
        steps = [(a + k, w) for a, part in step for k, w in enumerate(part)]

        def traffic(hh, i):
            oe = hh.m.pad_out(0)[1]
            up = [int(not (st['up'][k] or oe >> k & 1)) for k in range(2)]
            down = [int(not (st['down'][k] or oe >> 2 + k & 1)) for k in range(2)]
            st['up'] = controller.send(up)
            st['down'] = target.step(tuple(down))
            kw = {'pads': [up[0] | up[1] << 1 | down[0] << 2 | down[1] << 3, 0, 0, 0]}
            e = hh.m.engines[0]
            if e.pc == p.labels['hit'] + 1:
                if st['edit'] is None:
                    st['edit'], st['stops'] = rng.randrange(256), st['stops'] + 1
                kw.update(_stop(hh, 0, (e.pc,), p.labels['byte'], st['edit'], {'hflags': (1, 0)}))
            else:
                st['edit'] = None
                if i > clocks // 2 and steps:                 # single steps from here on
                    a, w = steps[0]
                    if hh.m.mem[a] == w:
                        steps.pop(0)
                    else:
                        kw['pm'] = (a, w)
            if e.rx and rng.random() < 0.01:
                kw['pop'], st['words'] = 0, st['words'] + 1
            return kw

        await h.run(clocks, traffic)
        assert st['stops'] and st['words'] and target.starts > 2, (st, target.starts)
        dut._log.info('lockstep i2c_break %d: %d clocks clean, %d stops, %d starts', seed,
                      h.m.cycle, st['stops'], target.starts)


@cocotb.test()
async def lockstep_uart_break(dut):
    """uart_break on engines 1 and 2 at 460,800 baud: random bytes with idle
    times, a sender 1 % fast that obeys flow control, stops with edits, and a
    receiver that holds the line now and then."""
    from chameleon import serialbreak
    start_clock(dut)
    rng = random.Random(SEED)
    h = Harness(dut, 'uart_break')
    await h.reset()
    (p,) = asm.assemble(read_program('uart_break/uart_break.cham'))
    words = list(p.words)
    base, part = serialbreak.value(p, 0, 0x55)
    words[base - p.base:base - p.base + 4] = part
    await h.load(words, p.base)
    baud = 460800
    for e, label, ticks in ((1, 'rx', 8), (2, 'tx', 32)):
        cfg = model.EngineConfig(div=round(60e6 / (4 * ticks * baud) * 256), in_right=1, out_right=1)
        cfg.apply_program(p)
        cfg.entry = p.labels[label]
        await h.configure(e, cfg)
    await h.cycle(cmds={1: 'start', 2: 'start'}, pads=[0, 1, 0, 0])
    bit = 60e6 / baud * 0.99
    st = {'t': 200.0, 'byte': None, 'sent': 0, 'stops': 0, 'busy': 0, 'wait': 0, 'edit': None}

    def traffic(hh, i):
        cts = hh.m.pad_out(2)[0] >> 1 & 1
        if st['byte'] is None and i >= st['t'] and not cts:
            st['byte'], st['t0'] = rng.choice([0x55, rng.randrange(256)]), i
            st['sent'] += 1
        line = 1
        if st['byte'] is not None:
            n = int((i - st['t0']) / bit)
            if n >= 10:
                st['byte'], st['t'] = None, i + rng.choice([0, 0, rng.randrange(2000)])
            else:
                line = (st['byte'] << 1 | 0x200) >> n & 1
        if rng.random() < 0.0002:
            st['busy'] ^= 1
        kw = {'pads': [0, line, st['busy'], 0]}
        if hh.m.mem[p.labels['hold']]:
            st['wait'] += 1
            if st['wait'] == 1:
                st['stops'] += 1
            elif st['wait'] > 3000:
                kw['pm'] = (p.labels['hold'], 0)
        else:
            st['wait'] = 0
        return kw

    await h.run(80000 * BREAK, traffic)
    assert st['sent'] > 20 and st['stops'] > 2, st
    dut._log.info('lockstep uart_break: %d clocks clean, %d bytes, %d stops', h.m.cycle,
                  st['sent'], st['stops'])


class _Cable:
    """The far end of a USB cable, one level per clock: J, K or SE0 as
    (D- high, D+ high). `heard` is each packet that the chip has sent."""
    J = (1, 0)

    def __init__(self, lane, link):
        self.lane, self.link = lane, link
        self.line, self.runs, self.heard = [], [], []
        self.level, self.quiet = self.J, 0

    def send(self, packet, rng):
        for d_plus, d_minus in self.link.encode(packet):
            self.line += [(d_minus, d_plus)] * 40
        if rng.random() < 0.05:                     # a bit that arrives turned
            k = rng.randrange(len(self.line) // 40 - 3) * 40
            self.line[k:k + 40] = [v[::-1] for v in self.line[k:k + 40]]

    def clock(self, m):
        lane = m.lanes[self.lane]
        if lane.tx_oe:
            assert not self.line, 'both ends drive cable %d' % self.lane
            level = (lane.tx_p, lane.tx_n)
            if self.runs and self.runs[-1][0] == level:
                self.runs[-1][1] += 1
            elif self.runs or level != self.J:
                if self.runs and self.runs[-1][0] == (0, 0):
                    self.end()
                else:
                    self.runs.append([level, 1])
        else:
            level = self.line.pop(0) if self.line else self.J
            assert not self.runs, 'a packet without an end'
        self.quiet = 0 if lane.tx_oe or self.line else self.quiet + 1
        return level

    def end(self):
        symbols = [(p, n) for (n, p), c in self.runs for _ in range(round(c / 40))]
        self.runs = []
        if len(symbols) > 8:                        # else a keep-alive
            self.heard.append(self.link.decode(symbols + [self.link.J])[0])


@cocotb.test(skip=not CORE)
async def lockstep_usb_break(dut):
    """usb_break on three engines and both lanes, between a computer that asks
    for endpoints 0 to 2 in random order and a device with reports for 1 and 2.
    Some bits arrive wrong, and reports are held and edited. The lanes, the
    engines and the memory are compared on every clock."""
    import sys
    sys.path.insert(0, os.path.join(ROOT, 'demos', 'usb'))
    from usbsim import link
    from chameleon import host, usbbreak
    start_clock(dut)
    rng = random.Random(SEED)
    h = Harness(dut, 'usb_break')
    await h.reset()
    programs = asm.assemble(read_program('usb_break/usb_break.cham'))
    down = next(p for p in programs if p.name == 'usb_break_down')
    for lane in (0, 1):
        await h.lane_configure(lane, {a - host.lane_addr(lane, 0): v
                                      for a, v in usbbreak.lane_regs(lane)})
    for p in programs:
        words = list(p.words)
        if p is down:
            base, part = usbbreak.every_report(down, 0)
            words[base - p.base:base - p.base + 4] = part
        await h.load(words, p.base)
        cfg = model.EngineConfig(in_right=0)
        cfg.apply_program(p)
        await h.configure(usbbreak.ENGINES[p.name], cfg)
    h.lane_rx = [(1, 0), (1, 0)]
    for engine in (1, 0, 2):
        await h.cycle(cmds={engine: 'start'})
    pc, dev = _Cable(0, link), _Cable(1, link)
    st = {'reports': 0, 'stops': 0, 'token': None, 'toggle': 0, 'wait': 0, 'data': None, 'asked': None}

    def computer():
        if pc.heard:
            got = pc.heard.pop(0)
            if got and got[0] in link.DATA and link.check_packet(got) is None:
                st['reports'] += st['asked'] in (1, 2)
                pc.send(link.handshake(link.ACK), rng)
            st['token'] = None
        elif st['data'] and pc.quiet > 100:
            pc.send(st['data'], rng)
            st['data'], st['token'] = None, 'reply'
        elif st['token'] is None and pc.quiet > 300 or pc.quiet > 2500:
            kind = rng.choice([link.IN] * 6 + [link.SETUP, link.OUT])
            st['asked'] = rng.choice([1, 1, 2, 0]) if kind == link.IN else 0
            pc.send(link.token(kind, 0, st['asked']), rng)
            st['token'] = 'reply'
            if kind != link.IN:
                payload = [0x80, 6, 0, 1, 0, 0, 18, 0] if kind == link.SETUP else [rng.randrange(256)]
                st['data'] = link.data_packet(link.DATA0, payload)

    def device():
        got = None
        if dev.heard and dev.quiet > 100:           # a token and its data: the data
            got, dev.heard = dev.heard[-1], []
        if got and link.check_packet(got) is None:
            if got[0] == link.IN:
                st['toggle'] ^= 1
                dev.send(rng.choice([link.handshake(link.NAK), link.data_packet(
                    link.DATA1 if st['toggle'] else link.DATA0,
                    [rng.choice([0, 255, 0x28]) for _ in range(rng.choice([2, 8]))])]), rng)
            elif got[0] in link.DATA:
                dev.send(link.handshake(link.ACK), rng)

    def traffic(hh, i):
        kw = {'lane_rx': [pc.clock(hh.m), dev.clock(hh.m)]}
        if not pc.line and not hh.m.lanes[0].tx_oe:
            computer()
        if not dev.line and not hh.m.lanes[1].tx_oe:
            device()
        held = hh.m.mem[0x304] == 1                     # the word that `hit` sets
        st['wait'] = st['wait'] + 1 if held else 0
        if st['wait'] == 1:
            st['stops'] += 1
        elif 6000 <= st['wait'] < 6004:          # one of these clocks is free
            kw['pm'] = (usbbreak.REPORT + 4, st['stops'] * 37 & 0xFF)
        elif st['wait'] == 6100:
            kw['hflags'] = (usbbreak.RESUME_FLAG, 0)
        return kw

    await h.run(120000 * BREAK, traffic)
    assert st['stops'] and st['reports'], st
    dut._log.info('lockstep usb_break: %d clocks clean, %d reports, %d stops', h.m.cycle,
                  st['reports'], st['stops'])
