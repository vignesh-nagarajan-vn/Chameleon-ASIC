"""The MAX7219 LED driver through the chip pins (public draw #64): registers
and digits, against a model that latches on LOAD."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, SPI_PINS, SPI_CHANNELS, rng, stack, named, refused)

SIGROK_ID = 'max7219'
RATE = 16e6
DECODE, INTENSITY, LIMIT, SHUTDOWN, TEST = 9, 10, 11, 12, 15


async def driver(b, registers):
    """A 16-bit shift register. LOAD (CS_N) rises: bits 11:8 select one."""
    sck, din, _, load = SPI_PINS
    shift, level = 0, (b.pin(sck), b.pin(load))
    while True:
        await b.changed.wait()
        now = b.pin(sck), b.pin(load)
        if now[0] and not level[0]:
            shift = (shift << 1 | b.pin(din)) & 0xFFFF
        if now[1] and not level[1]:
            registers[shift >> 8 & 15] = shift & 255
        level = now


def said(register, value):
    if 1 <= register <= 8:
        return 'digit', 'Digit %d: %02X' % (register, value)
    return 'register', {
        DECODE: 'Decode: 0b{:08b}'.format(value),
        INTENSITY: 'Intensity: %s' % {0: 'min', 15: 'max'}.get(value, value),
        LIMIT: 'Scan limit: %d' % (value + 1), SHUTDOWN: 'Shutdown: ' + ('off' if value else 'on'),
        TEST: 'Display test: ' + ('on' if value else 'off'), 0: 'No-op: '}[register]


def check(samples, want):
    got = named(SIGROK_ID, stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, SPI_CHANNELS))
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_max7219_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('max7219')
    link, registers = await SpiLink(b).open(2), {}
    cocotb.start_soon(driver(b, registers))
    await b.wait(2)
    writes = [(TEST, 0), (DECODE, r.randrange(256)), (INTENSITY, r.randrange(16)), (LIMIT, 7),
              (SHUTDOWN, 1)] + [(k, r.randrange(256)) for k in range(1, 9)] + [(0, 0)]
    await link.many([list(w) for w in writes])
    assert registers == dict(writes), registers
    want, samples = [said(*w) for w in writes], b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-2] + [('digit', 'Digit 9: 00'), want[-1]]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][-20]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[1], rise - 0.15, rise + 0.15)]), want))
