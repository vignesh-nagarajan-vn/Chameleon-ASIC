"""The NES gamepad through the chip pins (public draw #21): the chip is the
console and the gamepad, on the same wires, and the console of a bench pad."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, ui, bits, rng, stack, texts, refused

SIGROK_ID = 'nes_gamepad'
RATE = 2e6
LATCH, CLK, DATA, BENCH_DATA = bidir(0), bidir(1), bidir(2), ui(0)
BUTTONS = ['A', 'B', 'Select', 'Start', 'North', 'South', 'West', 'East']


def check(samples, pressed):
    """`pressed` lists the sets of buttons. CPOL 1 and CPHA 0: DATA is taken
    at the falling edge of a clock that idles high."""
    got = texts(stack([('spi', {'cpol': 1, 'cpha': 0}), (SIGROK_ID, {})], samples, RATE,
                      {'clk': 0, 'miso': 1}))
    want = [' + '.join(b for b in BUTTONS if b in p) or 'No button is pressed' for p in pressed]
    assert got == want, (got, want)


def word(pressed):
    return sum(1 << 7 - k for k, name in enumerate(BUTTONS) if name not in pressed)


async def console(b, data):
    await b.load(1, 'nes_gamepad/nes_console.cham', 1.0, outs=(LATCH, CLK), ins=(None, None, data),
                 in_right=False, in_base=2)
    await b.start(1)


def plays(r):
    return [{'A'}, set()] + [set(r.sample(BUTTONS, r.randrange(2, 7))) for _ in range(4)]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_nes_both_and_negative(dut):
    b, states = DrawBench(dut, await reset(dut)), plays(rng('both'))
    await console(b, DATA)
    pad = await b.load(2, 'nes_gamepad/nes_pad.cham', 1 / 15, base=0x40, outs=(None, None, DATA),
                       ins=(LATCH, CLK), out_right=False, out_base=2)
    await b.start(2)
    for state in states:
        await b.spi.write(pad.labels['buttons'], [word(state) << 24])
        await b.put(1, [1])
        assert await b.get(1, 1) == [word(state)]
        await b.wait(10)
    samples = b.samples((CLK, DATA), RATE)
    check(samples, states)
    widths = [w for level, w in b.pulses(LATCH) if level]
    assert len(widths) == 6 and all(abs(w - 12) < 0.1 for w in widths)
    dut._log.info(refused(check, samples, [{'B'}] + states[1:]))
    fall = [t for t, v in b.edges(CLK) if not v][-3]
    dut._log.info(refused(check, b.samples((CLK, DATA), RATE, flip=[(DATA, fall - 1, fall + 1)]),
                          states))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_nes_console(dut):
    """A bench 4021 with 1 us from clock to data. Polls are queued back to
    back."""
    b, states = DrawBench(dut, await reset(dut)), plays(rng('console'))
    await console(b, BENCH_DATA)

    async def pad():
        for state in states:
            while not b.pin(LATCH):
                await b.changed.wait()
            for k, level in enumerate(bits(word(state), 8)):
                if k:
                    await b.until(CLK, 0)
                    await b.until(CLK, 1)
                    await b.wait(1)
                b.drive(BENCH_DATA, level)
            await b.until(LATCH, 0)
    cocotb.start_soon(pad())
    cocotb.start_soon(b.put(1, [1] * len(states)))
    assert await b.get(1, len(states)) == [word(s) for s in states]
    check(b.samples((CLK, BENCH_DATA), RATE), states)
