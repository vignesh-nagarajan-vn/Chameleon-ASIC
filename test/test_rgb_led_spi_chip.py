"""A string of RGB LEDs with clock and data (public draw #12): the chip is
the controller (spi_stream) and the first LED of the string (rgb_led.cham). A
bench LED hangs behind it."""

import cocotb

from test import reset
from draw_bench import DrawBench, SpiLink, SCK, MOSI, out, rng, stack, texts, refused

SIGROK_ID = 'rgb_led_spi'
RATE = 16e6
NEXT_CLK, NEXT_DATA = out(0), out(1)


def check(samples, colors):
    got = texts(stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, {'clk': 0, 'mosi': 1}))
    want = ['#%06x' % c for c in colors]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_rgb_led_string_and_negative(dut):
    """Two frames for three LEDs. The decoder sees both ends of the first."""
    b, r = DrawBench(dut, await reset(dut)), rng('string')
    link = await SpiLink(b).open(0.5)
    await b.load(2, 'rgb_led_spi/rgb_led.cham', 1 / 15, base=0x40, outs=(NEXT_CLK, NEXT_DATA),
                 ins=(SCK, MOSI), in_right=False, in_base=1, out_base=1)
    await b.start(2)
    first, sent, behind = [], [], []
    for k in range(2):
        colors = [r.randrange(1 << 24) for _ in range(3)]
        await link.xfer([c >> s & 0xFF for c in colors for s in (16, 8, 0)])
        first += await b.get(2, 1)
        assert first[-1] == colors[0]
        sent += colors
        behind += colors[1:]
        await b.wait(520)                                 # the pause that latches
    check(b.samples((SCK, MOSI), RATE), sent)
    check(b.samples((NEXT_CLK, NEXT_DATA), RATE), behind)
    dut._log.info(refused(check, b.samples((SCK, MOSI), RATE), sent[1:] + sent[:1]))
    rise = [t for t, v in b.edges(SCK) if v][30]
    dut._log.info(refused(check, b.samples((SCK, MOSI), RATE, flip=[(MOSI, rise - .2, rise + .2)]),
                          sent))
