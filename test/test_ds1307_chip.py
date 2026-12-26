"""The DS1307 clock through the chip pins (public draw #53), I2C at 100 kHz: the
chip as the controller, then as the clock with its registers in host software."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)
from draw_links import I2cTargetLink, i2c_controller
from draw_clock import bcd, moment

SIGROK_ID = 'ds1307'
RATE = 12e6
CLOCK = 0x68
DAYS = 'Sunday Monday Tuesday Wednesday Thursday Friday Saturday'.split()
SHOWN = ('read_date_time', 'write_date_time', 'bit_out', 'bit_sqwe', 'bit_rs', 'bit_ram',
         'bit_clock_halt', 'warning')


def registers(when):
    day, weekday, month, year, hour, minute, second = when
    return [bcd(v) for v in (second, minute, hour, weekday + 1, day, month, year)]


def said(way, when):
    day, weekday, month, year, hour, minute, second = when
    return [('bit_clock_halt', 'Clock halt: 0'),
            ('read_date_time' if way == 'Read' else 'write_date_time',
             '%s date/time: %s, %02d.%02d.%4d %02d:%02d:%02d' % (
                 way, DAYS[weekday], day, month, 2000 + year, hour, minute, second))]


def check(samples, want):
    got = named(SIGROK_ID, stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS),
                *SHOWN)
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ds1307_host_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('host')
    clock = I2cRegs(CLOCK, [0x80] + [0] * 63, wrap=64)
    cocotb.start_soon(i2c_device(b, clock))
    link = await I2cLink(b).open(100)
    when, ram = moment(r), r.randrange(256)
    # Set the clock with a 4096 Hz output and one byte of RAM.
    got = await link.run(link.write(CLOCK, [0] + registers(when) + [0x11, ram]))
    assert all(ack for _, ack in got) and clock.regs[:9] == registers(when) + [0x11, ram]
    later = when[:6] + ((when[6] + 1) % 60,)
    clock.regs[0] = bcd(later[6])
    got = await link.run(link.write(CLOCK, [0], stop=False) + link.read(CLOCK, 7))
    assert [v for v, _ in got[3:]] == registers(later), got
    first, second = said('Written', when), said('Read', later)
    want = first[:1] + [('bit_out', 'Output control: 0'), ('bit_sqwe', 'Square wave output: enabled'),
                        ('bit_rs', 'Square wave output rate: 4096Hz'),
                        ('bit_ram', 'SRAM: 0x%02X' % ram)] + first[1:] + second
    samples = b.samples(I2C_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + said('Read', when)[1:]))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][-3]      # the lowest bit of the year
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 2.0)]), want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ds1307_clock(dut):
    """The chip is the clock: it keeps the registers and sends them."""
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('clock')
    clock, when = I2cRegs(CLOCK, [0] * 64, wrap=64), moment(r)
    link = await I2cTargetLink(b).open(CLOCK)
    cocotb.start_soon(link.serve(clock, [7]))
    got = await i2c_controller(b, ['start'] + [('write', v) for v in [CLOCK << 1, 0]
                                               + registers(when)] + ['stop'], half=5)
    assert got == [True] * 9, got
    got = await i2c_controller(b, ['start', ('write', CLOCK << 1), ('write', 0), 'start',
                                   ('write', CLOCK << 1 | 1)]
                               + [('read', k < 6) for k in range(7)] + ['stop'], half=5)
    assert got == [True] * 3 + registers(when), got
    check(b.samples(I2C_PINS, RATE), said('Written', when) + said('Read', when))
