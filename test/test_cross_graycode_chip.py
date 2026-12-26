"""Second test of programs/graycode. The programs and their first test were not
opened, only the README and the comment blocks at their top
(docs/draw/second-tests.md).

Source: Gray's patent, US 2632058: "successive code groups differ by one digit
only". The table is built by reflection, as in the patent, not with n ^ n >> 1."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui


def table(bits):
    """Reflected binary code: the list, then the list from the end with a new 1."""
    codes = [0]
    for k in range(bits):
        codes += [c | 1 << k for c in reversed(codes)]
    return codes


@cocotb.test(expect_fail=True)      # FV-73
@cocotb.parametrize(lines=[2, 3, 6])
async def cross_graycode_out(dut, lines):
    """An encoder with 2, 3 and 6 lines: moves in both directions, across the end of
    the code, the shortest time between steps. Every step moves one line."""
    r = rng('out')
    b = Bench(dut, await reset(dut))
    prog = await b.load(0, 'graycode/gray_out.cham', 1 / 15, outs=[out(k) for k in range(lines)])
    await b.spi.write(prog.labels['mask'], [2 ** lines - 1])
    await b.start(0)
    await b.wait(3)
    codes, position, start, sent = table(lines), 0, b.us(), []
    moves = [(1, 0, 30), (1, 1, 30), (3, 1, 9), (9, 0, 9)]
    moves += [(r.randrange(1, 40), r.randrange(2), r.randrange(9, 60)) for _ in range(4)] + [(70, 0, 9)]
    for steps, down, ticks in moves:
        await b.put(0, [steps - 1 | down << 8 | ticks - 9 << 16])
        for k in range(steps):
            position = (position - 1 if down else position + 1) % 2 ** lines
            sent.append((position, None if k == 0 else ticks))
    await b.wait(200)
    rows = [(t / 1e6, v & 2 ** lines - 1) for t, v in b.trace if t / 1e6 >= start]
    steps = [(t, v, u) for (_, u), (t, v) in zip(rows, rows[1:]) if u != v]
    assert all(bin(u ^ v).count('1') == 1 for _, v, u in steps), 'two lines move at once'
    assert [codes.index(v) for _, v, _ in steps] == [p for p, _ in sent], lines
    for (t0, _, _), (t, _, _), (_, ticks) in zip(steps, steps[1:], sent[1:]):
        assert ticks is None or abs((t - t0) * 15 / ticks - 1) < .02, (lines, t - t0, ticks, steps[:12])


async def reader(dut, pins):
    b = Bench(dut, await reset(dut))
    for pin in pins:
        b.drive(pin, 0)
    await b.load(1, 'graycode/gray_in.cham', 1 / 15, base=0x100, ins=pins)
    await b.start(1)
    await b.wait(5)
    got = []

    async def host():
        while True:
            got.extend(await b.get(1, 1, 1e6))
    cocotb.start_soon(host())
    return b, got


@cocotb.test()
@cocotb.parametrize(lines=[8, 2])
async def cross_graycode_in(dut, lines):
    """A disk with 8 lines and one with 2. Steps in both directions across the end,
    a line that bounces, and a turn that is faster than the host."""
    r = rng('in')
    pins = [bidir(k) for k in range(8)] if lines == 8 else [ui(0), ui(1)]
    b, got = await reader(dut, pins)
    codes, at, sent = table(lines), 0, []

    def show(position):
        for k, pin in enumerate(pins):
            if b.ext[pin] != codes[position] >> k & 1:
                b.drive(pin, codes[position] >> k & 1)
    for step in [-1, 1, 1, 1, -1] + [r.choice([-1, 1, 1, 1]) for _ in range(20)]:
        at = (at + step) % 2 ** lines
        show(at)
        sent.append(at)
        await b.wait(r.uniform(45, 70))         # the host reads each one
    assert got == sent, (lines, got, sent)
    was, at = at, (at + 1) % 2 ** lines
    for k in range(15):                         # contact bounce of 1 to 5 us
        show(at if k % 2 == 0 else was)
        await b.wait(r.uniform(1, 5))
    await b.wait(150)
    assert set(got[len(sent):]) <= {was, at} and got[-1] == at, got[len(sent):]
    first = len(got)
    for _ in range(50):
        at = (at + 1) % 2 ** lines
        show(at)
        await b.wait(1.5)
    await b.wait(150)
    assert got[-1] == at and len(got) > first, (got[first:], at)
