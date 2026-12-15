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

Lanes are a stub (`LaneStub`) with the documented status bits and queue
interfaces; full lane modeling comes later.
"""

from . import isa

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
        self.update(**kw)

    def update(self, **kw):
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


class LaneStub:
    """Lane placeholder: queues and status bits only (architecture.md 4).

    The TX queue only drains when a test calls `drain_tx`; RX bits arrive
    only through `feed_rx`. CRC values are whatever the test sets.
    """

    TX_CAP = 32
    RX_CAP = 32

    def __init__(self):
        self.mode = 0
        self.line = 0
        self.txq = []          # bits, first to send at index 0
        self.rxq = []          # bits, first received at index 0
        self.crc_width = 16
        self.crc_tx_out = 0    # TX CRC after reflection and final XOR
        self.crc_rx_out = 0    # RX CRC after reflection and final XOR
        self.crc_resets = []   # log of `lane crc reset` arguments
        self.rx_arms = 0
        self.flags = 0         # SYNC .. CRC_OK, set by tests

    # engine side
    def tx_room(self, n):
        return len(self.txq) + n <= self.TX_CAP

    def push_tx(self, value, n):
        for i in range(n):
            self.txq.append((value >> i) & 1)

    def rx_count(self):
        return len(self.rxq)

    def peek_rx(self, n):
        v = 0
        for i in range(n):
            v |= self.rxq[i] << i
        return v

    def pop_rx(self, n):
        v = self.peek_rx(n)
        del self.rxq[:n]
        return v

    def crc_reset(self, which):
        self.crc_resets.append(which)

    def crc_emit(self):
        self.push_tx(self.crc_tx_out, self.crc_width)

    def rx_arm(self):
        self.rxq = []
        self.flags &= ~((1 << SYNC) | (1 << STUFF_ERR))
        self.rx_arms += 1

    def status(self):
        s = self.flags & ~0x07
        if not self.txq:
            s |= 1 << TX_IDLE
        if self.tx_room(8):
            s |= 1 << TX_READY
        if len(self.rxq) >= 8:
            s |= 1 << RX_AVAIL
        return s & 0xFF

    # test side
    def drain_tx(self, n=None):
        n = len(self.txq) if n is None else n
        out = self.txq[:n]
        del self.txq[:n]
        return out

    def feed_rx(self, bits):
        for b in bits:
            if len(self.rxq) < self.RX_CAP:
                self.rxq.append(b & 1)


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
        self.cmds = {}         # pending host commands: name -> pulse clock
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

    def command(self, name, clock):
        """Record a host command pulse in `clock` (see Model.command).

        R15: each command has its own pending flag; a repeated pulse keeps
        the flag set.
        """
        if name not in COMMANDS:
            raise ValueError('unknown engine command %r' % name)
        if name not in self.cmds:
            self.cmds[name] = clock

    def _due_command(self, clock):
        """The command that takes effect in this slot clock, or None.

        A flag pulsed before `clock` is due (R14: one pulsed in this very
        slot clock waits for the next). R15: start wins over stop, which
        wins over resume. V-21: all due flags clear, losers included.
        """
        due = [n for n in self.cmds if self.cmds[n] < clock]
        if not due:
            return None
        for n in due:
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
                d = isa.decode(self.m.mem[self.pc])
                if d['illegal'] is not None:
                    self._halt(ILLEGAL, d['illegal'])
                    return
                self.cur = d
                self.issues += 1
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
        if hold:
            if src == 3 and (arg >> 3) & 1:
                if pol:
                    self.m.engine_flag_write(0, 1 << idx)
                else:
                    self.m.engine_flag_write(1 << idx, 0)
            self._advance()
            return True
        if d['tmo_en']:
            if self.wait_tmo == 0:
                self.t = 1
                self._advance()
                return True
            self.wait_tmo -= 1
        return False

    def _out(self, d):
        n = d['n'] or 32
        dst = d['dst']
        need_pull = self.cfg.autopull and self.osr_bits == 0
        if need_pull and not self.tx:
            return False
        if dst == 5 and not self.lane().tx_room(n):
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
            return self.lane().peek_rx(n)
        if src == 5:
            return self.lane().crc_rx_out & MASK32
        if src == 6:
            return self.osr
        return self.m.cycle & MASK32

    def _in(self, d):
        n = d['n'] or 32
        src = d['src']
        if src == 4 and self.lane().rx_count() < n:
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
            self.lane().pop_rx(n)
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
            self.lane().mode = arg
        elif sub == 2:
            self.lane().crc_reset(arg & 3)
        elif sub == 3:
            lane = self.lane()
            if not lane.tx_room(lane.crc_width):
                return False
            lane.crc_emit()
        elif sub == 4:
            self.lane().line = arg & 3
        else:
            self.lane().rx_arm()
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
        self.flags = 0
        self.cycle = 0
        self.irqs = []
        # What the slot engine did in the last clock (arch 3.1 trace port).
        self.trace = {'tick': 0, 'issue': 0, 'retire': 0, 'engine': 0,
                      'pc': 0}
        self.lanes = [LaneStub(), LaneStub()]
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
        self.engines[e].slot(self._in_hist[e][0], c)
        for k in range(4):
            eng = self.engines[k]
            if self._host_rx_pops[k]:
                del eng.rx[:self._host_rx_pops[k]]
                self._host_rx_pops[k] = 0
            if self._host_tx[k]:
                eng.tx.extend(self._host_tx[k])
                self._host_tx[k] = []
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
