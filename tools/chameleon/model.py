"""Cycle-accurate golden model of the Chameleon engines, at clock level.

Written from docs/isa.md and docs/architecture.md only (differentiator D6).
Section references below are to those documents. Rulings from isa.md
section 8 (ISA v1.1, decision D-19) are cited as "R1" to "R13"; the
questions behind them are V-01 to V-14 in docs/ai-log.md.

Clock model (architecture.md sections 2 and 5):

- Clock c belongs to engine c % 4 (D-15). Only that engine's divider runs.
- `Model.pad_out(e)` before `step()` is engine e's (out, oe) at the pads
  during the coming clock: the register value written in clock c - 2.
- `Model.pad_in[e]` set before `step()` is engine e's 8 input pads during
  the coming clock. An engine sampling in clock c sees the value from
  clock c - 3 (synchronizer, glitch filter off).
- `CYCLES` read in clock c is c (R8).
- Host commands (`Model.command`, `start`, `stop`, `resume`) are one-clock
  pulses in clock `cycle`, the coming clock. They take effect at the
  engine's first slot clock s > c, where nothing executes; the first issue
  after start or resume is at s + 4 (architecture.md 3.1, R11).
- Host FIFO pushes and pops in clock c are visible to the engine from
  c + 1; engine pushes and pops are visible to the host from the next
  clock (architecture.md 3.1).

Command and host-access details follow rulings R14 to R19 (ISA v1.2,
decision D-21).

Lanes are modeled in `lane.py` (architecture.md section 4). An engine reads
a lane's registers as they were after the previous clock and its lane
commands act at the end of its slot clock.

ISA v1.4 (decision D-28): `LD` and `ST` (isa.md 4.7) use the engine's own
fetch clock: the model fetches engine e's next word in clock s - 2 for slot
s, and an `LD` or `ST` issued in slot s accesses memory in clock s + 2
instead of a fetch.
"""

from . import isa
from .lane import Lane

MASK16 = 0xFFFF
MASK32 = 0xFFFFFFFF
FIFO_DEPTH = 2  # architecture.md sections 3 and 3.1, decision D-20
PC_MASK = 0x3FF

# Engine run states (architecture.md 3.1, STATUS bits 2:0).
STOPPED = 'STOPPED'    # after reset, or after a stop command
RUNNING = 'RUNNING'
HALTED = 'HALTED'      # HALT instruction
ILLEGAL = 'ILLEGAL'    # reserved encoding
STACK = 'STACK'        # CALL on a full stack or RET on an empty one
RUN_STATE_CODE = {STOPPED: 0, RUNNING: 1, HALTED: 2, ILLEGAL: 3, STACK: 4}
COMMANDS = ('start', 'stop', 'resume')

# Lane status bit numbers (architecture.md section 4.3).
TX_IDLE, TX_READY, RX_AVAIL, SYNC, SE0, RX_IDLE, STUFF_ERR, CRC_OK = range(8)


class EngineConfig:
    """Host-written per-engine configuration (isa.md section 1).

    Defaults are the reset values of ruling R9.
    """

    FIELDS = ('entry', 'wrap_bottom', 'wrap_top', 'div', 'out_right',
              'in_right', 'pull_bits', 'push_bits', 'autopull', 'autopush',
              'side_base', 'side_count', 'out_base', 'in_base')

    def __init__(self, **kw):
        self.entry = 0
        self.wrap_bottom = 0
        self.wrap_top = PC_MASK
        self.div = 0x100
        self.out_right = 1
        self.in_right = 1
        self.pull_bits = 32
        self.push_bits = 32
        self.autopull = 0
        self.autopush = 0
        self.side_base = 0
        self.side_count = 0
        self.out_base = 0
        self.in_base = 0
        self.codes = None   # (PULL_BITS, PUSH_BITS) codes as last written
        self.update(**kw)

    def update(self, **kw):
        self.codes = None
        for k in kw:
            if k not in self.FIELDS:
                raise ValueError('unknown engine config %r' % k)
            setattr(self, k, kw[k])
        self.check()

    def check(self):
        if not 0 <= self.div <= 0xFFFFFF:
            # R10: a DIV below 1.0 is stored as written (the divider
            # treats it as 1.0, see Engine.slot); only the width is checked.
            raise ValueError('DIV 0x%x does not fit 24 bits' % self.div)
        if self.pull_bits not in (8, 16, 32):
            raise ValueError('PULL_BITS must be 8, 16 or 32')
        if self.push_bits not in (8, 16, 32):
            raise ValueError('PUSH_BITS must be 8, 16 or 32')
        if not 0 <= self.side_count <= isa.MAX_SIDE_COUNT:
            raise ValueError('SIDE_COUNT must be 0..3')
        for k in ('entry', 'wrap_bottom', 'wrap_top'):
            if not 0 <= getattr(self, k) <= PC_MASK:
                raise ValueError('%s out of range' % k)
        for k in ('side_base', 'out_base', 'in_base'):
            if not 0 <= getattr(self, k) <= 7:
                raise ValueError('%s out of range 0..7' % k)

    def apply_program(self, prog):
        """Take entry, wrap and side count from an assembled Program."""
        self.update(**prog.config())


class Engine:
    """One engine context: architectural state plus timing state."""

    def __init__(self, model, index):
        self.m = model
        self.index = index
        self.cfg = EngineConfig()
        self.tx = []   # TX FIFO, host to engine
        self.rx = []   # RX FIFO, engine to host
        self.reset()

    def reset(self):
        """Chip reset: FIFOs empty, engine STOPPED, context at reset values."""
        self.tx = []
        self.rx = []
        self.status = STOPPED
        self.cmds = {}         # pending host commands: name -> pulse clocks
        self.ticks = 0         # ticks seen (for tests)
        self.issues = 0        # instructions issued (for tests)
        self.out = 0           # chip reset clears pins (R17)
        self.oe = 0
        self._load_reset_state()

    def _load_reset_state(self):
        """isa.md section 1 reset values plus timing state (arch 3.1 start).

        Config registers, FIFOs, the run state and the engine pin values
        and output enables are not touched (R17: start never glitches a
        live bus).
        """
        self.pc = self.cfg.entry
        self.x = 0
        self.y = 0
        self.osr = 0
        self.osr_bits = 0
        self.isr = 0
        self.isr_bits = 0
        self.z = 0
        self.c = 0
        self.t = 0
        self.stack = []
        self.tmo = 0
        self.lsel = 0
        # Sticky host-visible bits, cleared by start (arch 3.1).
        self.rx_overflow = False
        self.irq = False
        self.irq_code = 0
        self.halt_reason = None
        # Timing state.
        self.acc = 0
        self.prev_in = 0       # R1: previous-tick sample is 0 at start
        self.sample = 0
        self.delay_left = 0
        self.stalled = False
        self.cur = None        # decoded instruction being executed
        self.wait_tmo = 0
        self.wait_cnt = 0
        # LD and ST in flight (isa.md 4.7): the access of clock s + 2 and
        # the word an LD read, held until the completion tick.
        self.mem_req = None     # (kind, addr, value) for clock s + 2
        self.mem_word = 0
        self.mem_addr = 0
        self.mem_busy = False   # between the issue and completion ticks

    def command(self, name, clock):
        """Record a host command pulse in `clock` (see Model.command).

        R15: each command has its own pending flag; a repeated pulse keeps
        the flag set. V-38: a pulse in the slot clock that consumes the
        flag sets it again, for the next slot.
        """
        if name not in COMMANDS:
            raise ValueError('unknown engine command %r' % name)
        self.cmds.setdefault(name, []).append(clock)

    def _due_command(self, clock):
        """The command that takes effect in this slot clock, or None.

        A flag pulsed before `clock` is due (R14: one pulsed in this very
        slot clock waits for the next). R15: start wins over stop, which
        wins over resume. V-21: all due flags clear, losers included.
        """
        due = [n for n in self.cmds if min(self.cmds[n]) < clock]
        if not due:
            return None
        for n in due:
            later = [c for c in self.cmds[n] if c >= clock]
            if later:
                self.cmds[n] = later[:1]
            else:
                del self.cmds[n]
        for n in COMMANDS:          # priority order: start, stop, resume
            if n in due:
                return n

    def _apply_command(self, name):
        # arch 3.1: in slot clock s nothing executes. Start loads the reset
        # state and runs; resume runs from the kept state with the divider
        # cleared (R11); stop keeps all state. R16: resume continues a
        # stalled instruction or the remaining delay ticks as if no time had
        # passed, in any run state; a halted engine re-evaluates the
        # instruction at PC.
        if name == 'start':
            self._load_reset_state()
            self.status = RUNNING
        elif name == 'resume':
            self.acc = 0
            self.status = RUNNING
        else:
            self.status = STOPPED

    # -------------------------------------------------------------- timing
    def slot(self, sample, clock):
        """Called in this engine's slot clock with the synchronized inputs."""
        name = self._due_command(clock) if self.cmds else None
        if name is not None:
            self._apply_command(name)
            return False
        if self.status != RUNNING:
            return False
        # isa.md section 2: fractional divider, evaluated once per slot.
        # R10: a DIV below 1.0 behaves as 1.0.
        div = max(self.cfg.div, 0x100)
        if self.acc < 0x100:
            self.acc += div - 0x100
        else:
            self.acc -= 0x100
            return False
        self._tick(sample)
        return True

    def _tick(self, sample):
        self.ticks += 1
        self.sample = sample
        tr = self.m.trace
        tr['tick'] = 1
        tr['pc'] = self.pc
        try:
            if self.delay_left > 0:
                self.delay_left -= 1     # delay ticks change nothing
                return
            issue = not self.stalled
            if issue:
                # Trace: the first evaluation of the word at PC, faults
                # included (V-23).
                tr['issue'] = 1
                # The word fetched in clock s - 2 (architecture.md 2).
                d = isa.decode(self.m.fetched[self.index])
                if d['illegal'] is not None:
                    self._halt(ILLEGAL, d['illegal'])
                    return
                self.cur = d
                self.issues += 1
            elif not self.mem_busy:
                # V-44 (RTL): a stalled instruction is re-fetched (arch 2)
                # and the word fetched now is evaluated, so an ST by another
                # engine over a stalled instruction takes effect at once.
                # It is not a new issue: no trace issue, no timeout reload.
                # The completion tick of an LD or ST keeps its instruction.
                d = isa.decode(self.m.fetched[self.index])
                if d['illegal'] is not None:
                    self._halt(ILLEGAL, d['illegal'])
                    return
                self.cur = d
            d = self.cur
            done = self._exec(d, issue)
            # R3: side-set is applied on every evaluation tick of the
            # instruction, after its own pin writes, so it wins. R4: a fault
            # (STACK) has no effect at all, side-set included; HALT keeps it.
            if self.status in (RUNNING, HALTED):
                self._side_set(d)
            if self.status != RUNNING:
                # Trace: HALT completes and retires; a STACK fault has no
                # effect and does not retire (V-23).
                tr['retire'] = 1 if self.status == HALTED else 0
                if self.status == HALTED:
                    self.stalled = False    # an ST may put it over a WAIT (V-55)
                return
            if done:
                tr['retire'] = 1
                self.stalled = False
                self.delay_left = d['delay']
            else:
                self.stalled = True
        finally:
            # R1: one sample per tick, stall and delay ticks included; edges
            # compare with the previous tick's sample.
            self.prev_in = sample

    def _halt(self, status, reason=None):
        self.status = status
        self.halt_reason = reason

    def _side_set(self, d):
        if not d['ss_en']:
            return
        for i in range(self.cfg.side_count):
            pin = (self.cfg.side_base + i) & 7
            if (d['ss'] >> i) & 1:
                self.out |= 1 << pin
            else:
                self.out &= ~(1 << pin)

    def _advance(self):
        """isa.md 4.1: 'PC advances', with wrap."""
        if self.pc == self.cfg.wrap_top:
            self.pc = self.cfg.wrap_bottom
        else:
            self.pc = (self.pc + 1) & PC_MASK

    def _next_pc(self):
        save = self.pc
        self._advance()
        nxt = self.pc
        self.pc = save
        return nxt

    # -------------------------------------------------------------- helpers
    def lane(self):
        return self.m.lanes[self.lsel]

    def status_word(self):
        """MOV source `status` (isa.md 4.2)."""
        s = self.z | (self.c << 1) | (self.t << 2)
        s |= (1 if self.osr_bits == 0 else 0) << 3
        s |= (1 if not self.tx else 0) << 4
        s |= (1 if len(self.rx) >= FIFO_DEPTH else 0) << 5
        s |= self.m.flags << 8
        return s

    def _cond(self, cond, idx):
        """isa.md 4.1 conditions, including the x--/y-- side effects."""
        if cond == 0:
            return True
        if cond == 1:
            return self.x == 0
        if cond == 2:
            r = self.x != 0
            self.x = (self.x - 1) & MASK16
            return r
        if cond == 3:
            return self.y == 0
        if cond == 4:
            r = self.y != 0
            self.y = (self.y - 1) & MASK16
            return r
        if cond == 5:
            return self.x != self.y
        if cond in (6, 7):
            return ((self.sample >> idx) & 1) == (1 if cond == 6 else 0)
        if cond in (8, 9):
            return (self.osr_bits == 0) == (cond == 8)
        if cond in (10, 11):
            return self.z == (1 if cond == 10 else 0)
        if cond in (12, 13):
            return self.c == (1 if cond == 12 else 0)
        if cond in (14, 15):
            return self.t == (1 if cond == 14 else 0)
        if cond in (16, 17):
            return ((self.m.flags >> idx) & 1) == (1 if cond == 16 else 0)
        if cond in (18, 19):
            bit = (self.lane().status() >> idx) & 1
            return bit == (1 if cond == 18 else 0)
        if cond == 20:
            return not self.tx
        if cond == 21:
            return len(self.rx) >= FIFO_DEPTH
        raise AssertionError('reserved condition reached execution')

    def _write_pins(self, attr, first, value, count):
        reg = getattr(self, attr)
        for i in range(count):
            pin = (first + i) & 7
            if (value >> i) & 1:
                reg |= 1 << pin
            else:
                reg &= ~(1 << pin)
        setattr(self, attr, reg)

    def _load_osr(self, w):
        """PULL data path (isa.md 4.2)."""
        if self.cfg.out_right:
            self.osr = w & MASK32
        else:
            self.osr = (w << (32 - self.cfg.pull_bits)) & MASK32
        self.osr_bits = self.cfg.pull_bits

    # -------------------------------------------------------------- execute
    def _exec(self, d, issue):
        """Evaluate the instruction once. True when it completes."""
        name = d['name']
        if name == 'nop':
            self._advance()
            return True
        if name == 'halt':
            self._halt(HALTED)
            return True
        if name == 'jmp':
            if self._cond(d['cond'], d['idx']):
                self.pc = d['addr']
            else:
                self._advance()
            return True
        if name == 'call':
            saved = (self.x, self.y)
            if self._cond(d['cond'], d['idx']):
                if len(self.stack) >= 2:
                    # R4: no effect at all, so undo any x--/y--.
                    self.x, self.y = saved
                    self._halt(STACK, 'call with a full stack')
                    return True
                # R5: the return address is the advanced address, wrap
                # included.
                self.stack.append(self._next_pc())
                self.pc = d['addr']
            else:
                self._advance()
            return True
        if name == 'ret':
            saved = (self.x, self.y)
            if self._cond(d['cond'], d['idx']):
                if not self.stack:
                    self.x, self.y = saved     # R4
                    self._halt(STACK, 'ret with an empty stack')
                    return True
                self.pc = self.stack.pop()
            else:
                self._advance()
            return True
        if name == 'wait':
            return self._wait(d, issue)
        if name == 'set':
            dst, imm = d['dst'], d['imm']
            if dst < 2:
                mask, val = imm >> 8, imm & 0xFF
                attr = 'out' if dst == 0 else 'oe'
                reg = getattr(self, attr)
                setattr(self, attr, (reg & ~mask) | (val & mask))
            elif dst == 2:
                self.x = imm
            else:
                self.y = imm
            self._advance()
            return True
        if name == 'out':
            return self._out(d)
        if name == 'in':
            return self._in(d)
        if name == 'mov':
            return self._mov(d)
        if name == 'pull':
            if self.tx:
                self._load_osr(self.tx.pop(0))
            elif d['block']:
                return False
            else:
                self.osr_bits = 0
            self._advance()
            return True
        if name == 'push':
            if len(self.rx) < FIFO_DEPTH:
                self.rx.append(self.isr)
            elif d['block']:
                return False
            else:
                self.rx_overflow = True
            self.isr = 0
            self.isr_bits = 0
            self._advance()
            return True
        if name == 'lane':
            return self._lane(d)
        if name in ('ld', 'st'):
            # The access phase follows the instruction's own state, not
            # the issue flag, so a re-fetched LD or ST starts with it (V-44).
            return self._mem(d, not self.mem_busy)
        if name == 'evt':
            a, mask = d['action'], d['mask']
            if a == 0:
                self.m.engine_flag_write(mask, 0)
            elif a == 1:
                self.m.engine_flag_write(0, mask)
            else:
                self.irq_code = mask
                self.irq = True
                self.m.irqs.append((self.m.cycle, self.index, mask))
            self._advance()
            return True
        if name in isa.ALU_OPS:
            self._alu(d)
            self._advance()
            return True
        raise AssertionError('unhandled opcode %r' % name)

    def _wait(self, d, issue):
        src, pol, arg = d['src'], d['pol'], d['arg']
        idx = arg & 7
        if issue:
            if d['tmo_en']:
                self.t = 0
                self.wait_tmo = self.tmo
            if src == 5:
                self.wait_cnt = self.x
        if src == 0:
            hold = ((self.sample >> idx) & 1) == pol
        elif src == 1:
            now = (self.sample >> idx) & 1
            before = (self.prev_in >> idx) & 1
            hold = now == pol and before != pol
        elif src == 2:
            mask = (self.x >> 8) & 0xFF
            match = (self.sample & mask) == (self.x & 0xFF)
            hold = match == (pol == 1)
        elif src == 3:
            hold = ((self.m.flags >> idx) & 1) == pol
        elif src == 4:
            hold = ((self.lane().status() >> idx) & 1) == pol
        else:
            if self.wait_cnt == 0:
                hold = True
            else:
                self.wait_cnt -= 1
                hold = False
        if not hold:
            if not d['tmo_en']:
                return False
            if self.wait_tmo:
                self.wait_tmo -= 1
                return False
            self.t = 1
        # A timeout completes the wait too (V-54), so consume writes the flag.
        if src == 3 and (arg >> 3) & 1:
            if pol:
                self.m.engine_flag_write(0, 1 << idx)
            else:
                self.m.engine_flag_write(1 << idx, 0)
        self._advance()
        return True

    def _out(self, d):
        n = d['n'] or 32
        dst = d['dst']
        need_pull = self.cfg.autopull and self.osr_bits == 0
        if need_pull and not self.tx:
            return False
        if dst == 5 and self.lane().tx_room < n:
            return False
        if need_pull:
            self._load_osr(self.tx.pop(0))
        if self.cfg.out_right:
            b = self.osr & ((1 << n) - 1)
            self.osr = self.osr >> n
        else:
            b = self.osr >> (32 - n)
            self.osr = (self.osr << n) & MASK32
        self.osr_bits = max(0, self.osr_bits - n)
        if dst == 0:
            self._write_pins('out', self.cfg.out_base, b, min(n, 8))
        elif dst == 1:
            self._write_pins('oe', self.cfg.out_base, b, min(n, 8))
        elif dst == 2:
            self.x = b & MASK16
        elif dst == 3:
            self.y = b & MASK16
        elif dst == 5:
            self.lane().push_tx(b, n)
        elif dst == 6:
            self.pc = b & PC_MASK
            return True
        elif dst == 7:
            self.isr = b
            self.isr_bits = n
        self._advance()
        return True

    def _in_source(self, src, n):
        if src == 0:
            s = self.sample & 0xFF
            r = self.cfg.in_base
            return ((s >> r) | (s << (8 - r))) & 0xFF
        if src == 1:
            return self.x
        if src == 2:
            return self.y
        if src == 3:
            return 0
        if src == 4:
            return self.lane().rx_data & ((1 << n) - 1)
        if src == 5:
            return self.lane().crc_read() & MASK32
        if src == 6:
            return self.osr
        return self.m.cycle & MASK32

    def _in(self, d):
        n = d['n'] or 32
        src = d['src']
        if src == 4 and self.lane().rx_count < n:
            return False
        s = self._in_source(src, n) & ((1 << n) - 1)
        if self.cfg.in_right:
            isr = (self.isr >> n) | (s << (32 - n))
        else:
            isr = ((self.isr << n) | s) & MASK32
        bits = min(32, self.isr_bits + n)
        push = self.cfg.autopush and bits >= self.cfg.push_bits
        if push and len(self.rx) >= FIFO_DEPTH:
            return False     # R2: nothing commits until the push can
        if src == 4:
            self.lane().take_rx(n)
        if push:
            self.rx.append(isr)
            self.isr = 0
            self.isr_bits = 0
        else:
            self.isr = isr
            self.isr_bits = bits
        self._advance()
        return True

    def _mov(self, d):
        dst, src, op = d['dst'], d['src'], d['op']
        if src == 0:
            v = self.sample & 0xFF
        elif src == 1:
            v = self.x
        elif src == 2:
            v = self.y
        elif src == 3:
            v = 0
        elif src == 4:
            v = self.isr
        elif src == 5:
            v = self.osr
        elif src == 6:
            v = self.status_word()
        elif src == 7:
            v = self.m.cycle & MASK32
        else:
            v = self.lane().status()
        width = isa.MOV_DST_WIDTH[dst]
        mask = (1 << width) - 1
        v &= mask
        if op == 1:
            v = ~v & mask
        elif op == 2:
            r = 0
            for i in range(width):
                if (v >> i) & 1:
                    r |= 1 << (width - 1 - i)
            v = r
        if dst == 0:
            self.out = v
        elif dst == 1:
            self.oe = v
        elif dst == 2:
            self.x = v
        elif dst == 3:
            self.y = v
        elif dst == 4:
            self.isr = v
            self.isr_bits = 0
        elif dst == 5:
            self.osr = v
            self.osr_bits = 32
        elif dst == 6:
            self.pc = v
            return True
        elif dst == 7:
            self.tmo = v
        else:
            self.lsel = v
        self._advance()
        return True

    def _lane(self, d):
        sub, arg = d['sub'], d['arg']
        if sub == 0:
            self.lsel = arg & 1
        elif sub == 1:
            self.lane().write_mode(arg)
        elif sub == 2:
            # R6 (v1.4): bits 2:0, TX, RX and the preset select.
            self.lane().crc_reset(arg & 7)
        elif sub == 3:
            lane = self.lane()
            # The CRC takes no queue room; only an earlier emit stalls it
            # (isa.md 4.5).
            if not lane.crc_emit_ready():
                return False
            lane.crc_emit()
        elif sub == 4:
            self.lane().write_line(arg & 3)
        else:
            self.lane().rx_arm()
        self._advance()
        return True

    def _mem(self, d, issue):
        """LD and ST (isa.md 4.7): issue tick, then the completion tick."""
        name, reg, base = d['name'], d['reg'], d['base']
        if issue:
            # Address and ST value from the state at the issue tick.
            if base == 0:
                addr = d['off']
            else:
                r = self.x if base == 1 else self.y
                addr = (r + d['off']) & PC_MASK
            self.mem_addr = addr
            self.mem_busy = True
            if name == 'ld':
                self.mem_req = ('ld', addr, 0)
            else:
                if reg == 0:
                    v = self.x
                elif reg == 1:
                    v = self.y
                elif reg == 2:
                    v = (self.y << 16) | self.x
                elif reg == 3:
                    v = self.osr
                elif reg == 4:
                    v = self.isr
                elif reg == 5:
                    v = self._in_source(0, 8)
                else:
                    v = self.m.cycle & MASK32
                self.mem_req = ('st', addr, v & MASK32)
            return False
        # Completion tick: index increment first, so a loaded value of the
        # same register wins (isa.md 4.7).
        self.mem_busy = False
        if base and d['inc']:
            if base == 1:
                self.x = (self.x + 1) & MASK16
            else:
                self.y = (self.y + 1) & MASK16
        if name == 'ld':
            w = self.mem_word
            if reg == 0:
                self.x = w & MASK16
            elif reg == 1:
                self.y = w & MASK16
            elif reg == 2:
                self.x = w & MASK16
                self.y = (w >> 16) & MASK16
            elif reg == 3:
                self.osr = w
                self.osr_bits = 32
            elif reg == 4:
                self.isr = w
                self.isr_bits = 32
            else:
                self.pc = w & PC_MASK
                return True
        self._advance()
        return True

    def _alu(self, d):
        name = d['name']
        a = self.y if d['dst'] else self.x
        if d['src_kind']:
            b = self.y if d['imm'] & 1 else self.x
        else:
            b = d['imm']
        if name == 'add':
            s = a + b
            r = s & MASK16
            self.c = s >> 16
        elif name in ('sub', 'cmp'):
            r = (a - b) & MASK16
            self.c = 1 if a >= b else 0
        elif name == 'and':
            r = a & b
        elif name == 'or':
            r = a | b
        elif name == 'xor':
            r = a ^ b
        elif name == 'shl':
            sh = b & 31
            r = (a << sh) & MASK16
            if sh:
                self.c = (a >> (16 - sh)) & 1 if sh <= 16 else 0
        else:
            sh = b & 31
            r = a >> sh
            if sh:
                self.c = (a >> (sh - 1)) & 1 if sh <= 16 else 0
        self.z = 1 if r == 0 else 0
        if name != 'cmp':
            if d['dst']:
                self.y = r
            else:
                self.x = r

    def debug_read(self, reg):
        """Debug read port, architecture.md 3.1 (dbg_reg 0 to 7)."""
        if reg == 0:
            return self.pc
        if reg == 1:
            return self.x
        if reg == 2:
            return self.y
        if reg == 3:
            return self.osr
        if reg == 4:
            return self.isr
        if reg == 5:
            return (RUN_STATE_CODE[self.status]
                    | int(self.stalled) << 3 | self.z << 4 | self.c << 5
                    | self.t << 6 | self.lsel << 7 | self.osr_bits << 8
                    | self.isr_bits << 16 | len(self.stack) << 24
                    | int(self.rx_overflow) << 26 | int(self.irq) << 27)
        if reg == 6:
            return self.tmo
        if reg == 7:
            return (self.irq_code << 8) | self.delay_left
        raise ValueError('debug register %d' % reg)

    def arch_state(self):
        """Architectural state for lockstep comparison."""
        return {
            'pc': self.pc, 'x': self.x, 'y': self.y,
            'osr': self.osr, 'osr_bits': self.osr_bits,
            'isr': self.isr, 'isr_bits': self.isr_bits,
            'z': self.z, 'c': self.c, 't': self.t,
            'stack': list(self.stack), 'tmo': self.tmo, 'lsel': self.lsel,
            'out': self.out, 'oe': self.oe, 'status': self.status,
            'rx_overflow': self.rx_overflow, 'irq': self.irq,
        }


class Model:
    """Four time-sliced engines, shared memory, flags, lanes and pins."""

    OUT_LATENCY = 2   # architecture.md 5: written in c, at the pad in c + 2
    IN_LATENCY = 3    # architecture.md 5: pad at c - 3 is seen in c

    def __init__(self):
        self.mem = [0] * isa.PROGRAM_WORDS
        # Word fetched for each engine's next slot (clock s - 2).
        self.fetched = [0, 0, 0, 0]
        self.flags = 0
        self.cycle = 0
        self.irqs = []
        # What the slot engine did in the last clock (arch 3.1 trace port).
        self.trace = {'tick': 0, 'issue': 0, 'retire': 0, 'engine': 0,
                      'pc': 0}
        self.lanes = [Lane(0), Lane(1)]
        self.lane_in = [(0, 0), (0, 0)]   # (rx_p, rx_n) per lane this clock
        self._lane_cfg = []               # host lane config writes
        self._cfg_writes = []             # host engine config writes
        self._host_flag_bits = None       # (set, clear) for this clock
        self.last_lane_cmds = []          # lane commands of the last clock
        self.engines = [Engine(self, e) for e in range(4)]
        self.pad_in = [0, 0, 0, 0]
        self._host_flags = None   # (value, mask) applied at the next clock
        self._host_tx = [[] for _ in range(4)]   # pushes landing next clock
        self._host_rx_pops = [0, 0, 0, 0]          # pops landing next clock
        self._eng_set = 0
        self._eng_clr = 0
        self._in_hist = [[0] * self.IN_LATENCY for _ in range(4)]
        self._out_hist = [[(0, 0)] * self.OUT_LATENCY for _ in range(4)]

    # ------------------------------------------------------------ host side
    def load(self, words, at=0):
        for i in range(len(words)):
            self.mem[(at + i) & PC_MASK] = words[i] & MASK32

    def load_program(self, engine, prog, start=False, **cfg):
        """Load an assembled Program and configure an engine for it.

        With start=True the engine starts as if the start pulse had come in
        the previous clock (`start_before`): it takes effect at the first
        slot clock s >= cycle and the first issue is at s + 4.
        """
        self.load(prog.words, prog.base)
        eng = self.engines[engine]
        eng.cfg.apply_program(prog)
        if cfg:
            eng.cfg.update(**cfg)
        if start:
            self.start_before(engine)
        return eng

    def command(self, engine, name):
        """Host command pulse ('start', 'stop', 'resume') in clock `cycle`.

        Takes effect at the engine's first slot clock s > cycle
        (architecture.md 3.1). A pulse in the engine's own slot clock
        therefore waits 4 clocks, and the engine executes normally in the
        pulse clock (R14).
        """
        self.engines[engine].command(name, self.cycle)

    def start(self, engine):
        self.command(engine, 'start')

    def stop(self, engine):
        self.command(engine, 'stop')

    def resume(self, engine):
        self.command(engine, 'resume')

    def start_before(self, engine):
        """Test helper: start as if pulsed in clock `cycle - 1`.

        The start then takes effect at the first slot clock s >= cycle, so
        at cycle 0 engine e first issues at clock e + 4. Not a hardware
        operation at cycle 0 (there is no clock -1); it keeps tests short.
        """
        self.engines[engine].command('start', self.cycle - 1)
        # (A pending start pulsed earlier keeps its own clock, R15.)

    def host_push(self, engine, word):
        """Host writes the TX FIFO in clock `cycle`. False when full.

        The word is visible to the engine from the next clock. R18:
        fullness is judged at the start of the clock, so a push in the clock
        the engine pops a full FIFO is ignored.
        """
        eng = self.engines[engine]
        if len(eng.tx) + len(self._host_tx[engine]) >= FIFO_DEPTH:
            return False
        self._host_tx[engine].append(word & MASK32)
        return True

    def host_write_flags(self, value, mask=0xFF):
        """Host writes event flags `mask` to `value` in clock `cycle`.

        R12: if an engine EVT writes the same flag in that clock, set wins.
        R19: engines see the write from the next clock, like FIFO writes, and
        a WAIT consume counts as an engine write.
        """
        self._host_flags = (value & 0xFF, mask & 0xFF)

    def engine_flag_write(self, set_mask, clr_mask):
        self.flags = (self.flags | set_mask) & ~clr_mask & 0xFF
        self._eng_set |= set_mask
        self._eng_clr |= clr_mask

    def host_pop(self, engine):
        """Host reads the RX FIFO in clock `cycle`. None when empty.

        The freed entry is visible to the engine from the next clock.
        R18: emptiness is judged at the start of the clock.
        """
        eng = self.engines[engine]
        k = self._host_rx_pops[engine]
        if k >= len(eng.rx):
            return None
        self._host_rx_pops[engine] = k + 1
        return eng.rx[k]

    def lane_cfg(self, lane, addr, data):
        """Host lane config write in clock `cycle`, acting at its end."""
        self._lane_cfg.append((lane, addr, data))

    def write_cfg_word(self, engine, addr, data):
        """Engine config register write (architecture.md 3.1 layout)."""
        cfg = self.engines[engine].cfg
        data &= MASK32
        if addr == 0:
            cfg.entry = data & PC_MASK
        elif addr == 1:
            cfg.wrap_bottom = data & PC_MASK
            cfg.wrap_top = (data >> 16) & PC_MASK
        elif addr == 2:
            cfg.div = data & 0xFFFFFF
        else:
            bits = {0: 32, 1: 8, 2: 16, 3: 32}
            cfg.out_right = data & 1
            cfg.in_right = (data >> 1) & 1
            cfg.autopull = (data >> 2) & 1
            cfg.autopush = (data >> 3) & 1
            cfg.pull_bits = bits[(data >> 4) & 3]
            cfg.push_bits = bits[(data >> 6) & 3]
            cfg.side_base = (data >> 8) & 7
            cfg.side_count = (data >> 12) & 3
            cfg.out_base = (data >> 16) & 7
            cfg.in_base = (data >> 20) & 7
            # Code 3 also means 32; readback keeps the code as written
            # (V-26).
            cfg.codes = ((data >> 4) & 3, (data >> 6) & 3)

    def cfg_write(self, engine, addr, data):
        """Host config write in clock `cycle`, taking effect at its end
        (architecture.md 3.1)."""
        self._cfg_writes.append((engine, addr, data))

    def host_flag_write(self, set_mask, clr_mask):
        """`host_flag_set` and `host_flag_clr` in clock `cycle`
        (architecture.md 3.1): a set from either side wins over a clear
        from either side, engines see the change from the next clock."""
        self._host_flag_bits = (set_mask & 0xFF, clr_mask & 0xFF)

    def cfg_read_word(self, engine, addr):
        """`cfg_rdata` (architecture.md 3.1): the register in the write
        layout. PULL_BITS and PUSH_BITS of 32 read back as code 0."""
        cfg = self.engines[engine].cfg
        if addr == 0:
            return cfg.entry
        if addr == 1:
            return cfg.wrap_bottom | cfg.wrap_top << 16
        if addr == 2:
            return cfg.div
        code = {32: 0, 8: 1, 16: 2}
        pull, push = cfg.codes or (code[cfg.pull_bits], code[cfg.push_bits])
        return (cfg.out_right | cfg.in_right << 1 | cfg.autopull << 2
                | cfg.autopush << 3 | pull << 4
                | push << 6 | cfg.side_base << 8
                | cfg.side_count << 12 | cfg.out_base << 16
                | cfg.in_base << 20)

    # ------------------------------------------------------------ pins
    def pad_out(self, engine):
        """(out, oe) of the engine's 8 pins at the pads in clock `cycle`."""
        return self._out_hist[engine][0]

    # ------------------------------------------------------------ clock
    def step(self):
        c = self.cycle
        e = c & 3
        self._eng_set = self._eng_clr = 0
        self.trace = {'tick': 0, 'issue': 0, 'retire': 0, 'engine': e,
                      'pc': 0}
        # Lane line inputs: SE0 status follows them in this clock (V-34).
        for l in range(2):
            self.lanes[l].present(*self.lane_in[l])
        # Program memory port: this clock serves the engine whose slot is
        # c + 2. Its LD or ST access if it issued one in slot c - 2, else
        # its fetch (architecture.md 2 and 3.1, isa.md 4.7).
        k = (c + 2) & 3
        fe = self.engines[k]
        if fe.mem_req is not None:
            kind, addr, v = fe.mem_req
            fe.mem_req = None
            if kind == 'ld':
                fe.mem_word = self.mem[addr]
            else:
                self.mem[addr] = v      # at the end of this clock
        else:
            self.fetched[k] = self.mem[fe.pc]
        self.engines[e].slot(self._in_hist[e][0], c)
        self.last_lane_cmds = [(l, cmd) for l in range(2)
                               for cmd in self.lanes[l]._cmds]
        for l in range(2):
            self.lanes[l].step()
        for l, addr, data in self._lane_cfg:
            self.lanes[l].write_cfg(addr, data)
        self._lane_cfg = []
        for k in range(4):
            eng = self.engines[k]
            if self._host_rx_pops[k]:
                del eng.rx[:self._host_rx_pops[k]]
                self._host_rx_pops[k] = 0
            if self._host_tx[k]:
                eng.tx.extend(self._host_tx[k])
                self._host_tx[k] = []
        for k, addr, data in self._cfg_writes:
            self.write_cfg_word(k, addr, data)
        self._cfg_writes = []
        if self._host_flag_bits is not None:
            h_set, h_clr = self._host_flag_bits
            self._host_flag_bits = None
            self.flags = ((self.flags | h_set)
                          & ~(h_clr & ~(h_set | self._eng_set)) & 0xFF)
        if self._host_flags is not None:
            value, mask = self._host_flags
            self._host_flags = None
            h_set = value & mask
            h_clr = mask & ~value
            # R12: set wins over clear between the host and an engine EVT.
            self.flags = ((self.flags | h_set) & ~(h_clr & ~self._eng_set)
                          & 0xFF)
        for k in range(4):
            eng = self.engines[k]
            self._in_hist[k] = self._in_hist[k][1:] + [self.pad_in[k] & 0xFF]
            self._out_hist[k] = self._out_hist[k][1:] + [(eng.out, eng.oe)]
        self.cycle = c + 1

    def run(self, clocks, until=None):
        """Step `clocks` times, or until `until(model)` is true."""
        for _ in range(clocks):
            if until is not None and until(self):
                return
            self.step()
