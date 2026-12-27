"""Open-drain I2C bus partners written from the I2C specification (NXP
UM10204), for program tests on the golden model and chip tests on the RTL.
They share no code with the Chameleon programs they test.

Both models are stepped once per chip clock with the resolved bus `(scl, sda)`
(1 is high) and return what they pull low, `(scl_low, sda_low)`. The caller
resolves the bus: a line is high unless some device pulls it low.
"""


class Controller:
    """Bit-banged controller. `ops` is a list of ('start',), ('stop',),
    ('write', byte) and ('read', ack). A repeated START is a 'start' after a
    byte. It honors clock stretching: after releasing SCL it waits for SCL to
    read high before timing the high half. Results go to `log`:
    ('write', byte, acked) and ('read', byte)."""

    def __init__(self, ops, half=80):
        self.half = half
        self.log = []
        self.scl_low = self.sda_low = False
        self.bus = (1, 1)
        self.done = False
        self._gen = self._run(list(ops))

    def step(self, bus):
        self.bus = bus
        if not self.done:
            try:
                next(self._gen)
            except StopIteration:
                self.done = True
        return self.scl_low, self.sda_low

    def _wait(self, n):
        for _ in range(n):
            yield

    def _release_scl(self):
        self.scl_low = False
        yield
        while not self.bus[0]:
            yield

    def _clock(self, sda_low):
        """One bit: set SDA while SCL is low, then a high half. Returns the
        SDA level sampled in the middle of the high half."""
        self.sda_low = bool(sda_low)
        yield from self._wait(self.half)
        yield from self._release_scl()
        yield from self._wait(self.half // 2)
        bit = self.bus[1]
        yield from self._wait(self.half - self.half // 2)
        self.scl_low = True
        return bit

    def _run_stop(self):
        self.sda_low = True
        yield from self._wait(self.half)
        yield from self._release_scl()
        yield from self._wait(self.half)
        self.sda_low = False            # SDA rises while SCL is high
        yield from self._wait(self.half)

    def _run(self, ops):
        yield from self._wait(self.half)
        for op in ops:
            if op[0] == 'start':
                if self.scl_low:        # repeated START: SDA high, SCL high
                    self.sda_low = False
                    yield from self._wait(self.half)
                    yield from self._release_scl()
                yield from self._wait(self.half)
                self.sda_low = True     # SDA falls while SCL is high
                yield from self._wait(self.half)
                self.scl_low = True
            elif op[0] == 'stop':
                yield from self._run_stop()
            elif op[0] == 'write':
                byte = op[1]
                for i in range(7, -1, -1):
                    yield from self._clock(not (byte >> i) & 1)
                ack = yield from self._clock(False)
                self.log.append(('write', byte, ack == 0))
            elif op[0] == 'read':
                value = 0
                for _ in range(8):
                    value = (value << 1) | (yield from self._clock(False))
                self.log.append(('read', value))
                if op[1] == 'stop':     # acknowledge and STOP in one clock
                    yield from self._run_stop()
                else:
                    yield from self._clock(op[1])
            else:
                raise ValueError(op)


class Target:
    """Target at a 7-bit `address` with a 256-byte register file and an
    auto-incremented pointer, like a 24xx EEPROM: the first byte of a write
    sets the pointer, later bytes store; reads return bytes from the pointer.
    With `stretch`, it holds SCL low for that many clocks before each byte
    it sends."""

    def __init__(self, address, regs=None, stretch=0):
        self.address = address
        self.regs = list(regs) if regs else [0] * 256
        self.stretch = stretch
        self.pointer = 0
        self.scl_low = self.sda_low = False
        self.prev = (1, 1)
        self.mode = None
        self.count = self.shift = 0
        self.first = self.after_address = self.nack = False
        self.starts = self.stops = self.stretches = 0
        self.stretch_left = 0
        self.byte = 0

    def step(self, bus):
        scl, sda = bus
        pscl, psda = self.prev
        self.prev = bus
        if self.stretch_left:
            self.stretch_left -= 1
            self.scl_low = self.stretch_left > 0
        if scl and pscl and psda != sda:
            self.sda_low = False
            if not sda:
                self.starts += 1
                self.mode, self.count, self.shift = 'address', 0, 0
            else:
                self.stops += 1
                self.mode = None
            return self.scl_low, self.sda_low
        if self.mode not in ('address', 'write', 'read'):
            return self.scl_low, self.sda_low
        if not pscl and scl:
            if self.count < 8:
                self.shift = ((self.shift << 1) | sda) & 0xFF
            else:
                self.nack = bool(sda)
            self.count += 1
        elif pscl and not scl:
            self._falling()
        return self.scl_low, self.sda_low

    def _falling(self):
        if self.count == 8:
            if self.mode == 'address':
                if self.shift >> 1 != self.address:
                    self.mode = None
                    return
                self.mode = 'read' if self.shift & 1 else 'write'
                self.first = self.after_address = True
                self.sda_low = True              # ACK the address
            elif self.mode == 'write':
                if self.first:
                    self.pointer = self.shift
                    self.first = False
                else:
                    self.regs[self.pointer] = self.shift
                    self.pointer = (self.pointer + 1) & 0xFF
                self.sda_low = True              # ACK the byte
            else:
                self.sda_low = False             # the controller's ACK bit
        elif self.count == 9:
            self.count, self.shift = 0, 0
            if self.mode == 'write':
                self.sda_low = False
            elif self.after_address or not self.nack:
                self.after_address = False
                self.byte = self.regs[self.pointer]
                self.pointer = (self.pointer + 1) & 0xFF
                self.sda_low = not (self.byte >> 7) & 1
                if self.stretch:
                    self.stretch_left = self.stretch
                    self.scl_low = True
                    self.stretches += 1
            else:
                self.sda_low = False             # NACK: wait for STOP or START
                self.mode = 'done'
        elif self.mode == 'read' and 1 <= self.count <= 7:
            self.sda_low = not (self.byte >> (7 - self.count)) & 1
