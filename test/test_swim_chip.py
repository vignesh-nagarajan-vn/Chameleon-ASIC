"""SWIM host through the Tiny Tapeout pins (sealed list #24).

The target model is written from ST's user manual UM0470 (STM8 SWIM
communication protocol and debug module): activation, synchronization frame,
low and high speed bit formats, ROTF, WOTF, SRST, parity and ACK. sigrok's
swim decoder reads the same line."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'swim'
PROGRAM = os.path.join(ROOT, 'programs', 'swim', 'swim_host.cham')
ENGINE = 1                        # pin 0 is uio[0]
SWIM_CLK = 7.5                    # chip clocks per 8 MHz SWIM clock
HALF = 600                        # activation half period in ticks: 40 us, not 250
THIN = 5                          # sigrok reads every 5th clock, 12 MHz: it allows
                                  # activation pulses to differ by 2 samples only
LINE, ROTF, WOTF, SRST = 0, 1, 2, 3
DONE, REFUSED, SILENT, SYNC = 0x100, 0x101, 0x102, 0x400
CSR, HS = 0x7F80, 0x10


class LineReset(Exception):
    """The host held the line low for more than 64 SWIM clocks."""


class Target:
    """An STM8's SWIM. step(level) runs once per chip clock with the line
    level and returns True while the target pulls low. `speed` scales its
    clock: 1.05 is a 5 % fast oscillator. `refuse` and `spoil` hold how many
    of the next frames get a NACK and how many bytes get a wrong parity."""

    def __init__(self, speed=1.0, active=False):
        self.period = SWIM_CLK / speed
        self.active, self.memory, self.hs = active, {}, False
        self.refuse, self.spoil, self.mute = 0, 0, False
        self.resets, self.nacks = 0, 0
        self.level, self.now, self.low = 1, 0, False
        self.fell = 0
        self.gen = self.main()
        next(self.gen)

    def step(self, level):
        self.level = level
        self.now += 1
        next(self.gen)
        return self.low

    def until(self, t):
        while self.now < t:
            yield

    def fall(self):
        while not self.level:
            yield
        while self.level:
            yield
        self.fell = self.now

    def pulse(self):
        """The length of the next low pulse in SWIM clocks."""
        yield from self.fall()
        while not self.level:
            yield
        return (self.now - self.fell) / self.period

    def bit_clocks(self):
        return (10, 8, 5) if self.hs else (22, 20, 8.5)

    def get(self, n):
        """n bits from the host, up to the end of the last one."""
        bits = []
        for _ in range(n):
            low = yield from self.pulse()
            if low > 64:
                raise LineReset
            total, _, limit = self.bit_clocks()
            bits.append(int(low < limit))
        yield from self.until(self.fell + total * self.period)
        return bits

    def put(self, bit):
        total, zero, _ = self.bit_clocks()
        start = self.now
        self.low = True
        yield from self.until(start + (2 if bit else zero) * self.period)
        self.low = False
        yield from self.until(start + total * self.period)

    def frame(self, n):
        """A frame of n data bits from the host, answered with ACK or NACK
        until it is right."""
        while True:
            bits = yield from self.get(n + 2)
            ok = bits[0] == 0 and sum(bits[1:]) % 2 == 0
            if self.refuse:
                self.refuse -= 1
                ok = False
            if self.mute:
                continue
            yield from self.put(int(ok))
            if ok:
                return int(''.join(map(str, bits[1:-1])), 2)
            self.nacks += 1

    def reply(self, value):
        while True:
            bits = [(value >> (7 - i)) & 1 for i in range(8)]
            parity = sum(bits) % 2
            if self.spoil:
                self.spoil -= 1
                parity ^= 1
            for b in [1] + bits + [parity]:
                yield from self.put(b)
            if (yield from self.get(1)) == [1]:
                return
            self.nacks += 1

    def activation(self):
        """16 us low, then four periods at one rate and four at twice the
        rate, each with its high half first."""
        while (yield from self.pulse()) < 120:
            pass
        rise, falls = self.now, []
        for _ in range(8):
            falls.append(((yield from self.pulse()), self.fell))
        lows = [n for n, _ in falls]
        gaps = [b[1] - a[1] for a, b in zip(falls, falls[1:])]
        assert abs(falls[0][1] - rise - 2 * lows[4] * self.period) < 60
        assert max(lows[:4]) - min(lows[:4]) < 2 and max(lows[4:]) - min(lows[4:]) < 2, lows
        assert abs(lows[0] - 2 * lows[4]) < 2, lows
        for g, n in zip(gaps, [4, 4, 4, 3, 2, 2, 2]):
            assert abs(g - n * lows[4] * self.period) < 60, gaps

    def session(self):
        yield from self.until(self.now + 30 * self.period)
        self.hs = False
        start = self.now
        self.low = True
        yield from self.until(start + 128 * self.period)
        self.low = False
        while True:
            cmd = yield from self.frame(3)
            if cmd == 0:
                self.resets += 1
                self.memory = {}
                continue
            assert cmd in (1, 2), cmd
            n = yield from self.frame(8)
            addr = 0
            for _ in range(3):
                addr = addr << 8 | (yield from self.frame(8))
            for i in range(n):
                if cmd == 1:
                    yield from self.reply(self.memory.get(addr + i, 0))
                else:
                    self.memory[addr + i] = yield from self.frame(8)
            if cmd == 2 and addr == CSR:
                self.hs = bool(self.memory[CSR] & HS)

    def main(self):
        yield
        if not self.active:
            yield from self.activation()
        else:
            assert (yield from self.pulse()) > 64
        while True:
            try:
                yield from self.session()
            except LineReset:
                pass


class Bench:
    def __init__(self, dut, target):
        self.dut, self.target, self.line, self.driven = dut, target, [], []
        dut.uio_in.value = 0xFF

    async def run(self):
        level = 1
        while True:
            await FallingEdge(self.dut.clk)
            out, oe = int(self.dut.uio_out.value) & 1, int(self.dut.uio_oe.value) & 1
            assert not (oe and out), 'drove a 1 on an open-drain line'
            pulled = self.target.step(level)
            level = int(not (oe or pulled))
            self.dut.uio_in.value = 0xFE | level
            self.line.append(level)
            self.driven.append(oe)


async def restart(spi):
    await spi.write(host.engine_addr(ENGINE, host.CONTROL),
                    [host.CTRL_FIFO_CLEAR | host.CTRL_START])


async def start(dut, target):
    spi = await reset(dut)
    bench = Bench(dut, target)
    prog = asm.assemble_file(PROGRAM)[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.xbar_in_addr(ENGINE), [host.input_selects([host.in_pin_uio(0)])])
    await spi.write(host.engine_addr(ENGINE, host.CFG0),
                    host.cfg_words(prog.config(), 0x100, in_right=False))
    task = cocotb.start_soon(bench.run())
    await restart(spi)
    return spi, bench, task


async def run_ops(spi, words):
    """Send host words with the FIFO kept full; returns the replies up to one
    status word per operation."""
    todo, got = list(words), []
    ops = 0
    k = 0
    while k < len(words):             # count the operations in the word list
        op, n = words[k] & 3, words[k] >> 8 & 0xFF
        k += {LINE: 2, SRST: 1, ROTF: 2, WOTF: 2 + n}[op]
        ops += 1
    while sum(w >= DONE for w in got) < ops:
        status = (await spi.read(host.engine_addr(ENGINE, host.FIFO_STATUS)))[0]
        room, ready = 2 - (status & 3), (status >> 2) & 3
        if ready:
            got += await spi.read(host.engine_addr(ENGINE, host.RX_FIFO), ready)
            if got[-1] in (REFUSED, SILENT):
                break
        if room and todo:
            await spi.write(host.engine_addr(ENGINE, host.TX_FIFO), todo[:room])
            todo = todo[room:]
    return got


def address(a):
    return a >> 16 | (a >> 8 & 0xFF) << 8 | (a & 0xFF) << 16


def rotf(addr, n, retries=3):
    return [ROTF | n << 8 | retries << 16, address(addr)]


def wotf(addr, data, retries=3):
    return [WOTF | len(data) << 8 | retries << 16, address(addr)] + list(data)


def decoded(line):
    """sigrok's protocol rows: enter and sync, commands, count, address, data."""
    kinds = {1: 'line', 9: 'unknown', 10: 'cmd', 11: 'n', 12: 'addr', 13: 'write', 14: 'read',
             6: 'nack'}
    ann = oracle.decode(SIGROK_ID, line[::THIN], CLOCK_HZ / THIN, {'swim': 0}, annotations=True)
    out = []
    for ss, es, (a, t) in ann:
        if a in kinds:
            value = t[0] if a in (1, 9, 10, 6) else int(t[-1], 16)
            out.append((kinds[a], value))
    return out


def seen_write(addr, data):
    return [('cmd', 'write on-the-fly'), ('n', len(data)), ('addr', addr)] + \
        [('write', b) for b in data]


def seen_read(addr, data):
    return [('cmd', 'read on-the-fly'), ('n', len(data)), ('addr', addr)] + \
        [('read', b) for b in data]


def lows(driven, begin, end):
    """Lengths in SWIM clocks of the chip's own low pulses."""
    d = driven[begin:end]
    edges = [k for k in range(1, len(d)) if d[k] != d[k - 1]]
    assert len(edges) % 2 == 0
    return [((b - a) / SWIM_CLK, a) for a, b in zip(edges[::2], edges[1::2])]


def check_bits(bench, begin, end, hs):
    """UM0470 bit formats: 2 + 20 or 20 + 2 clocks, high speed 2 + 8 or 8 + 2."""
    total, zero = (10, 8) if hs else (22, 20)
    p = lows(bench.driven, begin, end)
    assert len(p) > 20
    for n, _ in p:
        assert abs(n - 2) < 0.2 or abs(n - zero) < 0.05 * zero + 0.3, n
    periods = [(b[1] - a[1]) / SWIM_CLK for a, b in zip(p, p[1:])]
    assert min(periods) > total * 0.97, min(periods)
    assert sum(abs(t - total) < 0.4 for t in periods) > len(periods) / 2


async def tolerance(dut, spi, bench, speed, rng):
    """Both speeds against a target with another clock. It starts each answer
    in the clock where the last bit ends."""
    target = bench.target = Target(speed, active=True)
    got = await run_ops(spi, [LINE, 0])
    assert abs((got[0] & 0x3FF) - 120 / speed) <= 2, got
    for hs in (False, True):
        data = [rng.randrange(256) for _ in range(2)]
        addr = rng.randrange(1 << 24)
        target.refuse = 1
        got = await run_ops(spi, wotf(addr, data) + rotf(addr, 2))
        assert got == [DONE] + data + [DONE], (hs, got)
        if not hs:
            assert await run_ops(spi, wotf(CSR, [HS])) == [DONE]
            await spi.write(host.global_addr(host.G_FLAGS_SET), [1])
    assert target.nacks == 2


@cocotb.test(skip=oracle is None)
async def chip_swim_session(dut):
    """Activation, writes and reads with refused frames and a parity error,
    the change to high speed, a line reset back to low speed, and SRST.
    Then targets whose clocks are 5 % fast and 5 % slow."""
    rng = random.Random(24)
    target = Target()
    spi, bench, task = await start(dut, target)
    got = await run_ops(spi, [LINE, HALF])
    assert abs((got[0] & 0x3FF) - 120) <= 2 and got[0] & SYNC, got
    data = [rng.randrange(256) for _ in range(3)]
    begin = len(bench.line)
    # Two operations queued together, with one byte refused twice.
    target.refuse = 2
    got = await run_ops(spi, wotf(CSR, [0xA0]) + wotf(0x01A5C3, data))
    assert got == [DONE, DONE] and target.nacks == 2
    assert target.memory == {CSR: 0xA0, **{0x01A5C3 + i: b for i, b in enumerate(data)}}
    target.spoil = 1
    got = await run_ops(spi, rotf(0x01A5C3, 3))
    assert got == data + [DONE] and target.nacks == 3
    await ClockCycles(dut.clk, 200)
    check_bits(bench, begin, len(bench.line), False)

    assert await run_ops(spi, wotf(CSR, [0xA0 | HS])) == [DONE]
    await spi.write(host.global_addr(host.G_FLAGS_SET), [1])
    begin = len(bench.line)
    fast = [0x00, 0xFF] + [rng.randrange(256) for _ in range(4)]
    target.refuse, target.spoil = 1, 1
    got = await run_ops(spi, wotf(0x8000, fast) + rotf(0x8000, 6))
    assert got == [DONE] + fast + [DONE] and target.nacks == 5
    await ClockCycles(dut.clk, 200)
    check_bits(bench, begin, len(bench.line), True)

    got = await run_ops(spi, [LINE, 0, SRST])          # back to low speed
    assert abs((got[0] & 0x3FF) - 120) <= 2 and got[1:] == [DONE], got
    assert target.resets == 1
    await ClockCycles(dut.clk, 1200)
    mark = len(bench.line)
    await tolerance(dut, spi, bench, 1.05, rng)
    await tolerance(dut, spi, bench, 0.95, rng)
    task.cancel()
    seen = decoded(bench.line[:mark])
    sync, nack = ('line', 'synchronization frame'), ('nack', 'negative acknowledgement')
    seen = [(k, 'negative acknowledgement' if k == 'nack' else v) for k, v in seen]
    # The first 16 us low and the synchronization frame look alike.
    assert seen[:3] == [sync, ('line', 'enter sequence'), sync], seen[:4]
    first = seen_read(0x01A5C3, data)
    second = seen_read(0x8000, fast)
    assert seen[3:] == [nack, nack] + seen_write(CSR, [0xA0]) + seen_write(0x01A5C3, data) + \
        first[:3] + [nack] + first[3:] + seen_write(CSR, [0xA0 | HS]) + \
        [nack] + seen_write(0x8000, fast) + second[:3] + [nack] + second[3:] + \
        [sync, sync, ('cmd', 'system reset')], seen


@cocotb.test(skip=oracle is None)
async def chip_swim_negative(dut):
    """A frame refused too often and a silent target must be reported, and
    the engine must work after a restart. A bit changed on the recorded line
    must change what sigrok reads."""
    target = Target(active=True)
    spi, bench, task = await start(dut, target)
    await run_ops(spi, [LINE, 0])
    await run_ops(spi, wotf(CSR, [HS]))
    await spi.write(host.global_addr(host.G_FLAGS_SET), [1])
    assert await run_ops(spi, wotf(0x8000, [0x5A])) == [DONE]
    await ClockCycles(dut.clk, 600)
    mark = len(bench.line)
    target.refuse = 3
    assert await run_ops(spi, wotf(0x8000, [0x11], retries=2)) == [REFUSED]
    assert target.nacks == 3 and target.memory[0x8000] == 0x5A
    await restart(spi)
    target.mute = True
    assert await run_ops(spi, wotf(0x8000, [0x22])) == [SILENT]
    target.mute = False
    await restart(spi)
    got = await run_ops(spi, [LINE, 0] + rotf(0x8000, 1))
    assert got[1:] == [0x5A, DONE], got
    task.cancel()

    line = bench.line[:mark]
    good = decoded(line)
    assert good[-1] == ('write', 0x5A)
    # The data byte is the last frame: ten bits and the target's ACK.
    falls = [k for k in range(1, len(line)) if line[k - 1] and not line[k]]
    bit6 = falls[-11 + 2]                       # start, bit 7, bit 6 (a 1)
    bad = list(line)
    bad[bit6:bit6 + 60] = [0] * 60              # now a 0
    assert decoded(bad)[-1] == ('write', 0x1A)
