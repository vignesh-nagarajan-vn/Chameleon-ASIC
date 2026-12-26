"""Second test of programs/lpc. The program and its first test were not opened,
only the README and the comment block at its top (docs/draw/second-tests.md).

Source: Intel LPC Interface Specification 1.1, 251289-001, 4.2.1: START is valid
on the last clock with LFRAME# low, type and direction, address with the highest
digit first, data with the lowest digit first, two clocks to turn the bus, wait
states with SYNC 0101 and 0110, error 1010, and the abort with LFRAME# for 4
clocks (4.2.1.13)."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng

LAD, FRAME, CLK = [bidir(k) for k in range(4)], out(4), out(5)
OPEN = 0xC00


def clock(lad=None, frame=1):
    """One clock of the host word. No LAD value: the host lets go of the lines."""
    return (0xF if lad is None else lad) | frame << 4 | OPEN | (0x3C0 if lad is not None else 0)


class Peripheral:
    """A device for memory and I/O cycles. It works at each rising edge and puts its
    levels on the bus after the edge."""

    def __init__(self, b, waits):
        self.b, self.waits = b, waits           # (SYNC value, count, last SYNC) for each cycle
        self.store, self.cycles, self.low, self.fields = {}, [], 0, None
        self.aborts = 0
        cocotb.start_soon(self.run())

    async def run(self):
        b, was = self.b, 0
        while True:
            await b.changed.wait()
            level = b.pin(CLK)
            if level and not was:
                self.rise([b.pin(p) for p in LAD], b.pin(FRAME))
            was = level

    def drive(self, value):
        for k, pin in enumerate(LAD):
            self.b.drive(pin, None if value is None else value >> k & 1)

    def rise(self, lad, frame):
        lad = sum(v << k for k, v in enumerate(lad))
        if not frame:
            self.low += 1
            self.start, self.fields = lad, []
            if self.low == 4 and lad == 15:
                self.aborts += 1
            self.drive(None)
            self.plan = []
            return
        self.low = 0
        if self.fields is None or self.start:
            return
        if self.plan:                           # what comes after this edge
            self.drive(self.plan.pop(0))
            if not self.plan:
                self.fields = None
            return
        f = self.fields
        f.append(lad)
        kind, write = f[0] >> 2, f[0] >> 1 & 1
        digits = {0: 4, 1: 8}[kind]
        if len(f) < 1 + digits + 2 * write + 1:     # up to the first clock of the turn
            return
        assert f[-1] == 15, 'the turn starts with %x' % f[-1]
        assert f[0] & 1 == 0
        address = sum(d << 4 * k for k, d in enumerate(reversed(f[1:1 + digits])))
        wait, count, sync = self.waits.pop(0)
        if write:
            data = f[1 + digits] | f[2 + digits] << 4
            self.store[kind, address] = data
            answer = []
        else:
            data = self.store.get((kind, address), 0xFF)
            answer = [data & 15, data >> 4]
        self.cycles.append((kind, write, address, data))
        # At the next edge the host has let go. After that edge comes SYNC
        self.plan = [wait] * count + [sync] + answer + [15, None]


async def cycle(b, kind, write, address, data=None, start=1):
    """The host software. It gives clocks until SYNC says that the device is ready."""
    digits = {0: 4, 1: 8}[kind]
    clocks = [clock(0xA, 0)] * (start - 1) + [clock(0, 0), clock(kind << 2 | write << 1)]
    clocks += [clock(address >> 4 * k & 15) for k in reversed(range(digits))]
    if write:
        clocks += [clock(data & 15), clock(data >> 4)]
    clocks += [clock(15), clock()]
    begin = len(clocks)
    clocks += [clock()] * (len(clocks) % 2)
    seen = []

    async def run(clocks):
        for k in range(0, len(clocks), 2):
            await b.put(0, [clocks[k] | clocks[k + 1] << 16])
            word = (await b.get(0, 1, 200))[0]
            seen.extend([word >> 4 & 15, word & 15])
    await run(clocks)
    end = None
    while True:
        after = seen[begin:]
        ready = [k for k, s in enumerate(after) if s not in (5, 6)]
        if ready:
            end = begin + ready[0] + 1 + (0 if write else 2) + 2
        if end is not None and len(seen) >= end:
            break
        if len(after) > 40:
            raise AssertionError('no SYNC')
        await run([clock(), clock()])
    first = begin + ready[0]
    return seen[first], None if write else seen[first + 1] | seen[first + 2] << 4


@cocotb.test()
async def cross_lpc_cycles(dut):
    """Memory and I/O cycles with 0 to 11 wait states, an error, LFRAME# low for
    more than one clock, an abort. All levels are stable around the rising clock."""
    b, r = Bench(dut, await reset(dut), od=()), rng('cycles')
    for pin in LAD:
        b.drive(pin, None)
    await b.load(0, 'lpc/lpc_host.cham', 1 / 15, outs=LAD + [FRAME, CLK], ins=LAD, autopull=True,
                 in_right=False, autopush=True, push_bits=8)
    await b.start(0)
    await b.wait(3)
    start = b.us()
    waits = [(5, 0, 0), (5, 3, 0), (6, 11, 0), (5, 1, 10), (6, 2, 0), (5, 8, 0), (5, 0, 0), (5, 2, 0)]
    device, sent = Peripheral(b, list(waits)), []
    cases = []
    for k in range(4):
        kind = k % 2
        address, data = r.getrandbits(32 if kind else 16), r.randrange(256)
        cases += [(kind, 1, address, data), (kind, 0, address, data)]
    for n, (kind, write, address, data) in enumerate(cases):
        sync, got = await cycle(b, kind, write, address, data, start=1 + n % 3)
        sent.append((kind, write, address, data))
        assert sync == waits[n][2] and got in (None, data), (n, sync, got, data)
    assert device.cycles == sent, (device.cycles, sent)
    for _ in range(2):                          # 4.2.1.13: LFRAME# low for at least 4 clocks, LAD 1111
        await b.put(0, [clock(15, 0) * 0x10001])
        await b.get(0, 1, 200)
    assert device.aborts == 1
    await b.wait(5)
    assert not b.fights, 'both sides drive LAD: %d times' % b.fights
    rows = [(t / 1e6, v) for t, v in b.trace if t / 1e6 >= start]
    mask = 1 << FRAME | sum(1 << p for p in LAD)
    rises = [t for (_, u), (t, v) in zip(rows, rows[1:]) if ~u & v & 1 << CLK]
    moves = [t for (_, u), (t, v) in zip(rows, rows[1:]) if (u ^ v) & mask]
    for t in rises:
        near = [m - t for m in moves if -.05 < m - t < 0]
        assert not near, 'a level moves %.3f us before the clock' % near[0]
