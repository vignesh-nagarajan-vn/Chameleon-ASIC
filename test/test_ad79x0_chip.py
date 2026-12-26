"""The AD7920 class of ADCs through the chip pins (public draw #49): 16-bit
conversions and the power-down frame, against a model of the converter."""

import cocotb

from test import reset
from draw_bench import (DrawBench, spi_device, pull_up, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'ad79x0'
RATE = 60e6
VREF = 3.3


def check(samples, want):
    got = named(SIGROK_ID, stack([('spi', {}), (SIGROK_ID, {'vref': VREF})], samples, RATE,
                                 SPI_CHANNELS))
    assert got == want, (got, want)


def said(code):
    """A conversion. sigrok divides by the highest code, the data sheet by
    one more."""
    return [('mode', 'Normal Mode'), ('validation', 'Complete conversion'),
            ('voltage', '%.6fV' % (VREF * code / 4095))]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ad79x0_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('ad79x0')
    # The voltages at each fall of CS_N. The sixth is a frame of 8 clocks, which
    # switches the converter off, the next one only wakes it up.
    codes = [r.randrange(4095) for _ in range(5)] + [0] + [0xFFF] + [r.randrange(4095)]
    taken = iter(codes)
    now = {'code': 0}

    def converter(got):
        if got is None:
            return None
        if not got:
            now['code'] = next(taken)          # 4 zeros, then 12 bits
        return now['code'] >> 8 if not got else now['code'] & 0xFF
    cocotb.start_soon(spi_device(b, converter))
    sck, _, miso, cs = SPI_PINS
    pull_up(b, cs)
    await b.load(1, 'ad79x0/ad79x0_adc.cham', 1 / 7.5, outs=(sck, None, None, cs),
                 ins=(None, None, miso, None), in_right=False, in_base=2)
    await b.start(1)
    await b.wait(2)
    b.begin = b.us()
    cocotb.start_soon(b.put(1, [15] * 5 + [7] + [15] * 2))
    got = await b.get(1, 8)
    await b.wait(2)
    assert got[:5] + got[6:] == codes[:5] + codes[6:], got
    want = [line for c in codes[:5] for line in said(c)]
    want += [('mode', 'Power Down Mode'), ('validation', 'Invalid data'),
             ('mode', 'Power Up Mode'), ('validation', 'Invalid data')] + said(codes[-1])
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-3] + said(codes[-1] ^ 1)))
    at = [t for t, v in b.edges(SPI_PINS[0], b.begin)[1:] if v][-5]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[2], at - 0.1, at + 0.1)]), want))
