"""STEP and DIR through the chip pins (public draw #3): stepper_drive.cham
makes a ramp up, a reversal and a stop. stepper_count.cham is the driver side
and counts the position, on the same wires or behind a bench partner."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, ui, rng, stack, refused

SIGROK_ID = 'stepper_motor'
RATE = 4e6
STEP, DIR = bidir(0), bidir(1)


def runs(plan):
    """Host words of [(direction, steps, period in us)]."""
    return [direction << 31 | steps - 1 << 16 | period - 5 for direction, steps, period in plan]


def signed(word):
    return (word & 0xFFFF ^ 0x8000) - 0x8000


def check(samples, plan):
    """Position after every step but the last, and the speed of each gap."""
    got = stack([(SIGROK_ID, {})], samples, RATE, {'step': 0, 'dir': 1})
    steps = [(d, p) for d, n, p in plan for _ in range(n)]
    position, want = 0, []
    for d, _ in steps[:-1]:
        position += 1 if d else -1
        want.append('%d steps' % position)
    assert [d[1][0] for _, _, d in got if d[0] == 1] == want
    speeds = [float(d[1][1]) for _, _, d in got if d[0] == 0]
    for k, (speed, (_, period)) in enumerate(zip(speeds, steps[1:])):
        assert abs(speed * period / 1e6 - 1) < 0.02, (k, speed, period)


async def counter(b, step, direction):
    prog = await b.load(2, 'stepper_motor/stepper_count.cham', 1 / 15, base=0x40,
                        ins=(step, direction))
    await b.start(2)
    return prog


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_stepper_drive_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('drive')
    up, down = [60, 50, 42, 36, 32], [38, 47, 58]
    plan = [(1, r.randrange(1, 4), p) for p in up] + [(1, r.randrange(6, 12), 30)]
    plan += [(1, 1, p) for p in down] + [(0, r.randrange(3, 9), 60 + r.randrange(20))]
    prog = await b.load(1, 'stepper_motor/stepper_drive.cham', 1.0, outs=(STEP, DIR), out_base=1)
    count = await counter(b, STEP, DIR)
    await b.start(1)
    await b.put(1, runs(plan))
    total = sum(n for _, n, _ in plan)
    while sum(v for _, v in b.edges(STEP)) < total:
        await b.wait(20)
    await b.wait(10)
    samples = b.samples((STEP, DIR), RATE)
    check(samples, plan)
    # The gaps inside the queue are exact, also from one run to the next.
    rises = [t for t, v in b.edges(STEP) if v]
    want = [p for _, n, p in plan for _ in range(n)][1:]
    for a, c, p in zip(rises, rises[1:], want):
        assert abs(c - a - p) < 0.02, (c - a, p)
    for level, width in b.pulses(STEP)[1:]:
        assert width > 1.9                      # DRV8825: at least 1.9 us high and low
    turn = [t for t, _ in b.edges(DIR)[1:]]
    assert len(turn) == 2 and all(min(abs(t - e) for e in rises) > 0.65 for t in turn)
    where = signed((await b.spi.read(count.labels['position']))[0])
    assert where == sum(n if d else -n for d, n, _ in plan)
    # The negative control: a wrong plan and a spike on STEP.
    wrong = list(plan)
    wrong[5] = (0, plan[5][1], plan[5][2])
    dut._log.info(refused(check, samples, wrong))
    spike = (STEP, rises[8] + 12, rises[8] + 14)
    dut._log.info(refused(check, b.samples((STEP, DIR), RATE, flip=[spike]), plan))
    assert prog


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_stepper_count(dut):
    """A partner drives fast, short pulses: 1.9 us high, up to 250 kHz."""
    b, r = DrawBench(dut, await reset(dut)), rng('count')
    step, direction = ui(0), ui(1)
    b.drive(step, 0)
    b.drive(direction, 0)
    count = await counter(b, step, direction)
    plan = [(d, r.randrange(5, 60), r.choice([4, 5, 9])) for d in (1, 0, 0, 1, 0)]
    position = 0
    for d, n, p in plan:
        b.drive(direction, d)
        await b.wait(0.65)
        for _ in range(n):
            b.drive(step, 1)
            await b.wait(1.9)
            b.drive(step, 0)
            await b.wait(p - 1.9)
        position += n if d else -n
        got = (await b.spi.read(count.labels['position'], 2))
        assert signed(got[0]) == position, (signed(got[0]), position)
