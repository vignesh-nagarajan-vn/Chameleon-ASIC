"""Cross test of programs/swim (sealed list #24) by a session that has not
read the program or its first test. Source: general knowledge of ST's UM0470
(bit formats of 22 and 10 SWIM clocks at 8 MHz, header 0, three command bits,
even parity, ACK 1 or NACK 0 from the receiver; ROTF: command, N, address E,
H, L; the target answers a read at once) and the program's README. The manual
was not opened."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng

from chameleon import host

BUS = bidir(0)
TICK = 1 / 15
SRST, ROTF, WOTF = 0, 1, 2
DONE, REFUSED, SILENT = 0x100, 0x101, 0x102


class Target:
    """An STM8 on the wire. `refuse` lists the numbers of received frames to
    answer with NACK, `spoil` the numbers of sent bytes with a wrong parity
    bit, `mute` the number of the frame from which on it says nothing."""

    def __init__(self, b, memory, clock=8.0, gap=0.0):
        self.b, self.memory, self.t, self.gap = b, memory, 1 / clock, gap
        self.fast, self.refuse, self.spoil, self.mute = False, set(), set(), None
        self.frames, self.sent, self.ops, self.lows, self.naks = 0, 0, [], [], 0
        cocotb.start_soon(self.run())

    @property
    def period(self):
        return (10 if self.fast else 22) * self.t

    async def bit_in(self):
        b = self.b
        await b.until(BUS, 1)
        await b.until(BUS, 0)
        width = await b.until(BUS, 1)
        self.lows.append((self.fast, width))
        return int(width < (5 if self.fast else 11) * self.t)

    async def bit_out(self, v):
        b, short = self.b, 2 * self.t
        low = short if v else self.period - short
        b.drive(BUS, 0)
        await b.wait(low)
        b.drive(BUS, None)
        await b.wait(self.period - low)

    async def frame_in(self, n):
        """n bits and parity after the header. None if it was refused."""
        first = await self.bit_in()
        assert first == 0, 'the header of the debugger is a 0'
        bits = [await self.bit_in() for _ in range(n + 1)]
        assert sum(bits) % 2 == 0, ('parity', bits)
        k, self.frames = self.frames, self.frames + 1
        if self.mute is not None and k >= self.mute:
            return None
        ok = k not in self.refuse
        await self.b.wait(self.period - 2 * self.t)     # rest of the last bit
        await self.b.wait(self.gap)
        await self.bit_out(int(ok))
        return sum(v << n - 1 - i for i, v in enumerate(bits[:n])) if ok else None

    async def need(self, n):
        while (v := await self.frame_in(n)) is None:
            pass
        return v

    async def byte_out(self, value):
        while True:
            bits = [value >> k & 1 for k in range(7, -1, -1)]
            parity = sum(bits) % 2 ^ (self.sent in self.spoil)
            self.sent += 1
            for v in [1] + bits + [parity]:
                await self.bit_out(v)
            ack = await self.bit_in()
            await self.b.wait(self.period - 2 * self.t)
            if ack:
                return
            self.naks += 1

    async def run(self):
        while True:
            op = await self.need(3)
            if op == SRST:
                self.ops.append((op,))
                continue
            n = await self.need(8)
            address = 0
            for _ in range(3):
                address = address << 8 | await self.need(8)
            if op == ROTF:
                self.ops.append((op, address, n))
                await self.b.wait(self.gap)
                for k in range(n):
                    await self.byte_out(self.memory.get(address + k, 0))
            else:
                data = [await self.need(8) for _ in range(n)]
                self.ops.append((op, address, data))
                self.memory.update({address + k: v for k, v in enumerate(data)})


async def bench(dut, memory, fast=False, **target):
    b = Bench(dut, await reset(dut), od=[BUS])
    await b.load(0, 'swim/swim_host.cham', TICK, outs=[BUS], ins=[BUS], od=[BUS],
                 out_right=True, in_right=False)
    t = Target(b, memory, **target)
    await b.start(0)
    if fast:
        await b.spi.write(host.global_addr(host.G_FLAGS_SET), [1])
        t.fast = True
    return b, t


def where(address):
    return address >> 16 | (address >> 8 & 255) << 8 | (address & 255) << 16


def read(address, n, tries=0):
    return [1 | n << 8 | tries << 16, where(address)]


def write(address, data, tries=0):
    return [2 | len(data) << 8 | tries << 16, where(address)] + list(data)


async def run(b, words, count, timeout=2e5):
    got = []

    async def collect():
        got.extend(await b.get(0, count, timeout))
    task = cocotb.start_soon(collect())
    await b.put(0, words)
    await task
    return got


async def mixed(dut, fast, clock, gap):
    r = rng('swim %d %s' % (fast, clock))
    memory = {}
    b, t = await bench(dut, memory, fast, clock=clock, gap=gap)
    want, words, answers, ops = {}, [], [], []
    for n in (1, r.randrange(3, 7), 2):
        address = r.choice((0, 0xFFFFF0, 0x007F80, r.randrange(1 << 24)))
        data = [r.choice((0, 0xFF, r.randrange(256))) for _ in range(n)]
        words += write(address, data) + read(address, n)
        want.update({address + k: v for k, v in enumerate(data)})
        answers += [DONE] + data + [DONE]
        ops += [(WOTF, address, data), (ROTF, address, n)]
    words.append(3)
    answers.append(DONE)
    ops.append((SRST,))
    assert await run(b, words, len(answers)) == answers
    assert t.ops == ops and memory == want
    for quick, low in t.lows:
        # 2 clocks for a 1, 20 (or 8) for a 0, at the debugger's 8 MHz.
        assert min(abs(low - x / 8) for x in ((2, 8) if quick else (2, 20))) < 0.07, low


@cocotb.test()
async def cross_swim_low_speed(dut):
    """Writes and reads that are queued together, a target 5 % slow that
    waits 3 us before each answer."""
    await mixed(dut, False, 7.6, 3.0)


@cocotb.test()
async def cross_swim_high_speed(dut):
    """The same in the fast format, a target 5 % fast that answers at once."""
    await mixed(dut, True, 8.4, 0.0)


@cocotb.test()
async def cross_swim_refused_frames(dut):
    """One refusal at each frame in turn: command, count, the three address
    bytes, first and last data byte. Then a spoiled parity in the first and
    the last byte of a read, twice in a row."""
    r = rng('swim refused')
    memory = {}
    b, t = await bench(dut, memory, True)
    for k in range(7):
        address, data = r.randrange(1 << 24), [r.randrange(256) for _ in range(2)]
        t.refuse = {t.frames + k}
        assert await run(b, write(address, data, tries=1), 1) == [DONE], k
        assert t.ops[-1] == (WOTF, address, data), k
    t.refuse, address = set(), r.randrange(1 << 24)
    data = [r.randrange(256) for _ in range(3)]
    memory.update({address + k: v for k, v in enumerate(data)})
    t.spoil = {t.sent, t.sent + 1, t.sent + 4}
    assert await run(b, read(address, 3, tries=3), 4) == data + [DONE]
    assert t.naks == 3


@cocotb.test()
async def cross_swim_gives_up(dut):
    """A frame refused once more than allowed, and a target that falls silent
    in the middle of a command. Each ends with its status and nothing after."""
    b, t = await bench(dut, {}, True)
    t.refuse = {2, 3, 4}
    assert await run(b, write(0x1234, [1], tries=2)[:2], 1) == [REFUSED]
    b, t = await bench(dut, {}, True)
    t.mute = 3
    assert await run(b, write(0x1234, [1], tries=2)[:2], 1) == [SILENT]
    await b.wait(100)
    assert await b.rx_level(0) == 0
