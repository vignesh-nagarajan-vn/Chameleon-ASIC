"""Cross test of programs/lin (sealed list #19), written without its .cham
file or its chip test. Source: general knowledge of LIN 2.x and search
extracts of the LIN 2.2A package (break of at least 13 bits, a node detects
break and sync even while it expects a byte). The document was not opened."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui


BUS = bidir(0)
BIT = 1e6 / 19200
DONE, NO_RESPONSE, CHECKSUM = 0, 1, 2


def pid(n):
    p0 = (n ^ n >> 1 ^ n >> 2 ^ n >> 4) & 1
    p1 = ~(n >> 1 ^ n >> 3 ^ n >> 4 ^ n >> 5) & 1
    return n | p0 << 6 | p1 << 7


def checksum(data, first=None):
    total = first or 0
    for d in data:
        total += d
        total = (total & 0xFF) + (total >> 8)
    return ~total & 0xFF


def entry(n, size, sends, addr, classic=False):
    return pid(n) | size << 8 | int(sends) << 12 | int(classic) << 13 | addr << 16


class Node:
    """The other node on the wire."""

    def __init__(self, b, rate=1.0):
        self.b, self.bit = b, BIT / rate

    async def level(self, v, bits):
        self.b.drive(BUS, 0 if v == 0 else None)
        await self.b.wait(bits * self.bit)

    async def byte(self, value):
        for v in [0] + [value >> k & 1 for k in range(8)] + [1]:
            await self.level(v, 1)

    async def header(self, n, brk=13, delimiter=1, space=0.0):
        await self.level(0, brk)
        await self.level(1, delimiter)
        await self.byte(0x55)
        await self.level(1, space)
        await self.byte(pid(n))

    async def response(self, data, first, space=0.0, spoil=0):
        for d in list(data) + [checksum(data, first) ^ spoil]:
            await self.byte(d)
            await self.level(1, space)


async def node(dut, table, buffers=()):
    b = Bench(dut, await reset(dut), scale=12, od=[BUS])
    await b.load(0, 'lin/lin_node.cham', BIT / 64, outs=[BUS], ins=[BUS], od=[BUS])
    words = [0] * 64
    for t in table:
        words[t & 0x3F] = t
    await b.spi.write(0x300, words)
    await b.spi.write(0x340, [0] * 24)   # the host reads one word ahead
    for addr, data in buffers:
        await b.spi.write(addr, data)
    await b.start(0)
    return b


async def listen(b, count):
    """`count` bytes that the chip sends, sampled at mid bit."""
    got = []
    for _ in range(count):
        assert await b.until(BUS, 0, 40 * BIT) is not None, 'no byte: %r' % got
        await b.wait(BIT / 2)
        bits = []
        for _ in range(10):
            bits.append(b.pin(BUS))
            await b.wait(BIT if len(bits) < 10 else 0)
        assert bits[0] == 0 and bits[9] == 1, bits
        got.append(sum(v << k for k, v in enumerate(bits[1:9])))
    return got


@cocotb.test()
async def cross_lin_receive_back_to_back(dut):
    """Frames with no pause: the break follows the stop bit of the checksum.
    1 and 8 bytes, checksum carries, a long break and delimiter, spaces
    between the bytes, a classic checksum, a sender 1.5% off."""
    r = rng('lin receive')
    b = await node(dut, [entry(0, 1, False, 0x340), entry(0x3B, 8, False, 0x344),
                         entry(0x3C, 8, False, 0x34C, True)])
    words = cocotb.start_soon(b.get(0, 4, timeout=3e4))
    a, c = [0xFF], [0xFF] * 8
    d = [r.randrange(256) for _ in range(8)]
    n = Node(b, 1.015)
    await n.header(0)
    await n.response(a, pid(0))
    await n.header(0x3B, brk=20, delimiter=3, space=1)
    await n.response(c, pid(0x3B), space=2)
    n = Node(b, 0.985)
    await n.header(0x3C)
    await n.response(d, None)
    await n.header(0)
    await n.response([0], pid(0))
    assert await words == [pid(0), pid(0x3B), pid(0x3C), pid(0)]
    assert await b.spi.read(0x340) == [0]
    assert await b.spi.read(0x344, 8) == c
    assert await b.spi.read(0x34C, 8) == d


@cocotb.test()
async def cross_lin_after_bad_frames(dut):
    """A spoiled checksum and a response that a new header cuts short: the frame
    right behind each is answered or received."""
    r = rng('lin errors')
    data = [r.randrange(256) for _ in range(3)]
    mine = [r.randrange(256) for _ in range(2)]
    b = await node(dut, [entry(0x21, 3, False, 0x340), entry(0x12, 2, True, 0x348)],
                   [(0x348, mine)])
    words = cocotb.start_soon(b.get(0, 3, timeout=3e4))
    n = Node(b)
    await n.header(0x21)
    await n.response(data, pid(0x21), spoil=0x10)
    await n.header(0x12)
    n.b.drive(BUS, None)
    assert await listen(b, 3) == mine + [checksum(mine, pid(0x12))]
    await b.wait(BIT)
    await n.header(0x21)
    await n.byte(data[0])
    await n.header(0x21)
    await n.response(data, pid(0x21))
    got = await words
    assert got[:2] == [pid(0x21) | CHECKSUM << 8, pid(0x12)], [hex(w) for w in got]
    assert got[-1] == pid(0x21), [hex(w) for w in got]
    assert await b.spi.read(0x340, 3) == data


@cocotb.test()
async def cross_lin_break_after_lone_break(dut):
    """FV-15. A break with no sync field, then 5 bits of idle and a
    whole frame. LIN 2.2A, 2.3.1.2 and 2.5.2.1: a node detects break and
    sync in any state. The chip took the second break for a bad sync field
    (0x600) and lost the frame."""
    r = rng('lin lone break')
    data = [r.randrange(256) for _ in range(3)]
    b = await node(dut, [entry(0x21, 3, False, 0x340)])
    n = Node(b)
    await n.level(0, 14)
    await n.level(1, 5)
    await n.header(0x21)
    await n.response(data, pid(0x21))
    await b.wait(40 * BIT)
    level = await b.rx_level(0)
    got = await b.get(0, level) if level else []
    assert pid(0x21) in got, [hex(w) for w in got]


@cocotb.test()
async def cross_lin_commander_next_header(dut):
    """The chip as commander: a header behind an unanswered one and behind
    its own 8-byte response. Breaks are 13 bits or more, delimiters 1 or
    more, and every byte is right."""
    r = rng('lin commander')
    mine = [r.randrange(256) for _ in range(8)]
    b = await node(dut, [entry(0x05, 2, False, 0x340), entry(0x2A, 8, True, 0x348)],
                   [(0x348, mine)])
    words = cocotb.start_soon(b.get(0, 3, timeout=4e4))
    cocotb.start_soon(b.put(0, [pid(0x05), pid(0x2A), pid(0x2A)]))
    for n in (0x05, 0x2A, 0x2A):
        assert await b.until(BUS, 0, 80 * BIT) is not None
        low = await b.until(BUS, 1, 40 * BIT)
        assert low >= 13 * BIT * 0.99, low / BIT
        high = await b.until(BUS, 0, 40 * BIT)
        assert high >= 0.99 * BIT, high / BIT
        got = await listen(b, 2 if n == 5 else 11)
        want = [0x55, pid(n)] + ([] if n == 5 else mine + [checksum(mine, pid(n))])
        assert got == want, [hex(v) for v in got]
    got = await words
    assert got == [pid(5) | NO_RESPONSE << 8, pid(0x2A), pid(0x2A)], [hex(w) for w in got]


# Added with the fix, by a session that had read the program.
@cocotb.test()
async def cross_lin_header_cut_after_sync(dut):
    """A break and a sync field with no ID behind them are one bad header: PID
    0, result 6. The next frame is received."""
    r = rng('lin no id')
    data = [r.randrange(256) for _ in range(3)]
    b = await node(dut, [entry(0x21, 3, False, 0x340)])
    n = Node(b)
    await n.level(0, 14)
    await n.level(1, 1)
    await n.byte(0x55)
    await n.level(1, 40)
    assert await b.get(0, 1) == [0x600]
    await n.header(0x21)
    await n.response(data, pid(0x21))
    assert await b.get(0, 1) == [pid(0x21)]
    assert await b.spi.read(0x340, 3) == data
