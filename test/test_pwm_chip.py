"""Pulse-width modulation through the chip pins (public draw #59): a generator
whose settings change without a glitch, and a meter."""

import cocotb

from test import reset
from draw_bench import DrawBench, out, ui, rng, stack, named, refused

SIGROK_ID = 'pwm'
CLOCK = 0.016666                   # us, as the test bench rounds it
RATE = 1e6 / CLOCK
TICK = 4 * CLOCK


def check(samples, settings, repeats=True):
    """`settings` are (high, low) in ticks. The decoder prints percent and us."""
    ann = stack([(SIGROK_ID, {})], samples, RATE, {'data': 0})
    got = [t for _, t in named(SIGROK_ID, ann)]
    want = []
    for high, low in settings:
        period = (high + low) * TICK
        want.append(('%f%%' % (100 * high / (high + low)),
                     '%.1f μs' % period if period > 1 else '%.1f ns' % (1000 * period)))
    pairs = list(zip(got[::2], got[1::2]))
    if repeats:
        pairs = [p for k, p in enumerate(pairs) if k == 0 or p != pairs[k - 1]]
    assert pairs == want, (pairs, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_pwm_out_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('out')
    pin = out(1)
    await b.load(2, 'pwm/pwm_out.cham', TICK, outs=(pin,))
    await b.start(2)
    settings = [(6, 7), (75, 225), (225, 75)] + [
        (r.randrange(6, 400), r.randrange(7, 400)) for _ in range(3)]
    begin = b.us() + CLOCK / 4
    for high, low in settings:
        await b.put(2, [high - 6 | low - 7 << 16])
        await b.wait(160)
    samples = b.samples((pin,), RATE, start=begin)
    check(samples, settings)
    dut._log.info(refused(check, samples, settings[:-1] + [(settings[-1][0] + 1,
                                                          settings[-1][1] - 1)]))
    rise = [t for t, v in b.edges(pin, begin)[1:] if v][-2]
    dut._log.info(refused(check, b.samples((pin,), RATE, start=begin,
                                           flip=[(pin, rise - TICK, rise)]), settings))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_pwm_in(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('in')
    pin = ui(1)
    b.drive(pin, 0)
    await b.load(2, 'pwm/pwm_in.cham', TICK, ins=(pin,), push_bits=32)
    await b.start(2)
    begin = b.us()
    await b.wait(2)
    pulses = [(r.randrange(15, 600), r.randrange(15, 600)) for _ in range(12)]

    async def signal():
        for high, low in pulses:
            for level, ticks in ((1, high), (0, low)):
                b.drive(pin, level)
                await b.wait(ticks * TICK)
        b.drive(pin, 1)
    cocotb.start_soon(signal())
    got = await b.get(2, len(pulses))
    for word, (high, low) in zip(got, pulses):
        assert abs((word & 0xFFFF) - 4 * high) <= 4, (word & 0xFFFF, 4 * high)
        assert abs((word >> 16) - 4 * (high + low)) <= 4, (word >> 16, 4 * (high + low))
    await b.wait(1)
    check(b.samples((pin,), RATE, start=begin), pulses, repeats=False)
