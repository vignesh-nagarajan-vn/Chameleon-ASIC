"""Cross test of programs/sae_j1850_vpw (sealed list #30) by a session that
has not read the programs or their first test. Source: a published J1850 driver
that lists the symbol times of SAE J1850 (cnblogs.com, shangdawei, 4769620,
opened): receive short 34 to 96 us, long 96 to 163, SOF 163 to 239, EOF from
239, IFS from 280. The standard itself was not opened. The CRC check value is
the catalogue's CRC-8/SAE-J1850, 0x4B for "123456789"."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

TX, BUS = out(0), ui(0)
SCALE = 15
PATH = 'sae_j1850_vpw/sae_j1850_vpw_%s.cham'


def crc(data):
    c = 0xFF
    for x in data:
        c ^= x
        for _ in range(8):
            c = (c << 1 ^ 0x1D if c & 0x80 else c << 1) & 0xFF
    return c ^ 0xFF


def symbols(data, short=64, long=128, sof=200):
    """[(level, us)]: passive 0 short, 1 long; active 1 short, 0 long."""
    out_, level = [(1, sof)], 0
    for x in data:
        for k in reversed(range(8)):
            bit = x >> k & 1
            out_.append((level, long if bit != level else short))
            level ^= 1
    return out_


class Bus:
    """A wired OR of the chip and one other node."""

    def __init__(self, b):
        self.b, self.other = b, 0
        b.drive(BUS, 0)
        cocotb.start_soon(self.join())

    async def join(self):
        while True:
            await self.b.changed.wait()
            self.set()

    def set(self):
        v = self.b.pin(TX) | self.other
        if self.b.pin(BUS) != v:
            self.b.drive(BUS, v)

    async def send(self, syms):
        for level, us in syms:
            self.other = level
            self.set()
            await self.b.wait(us)
        self.other = 0
        self.set()


async def bench(dut, tx=False):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(BUS, 0)
    if tx:
        await b.load(0, PATH % 'tx', 2, outs=[TX], ins=[BUS], out_right=False)
    await b.load(1, PATH % 'rx', 2, base=0x200, ins=[BUS], in_right=False, autopush=True,
                 push_bits=8)
    bus = Bus(b)
    await b.start(*([0, 1] if tx else [1]))
    await b.wait(400)
    return b, bus


def full(data):
    return list(data) + [crc(data)]


def host_words(data):
    return [x << 24 | (k == len(data) - 1) for k, x in enumerate(data)]


@cocotb.test()
async def cross_j1850_receive_windows(dut):
    """Both ends of the receive windows, away from the 91 to 97 us that the
    README leaves open; the CRC check value; frames 285 us apart."""
    assert crc(b'123456789') == 0x4B
    r = rng('j1850 rx')
    b, bus = await bench(dut)
    want = []
    frames = [(list(b'123456789'), 64, 128, 200), ([0x00, 0xFF, r.randrange(256)], 36, 100, 166),
              ([0xFF, 0x00, r.randrange(256)], 88, 160, 236), ([r.randrange(256)], 64, 128, 200)]
    got = cocotb.start_soon(b.get(1, sum(len(f[0]) + 2 for f in frames), 5e4))
    for data, short, long, sof in frames:
        await bus.send(symbols(full(data), short, long, sof))
        await b.wait(285)
        want += full(data) + [0x101]
    assert await got == want


@cocotb.test()
async def cross_j1850_receive_recovers(dut):
    """A spike of 8 us on the idle bus, a frame cut off inside a byte and a
    break: the next frame arrives and nothing before it has a good CRC."""
    b, bus = await bench(dut)
    good = [0x48, 0x6B, 0x10]
    for fault in ([(1, 8)], symbols(full([0xA5, 0x3C]))[:14], [(1, 800)],
                  symbols([0xA5])[:5] + [(1, 800)]):
        got = []

        async def reader():
            while True:
                got.extend(await b.get(1, 1, 1e6))
        task = cocotb.start_soon(reader())
        await bus.send(fault)
        await b.wait(320)
        await bus.send(symbols(full(good)))
        await b.wait(1500)
        task.cancel()
        b.spi._pin(7, 1)
        b.spi._pin(6, 0)
        b._lock = type(b._lock)()
        await b.wait(20)
        assert got[-5:] == full(good) + [0x101], [hex(w) for w in got]
        assert 0x101 not in got[:-5], [hex(w) for w in got]


@cocotb.test()
async def cross_j1850_send_waits(dut):
    """The host queues a frame while another node sends, and one during a
    break. The transmitter stays off the bus until 280 us after them and both
    frames of each pair are whole. The longest frame has 12 bytes."""
    r = rng('j1850 tx')
    b, bus = await bench(dut, tx=True)
    other = [0x28, r.randrange(256), 0x55]
    long = [r.randrange(256) for _ in range(11)]
    want = full(other) + [0x101] + full(long) + [0x101]
    got = cocotb.start_soon(b.get(1, len(want), 5e4))
    sending = cocotb.start_soon(bus.send(symbols(full(other))))
    await b.wait(900)
    putting = cocotb.start_soon(b.put(0, host_words(long)))
    await sending
    end = b.us()
    assert await b.until(TX, 1, 2000) is not None
    assert 279 <= b.us() - end <= 400, b.us() - end
    await putting
    assert await got == want
    assert await b.get(0, 1) == [1]
    # A break while the bus is idle, with a frame queued in the middle of it.
    await b.wait(400)
    got = cocotb.start_soon(b.get(1, 5, 5e4))
    brk = cocotb.start_soon(bus.send([(1, 900)]))
    await b.wait(300)
    putting = cocotb.start_soon(b.put(0, host_words([0x11, 0x22, 0x33])))
    await brk
    end = b.us()
    assert b.pin(TX) == 0
    assert await b.until(TX, 1, 2000) is not None
    assert b.us() - end >= 279, b.us() - end
    await putting
    words = await got
    words += await b.get(1, 1, 1e4)
    assert words == [0x102] + full([0x11, 0x22, 0x33]) + [0x101], [hex(w) for w in words]
    assert await b.get(0, 1) == [1]


@cocotb.test()
async def cross_j1850_arbitration(dut):
    """Two nodes start together. An active symbol wins over a passive one, so
    the lower first byte wins (0 is dominant). Three seeds of the point where
    the frames differ. The loser sends its frame when the bus is free."""
    r = rng('j1850 arbitration')
    b, bus = await bench(dut, tx=True)
    for _ in range(3):
        mine = [r.randrange(256) for _ in range(3)]
        k = r.randrange(16)
        mine[k // 8] |= 0x80 >> k % 8
        theirs = list(mine)
        theirs[k // 8] ^= 0x80 >> k % 8                   # a 0 where the chip has a 1
        want = full(theirs) + [0x101] + full(mine) + [0x101]
        got = cocotb.start_soon(b.get(1, len(want), 5e4))
        await b.put(0, host_words(mine)[:2])
        rest = cocotb.start_soon(b.put(0, host_words(mine)[2:]))
        assert await b.until(TX, 1, 3000) is not None
        await bus.send(symbols(full(theirs)))
        await rest
        assert await b.get(0, 1) == [0]
        await b.put(0, host_words(mine))
        assert await got == want, (mine, theirs)
        assert await b.get(0, 1) == [1]
        await b.wait(100)
