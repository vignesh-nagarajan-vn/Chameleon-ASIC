"""Second test of programs/z80. The programs and their first test were not opened,
only the README and the comment blocks at their top (docs/draw/second-tests.md).

Source: Zilog Z80 CPU user manual, figures 5 to 7: a fetch takes the byte before
RD_N rises, "the WR signal goes inactive one-half T state before the address and
data bus contents are changed", RD_N and MREQ_N fall together. A T state of a
2.5 MHz CPU is 0.4 us."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng

DATA = [bidir(k) for k in range(8)]
M1, RD, WR, MREQ, IORQ = LINES = [out(k) for k in range(5)]
T = .4


def phases(first, second):
    """Host word: the lines that are low in each phase."""
    word = 0
    for n, lines in enumerate((first, second)):
        word |= (31 - sum(1 << LINES.index(p) for p in lines)) << 5 * n
    return word


CYCLES = dict(fetch=phases((M1,), (M1, MREQ, RD)), read=phases((), (MREQ, RD)), write=phases((MREQ,), (MREQ, WR)),
              port_in=phases((), (IORQ, RD)), port_out=phases((), (IORQ, WR)))


@cocotb.test()
async def cross_z80_cycles(dut):
    """Cycles of all five kinds in a random order, a memory with an access time of
    one T state that keeps the bus for 80 ns after RD_N. The chip is off the bus in
    each read."""
    b, r = Bench(dut, await reset(dut)), rng('cycles')
    for pin in DATA:
        b.drive(pin, None)
    await b.load(0, 'z80/z80_control.cham', 1 / 15, outs=LINES)
    await b.load(1, 'z80/z80_data.cham', 1 / 15, base=0x100, outs=DATA, ins=DATA)
    await b.start(1, 0)
    await b.wait(3)
    assert all(b.pin(p) for p in LINES)
    answers = []

    async def memory():
        while True:
            await b.until(RD, 0)
            value, start = answers.pop(0), b.us()
            await b.wait(T)
            for k, pin in enumerate(DATA):
                b.drive(pin, value >> k & 1)
            await b.until(RD, 1)
            await b.wait(.08)
            for pin in DATA:
                b.drive(pin, None)
            assert b.us() - start > 1.5 * T, 'RD_N is low for %.2f us' % (b.us() - start)
    cocotb.start_soon(memory())
    cases = [(k, x) for k in CYCLES for x in (0, 255)] + [(r.choice(list(CYCLES)), r.randrange(256)) for _ in range(30)]
    start, reads, got = b.us(), [], []

    async def host():
        while True:
            got.extend(await b.get(1, 1, 1e6))
    cocotb.start_soon(host())
    for kind, value in cases:
        write = kind in ('write', 'port_out')
        if not write:
            answers.append(value)
            reads.append(value)
        await b.put(1, [value | write << 8])
        await b.put(0, [CYCLES[kind]])
    await b.wait(80)
    assert got == reads, (got, reads)
    assert not b.fights, 'two drivers on the bus, %d times' % b.fights
    rows = [(t / 1e6, v) for t, v in b.trace if t / 1e6 >= start]
    seen, low, first = [], None, None
    data = [(t, y >> 8 & 255) for (_, x), (t, y) in zip(rows, rows[1:]) if (x ^ y) >> 8 & 255]
    for (_, x), (t, y) in zip(rows, rows[1:]):
        for p in LINES:
            if x >> p & 1 and not y >> p & 1:
                if first is None:
                    first, falls = t, {}
                falls[p] = t
        if first is not None and all(y >> p & 1 for p in LINES):
            strobe = WR if WR in falls else RD
            request = IORQ if IORQ in falls else MREQ
            kind = {(M1, RD, MREQ): 'fetch', (RD, MREQ): 'read', (WR, MREQ): 'write', (RD, IORQ): 'port_in',
                    (WR, IORQ): 'port_out'}[tuple(sorted(falls))]
            value = None
            if strobe == RD:
                assert abs(falls[RD] - falls[request]) < .02
            else:
                value = x >> 8 & 255
                near = [m - t for m, _ in data if falls[WR] - .02 < m < t + T / 2 - .01]
                assert not near, 'data moves %.2f us from the rise of WR_N' % near[0]
            if kind == 'write':
                assert falls[WR] - falls[MREQ] > .9 * T / 2, 'WR_N falls with MREQ_N'
            seen.append((kind, value))
            first = None
    assert seen == [(k, v if k in ('write', 'port_out') else None) for k, v in cases], seen
