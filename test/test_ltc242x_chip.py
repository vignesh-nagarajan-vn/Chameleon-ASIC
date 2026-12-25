"""The LTC2422 20-bit ADC through the chip pins (public draw #67), read-only
SPI, against a model with a busy time."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'ltc242x'
RATE = 16e6
VREF = 2.5


class Adc:
    """24 bits: EOC_N, channel, sign, extended range, 20 bits of result."""

    def __init__(self, b, codes):
        self.b, self.codes, self.channel, self.ready, self.word = b, list(codes), 0, 0, None

    def __call__(self, got):
        if got is None:
            return None
        if not got:
            self.word = None
            if self.b.us() >= self.ready and self.codes:
                self.word = self.channel << 22 | 1 << 21 | self.codes[0]
        if self.word is None:
            return 0xFF
        if len(got) == 3:                   # read: the next conversion starts
            self.codes.pop(0)
            self.channel, self.ready = 1 - self.channel, self.b.us() + 150
            return 0xFF
        return self.word >> 8 * (2 - len(got)) & 255


def said(word):
    return ('ch%d_voltage' % (word >> 22 & 1),
            '%fV' % (((word & 0x3FFFFF) - (1 << 21)) / 0xFFFFF * VREF))


def check(samples, want):
    got = [t for _, t in named(SIGROK_ID, stack([('spi', {}), (SIGROK_ID, {'vref': VREF})],
                                                samples, RATE, SPI_CHANNELS))]
    assert got == [t for _, t in want], (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ltc242x_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('ltc242x')
    codes = [r.randrange(1 << 20) for _ in range(4)]
    adc = Adc(b, codes)
    cocotb.start_soon(spi_device(b, adc))
    link = await SpiLink(b).open(1)      # SCK high for 333 ns: tHESCK is 250 ns
    results, want, busy = [], [], 0
    while len(results) < 4:
        word = int.from_bytes(bytes(await link.xfer([0, 0, 0])), 'big')
        want.append(said(word))             # sigrok shows a busy read as a voltage too
        if word >> 23:
            busy += 1
        else:
            results.append((word >> 22 & 1, word >> 21 & 1, word & 0xFFFFF))
    assert results == [(k % 2, 1, code) for k, code in enumerate(codes)], results
    assert busy >= 3
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('', '0.000000V')]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][-15]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[2], rise - 0.2, rise + 0.2)]), want))
