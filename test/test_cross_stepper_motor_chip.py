"""Second test of programs/stepper_motor, written from the document. The program
and its first test were not opened, only the comment block at its top, which has
the host words (docs/draw/second-tests.md).

Source: Allegro A4988 data sheet, timing requirements, figure 1: STEP high (tA)
and low (tB) at least 1 us, DIR stable 200 ns before (tC) and after (tD) STEP
rises. The driver moves at the rising edge."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

HOLD = SETUP = 0.2


def run(period, steps, down):
    return period - 5 | steps - 1 << 16 | down << 31


async def driver(dut, scale=1):
    b = Bench(dut, await reset(dut), scale=scale)
    await b.load(0, 'stepper_motor/stepper_drive.cham', 1, outs=[out(0), out(1)], out_base=1)
    await b.start(0)
    return b


def rises(b):
    """[(time, DIR)] of the steps, after a look at every time of figure 1."""
    step, direction = b.edges(out(0)), b.edges(out(1))
    for (t, level), (u, _) in zip(step[1:], step[2:]):
        assert u - t > 1 - .02, 'STEP is %s for %.2f us' % ('high' if level else 'low', u - t)
    found = []
    for t in (t for t, level in step[1:] if level):
        near = [c for c, _ in direction[1:] if t - SETUP < c < t + HOLD]
        assert not near, 'DIR moves %.3f us from a step' % (near[0] - t)
        found.append((t, [level for c, level in direction if c <= t][-1]))
    return found


@cocotb.test()
async def cross_stepper_turns(dut):
    """Runs of 1 to 3 steps at the shortest period, with a turn at each run, then
    random ones: tA to tD hold, no step is lost and the period is the asked one."""
    b, r = await driver(dut), rng('turns')
    runs = [(13, r.randrange(2, 5), k & 1) for k in range(6)] + [(13, 1, 0), (14, 2, 1), (40, 1, 0), (41, 1, 1)] + [
        (r.choice([13, 20, r.randrange(13, 90)]), r.randrange(1, 5), r.randrange(2)) for _ in range(12)]
    cocotb.start_soon(b.put(0, [run(*x) for x in runs]))
    await b.wait(sum(p * n for p, n, _ in runs) + 400)
    steps = rises(b)
    assert [d for _, d in steps] == [d for _, n, d in runs for _ in range(n)]
    k = 0
    for period, count, _ in runs:
        for a, c in zip(steps[k:k + count], steps[k + 1:k + count]):
            assert abs(c[0] - a[0] - period) < .03, (period, c[0] - a[0])
        k += count


@cocotb.test()
async def cross_stepper_rest(dut):
    """A long period, then an empty queue: the motor stands still and does not
    lose its next first step. The gap between two queued runs is one period."""
    b = await driver(dut, scale=15)
    await b.put(0, [run(9000, 2, 0), run(500, 3, 1)])
    await b.wait(24000)
    first = rises(b)
    assert [d for _, d in first] == [0, 0, 1, 1, 1]
    gaps = [c[0] - a[0] for a, c in zip(first, first[1:])]
    assert abs(gaps[0] - 9000) < 1 and min(abs(gaps[1] - p) for p in (9000, 500)) < 1, gaps
    assert all(abs(g - 500) < 1 for g in gaps[2:]), gaps
    await b.put(0, [run(300, 1, 0)])
    await b.wait(3000)
    assert [d for _, d in rises(b)][5:] == [0]


async def counter(dut):
    b = Bench(dut, await reset(dut))
    b.drive(ui(0), 0)
    b.drive(ui(1), 0)
    prog = await b.load(1, 'stepper_motor/stepper_count.cham', 1 / 15, base=0x100, ins=[ui(0), ui(1)])
    await b.start(1)
    await b.wait(5)

    async def read(name):
        return (await b.spi.read(prog.labels[name]))[0]
    return b, read


async def step(b, up, high, low, setup=.22, hold=.21):
    """DIR has its value only from tC before to tD after the rising edge."""
    b.drive(ui(1), up)
    await b.wait(setup)
    b.drive(ui(0), 1)
    at = b.us()
    await b.wait(hold)
    b.drive(ui(1), 1 - up)
    await b.wait(high - hold)
    b.drive(ui(0), 0)
    await b.wait(low - setup)
    return at


@cocotb.test(expect_fail=True)      # FV-62
async def cross_stepper_count_dir(dut):
    """The counter as a motor driver: DIR is valid for tC and tD only, STEP is
    1.05 us high or 1.05 us low, through 0 in both directions."""
    b, read = await counter(dut)
    r, position = rng('count'), 0
    for burst in range(12):
        up = [0, 0, 1][burst % 3]
        for _ in range(r.randrange(3, 9)):
            up = up if r.random() < .7 else 1 - up
            await step(b, up, *r.choice([(1.05, 3), (3, 1.05), (2, 2.5)]))
            position += 1 if up else -1
        await b.wait(4)
        got = await read('position')
        assert got & 0xFFFF == position & 0xFFFF, (burst, hex(got), position)


@cocotb.test()
async def cross_stepper_count_time(dut):
    """`time` is the CYCLES value of the last step, and a change of DIR alone is
    no step."""
    b, read = await counter(dut)
    seen = []
    for wait in (6, 30, 111):
        at = await step(b, 1, 2, 2, hold=1)
        await b.wait(4)
        for level in 1, 0, 1:
            b.drive(ui(1), level)
            await b.wait(1)
        seen.append((at, await read('time'), await read('position')))
        await b.wait(wait)
    assert [p & 0xFFFF for _, _, p in seen] == [1, 2, 3]
    for (a, x, _), (c, y, _) in zip(seen, seen[1:]):
        assert abs((y - x) / 60 - (c - a)) < .3, (y - x, c - a)
