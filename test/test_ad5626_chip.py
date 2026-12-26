"""The AD5626 12-bit DAC through the chip pins (public draw #51), against a
model with a shift register, an input latch and a DAC register."""

import cocotb

from test import reset
from draw_bench import DrawBench, out, rng, stack, texts, refused

SIGROK_ID = 'ad5626'
RATE = 60e6
PINS = SCLK, SDIN, CS, LDAC = tuple(out(k) for k in range(4))
CHANNELS = {'clk': 0, 'mosi': 1, 'cs': 2}


def check(samples, want):
    got = texts(stack([('spi', {'wordsize': 12}), (SIGROK_ID, {})], samples, RATE, CHANNELS))
    assert got == ['%.3fV' % (code / 1000) for code in want], (got, want)


async def dac(b, outputs):
    """Shifts when SCLK or CS_N rises while the other one is low (data sheet,
    table 5): a CS_N that rises with SCLK low is one clock too many. Loads at
    LDAC_N low."""
    shift, old = 0, [1] * 4
    while True:
        await b.changed.wait()
        now = [b.pin(p) for p in PINS]
        if (now[0] or now[2]) and not (old[0] or old[2]):
            shift = (shift << 1 | now[1]) & 0xFFF
        if old[3] and not now[3]:
            assert now[2], 'LDAC_N while CS_N is low'
            outputs.append(shift)
        old = now


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ad5626_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('ad5626')
    await b.load(1, 'ad5626/ad5626_dac.cham', 1 / 15, outs=PINS, out_right=False, out_base=1)
    await b.start(1)
    await b.wait(1)
    b.begin, outputs = b.us(), []
    cocotb.start_soon(dac(b, outputs))
    codes = [0, 0xFFF] + [r.randrange(1 << 12) for _ in range(6)]
    await b.put(1, [c << 20 for c in codes])
    await b.wait(20)
    assert outputs == codes, (outputs, codes)
    # Data sheet: SCLK high and low 30 ns or more, setup and hold 15 ns or more.
    edges = b.edges(SCLK, b.begin)[1:]
    assert min(q[0] - p[0] for p, q in zip(edges, edges[1:])) > 0.03
    data = [t for t, _ in b.edges(SDIN, b.begin)[1:]]
    assert all(abs(t - u) > 0.015 for t, v in edges if v for u in data)
    samples = b.samples(PINS, RATE)
    check(samples, codes)
    dut._log.info(refused(check, samples, codes[:-1] + [codes[-1] ^ 1]))
    at = [t for t, v in edges if v][-4]
    dut._log.info(refused(check, b.samples(PINS, RATE, flip=[(SDIN, at - 0.05, at + 0.05)]), codes))
