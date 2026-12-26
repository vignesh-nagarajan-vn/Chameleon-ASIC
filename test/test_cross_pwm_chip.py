"""Second test of programs/pwm. The programs and their first test were not opened,
only the README and the comment blocks at their top (docs/draw/second-tests.md).

There is no standard: a signal has a high time and a period. The rules here are
those of the README: the shortest and the longest settings, no pulse of a mixed
length when the setting changes, and a measured period for each reply."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

TICK = 4 * 16_666e-6                        # us


@cocotb.test()
async def cross_pwm_out(dut):
    """The shortest and longest high and low times, changes at any moment, two
    settings in a row."""
    b, r = Bench(dut, await reset(dut)), rng('out')
    await b.load(0, 'pwm/pwm_out.cham', 1 / 15)
    from chameleon import host
    await b.spi.write(host.xbar_out_addr(0), [host.route(host.src_engine(0, 0))])
    await b.start(0)
    await b.wait(3)
    start, settings = b.us(), [(6, 7), (6, 900), (900, 7), (7, 8), (30, 40), (450, 31), (6, 7)]
    settings += [(r.randrange(6, 300), r.randrange(7, 300)) for _ in range(5)]
    for k, (high, low) in enumerate(settings):
        await b.put(0, [high - 6 | low - 7 << 16])
        if k not in (3, 4):                 # two of them come with no wait
            await b.wait(r.uniform(.1, 3) + 2 * (high + low) * TICK)
    await b.wait(100)
    pulses = b.pulses(out(0), start)[1:]
    assert pulses[0][0] == 1
    seen = []
    for (_, high), (_, low) in zip(pulses[::2], pulses[1::2]):
        pair = high / TICK, low / TICK
        assert all(abs(x - round(x)) < .02 for x in pair), pair
        pair = tuple(round(x) for x in pair)
        if not seen or seen[-1] != pair:
            seen.append(pair)
    rest = iter(seen)
    assert set(seen) <= set(settings), 'a mixed period: %s' % (set(seen) - set(settings))
    assert all(x in rest for x in seen[:1]) and seen[-1] == settings[-1]
    at = [settings.index(x) if x != (6, 7) else None for x in seen]
    assert [x for x in at if x is not None] == sorted(x for x in at if x is not None), seen
    assert len(seen) >= len(settings) - 2, seen


@cocotb.test()
async def cross_pwm_in(dut):
    """Every reply is one period of the signal, in order, also when the host is
    slow. High and low times from 10 ticks to 300 us, no two periods the same."""
    b, r = Bench(dut, await reset(dut)), rng('in')
    b.drive(ui(0), 0)
    await b.load(1, 'pwm/pwm_in.cham', 1 / 15, base=0x100, ins=[ui(0)])
    await b.start(1)
    await b.wait(3)
    got, sent = [], []

    async def host():
        while True:
            got.extend(await b.get(1, 1, 1e6))
    cocotb.start_soon(host())
    cases = [(300, .7), (.7, 300), (.7, .7), (.8, 1.1)] + [(r.uniform(.7, 90), r.uniform(.7, 90)) for _ in range(24)]
    for high, low in cases:
        b.drive(ui(0), 1)
        await b.wait(high)
        b.drive(ui(0), 0)
        await b.wait(low)
        sent.append((60 * high, 60 * (high + low)))
    b.drive(ui(0), 1)
    await b.wait(80)
    at = 0
    for word in got:
        high, period = word & 0xFFFF, word >> 16
        while at < len(sent) and not (abs(sent[at][0] - high) <= 5 and abs(sent[at][1] - period) <= 5):
            at += 1
        assert at < len(sent), 'no such period: %d of %d clocks in %s' % (high, period, sent)
        at += 1
    assert len(got) >= len(cases) - 6, (len(got), len(cases))
