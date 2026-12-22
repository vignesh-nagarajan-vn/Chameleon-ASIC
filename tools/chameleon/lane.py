"""Clock-level golden model of one Chameleon lane (architecture.md section 4).

Written from docs/architecture.md section 4 and docs/isa.md section 4.5
only (differentiator D6). Points the spec leaves open are logged as V-rows
in docs/ai-log.md; the choice made here is named at each place.

Interface, one call to `step()` per clock:

- Engines call the command methods (`push_tx`, `take_rx`, `write_mode`,
  `crc_reset`, `crc_emit`, `write_line`, `rx_arm`) during the clock. They
  act at the end of the clock (architecture.md 4.5, "Lane timing").
- The host writes configuration with `write_cfg(addr, data)`; it acts at
  the end of the clock too.
- `step(rx_p, rx_n)` ends the clock: the bit clock, the TX symbol, the RX
  sample and the commands of this clock.
- The register outputs (`status()`, `tx_room`, `rx_count`, `rx_data`,
  `crc_read()`, `crc_emit_ready()`, `tx_p`, `tx_n`, `tx_oe`) are the values
  after the last `step()`, which is what an engine sees in the next clock.

MicroPython-compatible subset: no dataclasses, no f-strings.
"""

import collections
MASK32 = 0xFFFFFFFF

# Status bits, architecture.md 4.3.
TX_IDLE, TX_READY, RX_AVAIL, SYNC, SE0, RX_IDLE, STUFF_ERR, CRC_OK = range(8)

# MODE bits, architecture.md 4.2.
M_TX_EN, M_RX_EN, M_CRC_TX, M_CRC_RX, M_STUFF = 0, 1, 2, 3, 4
M_DIFF, M_SYNC, M_LOOP, M_RX_INV, M_TX_INV = 7, 8, 9, 10, 11
CODEC_NRZ, CODEC_NRZI, CODEC_MAN_IEEE, CODEC_MAN_THOMAS = 0, 1, 2, 3

# Line states (isa.md 4.5, `line s`).
LINE_NORMAL, LINE_SE0, LINE_IDLE, LINE_ACTIVE = 0, 1, 2, 3

TX_CAP = 32
RX_CAP = 32
LDIV_MIN = 0x200          # 2.0 clocks (architecture.md 4.5)


def reverse_bits(v, width):
    r = 0
    for i in range(width):
        if (v >> i) & 1:
            r |= 1 << (width - 1 - i)
    return r


def crc_feed(reg, bit, poly):
    """One bit into a left-aligned CRC register (architecture.md 4.5)."""
    fb = ((reg >> 31) & 1) ^ (bit & 1)
    reg = (reg << 1) & MASK32
    if fb:
        reg ^= poly
    return reg & MASK32


class Preset:
    """One CRC configuration (architecture.md 3.1, preset A or B)."""

    def __init__(self):
        self.poly = 0
        self.init = 0
        self.xorout = 0
        self.residue = 0
        self.width_code = 0     # 5 bits, 0 means 32
        self.refout = 0

    @property
    def width(self):
        return self.width_code or 32

    def mask(self):
        """Register bits the CRC of this width occupies (31 down to 32 - w)."""
        w = self.width
        return (MASK32 << (32 - w)) & MASK32


class Lane:
    def __init__(self, index=0):
        self.index = index
        # Event counts for test coverage reports; not lane state.
        self.stats = collections.Counter()
        self.reset()

    # ------------------------------------------------------------ reset
    def reset(self):
        """Chip reset: every register 0 except LDIV (2.0)."""
        self.ldiv = LDIV_MIN
        self.presets = [Preset(), Preset()]
        self.stuff_n = 0
        self.stuff_kind = 0
        self.idle_bits = 0
        self.sync_pattern = 0
        self.sync_mask = 0
        self.mode = 0
        self.line = LINE_NORMAL
        # TX
        self.acc = 0
        self.txq = []          # entries: [bit, line, stuff, reset_preset]
        self.pending_reset = None   # preset of a TX reset waiting for a bit
        self.emit_pending = False   # an emit waiting for earlier bits
        self.emit_ahead = 0         # queued bits still ahead of it
        self.emit_stuff = 0
        self.crc_out = []      # CRC bits being sent, next first
        self.crc_out_stuff = 0
        self.tx_preset = 0
        self.tx_crc = 0        # chip reset: 0 and fed (architecture.md 4.5)
        self.tx_fed = True
        self.run_val = 0       # TX stuff run
        self.run_cnt = 0
        self.stuff_due = None  # value of a due stuff bit
        self.nrzi = 1          # NRZI level, before tx_inv
        self.half = 0          # Manchester: 0 first half, 1 second half
        self.sym = None        # symbol being sent (Manchester second half)
        self.busy = False      # a queued symbol's period has not ended
        # Line output registers: 0 at reset. They load at TX boundaries
        # (each half of a Manchester bit) and hold in between (V-39). A
        # symbol takes tx_inv and diff from MODE at its first boundary; a
        # Manchester second half keeps them (V-52). While tx_en is 0 they load
        # the idle line every clock (V-31).
        self.shown = (False, 1, 1, 0)   # (se0, level, second level, oe)
        self.half_now = 0
        self.sym_inv = 0        # tx_inv and diff of the symbol's first half
        self.sym_diff = 0
        self.tx_p = 0
        self.tx_n = 0
        self.tx_oe = 0
        # RX
        self.rx_preset = 0
        self.rx_crc = 0
        self.armed = False     # accepting after sync, since the first arm
        self.synced = False
        self.sync_sr = 0
        self.sync_count = 0    # decoded bits since rx arm (saturates at 16)
        self.rx_run_val = 0
        self.rx_run_cnt = 0
        self.rx_stuff_due = False
        self.stuff_err = False
        self.rxbuf = []        # first received bit at index 0
        self.dp_acc = 0        # DPLL accumulator (see _rx_clock)
        # Previous clock's RX line value. It resets to 1, the idle level, so
        # a line that is low after reset is an edge (V-49).
        self.prev_d = 1
        # RX bit periods since the last edge, saturating at 255. It resets
        # to 255 as architecture.md 4.5 first said, so RX_IDLE is 1 after
        # reset until an edge. V-32 measured 0 because its line was low
        # after reset, and that edge cleared the count (V-49).
        self.idle_cnt = 255
        # NRZI decoder: the previous sample resets to 1, the idle level, so
        # a first sample of 0 decodes as 0 (V-50, measured on the RTL).
        self.prev_sample = 1
        self.man_have = False  # Manchester decoder: a first half is held
        self.man_first = 0
        self.se0_now = 0
        self.raw = (0, 0)       # line inputs of this clock
        self._cmds = []

    # ------------------------------------------------------------ config
    def write_cfg(self, addr, data):
        """Lane config port (architecture.md 3.1), acting at once.

        Callers that model clock timing call this at the end of the clock.
        """
        data &= MASK32
        if addr == 0:
            self.ldiv = data & 0xFFFFFF
        elif 1 <= addr <= 4 or 8 <= addr <= 11:
            p = self.presets[0 if addr < 8 else 1]
            k = (addr - 1) % 8 if addr < 8 else addr - 8
            setattr(p, ('poly', 'init', 'xorout', 'residue')[k], data)
        elif addr == 5 or addr == 12:
            p = self.presets[0 if addr == 5 else 1]
            p.width_code = data & 0x1F
            p.refout = (data >> 5) & 1
            if addr == 5:
                self.stuff_n = (data >> 8) & 0xF
                self.stuff_kind = (data >> 12) & 3
                self.idle_bits = (data >> 16) & 0xFF
        elif addr == 6:
            self.sync_pattern = data & 0xFFFF
            self.sync_mask = (data >> 16) & 0xFFFF
        # 7 and 13 to 15 are reserved: ignored.

    # ------------------------------------------------------------ registers
    def m(self, bit):
        return (self.mode >> bit) & 1

    def codec(self):
        return (self.mode >> 5) & 3

    @property
    def tx_room(self):
        return TX_CAP - len(self.txq)

    @property
    def rx_count(self):
        return len(self.rxbuf)

    @property
    def rx_data(self):
        v = 0
        for i in range(len(self.rxbuf)):
            v |= self.rxbuf[i] << i
        return v

    def crc_emit_ready(self):
        return 0 if (self.emit_pending or self.crc_out) else 1

    def crc_read(self):
        """`IN crc` (architecture.md 4.5): the RX CRC after the final XOR and
        reflection of the RX preset."""
        p = self.presets[self.rx_preset]
        w = p.width
        v = (self.rx_crc ^ p.xorout) & MASK32
        if p.refout:
            return reverse_bits(v, 32)
        return v >> (32 - w)

    def tx_idle(self):
        return (not self.txq and self.stuff_due is None and not self.crc_out
                and not self.emit_pending and not self.busy)

    def status(self):
        p = self.presets[self.rx_preset]
        s = 0
        s |= int(self.tx_idle()) << TX_IDLE
        s |= int(self.tx_room >= 8) << TX_READY
        s |= int(len(self.rxbuf) >= 8) << RX_AVAIL
        s |= int(self.armed and self.synced) << SYNC
        s |= self.se0_now << SE0
        s |= int(self.idle_cnt >= self.idle_bits) << RX_IDLE
        s |= int(self.stuff_err) << STUFF_ERR
        # CRC_OK compares the bits of the CRC width (V-27).
        s |= int(((self.rx_crc ^ p.residue) & p.mask()) == 0) << CRC_OK
        return s

    # ------------------------------------------------------------ commands
    def push_tx(self, value, n):
        self._cmds.append(('push', value & MASK32, n))

    def take_rx(self, n):
        self._cmds.append(('take', n))

    def write_mode(self, m):
        self._cmds.append(('mode', m & 0x7FFF))

    def crc_reset(self, arg):
        self._cmds.append(('crc_reset', arg & 7))

    def crc_emit(self):
        self._cmds.append(('emit',))

    def write_line(self, s):
        self._cmds.append(('line', s & 3))

    def rx_arm(self):
        self._cmds.append(('arm',))

    # ------------------------------------------------------------ clock
    def present(self, rx_p, rx_n):
        """The line inputs of this clock, before any engine reads the status:
        SE0 status follows them in the same clock (V-34). In loop mode the RX
        reads the lane's own registered outputs (architecture.md 4.5)."""
        if self.m(M_LOOP):
            self.raw = (self.tx_p, self.tx_n)
        else:
            self.raw = (rx_p & 1, rx_n & 1)
        p, n = self.raw
        self.se0_now = int(self.m(M_DIFF) and not p and not n)

    def step(self, rx_p=None, rx_n=None):
        """One clock. Without arguments, the inputs given to present()."""
        if rx_p is not None:
            self.present(rx_p, rx_n)
        cmds = self._cmds
        self._cmds = []
        raw_p, raw_n = self.raw
        self._tx_clock()
        rx_cmds = [c for c in cmds if c[0] in ('crc_reset', 'arm', 'take')]
        self._rx_clock(raw_p, raw_n, rx_cmds)
        for c in cmds:
            self._apply(c)

    def _apply(self, c):
        k = c[0]
        if k == 'push':
            value, n = c[1], c[2]
            for i in range(n):
                e = [(value >> i) & 1, self.line, self.m(M_STUFF), None]
                if self.pending_reset is not None:
                    e[3] = self.pending_reset
                    self.pending_reset = None
                self.txq.append(e)
        elif k == 'mode':
            was = self.m(M_TX_EN)
            self.mode = c[1]
            if not self.m(M_TX_EN):
                self.acc = 0     # accumulator held at 0 while tx_en is 0
                # The rest of a Manchester symbol is dropped: with tx_en set
                # again the next symbol starts (V-52, measured on the RTL).
                self.half = 0
            elif not was:
                self.acc = 0
        elif k == 'line':
            self.line = c[1]
        elif k == 'crc_reset':
            arg = c[1]
            if arg & 1:
                # TX: marks the next bit queued after it; the last reset's
                # preset applies (isa.md 4.5).
                self.pending_reset = (arg >> 2) & 1
        elif k == 'emit':
            self.emit_pending = True
            self.emit_ahead = len(self.txq)
            self.emit_stuff = self.m(M_STUFF)
        # 'take', 'arm' and the RX half of 'crc_reset' act in _rx_clock.

    # ------------------------------------------------------------ TX
    def _boundary(self):
        """The TX bit clock (architecture.md 4.5): same divider as engines."""
        if not self.m(M_TX_EN):
            return False
        div = max(self.ldiv, LDIV_MIN)
        if self.acc < 0x100:
            self.acc += div - 0x100
            return True
        self.acc -= 0x100
        return False

    def _tx_clock(self):
        if not self._boundary():
            if not self.m(M_TX_EN):
                self._output()
            return
        manchester = self.codec() >= 2
        if manchester and self.half == 1:
            # Second half of the symbol started at the last boundary.
            self.half_now = 1
            self.half = 0
        else:
            self.shown = self._levels(self._next_symbol())
            self.half_now = 0
            self.half = 1 if manchester else 0
        self._output()

    def _next_symbol(self):
        """Pick the symbol for this boundary (architecture.md 4.5, "Symbol
        order"). Returns ('data', bit, kind) or ('line', state)."""
        p = self.presets[self.tx_preset]
        if self.stuff_due is not None:
            b = self.stuff_due
            self.stuff_due = None
            self.run_val, self.run_cnt = b, 1
            self.busy = True
            return ('data', b, 'stuff')
        if self.crc_out:
            b = self.crc_out.pop(0)
            self._count_run(b, self.crc_out_stuff)
            self.busy = True
            return ('data', b, 'crc')
        if self.emit_pending and self.emit_ahead == 0:
            self.emit_pending = False
            p = self.presets[self.tx_preset]
            v = (self.tx_crc ^ p.xorout) & MASK32
            self.crc_out = [(v >> (31 - i)) & 1 for i in range(p.width)]
            self.crc_out_stuff = self.emit_stuff
            self.tx_fed = False     # not fed until the next TX reset
            b = self.crc_out.pop(0)
            self._count_run(b, self.crc_out_stuff)
            self.busy = True
            return ('data', b, 'crc')
        if self.txq:
            bit, line, stuff, rst = self.txq.pop(0)
            if self.emit_pending:
                self.emit_ahead -= 1
            if rst is not None:
                self.tx_preset = rst
                self.tx_crc = self.presets[rst].init & MASK32
                self.tx_fed = True
            self.busy = True
            if line != LINE_NORMAL:
                self.run_cnt = 0
                return ('line', line)
            if self.m(M_CRC_TX) and self.tx_fed:
                self.tx_crc = crc_feed(self.tx_crc, bit,
                                       self.presets[self.tx_preset].poly)
            self._count_run(bit, stuff)
            return ('data', bit, 'queue')
        self.busy = False
        self.run_cnt = 0
        return ('line', self.line)

    def _count_run(self, b, stuff):
        if not stuff:
            self.run_cnt = 0
            return
        if self.run_cnt and b == self.run_val:
            self.run_cnt += 1
        else:
            self.run_val, self.run_cnt = b, 1
        n = self.stuff_n
        if stuff and n and self.run_cnt == n and self._counted(self.run_val,
                                                               self.stuff_kind):
            self.stuff_due = 1 - self.run_val

    @staticmethod
    def _counted(v, kind):
        if kind == 0:
            return v == 1
        if kind == 1:
            return v == 0
        return True

    def _levels(self, sym):
        """Line levels of a symbol, before tx_inv: (se0, first half, second
        half, oe). Encoder state (NRZI level) moves here, at the boundary."""
        codec = self.codec()
        if sym[0] == 'line':
            state = sym[1]
            if state == LINE_SE0:
                # After SE0 the NRZI level is 1, the idle level, whatever it
                # was before (V-52, measured on the RTL; USB resumes from J).
                self.nrzi = 1
                return (True, 0, 0, 1)
            level = 0 if state == LINE_ACTIVE else 1
            self.nrzi = level
            oe = 1 if (self.busy or state != LINE_NORMAL) else 0
            return (False, level, level, oe)
        bit = sym[1]
        # The NRZI level moves with every data bit whatever the codec, so a
        # switch to NRZI continues from it (V-52, measured on the RTL).
        if bit == 0:
            self.nrzi ^= 1
        if codec == CODEC_NRZ:
            return (False, bit, bit, 1)
        if codec == CODEC_NRZI:
            return (False, self.nrzi, self.nrzi, 1)
        # Manchester: codec 2 sends 0 as high then low (IEEE 802.3), codec 3
        # the opposite (architecture.md 4.2).
        first = (1 - bit) if codec == CODEC_MAN_IEEE else bit
        return (False, first, 1 - first, 1)

    def _output(self):
        """Load the line output registers (architecture.md 4.5, TX line)."""
        tx_inv = self.m(M_TX_INV)
        diff = self.m(M_DIFF)
        if not self.m(M_TX_EN):
            p = 1 ^ tx_inv
            self.tx_p, self.tx_n, self.tx_oe = p, (1 - p) if diff else 0, 0
            return
        se0, l1, l2, oe = self.shown
        if self.half_now:
            # A Manchester second half keeps the tx_inv and diff of its
            # symbol's first half (V-52, measured on the RTL; V-39 had
            # assumed each half reads MODE).
            tx_inv, diff = self.sym_inv, self.sym_diff
        else:
            self.sym_inv, self.sym_diff = tx_inv, diff
        if se0:
            self.tx_p, self.tx_n = 0, 0
        else:
            p = (l2 if self.half_now else l1) ^ tx_inv
            self.tx_p, self.tx_n = p, (1 - p) if diff else 0
        self.tx_oe = oe

    # ------------------------------------------------------------ RX
    def _rx_clock(self, raw_p, raw_n, cmds):
        # An RX crc reset acts before the bit received in its clock
        # (architecture.md 4.5), and so does a take (V-29). An rx arm acts
        # after it: the arm clears what that bit did, except to the CRC
        # (V-36).
        for c in cmds:
            if c[0] == 'crc_reset' and c[1] & 2:
                self.rx_preset = (c[1] >> 2) & 1
                self.rx_crc = self.presets[self.rx_preset].init & MASK32
            elif c[0] == 'take':
                del self.rxbuf[:c[1]]
        self._rx_line(raw_p)
        if any(c[0] == 'arm' for c in cmds):
            self.rxbuf = []
            # The arm also drops a held Manchester first half, also one
            # sampled in this clock; NRZI keeps its previous sample (V-50,
            # measured on the RTL).
            self.man_have = False
            self.synced = not self.m(M_SYNC)
            self.stuff_err = False
            self.sync_sr = 0
            self.sync_count = 0
            self.armed = True
            self.rx_run_cnt = 0
            self.rx_stuff_due = False

    def _rx_line(self, raw_p):
        d = raw_p ^ self.m(M_RX_INV)
        edge = d != self.prev_d
        self.prev_d = d
        if not self.m(M_RX_EN):
            # RX off (V-49, measured on the RTL): an edge still clears the
            # idle count, and the DPLL phase restarts, so the first clock
            # with RX on ends a period, which the idle count counts.
            if edge:
                self.idle_cnt = 0
            self.dp_acc = 0
            return
        div = max(self.ldiv, LDIV_MIN)
        sample = None
        # DPLL (architecture.md 4.5). The phase is an accumulator like the
        # engines' divider: a clock that starts with acc < 0x100 ends a
        # period. A used edge starts a period in its own clock, so the next
        # boundaries fall at edge + LDIV, edge + 2 LDIV (V-33). The window
        # as the RTL has it (V-35) compares whole clocks only: with
        # n = floor(LDIV), q = floor(LDIV / 4) and a = floor(acc) at the
        # start of the clock, an edge is used when a < q (late in the
        # period, boundary clocks included) or a >= n - q (early in the
        # period), and at any phase while RX_IDLE is 1. Any edge clears the
        # idle count, also in a boundary clock.
        if edge:
            a, n, q = self.dp_acc >> 8, div >> 8, div >> 10
            near = a < q or a >= n - q
            rx_idle = self.idle_cnt >= self.idle_bits
            self.idle_cnt = 0
            if rx_idle or near:
                self.dp_acc = div - 0x100
                return
            if self.dp_acc < 0x100:
                self.dp_acc += div - 0x100
                return
        if self.dp_acc < 0x100:
            self.dp_acc += div - 0x100
            if self.idle_cnt < 255:
                self.idle_cnt += 1
        else:
            # The sample point (V-37): the clock that starts with
            # floor(acc) = floor(floor(LDIV) / 2) clocks left in the period,
            # so the first sample after a used edge is
            # ceil(floor(LDIV) / 2) clocks after it.
            if (self.dp_acc >> 8) == (div >> 9):
                sample = d
            self.dp_acc -= 0x100
        if sample is None:
            return
        self.stats['samples'] += 1
        bit = self._decode(sample)
        if bit is None:
            return
        self._rx_bit(bit)

    def _decode(self, s):
        # Both decoders track every sample whatever the codec, so a codec
        # change keeps their state: the NRZI previous sample and a held
        # Manchester first half (V-50, measured on the RTL).
        nrzi = 1 if s == self.prev_sample else 0
        self.prev_sample = s
        man = None
        if not self.man_have:
            self.man_have = True
            self.man_first = s
        elif s == self.man_first:
            # Equal halves: drop the first and keep this one as a first half.
            pass
        else:
            self.man_have = False
            man = self.man_first
            if self.codec() == CODEC_MAN_IEEE:
                man = 1 - man
        codec = self.codec()
        if codec == CODEC_NRZ:
            return s
        if codec == CODEC_NRZI:
            return nrzi
        return man

    def _rx_bit(self, b):
        self.stats['decoded bits'] += 1
        if not self.armed:
            return
        if not self.synced:
            self.sync_sr = ((self.sync_sr << 1) | b) & 0xFFFF
            if self.sync_count < 16:
                self.sync_count += 1
            valid = (1 << self.sync_count) - 1
            mask = self.sync_mask
            # A match needs MODE sync set now, not only at rx arm: with sync
            # cleared after the arm, SYNC never sets (V-50, measured on the
            # RTL). The shift register fills either way.
            if self.m(M_SYNC) and (mask & ~valid) == 0 and (
                    self.sync_sr & mask) == (self.sync_pattern & mask):
                self.synced = True
                # The destuffer starts with the last pattern bit as a run of
                # one (architecture.md 4.5).
                self.rx_run_val, self.rx_run_cnt = b, 1
                self.rx_stuff_due = self._rx_stuff_check()
            return
        # Whether this bit is a stuff bit is decided when it arrives, from
        # the run and the current MODE and stuff settings, so a STUFF or
        # STUFF_N change between bits applies to the next bit (V-50,
        # measured on the RTL).
        self.rx_stuff_due = self._rx_stuff_check()
        if self.rx_stuff_due:
            self.rx_stuff_due = False
            if b == self.rx_run_val:
                self.stuff_err = True
                self.rx_run_cnt += 1
            else:
                self.rx_run_val, self.rx_run_cnt = b, 1
            self.rx_stuff_due = self._rx_stuff_check()
            return
        if self.rx_run_cnt and b == self.rx_run_val:
            self.rx_run_cnt += 1
        else:
            self.rx_run_val, self.rx_run_cnt = b, 1
        self.rx_stuff_due = self._rx_stuff_check()
        if self.m(M_CRC_RX):
            self.rx_crc = crc_feed(self.rx_crc, b,
                                   self.presets[self.rx_preset].poly)
        self.stats['data bits'] += 1
        if len(self.rxbuf) < RX_CAP:
            self.rxbuf.append(b)

    def _rx_stuff_check(self):
        n = self.stuff_n
        return bool(self.m(M_STUFF) and n and self.rx_run_cnt == n
                    and self._counted(self.rx_run_val, self.stuff_kind))
