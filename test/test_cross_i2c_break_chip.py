"""Cross test of programs/i2c_break by a session that has not read the program,
its host helper or its first test. Sources: the program's README, and the I2C
bus rules of NXP UM10204 (from knowledge, the document was not opened). START,
STOP, repeated START, stable data, ACK and NACK were read in TI SLVA704A
sections 2.1 to 2.3. The Fast-mode bus-free time (1.3 us), STOP setup (0.6 us)
and data setup (0.1 us) and the Standard-mode bus-free time (4.7 us) were seen
in search extracts of TI data sheets (TPS65023B, MCF8316A), the other limits not.

The controller, the devices, the line decoder and the electrical checks below
are written for this file. Each line has a pull-up with its own rise time."""

import os

import cocotb
from cocotb.triggers import Timer

from test import reset
from blind_bench import Bench, bidir, out, rng

from chameleon import asm, host, wirebreak

UP, DN = (bidir(0), bidir(1)), (bidir(2), bidir(3))     # (SCL, SDA)
IRQ = out(6)
# UM10204 table 10, in us.
FAST = dict(low=1.3, high=0.6, hd_sta=0.6, su_sta=0.6, su_sto=0.6, buf=1.3, su_dat=0.1)
STANDARD = dict(low=4.7, high=4.0, hd_sta=4.0, su_sta=4.7, su_sto=4.0, buf=4.7, su_dat=0.25)
SDA_RISE = 0.426, 1.421        # us until 70 %, with 300 ns (Fast) and 1000 ns (Standard) from 30 to 70 %
CLOCK = 0.0167


class Wires(Bench):
    """Open-drain lines that fall at once and rise after a time per line."""

    def __init__(self, dut, spi, rise):
        self.rise, self.mine = rise, {}
        self.up, self.turn = {p: True for p in rise}, {p: 0 for p in rise}
        self.waiting = set()
        super().__init__(dut, spi, od=list(rise))

    def _update(self):
        drive, oe = int(self.dut.uio_out.value), int(self.dut.uio_oe.value)
        for p in self.rise:
            k = p - 8
            if self.mine.get(p) == 0 or oe >> k & 1 and not drive >> k & 1:
                self.up[p] = False
                self.turn[p] += 1
                self.waiting.discard(p)
            elif not self.up[p] and p not in self.waiting:
                self.waiting.add(p)
                cocotb.start_soon(self._rise(p, self.turn[p]))
            self.ext[p] = None if self.up[p] else 0
        super()._update()

    async def _rise(self, p, turn):
        await Timer(max(1, round(self.rise[p] * 1e6)), unit='ps')
        if self.turn[p] == turn:
            self.waiting.discard(p)
            self.up[p] = True
            self._update()

    def drive(self, pin, level):
        self.mine[pin] = level
        self._update()


class Controller:
    """An I2C controller that waits for SCL to be high (clock stretching). It
    logs what it learned: 'S', 'P' and (byte, acknowledged)."""

    def __init__(self, b, r, t, slow=0.0, limit=2000):
        self.b, self.r, self.t = b, r, t
        self.slow, self.limit = slow, limit
        self.busy, self.free, self.log = False, -1e9, []

    async def low(self, sda):
        """The low half of a clock pulse, with SDA set somewhere in it."""
        b, t = self.b, self.t
        extra = self.r.uniform(1, 40) if self.r.random() < self.slow else 0
        hold = self.r.uniform(0.02, t['low'] - t['su_dat'] - 0.35)
        await b.wait(hold)
        b.drive(UP[1], None if sda else 0)
        await b.wait(t['low'] - hold + extra)
        b.drive(UP[0], None)
        assert await b.until(UP[0], 1, self.limit) is not None, 'SCL of the controller stays low'

    async def bit(self, level=1):
        await self.low(level)
        extra = self.r.uniform(1, 40) if self.r.random() < self.slow else 0
        await self.b.wait(self.t['high'] + extra)
        value = self.b.pin(UP[1])
        self.b.drive(UP[0], 0)
        return value

    async def start(self):
        b, t = self.b, self.t
        if self.busy:
            await self.low(1)
            assert b.pin(UP[1]), 'SDA is held low before a repeated START'
            await b.wait(t['su_sta'])
        else:
            await b.wait(max(0.001, self.free + t['buf'] - b.us()))
        assert b.pin(UP[0]) and b.pin(UP[1]), 'the bus is not free'
        b.drive(UP[1], 0)
        await b.wait(t['hd_sta'])
        b.drive(UP[0], 0)
        self.busy = True
        self.log.append('S')

    async def stop(self):
        await self.low(0)
        await self.b.wait(self.t['su_sto'])
        self.b.drive(UP[1], None)
        assert await self.b.until(UP[1], 1, 5) is not None, 'SDA is held low after STOP'
        self.busy, self.free = False, self.b.us()
        self.log.append('P')

    async def write(self, byte):
        for k in range(7, -1, -1):
            await self.bit(byte >> k & 1)
        ack = not await self.bit()
        self.log.append((byte, ack))
        return ack

    async def read(self, ack):
        value = 0
        for _ in range(8):
            value = value << 1 | await self.bit()
        await self.bit(not ack)
        self.log.append((value, bool(ack)))
        return value

    async def transfer(self, *parts):
        """Parts joined by repeated START: (address, bytes to write) or
        (address, number of bytes to read). Ends at the first refusal. Returns
        the bytes read and the number of bytes acknowledged."""
        got, acked = [], 0
        for address, what in parts:
            await self.start()
            read = isinstance(what, int)
            if not await self.write(address << 1 | read):
                break
            acked += 1
            if read:
                got += [await self.read(k < what - 1) for k in range(what)]
                continue
            for byte in what:
                if not await self.write(byte):
                    await self.stop()
                    return got, acked
                acked += 1
        await self.stop()
        return got, acked


class Devices:
    """Register devices on the downstream bus: {address: bytearray(256)}. The
    first byte written sets the pointer, which counts up. `refuse` gives the
    number of the data byte after the pointer that a device does not
    acknowledge. SDA moves 0.05 to 0.55 us after SCL falls."""

    def __init__(self, b, r, regs, stretch=0.0, longest=20, refuse=None):
        self.b, self.r, self.regs = b, r, regs
        self.stretch, self.longest, self.refuse = stretch, longest, refuse or {}
        self.pointer = {a: 0 for a in regs}
        self.turn = 0
        cocotb.start_soon(self.run())

    def put(self, level):
        self.turn += 1

        async def later(turn, delay):
            await self.b.wait(delay)
            if self.turn == turn:
                self.b.drive(DN[1], None if level else 0)
        cocotb.start_soon(later(self.turn, self.r.uniform(0.05, 0.55)))

    async def hold(self):
        self.b.drive(DN[0], 0)
        await self.b.wait(self.r.uniform(2, self.longest))
        self.b.drive(DN[0], None)

    async def run(self):
        b = self.b
        scl, sda = 1, 1
        state, count, shift, ack, who, data = None, 0, 0, False, None, 0
        while True:
            await b.changed.wait()
            c, d = b.pin(DN[0]), b.pin(DN[1])
            was, scl, sda = (scl, sda), c, d
            if c and was[0] and d != was[1]:
                self.turn += 1
                b.drive(DN[1], None)
                state, count, shift = (None if d else 'address'), 0, 0
            elif c and not was[0]:
                count += 1
                if count <= 8:
                    shift = shift << 1 | d
                elif state == 'read':
                    ack = not d
            elif not c and was[0] and state:
                if self.r.random() < self.stretch:
                    cocotb.start_soon(self.hold())
                if state == 'read' and count < 8:
                    if count:
                        self.put(data >> (7 - count) & 1)
                    continue
                if count == 8:
                    if state == 'read':
                        self.put(1)
                        continue
                    if state == 'address':
                        who = shift >> 1
                        ack = who in self.regs
                    elif state == 'pointer':
                        ack, self.pointer[who] = True, shift
                        number = 0
                    elif state == 'write':
                        ack = number != self.refuse.get(who)
                        number += 1
                        if ack:
                            self.regs[who][self.pointer[who]] = shift
                            self.pointer[who] = self.pointer[who] + 1 & 255
                    self.put(not ack)
                elif count == 9:
                    if state == 'address' and ack:
                        state = 'read' if shift & 1 else 'pointer'
                    elif state == 'pointer':
                        state = 'write'
                    elif not ack:
                        state = None
                    count, shift = 0, 0
                    if state == 'read':
                        data = self.regs[who][self.pointer[who]]
                        self.pointer[who] = self.pointer[who] + 1 & 255
                        self.put(data >> 7)
                    else:
                        self.put(1)


def decode(b, bus, start=0):
    """What a listener sees on a bus: the list of 'S', 'P' and (byte, ack), and
    the number of clock pulses in the byte that is not complete."""
    log, bits, was = [], [], (1, 1)
    for t, value in b.trace:
        c, d = value >> bus[0] & 1, value >> bus[1] & 1
        if t / 1e6 < start:
            was = c, d
            continue
        if c and was[0] and d != was[1]:
            log.append('P' if d else 'S')
            bits = []
        elif c and not was[0]:
            bits.append(d)
            if len(bits) == 9:
                log.append((int(''.join(map(str, bits[:8])), 2), not bits[8]))
                bits = []
        was = c, d
    return log, len(bits)


def electrical(b, bus, t, start):
    """The shortest of each time of UM10204 table 10 on a bus, checked against
    the limits `t`. Data that moves while SCL is high shows in decode()."""
    found = {k: [] for k in t}
    fall = rise = -1e9
    moved = stop = -1e9
    was = (1, 1)
    began = False                       # the last START has no SCL fall yet
    ready = False                       # the last SDA edge was in this low phase
    for now, value in b.trace:
        now /= 1e6
        c, d = value >> bus[0] & 1, value >> bus[1] & 1
        if now >= start and (c, d) != was:
            if c and was[0] and d != was[1]:
                if d:
                    found['su_sto'].append(now - rise)
                    stop = now
                else:
                    found['su_sta'].append(now - rise)
                    found['buf'].append(now - stop)
                    moved, began = now, True
            elif was[0] and not c:
                found['high'].append(now - rise)
                if began:
                    found['hd_sta'].append(now - moved)
                fall, began, ready = now, False, False
                if d != was[1]:
                    moved, ready = now, True
            elif c and not was[0]:
                found['low'].append(now - fall)
                rise = now
                if d != was[1]:
                    found['su_dat'].append(0)
                elif ready:
                    found['su_dat'].append(now - moved)
            elif d != was[1]:
                moved, ready = now, True
        was = c, d
    found = {k: min(v, default=1e9) for k, v in found.items()}
    b.dut._log.info('%s: %s', 'upstream' if bus == UP else 'downstream',
                    {k: round(v, 3) for k, v in found.items() if v < 1e6})
    for k, limit in t.items():
        assert found[k] >= limit - 1.5 * CLOCK, (bus, k, found[k], limit)


def traced(log):
    """The trace the README promises for what a bus carried."""
    words, pointer, index, address = [], 0, 0, None
    first = False
    for x in log:
        if x == 'S':
            address = None
        elif x != 'P':
            if address is None:
                address, first, index = x[0], not x[0] & 1, 0
            elif first:
                pointer, first = x[0], False
            else:
                words.append(address << 24 | pointer << 16 | index << 8 | x[0])
                index += 1
    return words


def forwarded(log):
    """What the device side has to show of a controller's log: all of it but a
    START whose address was cut off, because the chip passes on whole bytes."""
    out_, on = [], False
    for k, x in enumerate(log):
        if x == 'S' and (k + 1 == len(log) or isinstance(log[k + 1], str)):
            continue
        if x != 'P' or on:
            out_.append(x)
        on = x != 'P' and (on or x == 'S')
    return out_


def passed_on(up, dn):
    """The bytes as the receiver got them, for the trace: writes as the device
    saw them, reads as the controller did (seen, the README does not say)."""
    out_, address = [], None
    for u, d in zip(up, dn):
        if u == 'S':
            address = None
        elif u != 'P' and address is None:
            address = u[0]
        elif u != 'P':
            u = u if address & 1 else d
        out_.append(u)
    return out_


class Rig:
    """Chip, program, controller, devices and the host's side."""

    async def begin(self, dut, name, regs, t=FAST, down=FAST, halfbit=20, slow=0.0,
                    drain=True, rise=None, **devices):
        self.r = r = rng('i2c break ' + name)
        self.t, self.down = t, down
        rise = rise or {p: r.uniform(0.02, 0.28) for p in UP + DN}
        allow = 0
        if os.environ.get('SLOW_SDA'):      # up or down: SDA of that bus as slow as I2C allows, all else fast
            allow = SDA_RISE[t is STANDARD]
            up = os.environ['SLOW_SDA'] == 'up'
            rise = dict.fromkeys(UP + DN, 0.02) | ({UP[1]: allow} if up else {DN[1]: SDA_RISE[down is STANDARD]})
        self.b = b = Wires(dut, await reset(dut), rise)
        pins = list(UP + DN)
        self.prog = await b.load(0, 'i2c_break/i2c_break.cham', 1 / 15, outs=pins, ins=pins,
                                 od=pins, out_right=False, in_right=False, out_base=3, in_base=1)
        await b.spi.write(host.X_FILTER_UI,
                          list(host.filter_words({host.in_pin_uio(k): 8 for k in range(4)})))
        # The host reads one word ahead: the word after the program must exist.
        await b.spi.write(self.prog.base + len(self.prog.words), [0])
        await self.poke('halfbit', halfbit)
        for slot in range(wirebreak.SLOTS):
            await self.slot(wirebreak.empty(self.prog, slot))
        await b.spi.write(host.global_addr(host.G_IRQ_MASK), [1])
        self.regs = regs
        # su_dat and buf count from the moment when SDA is high, so a controller begins earlier on a slow wire
        self.c = Controller(b, r, dict(t, su_dat=t['su_dat'] + allow, buf=t['buf'] + allow), slow)
        self.d = Devices(b, r, regs, **devices)
        self.stops, self.rx, self.traced = [], [], drain
        await b.start(0)
        await b.wait(10)
        if drain:
            cocotb.start_soon(self.drain())
        return self

    async def poke(self, label, word):
        await self.b._host(self.b.spi.write, self.prog.labels[label], [word])

    async def peek(self, label):
        return (await self.b._host(self.b.spi.read, self.prog.labels[label], 1))[0]

    async def slot(self, slot):
        """Write one slot in the order that is safe while the bus runs."""
        for address, part in wirebreak.writes(*slot):
            await self.b._host(self.b.spi.write, address, part)

    async def stop_on(self, n, *args, **kw):
        await self.slot(wirebreak.breakpoint(self.prog, n, *args, **kw))

    async def drain(self):
        while True:
            n = await self.b.rx_level(0)
            if n:
                self.rx += await self.b.get(0, n)
            else:
                await self.b.wait(15)

    async def serve(self, edit=lambda k, event: None, hold=0):
        """The host at each stop. edit gives the new byte or None. Logs
        (key, byte, bits of the open byte upstream and downstream)."""
        b = self.b
        while True:
            await b.until(IRQ, 1)
            key, byte = await self.peek('key'), await self.peek('byte')
            self.now = begin = b.us()
            up, dn = decode(b, UP), decode(b, DN)
            assert up[0] == dn[0] or self.edited, 'one bus is ahead of the other'
            new = edit(len(self.stops), (key, byte))
            self.stops.append((key, byte, up[1], dn[1]))
            if new is not None:
                self.edited = True
                await self.poke('byte', new)
            if hold:
                await b.wait(hold)
            for scl in (UP[0], DN[0]):
                assert b.edges(scl, begin) in ([], [(begin, 0)]), 'SCL moved during a stop'
            await b._host(b.spi.write, host.engine_addr(0, host.CONTROL), [host.CTRL_STICKY_CLEAR])
            await b._host(b.spi.write, host.global_addr(host.G_FLAGS_SET), [wirebreak.RESUME_FLAG])

    edited = False

    async def finish(self, same=True):
        """End of a test: idle buses, the rules of both, one decode of each."""
        b = self.b
        await b.wait(80)
        for p in UP + DN:
            assert b.pin(p), 'a line is low on an idle bus: %d' % p
        electrical(b, UP, self.t, b.begin)
        electrical(b, DN, self.down, b.begin)
        up, dn = decode(b, UP)[0], decode(b, DN)[0]
        assert up == self.c.log, ('controller', up, self.c.log)
        up = forwarded(up)
        if same:
            assert up == dn, ('the buses differ', up, dn)
        else:
            assert len(up) == len(dn), ('the buses differ', up, dn)
            assert all(u == d or u[1] == d[1] for u, d in zip(up, dn)), (up, dn)
        if self.traced:
            assert self.rx == traced(passed_on(up, dn)), [hex(w) for w in self.rx]
        return up, dn


def memory(r):
    return bytearray(r.choice((0, 255, r.randrange(256))) for _ in range(256))


def mem(r):
    return bytearray(r.choice((0, 255, r.randrange(256), r.randrange(256))) for _ in range(256))


def at(address, read, pointer, index):
    """The word at `key`: index, address byte, pointer (seen, not in the README)."""
    return index << 16 | address << 9 | read << 8 | pointer


@cocotb.test()
async def cross_i2c_break_transparent(dut):
    """No breakpoint: random transfers, with tBUF at its shortest, look the
    same on both buses, and the trace has every data byte (README, Trace).
    UM10204 3.1.5, 3.1.6, 3.1.10. Device addresses at both ends of the range."""
    r = rng('i2c break transparent')
    regs = {0x08: mem(r), 0x77: mem(r)}
    want = {a: bytearray(m) for a, m in regs.items()}
    x = await Rig().begin(dut, 'transparent', regs, stretch=0.03)
    order = [0, 1, 2, 3, r.randrange(4)]
    r.shuffle(order)
    for kind in order:
        a, p = r.choice((0x08, 0x77)), r.choice((0, 0xFF, 0xFE, r.randrange(256)))
        b, count = 0x7F - a, r.randrange(1, 4)
        data = [r.choice((0, 255, r.randrange(256))) for _ in range(r.randrange(1, 4))]

        def write(a=a, p=p, data=data):
            for k, v in enumerate(data):
                want[a][p + k & 255] = v
        if kind == 0:
            assert await x.c.transfer((a, [p, *data])) == ([], 2 + len(data))
            write()
        elif kind == 1:
            got, _ = await x.c.transfer((a, [p]), (a, count))
            assert got == [want[a][p + k & 255] for k in range(count)]
        elif kind == 2:
            q = x.d.pointer[a]                          # no pointer in this transfer
            got, _ = await x.c.transfer((a, 1), (b, [p, *data]))
            assert got == [want[a][q]]
            write(b)
        else:
            got, _ = await x.c.transfer((a, [p, *data]), (b, [p]), (b, count))
            write()
            assert got == [want[b][p + k & 255] for k in range(count)]
    await x.finish()
    assert regs == want


@cocotb.test()
async def cross_i2c_break_slow_device_bus(dut):
    """A Fast-mode controller with the shortest gaps in front of a Standard-mode
    bus: the chip falls behind and has to stretch, and every START after a tBUF
    of 1.3 us must still be seen. Table 10 on both sides, 100 kHz values below.
    The last transfer has the form of a 10-bit address (UM10204 3.1.11)."""
    r = rng('i2c break slow bus')
    regs = {0x50: mem(r), 0x79: mem(r)}
    x = await Rig().begin(dut, 'slow bus', regs, down=STANDARD, halfbit=75)
    v, p = r.randrange(256), r.randrange(256)
    assert await x.c.transfer((0x50, [])) == ([], 1)
    assert await x.c.transfer((0x50, [p, v])) == ([], 3)
    assert await x.c.transfer((0x51, [])) == ([], 0)
    assert await x.c.transfer((0x79, [p]), (0x79, 1)) == ([regs[0x79][p]], 3)
    assert regs[0x50][p] == v
    await x.finish()


@cocotb.test()
async def cross_i2c_break_standard_mode(dut):
    """Both sides at 100 kHz: halfbit 75 (README, Speed) and the Standard-mode
    column of UM10204 table 10, tBUF 4.7 us included."""
    r = rng('i2c break standard')
    regs = {0x50: mem(r)}
    x = await Rig().begin(dut, 'standard', regs, t=STANDARD, down=STANDARD, halfbit=75)
    p = r.randrange(256)
    value = regs[0x50][p]
    assert await x.c.transfer((0x50, [p]), (0x50, 1)) == ([value], 3)
    assert await x.c.transfer((0x50, [p, value ^ 255])) == ([], 3)
    await x.finish()
    assert regs[0x50][p] == value ^ 255


# Added with the repair of FV-85, by a session that had read the program.
@cocotb.test()
async def cross_i2c_break_slow_data_line(dut):
    """SDA of the controller's bus rises as slowly as I2C allows at 400 kHz, 300 ns from 30 to 70 %, and its SCL
    fast. Seen at 70 % that is 0.43 us after the release. The controller sets its data so much earlier. The chip
    has to do the same, or its own SDA moves while SCL is high. At 100 kHz the controller itself holds SCL low for
    4.7 us, which is always enough."""
    late = 0.426
    r = rng('i2c break slow data fast')
    regs = {0x50: mem(r)}
    p = r.randrange(250)
    regs[0x50][p:p + 3] = b'\x55\x0f\xaa'
    x = await Rig().begin(dut, 'slow data fast', regs, rise={UP[0]: 0.02, UP[1]: late, DN[0]: 0.02, DN[1]: 0.02})
    x.c.t = dict(FAST, su_dat=FAST['su_dat'] + late, buf=FAST['buf'] + late)
    assert await x.c.transfer((0x50, [p]), (0x50, 3)) == ([0x55, 0x0f, 0xaa], 3)
    assert await x.c.transfer((0x50, [p, 0xAA, 0x55, 0x00])) == ([], 5)
    await x.finish()
    assert regs[0x50][p:p + 3] == b'\xaa\x55\x00'


@cocotb.test()
async def cross_i2c_break_odd_stops(dut):
    """STOP or repeated START where a transfer may end: after the address (as
    i2cdetect probes), after the pointer, in the middle of a written byte (README,
    Limits: found at any bit). START then STOP at once is illegal (UM10204
    3.1.10 note 5) but must not hang the bus. A normal transfer follows each."""
    r = rng('i2c break odd stops')
    regs = {0x21: mem(r)}
    x = await Rig().begin(dut, 'odd stops', regs)
    c, b = x.c, x.b
    want = bytearray(regs[0x21])

    async def normal():
        p, v = r.randrange(256), r.randrange(256)
        assert await c.transfer((0x21, [p, v])) == ([], 3)
        want[p] = v

    async def bits(n):
        for _ in range(n):
            await c.bit(r.randrange(2))

    assert await c.transfer((0x21, [])) == ([], 1)
    assert await c.transfer((0x22, [])) == ([], 0)
    assert await c.transfer((0x21, [0x55])) == ([], 2)
    await normal()
    for before in ([], [0x42], [0x42, r.randrange(256), r.randrange(256)][:r.choice((2, 3))]):
        for end in ('stop', 'start'):
            await c.start()
            if before or r.randrange(2):
                assert await c.write(0x42)
                for byte in before[1:]:
                    assert await c.write(byte)
                for k, byte in enumerate(before[2:]):
                    want[before[1] + k] = byte
            await bits(r.randrange(8))
            if end == 'stop':
                await c.stop()
            await normal()
    # START, then STOP with no clock pulse between.
    await b.wait(FAST['buf'])
    b.drive(UP[1], 0)
    await b.wait(FAST['hd_sta'])
    b.drive(UP[1], None)
    await b.until(UP[1], 1)
    c.free = b.us()
    c.log += ['S', 'P']
    await normal()
    assert await c.transfer((0x21, [0x42]), (0x21, 2)) == (list(want[0x42:0x44]), 3)
    await x.finish()
    assert regs[0x21] == want, 'a byte that was cut off reached the device'


@cocotb.test()
async def cross_i2c_break_refused_byte(dut):
    """A device that does not acknowledge its address, the pointer, or a data
    byte halfway: the controller learns it at that byte (UM10204 3.1.6), and may
    then send STOP or a repeated START. Also at a byte that was edited."""
    r = rng('i2c break refused')
    regs = {0x30: mem(r), 0x31: mem(r), 0x32: mem(r)}
    x = await Rig().begin(dut, 'refused', regs, refuse={0x30: 1, 0x31: 0})
    data = [r.randrange(256) for _ in range(4)]
    assert await x.c.transfer((0x30, [0x10, *data])) == ([], 3)
    assert await x.c.transfer((0x31, [0x10, *data])) == ([], 2)
    assert regs[0x30][0x10] == data[0]
    # Repeated START after a refused address and after a refused byte.
    await x.c.start()
    assert not await x.c.write(0x33 << 1)
    await x.c.start()
    assert await x.c.write(0x31 << 1) and await x.c.write(5)
    assert not await x.c.write(data[1])
    assert await x.c.transfer((0x32, [7]), (0x32, 1)) == ([regs[0x32][7]], 3)
    await x.stop_on(3, 0x30, 0x20, False, 1)
    cocotb.start_soon(x.serve(lambda k, e: 0x5A))
    keep = regs[0x30][0x21]
    assert await x.c.transfer((0x30, [0x20, *data])) == ([], 3)
    assert await x.c.transfer((0x32, [7]), (0x32, 1)) == ([regs[0x32][7]], 3)
    up, dn = await x.finish(same=False)
    assert x.stops == [(at(0x30, 0, 0x20, 1), data[1], 8, 0)]
    assert regs[0x30][0x20] == data[0] and regs[0x30][0x21] == keep
    assert (data[1], False) in up and (0x5A, False) in dn


@cocotb.test()
async def cross_i2c_break_edit(dut):
    """README, At a stop: a write stops before the device has seen the byte, a
    read before the controller has, SCL low on both buses, and the new byte goes
    on. First and last byte, register and data at their limits, both slots of a
    transfer that writes and reads."""
    r = rng('i2c break edit')
    regs = {0x08: mem(r), 0x77: mem(r)}
    x = await Rig().begin(dut, 'edit', regs)
    await x.stop_on(0, 0x77, 0xFF, False, 0)
    await x.stop_on(1, 0x77, 0xFF, True, 0)
    await x.stop_on(2, 0x08, 0x00, True, 2)
    edits = [0xFF, 0x00, None, r.randrange(256), 0x00]
    cocotb.start_soon(x.serve(lambda k, e: edits[k], hold=r.uniform(5, 60)))
    v = r.randrange(1, 255)
    assert await x.c.transfer((0x77, [0xFF, 0x00])) == ([], 3)
    assert regs[0x77][0xFF] == 0xFF, 'the edit did not reach the device'
    # The device has 0xFF. The read sees 0x00, its next byte is not touched.
    assert await x.c.transfer((0x77, [0xFF]), (0x77, 2)) == ([0x00, regs[0x77][0]], 3)
    assert await x.c.transfer((0x77, [0xFF, v])) == ([], 3)
    assert regs[0x77][0xFF] == v, 'no edit: the byte goes on as it was'
    row = list(regs[0x08][:3])
    assert await x.c.transfer((0x08, [0]), (0x08, 3)) == ([*row[:2], edits[3]], 3)
    # Near misses: another index, register, direction and address.
    assert await x.c.transfer((0x08, [0, *row])) == ([], 5)
    assert await x.c.transfer((0x08, [1]), (0x08, 2)) == (row[1:], 3)
    assert await x.c.transfer((0x08, [0]), (0x08, 2)) == (row[:2], 3)
    assert x.stops == [(at(0x77, 0, 0xFF, 0), 0x00, 8, 0), (at(0x77, 1, 0xFF, 0), 0xFF, 0, 8),
                       (at(0x77, 0, 0xFF, 0), v, 8, 0), (at(0x08, 1, 0, 2), row[2], 0, 8)]
    up, dn = await x.finish(same=False)
    assert [t for t in up if isinstance(t, str)] == [t for t in dn if isinstance(t, str)]
    assert sum(a != b for a, b in zip(up, dn)) == 2 + (edits[3] != row[2])


@cocotb.test()
async def cross_i2c_break_every_byte(dut):
    """README, every_byte: each data byte of a transfer stops, one after the
    other, addresses and pointers do not, and each can be changed. Then the slot
    is emptied and nothing stops."""
    r = rng('i2c break every byte')
    regs = {0x40: mem(r)}
    x = await Rig().begin(dut, 'every byte', regs, stretch=0.05)
    await x.slot(wirebreak.every_byte(x.prog, 2))
    new = [r.choice((None, 0, 255, r.randrange(256))) for _ in range(7)]
    cocotb.start_soon(x.serve(lambda k, e: new[k]))
    p, sent = r.randrange(250), [r.randrange(256) for _ in range(3)]
    wire = [s if n is None else n for s, n in zip(sent, new)]
    old = regs[0x40][p + 3]
    got, acked = await x.c.transfer((0x40, [p, *sent]), (0x40, [p]), (0x40, 4))
    assert acked == 8 and list(regs[0x40][p:p + 3]) == wire
    there = [*wire, old]
    assert got == [s if n is None else n for s, n in zip(there, new[3:])]
    assert x.stops == [(at(0x40, 0, p, k), v, 8, 0) for k, v in enumerate(sent)] + \
        [(at(0x40, 1, p, k), v, 0, 8) for k, v in enumerate(there)]
    await x.slot(wirebreak.empty(x.prog, 2))
    assert await x.c.transfer((0x40, [p]), (0x40, 2)) == (there[:2], 3)
    assert len(x.stops) == 7
    await x.finish(same=False)


@cocotb.test()
async def cross_i2c_break_changed_while_running(dut):
    """README, Breakpoints: the host writes slots while the bus runs. The write
    lands at any moment of a transfer. That transfer may stop or not on what
    changed, the next one follows the new set exactly, and no byte is lost."""
    r = rng('i2c break changed')
    regs = {0x50: mem(r)}
    x = await Rig().begin(dut, 'changed', regs)
    cocotb.start_soon(x.serve())
    slots = {}
    p = r.randrange(200)
    row = list(regs[0x50][p:p + 3])

    async def change(delay, slot, index):
        await x.b.wait(delay)
        if index is None:
            await x.slot(wirebreak.empty(x.prog, slot))
        else:
            await x.stop_on(slot, 0x50, p, True, index)

    for k in range(4):
        slot, index = r.randrange(2), r.choice((0, 1, 2)) if k != 2 else None
        before = set(slots.values())
        slots[slot] = index
        after = set(slots.values())
        first = len(x.stops)
        task = cocotb.start_soon(change(r.uniform(0, 330), slot, index))
        assert await x.c.transfer((0x50, [p]), (0x50, 3)) == (row, 3)
        hit = [k >> 16 for k, *_ in x.stops[first:]]
        assert hit == sorted(set(hit)) and set(hit) <= (before | after), (hit, before, after)
        assert set(hit) >= (before & after) - {None}, (hit, before, after)
        await task
        first = len(x.stops)
        assert await x.c.transfer((0x50, [p]), (0x50, 3)) == (row, 3)
        assert x.stops[first:] == [(at(0x50, 1, p, k), row[k], 0, 8)
                                   for k in sorted(after - {None})]
    await x.finish()


@cocotb.test()
async def cross_i2c_break_long_stop(dut):
    """A stop of 2.5 ms: SCL stays low on both buses (UM10204 3.1.9 sets no limit),
    then the transfer and the next one end well."""
    r = rng('i2c break long stop')
    regs = {0x50: mem(r)}
    x = await Rig().begin(dut, 'long stop', regs)
    x.c.limit = 10000
    await x.stop_on(1, 0x50, 3, False, 0)
    cocotb.start_soon(x.serve(lambda k, e: 0xC3, hold=2500))
    row = r.randrange(256)
    assert await x.c.transfer((0x50, [3, row, 0x3C])) == ([], 4)
    assert await x.c.transfer((0x50, [3]), (0x50, 2)) == ([0xC3, 0x3C], 3)
    assert x.stops == [(at(0x50, 0, 3, 0), row, 8, 0)]
    up = max(w for v, w in x.b.pulses(UP[0]) if not v)
    dn = max(w for v, w in x.b.pulses(DN[0]) if not v)
    assert up > 2500 and dn > 2500, (up, dn)
    await x.finish(same=False)


@cocotb.test()
async def cross_i2c_break_linear(dut):
    """README, linear: a transfer that begins at a lower register reaches the
    breakpoint by counting up, in a write and in a read, up to register 0xFF.
    The same breakpoint without `linear` does not stop there. A high index."""
    r = rng('i2c break linear')
    regs = {0x50: mem(r)}
    x = await Rig().begin(dut, 'linear', regs)
    await x.stop_on(0, 0x50, 0xFF, True, linear=True)
    await x.stop_on(1, 0x50, 0x80, False, linear=True)
    await x.stop_on(2, 0x50, 0x82, False)
    await x.stop_on(3, 0x50, 0x10, True, 17)
    cocotb.start_soon(x.serve(lambda k, e: e[1] ^ 0xFF))
    m = regs[0x50]
    row = [m[0xFD], m[0xFE], m[0xFF] ^ 0xFF, m[0]]
    assert await x.c.transfer((0x50, [0xFD]), (0x50, 4)) == (row, 3)
    assert await x.c.transfer((0x50, [0xFF]), (0x50, 1)) == (row[2:3], 3)
    sent = [r.randrange(256) for _ in range(5)]
    assert await x.c.transfer((0x50, [0x7E, *sent])) == ([], 7)
    assert list(m[0x7E:0x83]) == [*sent[:2], sent[2] ^ 0xFF, *sent[3:]]
    row = list(m[0x10:0x22])
    assert await x.c.transfer((0x50, [0x10]), (0x50, 18)) == ([*row[:17], row[17] ^ 0xFF], 3)
    assert [k for k, *_ in x.stops] == [at(0x50, 1, 0xFD, 2), at(0x50, 1, 0xFF, 0),
                                        at(0x50, 0, 0x7E, 2), at(0x50, 1, 0x10, 17)]
    await x.finish(same=False)


@cocotb.test()
async def cross_i2c_break_linear_wrap(dut):
    """README, linear: "The same register however the transfer reached it". A
    device of 256 registers goes from 0xFF on to 0x00. The first program did not
    stop when a read that began at 0xFF passed register 0x00."""
    r = rng('i2c break wrap')
    x = await Rig().begin(dut, 'wrap', {0x50: mem(r)})
    await x.stop_on(0, 0x50, 0x00, True, linear=True)
    cocotb.start_soon(x.serve())
    await x.c.transfer((0x50, [0xFF]), (0x50, 2))
    await x.finish()
    assert len(x.stops) == 1, x.stops


@cocotb.test()
async def cross_i2c_break_linear_goes_on(dut):
    """README, linear: "The same register however the transfer reached it, for
    devices that count their pointer up". A read with no pointer before it goes
    on at the next register (the current address read of an EEPROM). The first
    program counted from the old pointer again after every START, so it did not
    stop at register 0x13 here."""
    r = rng('i2c break goes on')
    x = await Rig().begin(dut, 'goes on', {0x50: mem(r)})
    await x.stop_on(0, 0x50, 0x13, True, linear=True)
    cocotb.start_soon(x.serve())
    await x.c.transfer((0x50, [0x12]), (0x50, 1))
    await x.c.transfer((0x50, 1))                       # register 0x13
    await x.finish()
    assert len(x.stops) == 1, x.stops


@cocotb.test()
async def cross_i2c_break_other_pointer(dut):
    """README: the pointer is the first byte after a write address, and a
    breakpoint is one byte of one register of one device. In the first program
    the pointer sent to device 0x50 counted for device 0x51 too, so a read of
    0x51 stopped on a register it was not at."""
    r = rng('i2c break other pointer')
    x = await Rig().begin(dut, 'other pointer', {0x50: mem(r), 0x51: mem(r)})
    await x.stop_on(0, 0x51, 0x12, True)
    cocotb.start_soon(x.serve())
    await x.c.transfer((0x50, [0x12]), (0x50, 1))
    await x.c.transfer((0x51, 1))                       # register 0x00
    await x.finish()
    assert not x.stops, x.stops


@cocotb.test()
async def cross_i2c_break_linear_next_device(dut):
    """Not blind: written after the program was read, with its fix. In the first
    program, counting on from 0xFF went into the address byte, so a read of
    device 0x50 stopped on a register of device 0x51, written."""
    r = rng('i2c break next device')
    x = await Rig().begin(dut, 'next device', {0x50: mem(r)})
    await x.stop_on(0, 0x51, 0x00, False, linear=True)
    cocotb.start_soon(x.serve())
    await x.c.transfer((0x50, [0xFF]), (0x50, 2))
    await x.finish()
    assert not x.stops, x.stops


@cocotb.test()
async def cross_i2c_break_slow_host(dut):
    """README, Trace: a host that does not read loses words and sees RX_OVERFLOW,
    the bus does not wait. With `push block` at tracepush it waits and no word is
    lost, with `nop` there is no trace."""
    r = rng('i2c break slow host')
    regs = {0x50: mem(r)}
    x = await Rig().begin(dut, 'slow host', regs, drain=False)
    p = r.randrange(200)
    row = list(regs[0x50][p:p + 5])
    words = [0xA1 << 24 | p << 16 | k << 8 | v for k, v in enumerate(row)]
    read, status = x.b.spi.read, host.global_addr(host.G_IRQ_STATUS)

    async def one():
        assert await x.c.transfer((0x50, [p]), (0x50, 5)) == (row, 3)
    begin = x.b.us()
    await one()
    took = x.b.us() - begin
    assert (await read(status))[0] >> 8 & 1, 'no RX_OVERFLOW'
    assert await x.b.get(0, 2) == words[:2]
    await x.b.spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_STICKY_CLEAR])
    assert await x.b.rx_level(0) == 0 and not (await read(status))[0]
    await x.poke('tracepush', asm.assemble_one('.program a\n    push block\n').words[0])
    task = cocotb.start_soon(one())
    await x.b.wait(3 * took)
    assert not task.done(), 'the bus did not wait for the host'
    assert not x.b.pin(UP[0]) and not x.b.pin(DN[0]), 'SCL has to be low while it waits'
    assert await x.b.get(0, 5) == words
    await task
    assert not (await read(status))[0]
    await x.poke('tracepush', asm.assemble_one('.program a\n    nop\n').words[0])
    await one()
    assert await x.b.rx_level(0) == 0 and not (await read(status))[0]
    await x.finish()


@cocotb.test()
async def cross_i2c_break_slow_partners(dut):
    """UM10204 3.1.9: the device holds SCL low after any bit, also after the
    ninth, and the controller pauses in either half of a clock. A stop falls in
    the middle of that."""
    r = rng('i2c break slow partners')
    regs = {0x50: mem(r)}
    x = await Rig().begin(dut, 'slow partners', regs, slow=0.25, stretch=0.35, longest=60)
    p, sent = r.randrange(200), [r.randrange(256) for _ in range(2)]
    await x.stop_on(0, 0x50, p, False, 1)
    await x.stop_on(1, 0x50, p, True, 0)
    cocotb.start_soon(x.serve(lambda k, e: e[1] ^ 0x81))
    assert await x.c.transfer((0x50, [p, *sent])) == ([], 4)
    assert list(regs[0x50][p:p + 2]) == [sent[0], sent[1] ^ 0x81]
    assert await x.c.transfer((0x50, [p]), (0x50, 2)) == ([sent[0] ^ 0x81, sent[1] ^ 0x81], 3)
    assert len(x.stops) == 2
    await x.finish(same=False)


@cocotb.test()
async def cross_i2c_break_controller_reset(dut):
    """A controller that is reset in the middle of a byte lets both lines go.
    After a read it finds SDA low and sends nine clock pulses and a STOP (bus
    clear, UM10204 3.1.16). The next transfer must work."""
    r = rng('i2c break reset')
    regs = {0x50: bytearray(256)}                       # zeros: SDA stays low
    x = await Rig().begin(dut, 'reset', regs)
    c, b = x.c, x.b

    async def vanish():
        await b.wait(1)
        b.drive(UP[1], None)
        b.drive(UP[0], None)
        await b.wait(r.uniform(100, 200))

    async def clear():
        b.drive(UP[0], 0)
        for _ in range(9):
            await c.bit()
        await c.stop()

    async def normal():
        p, v = r.randrange(256), r.randrange(1, 256)
        assert await c.transfer((0x50, [p, v]), (0x50, [p]), (0x50, 1)) == ([v], 6)
        regs[0x50][p] = 0

    for read in (False, True, True):
        await c.start()
        if read:
            assert await c.write(0xA0) and await c.write(9)
            await c.start()
            assert await c.write(0xA1)
        else:
            assert await c.write(0xA0)
        for _ in range(r.randrange(1, 7)):
            await c.bit(0 if not read else 1)
        await vanish()
        if read:
            assert not b.pin(UP[1]), 'the read byte is 0'
        await clear()
        await normal()
    await b.wait(60)
    for p in UP + DN:
        assert b.pin(p), 'a line is low on an idle bus: %d' % p
    electrical(b, DN, FAST, b.begin)
