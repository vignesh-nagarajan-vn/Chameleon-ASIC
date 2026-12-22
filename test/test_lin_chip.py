"""LIN commander and responder through the Tiny Tapeout pins (sealed list
#19), at 230.4 kbit/s, 12 times the usual 19.2 kbit/s.

The bus is modelled as a transceiver gives it: a wired AND of the chip's TXD
and a second node written here (rules: see Source in programs/lin/README.md). The listed sigrok decoder (on
the uart decoder) reads every frame on the bus."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'lin'
PROGRAM = os.path.join(ROOT, 'programs', 'lin', 'lin_node.cham')
BAUD = 230_400
BIT = CLOCK_HZ / BAUD                     # clocks
STEP = 4                                  # clocks per recorded sample
TABLE, BUFFERS = 0x300, 0x340
loaded = {}                               # table entries of the last test
OK, NO_RESPONSE, CHECKSUM, FRAMING, BIT_ERROR, PARITY, SYNC = range(7)


def protected(ident):
    b = [ident >> i & 1 for i in range(6)]
    p0 = b[0] ^ b[1] ^ b[2] ^ b[4]
    p1 = 1 ^ b[1] ^ b[3] ^ b[4] ^ b[5]
    return ident | p0 << 6 | p1 << 7


def checksum(ident, data):
    """Enhanced (with the protected ID), classic for the diagnostic IDs."""
    total = sum(data) + (0 if ident in (0x3C, 0x3D) else protected(ident))
    return 255 - ((total - 1) % 255 + 1 if total else 0)


def entry(ident, count, send, slot):
    return (protected(ident) | count << 8 | int(send) << 12
            | int(ident in (0x3C, 0x3D)) << 13 | (BUFFERS + 8 * slot) << 16)


class Bus:
    """The wire, the chip on it, and the second node."""

    def __init__(self, dut, spi, skew=1.0):
        self.dut, self.spi, self.bit = dut, spi, BIT * skew
        self.mine = self.wire = 1
        self.samples, self.chip = [], []
        self.answers = {}                 # protected ID: (gap in bits, bytes)
        self.heard = []                   # bytes the second node received

    async def run(self):
        while True:
            await ClockCycles(self.dut.clk, STEP, rising=False)
            chip = int(self.dut.uo_out.value) & 1
            self.wire = chip & self.mine
            self.spi._pin(0, self.wire)
            self.samples.append(self.wire)
            self.chip.append(chip)

    async def bits(self, n):
        await ClockCycles(self.dut.clk, round(n * self.bit))

    async def send(self, data, gap=0.0):
        for byte in data:
            for level in [0] + [byte >> i & 1 for i in range(8)] + [1]:
                self.mine = level
                await self.bits(1)
            if gap:
                await self.bits(gap)

    async def header(self, pid, brk=13, sync=0x55):
        self.mine = 0
        await self.bits(brk)
        self.mine = 1
        await self.bits(1)
        await self.send([sync, pid])

    async def receive(self):
        while self.wire:
            await ClockCycles(self.dut.clk, STEP)
        await self.bits(1.5)
        byte = 0
        for i in range(8):
            byte |= self.wire << i
            await self.bits(1)
        return byte, self.wire

    async def responder(self):
        """The second node as a responder to the chip's headers."""
        while True:
            byte, stop = await self.receive()
            if byte or stop:
                continue
            while not self.wire:
                await ClockCycles(self.dut.clk, STEP)
            sync, _ = await self.receive()
            assert sync == 0x55, hex(sync)
            pid, stop = await self.receive()
            assert stop
            self.heard.append(pid)
            if pid in self.answers:
                gap, data = self.answers[pid]
                await self.bits(0.5 + gap)
                await self.send(data)


async def start(dut, entries, skew=1.0):
    """entries: {ID: (count, send, data)}; buffers are used in this order."""
    spi = await reset(dut)
    spi._pin(0, 1)
    prog = asm.assemble_file(PROGRAM)[0]
    assert len(prog.words) <= TABLE
    if not loaded:
        # The SRAM keeps its contents through a reset, so once is enough. The
        # host interface fetches one word past a read, so no word near the
        # buffers may be left unwritten (X in simulation).
        await spi.write(prog.base, prog.words)
        await spi.write(TABLE, [0] * (BUFFERS + 8 * 4 + 1 - TABLE))
        loaded['once'] = True
    for ident in [k for k in loaded if k != 'once']:
        await spi.write(TABLE + ident, [0])
        del loaded[ident]
    for slot, (ident, (count, send, data)) in enumerate(entries.items()):
        await spi.write(TABLE + ident, [entry(ident, count, send, slot)])
        loaded[ident] = True
        if data:
            await spi.write(BUFFERS + 8 * slot, data)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), round(BIT / 4 / 64 * 256)))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    bus = Bus(dut, spi, skew)
    cocotb.start_soon(bus.run())
    await bus.bits(3)
    return spi, bus


async def result(bus, limit=80):
    """The next RX word of the chip as (protected ID, result)."""
    for _ in range(limit):
        if (await bus.spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] >> 2 & 3:
            word, = await bus.spi.read(host.engine_addr(0, host.RX_FIFO))
            assert word >> 12 == 0
            return word & 0xFF, word >> 8
        await bus.bits(1)
    raise AssertionError('no RX word')


def decoded(samples):
    """[(kind, text)] from sigrok's lin decoder on its uart decoder."""
    idle = [1] * round(25 * BIT / STEP)
    rate = CLOCK_HZ / STEP
    lower = oracle.decode('uart', idle + samples + idle, rate, {'rx': 0},
                          {'baudrate': BAUD, 'data_bits': 8, 'parity': 'none',
                           'stop_bits': 1.0, 'bit_order': 'lsb-first'})
    return [(d[0], d[1][0]) for _, _, d in
            oracle.decode_stacked(SIGROK_ID, lower, annotations=True)]


def frame_text(ident, data=None, check=None):
    out = [(1, 'Break condition'), (0, 'Sync'),
           (0, 'ID: %02X Parity: %d (ok)' % (ident, protected(ident) >> 6))]
    if data:
        out += [(0, 'Data: 0x%02X' % b) for b in data]
        out += [(0, 'Checksum: 0x%02X' % (checksum(ident, data) if check is None else check))]
    return out


def runs(samples):
    """[(level, start in bits, length in bits)] of a sampled line."""
    out, begin = [], 0
    for k in range(1, len(samples) + 1):
        if k == len(samples) or samples[k] != samples[begin]:
            out.append((samples[begin], begin * STEP / BIT, (k - begin) * STEP / BIT))
            begin = k
    return out


@cocotb.test(skip=oracle is None)
async def chip_lin_commander(dut):
    """Two headers queued together: the chip sends the data of the first and
    a second node answers the other. Then a frame that nobody answers, and a
    diagnostic frame with the classic checksum."""
    rnd = random.Random(19)
    d1 = [rnd.randrange(256) for _ in range(4)]
    d2 = [0xFF, rnd.randrange(256)]
    d3 = [0x3C, 0xFF, 0x00]
    spi, bus = await start(dut, {0x11: (4, True, d1), 0x2A: (2, False, None),
                                 0x05: (1, False, None), 0x3C: (3, True, d3)}, skew=1.015)
    bus.answers[protected(0x2A)] = (3, d2 + [checksum(0x2A, d2)])
    cocotb.start_soon(bus.responder())
    await spi.write(host.engine_addr(0, host.TX_FIFO), [protected(0x11), protected(0x2A)])
    assert await result(bus) == (protected(0x11), OK)
    assert await result(bus) == (protected(0x2A), OK)
    assert await spi.read(BUFFERS + 8, 2) == d2
    await spi.write(host.engine_addr(0, host.TX_FIFO), [protected(0x05)])
    assert await result(bus) == (protected(0x05), NO_RESPONSE)
    await spi.write(host.engine_addr(0, host.TX_FIFO), [protected(0x3C)])
    assert await result(bus) == (protected(0x3C), OK)
    assert bus.heard == [protected(i) for i in (0x11, 0x2A, 0x05, 0x3C)]

    want = frame_text(0x11, d1) + frame_text(0x2A, d2) + frame_text(0x05) + frame_text(0x3C, d3)
    got = decoded(bus.samples)
    assert got == want, got

    # Break of at least 13 bits, delimiter of at least one, and every other
    # low or high period of the header a whole number of bits.
    line = runs(bus.chip)
    breaks = [k for k, (level, _, n) in enumerate(line) if level == 0 and n > 11]
    assert len(breaks) == 4
    for k in breaks:
        assert 13 <= line[k][2] < 13.2 and 1 <= line[k + 1][2] < 1.2
        for level, _, n in line[k + 2:k + 11]:        # the sync field
            assert abs(n - 1) < 0.03, n
        # Header no longer than 1.4 times its nominal 34 bits.
        assert line[k + 11][1] - line[k][1] < 1.4 * 24


@cocotb.test(skip=oracle is None)
async def chip_lin_responder(dut):
    """A second node commands: the chip sends data, receives data, leaves an
    unknown ID alone, and follows a break that cuts a response short."""
    rnd = random.Random(27)
    mine = [rnd.randrange(256) for _ in range(3)]
    his = [rnd.randrange(256), 0x00]
    spi, bus = await start(dut, {0x22: (3, True, mine), 0x07: (2, False, None)}, skew=0.985)
    await bus.header(protected(0x22))
    begin = len(bus.chip)
    assert await result(bus) == (protected(0x22), OK)
    # The response starts after the whole stop bit of the ID, within a bit.
    first = bus.chip.index(0, begin - 200) - begin
    assert 0 <= first * STEP / BIT < 1, first

    # Another node's frame, and straight after it a frame for the chip.
    await bus.header(protected(0x30))
    await bus.send([0x00, 0x12, checksum(0x30, [0x00, 0x12])])
    await bus.header(protected(0x07))
    await bus.send(his + [checksum(0x07, his)])
    assert await result(bus) == (protected(0x07), OK)
    assert await spi.read(BUFFERS + 8, 2) == his

    # The commander gives up after one data byte and starts again.
    await bus.header(protected(0x07))
    await bus.send([0xA5])
    await bus.header(protected(0x07), brk=14)
    await bus.send([0x5A, 0xC3, checksum(0x07, [0x5A, 0xC3])], gap=2)
    assert await result(bus) == (protected(0x07), OK)
    assert await spi.read(BUFFERS + 8, 2) == [0x5A, 0xC3]

    got = decoded(bus.samples)
    head = frame_text(0x22, mine) + frame_text(0x30, [0x00, 0x12]) + frame_text(0x07, his)
    assert got[:len(head)] == head, got
    tail = frame_text(0x07, [0x5A, 0xC3])
    assert got[-len(tail):] == tail, got


@cocotb.test(skip=oracle is None)
async def chip_lin_negative(dut):
    """A bad checksum, a bad ID parity bit, a bad sync field, a missing stop
    bit and a disturbed response: the chip reports each, sigrok reports the
    ones on the wire, and the node works again after them."""
    mine = [0x81, 0x7E]
    spi, bus = await start(dut, {0x22: (2, True, mine), 0x07: (1, False, None)})
    good = checksum(0x07, [0x42])
    await bus.header(protected(0x07))
    await bus.send([0x42, good ^ 0x10])
    assert await result(bus) == (protected(0x07), CHECKSUM)
    got = decoded(bus.samples)
    assert (2, 'Checksum invalid') in got and got != frame_text(0x07, [0x42]), got

    mark = len(bus.samples)
    await bus.header(protected(0x07) ^ 0x80)
    assert await result(bus) == (protected(0x07) ^ 0x80, PARITY)
    assert any(k == 2 and t.startswith('P != ') for k, t in decoded(bus.samples[mark:]))

    mark = len(bus.samples)
    await bus.header(protected(0x07), sync=0x54)
    assert await result(bus) == (0, SYNC)
    assert (2, 'Sync is not 0x55') in decoded(bus.samples[mark:])

    await bus.header(protected(0x07))
    for level in [0] + [1] * 8 + [0, 1]:
        bus.mine = level
        await bus.bits(1)
    assert await result(bus) == (protected(0x07), FRAMING)

    # Another node pulls a recessive bit of the chip's first byte low.
    await bus.header(protected(0x22))
    while bus.chip[-1]:
        await FallingEdge(dut.clk)
    await bus.bits(1.1)
    while not bus.chip[-1]:
        await FallingEdge(dut.clk)
    bus.mine = 0
    await bus.bits(1)
    bus.mine = 1
    assert await result(bus) == (protected(0x22), BIT_ERROR)
    await bus.bits(12)
    assert all(bus.chip[-round(10 * BIT / STEP):]), 'kept sending after the bit error'

    mark = len(bus.samples)
    await bus.header(protected(0x22))
    assert await result(bus) == (protected(0x22), OK)
    clean = bus.samples[mark:]
    want = frame_text(0x22, mine)
    assert decoded(clean) == want
    # The same recording with the last data bit of the first byte flipped.
    start_bit = round(34 * BIT / STEP) + next(
        k for k in range(200) if not clean[round(34 * BIT / STEP) + k])
    a = start_bit + round(8 * BIT / STEP)
    b = start_bit + round(9 * BIT / STEP)
    bad = [s ^ 1 if a <= k < b else s for k, s in enumerate(clean)]
    assert (2, 'Checksum invalid') in decoded(bad) and decoded(bad) != want
