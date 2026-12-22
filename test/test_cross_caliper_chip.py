"""Cross test of programs/caliper, written without reading the program or its
first test (docs/prereg/cross-test-brief.md). Source: the program's README and
general knowledge of the port; no maker's document exists and no web page was
opened."""

import cocotb

from test import reset
from blind_bench import Bench, out, ui, rng

SCALE = 200
TICK = 17.0


async def setup(dut, source, reader):
    b = Bench(dut, await reset(dut), scale=SCALE)
    b.drive(ui(0), 1)
    b.drive(ui(1), 1)
    if source:
        await b.load(0, 'caliper/caliper.cham', TICK, outs=[out(0), out(1)],
                     side_base=0, out_base=1)
    if reader:
        await b.load(2, 'caliper/caliper_reader.cham', TICK, base=0x200, ins=[ui(0), ui(1)],
                     in_right=True, in_base=1)
    await b.start(*([0] if source else []) + ([2] if reader else []))
    return b


def packets(b):
    """The packets on the pins: DATA at each rising CLK, split at gaps of 2 ms."""
    out_, last = [], None
    clk = None
    for t, v in b.trace:
        t = t * SCALE / 1e6
        if clk == 0 and v & 1 and t > b.begin:
            if last is None or t - last > 2000:
                out_.append([])
            out_[-1].append(v >> 1 & 1)
            last = t
        clk = v & 1
    return [(len(p), sum(x << i for i, x in enumerate(p))) for p in out_]


@cocotb.test()
async def cross_caliper_update_does_not_tear(dut):
    """A reading that the host changes in the middle of a packet: each packet
    is the old one or the new one, never a mix. Extreme values."""
    r = rng('tear')
    b = await setup(dut, True, True)

    async def wire():
        while True:
            b.drive(ui(1), b.pin(1))
            b.drive(ui(0), b.pin(0))
            await b.changed.wait()
    cocotb.start_soon(wire())
    values = [0x000000, 0xFFFFFF, r.randrange(1 << 24), 0x800001, r.randrange(1 << 24)]
    got = []
    for v in values:
        await b.put(0, [1 << 24 | v])        # 4.35 ms of quiet time
        await b.wait(r.uniform(1000, 9000))
        while await b.rx_level(2):
            got += await b.get(2, 1)
    for _ in range(2):
        got += await b.get(2, 1)
    sent = packets(b)
    full = [v for n, v in sent if n == 24]
    assert all(n == 24 for n, _ in sent[:-1]), sent
    order = [v for k, v in enumerate(full) if k == 0 or v != full[k - 1]]
    assert order == values[:len(order)] and len(order) >= 4, [hex(v) for v in full]
    # The pulse on CLK as the caliper starts may be read as a cut packet.
    assert [w for w in got if w >> 24 == 0] == full[:len(got)], [hex(g) for g in got]


@cocotb.test()
async def cross_caliper_reader_limits(dut):
    """The longest gap of 605 us between groups, a fast instrument, packets
    cut after 1 and 23 clocks, and good packets right after 3 ms."""
    r = rng('reader')
    b = await setup(dut, False, True)
    await b.wait(4000)

    async def packet(value, n=24, high=100, low=100, gap=605):
        for i in range(n):
            b.drive(ui(1), value >> i & 1)
            b.drive(ui(0), 0)
            await b.wait(low)
            b.drive(ui(0), 1)
            await b.wait(high if i % 4 != 3 else gap)
        b.drive(ui(1), 1)
        await b.wait(3000)

    for kw in (dict(), dict(high=60, low=60, gap=60), dict(high=300, low=300, gap=600)):
        v = r.randrange(1 << 24)
        await packet(v, **kw)
        assert await b.get(2, 1) == [v], kw
        n = r.choice([1, 23])
        await packet(0x555555, n=n)
        w, = await b.get(2, 1)
        assert w >> 24 == 0xFF and 23 - (~w & 0xFFFF) == n, (n, hex(w))
    v = r.randrange(1 << 24)
    await packet(v)
    assert await b.get(2, 1) == [v]
