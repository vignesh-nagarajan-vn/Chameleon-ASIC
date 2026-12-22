"""Cross test of programs/cjtag (sealed list #14) by a session that has not
read the programs or their first test. Source: general knowledge of IEEE
1149.7 and search extracts of open implementations (escapes of 4 or 5 edges
deselect, 6 or 7 select, 8 or more reset; activation code 1100, extension code
1000, check packet), and the program's README. The standard was not opened."""

import cocotb

from test import reset
from chameleon import host
from blind_bench import Bench, bidir, out, rng, ui

TCKC, TMSC, TDO = ui(0), bidir(1), ui(1)
TCK, TMS, TDI = out(1), out(2), out(3)
HALF = 0.6                    # us, half a TCKC cycle


class Probe:
    """A two-wire probe that drives the chip's target."""

    def __init__(self, b):
        self.b, self.tms = b, 0

    async def escape(self, edges):
        b = self.b
        b.drive(TMSC, self.tms)
        await b.wait(HALF)
        b.drive(TCKC, 1)
        await b.wait(HALF)
        for _ in range(edges):
            self.tms ^= 1
            b.drive(TMSC, self.tms)
            await b.wait(HALF / 2)
        await b.wait(HALF / 2)
        b.drive(TCKC, 0)
        await b.wait(HALF)

    async def cycle(self, level):
        """One TCKC cycle. level None: the target drives; returns TMSC."""
        b = self.b
        b.drive(TMSC, level)
        if level is not None:
            self.tms = level
        await b.wait(HALF)
        b.drive(TCKC, 1)
        await b.wait(HALF * 0.9)
        got = b.pin(TMSC)
        await b.wait(HALF * 0.1)
        b.drive(TCKC, 0)
        return got

    async def activate(self, code=(0, 0, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0)):
        await self.escape(6)
        for v in code:
            await self.cycle(v)

    async def scan(self, tdi, tms, tdo):
        self.b.drive(TDO, tdo)
        await self.cycle(1 - tdi)
        await self.cycle(tms)
        got = await self.cycle(None)
        await self.b.wait(0.4)           # the target lets go after the fall
        return got


async def target(dut):
    b = Bench(dut, await reset(dut))
    for p in (TCKC, TMSC, TDO):
        b.drive(p, 0)
    await b.load(1, 'cjtag/cjtag_target.cham', 4 / 60, outs=[TCK, TMS, TDI],
                 ins=[TCKC, TMSC], in_base=1)
    await b.spi.write(host.xbar_bidir_addr(1),
                      [host.route(host.src_pass(host.in_pin_ui(1)), host.src_engine(1, 3))])
    await b.start(1)
    await b.wait(2)
    return b, Probe(b)


def tap(b, start):
    """(TMS, TDI) at every rising TCK since start."""
    tms, tdi = b.edges(TMS, 0), b.edges(TDI, 0)

    def at(e, t):
        return [lv for u, lv in e if u <= t][-1]
    return [(at(tms, t), at(tdi, t)) for t, lv in b.edges(TCK, start)[1:] if lv]


async def scans(b, p, r, n):
    start = b.us()
    want = [(r.randrange(2), r.randrange(2)) for _ in range(n)]
    tdo = [r.randrange(2) for _ in range(n)]
    got = [await p.scan(tdi, tms, v) for (tms, tdi), v in zip(want, tdo)]
    b.drive(TMSC, p.tms)
    await b.wait(2)
    return tap(b, start), want, got, tdo


@cocotb.test()
async def cross_cjtag_target_escapes(dut):
    """Scans reach the TAP only while the target is online: not before the
    activation, not after a deselect or reset escape, and again after the
    next activation. Every escape length of the classes is tried."""
    r = rng('cjtag escapes')
    b, p = await target(dut)
    clocks, _, _, _ = await scans(b, p, r, 4)
    assert clocks == [], 'TCK while offline'
    for edges in (4, 5, 8, 10):
        await p.activate()
        clocks, want, got, tdo = await scans(b, p, r, 12)
        assert (clocks, got) == (want, tdo), edges
        await p.escape(edges)
        clocks, _, _, _ = await scans(b, p, r, 6)
        assert clocks == [], 'TCK after an escape of %d edges' % edges
        await p.escape(8)
    assert b.fights == 0, b.fights


@cocotb.test()
async def cross_cjtag_target_select(dut):
    """An escape of 7 edges selects like one of 6. A wrong activation or
    extension code leaves the target offline, and the next activation works."""
    r = rng('cjtag select')
    b, p = await target(dut)
    for bad in ((1, 0, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0), (0, 0, 1, 1, 0, 1, 0, 1, 0, 0, 0, 0)):
        await p.activate(bad)
        clocks, _, _, _ = await scans(b, p, r, 5)
        assert clocks == [], bad
        await p.escape(8)
        await p.activate()
        clocks, want, got, tdo = await scans(b, p, r, 5)
        assert (clocks, got) == (want, tdo)
        await p.escape(8)
    await p.escape(7)
    for v in (0, 0, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0):
        await p.cycle(v)
    clocks, want, got, tdo = await scans(b, p, r, 5)
    assert (clocks, got) == (want, tdo)


@cocotb.test()
async def cross_cjtag_probe(dut):
    """1, 16 and 7 scans queued together against a target that answers in the
    third cycle; escapes of 4, 6 and 8 edges before, between and after."""
    r = rng('cjtag probe')
    b = Bench(dut, await reset(dut))
    clk, data = out(0), bidir(1)
    await b.load(0, 'cjtag/cjtag_probe.cham', 2 * 4 / 60, outs=[clk, data], ins=[data],
                 in_base=0, side_base=0, out_base=1)
    await b.start(0)
    await b.wait(5)
    counts, answers, seen = (1, 16, 7), [], []
    b.on = False

    async def target_side():
        """Counts escape edges and cycles; drives TDO in the third cycle."""
        edges, k = 0, 0
        last = (b.pin(clk), b.pin(data))
        while True:
            await b.changed.wait()
            await b.wait(0.002)              # both pins change in one clock
            now = (b.pin(clk), b.pin(data))
            if now == last:
                continue
            (c0, d0), (c, d) = last, now
            last = now
            if c and not c0:
                edges, level = 0, d
            elif c and c0 and d != d0:
                edges += 1
            elif c0 and not c:
                b.drive(data, None)
                if edges:
                    seen.append(('escape', edges))
                    k = 0
                    continue
                seen.append(level)
                k += 1
                if b.on and k % 3 == 2:
                    await b.wait(0.05)
                    answers.append(r.randrange(2))
                    b.drive(data, answers[-1])
                    last = (b.pin(clk), b.pin(data))
    cocotb.start_soon(target_side())
    await b.put(0, [0x20 | 7, 0x20 | 5, 0x40 | 11, 0x08C])
    await b.wait(60)
    code = [0x08C >> k & 1 for k in range(12)]
    assert seen == [('escape', 8), ('escape', 6)] + code, seen
    seen.clear()
    b.on = True
    want, words = [], []
    for n in counts:
        bits = [(r.randrange(2), r.randrange(2)) for _ in range(n)]
        words += [n - 1, sum((1 - tdi) << 2 * i | tms << 2 * i + 1
                             for i, (tdi, tms) in enumerate(bits))]
        want += bits
    got = cocotb.start_soon(b.get(0, 3))
    await b.put(0, words + [0x20 | 3])
    got = await got
    await b.wait(20)
    assert seen[-1] == ('escape', 4) and len(seen) == 3 * 24 + 1, seen
    assert [(1 - seen[3 * i], seen[3 * i + 1]) for i in range(24)] == want
    tdo = [w >> 32 - n + i & 1 for w, n in zip(got, counts) for i in range(n)]
    assert tdo == answers[:24]
    assert b.fights == 0
