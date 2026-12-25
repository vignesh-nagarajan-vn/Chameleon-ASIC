"""The RTC-8564 clock through the chip pins (public draw #54), I2C at 100 kHz:
the chip as the controller, then as the clock with its registers in host
software."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)
from draw_links import I2cTargetLink, i2c_controller
from draw_clock import bcd, moment

SIGROK_ID = 'rtc8564'
RATE = 12e6
CLOCK = 0x51
SHOWN = ('read', 'write', 'bit-vl', 'reg-read', 'reg-write')


def registers(when):
    """Registers 2 to 8."""
    day, weekday, month, year, hour, minute, second = when
    return [bcd(v) for v in (second, minute, hour, day, weekday, month, year)]


def said(way, when):
    """The decoder names the classes wrong: a register that is read is 'reg-write',
    and 'read' and 'write' are exchanged for the date. The texts are right."""
    day, weekday, month, year, hour, minute, second = when
    lines = []
    for k, v in enumerate(registers(when)):
        lines.append(('reg-write', '%s register %02X: %02X' % (way, k + 2, v)))
        lines += [('bit-vl', 'Voltage low: 0')] if k == 0 else []
    return lines + [({'Write': 'read', 'Read': 'write'}[way], '%s date/time: %02d.%02d.%02d %02d:%02d:%02d' % (
        way, day, month, year, hour, minute, second))]


def check(samples, want):
    got = named(SIGROK_ID, stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS),
                *SHOWN)
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_rtc8564_host_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('host')
    clock, when = I2cRegs(CLOCK, [0] * 16, wrap=16), moment(r)
    cocotb.start_soon(i2c_device(b, clock))
    link = await I2cLink(b).open(100)
    got = await link.run(link.write(CLOCK, [2] + registers(when)))
    assert all(ack for _, ack in got) and clock.regs[2:9] == registers(when)
    later = when[:6] + ((when[6] + 1) % 60,)
    clock.regs[2] = bcd(later[6])
    got = await link.run(link.write(CLOCK, [2], stop=False) + link.read(CLOCK, 7))
    assert [v for v, _ in got[3:]] == registers(later), got
    # Data sheet, AC characteristics: SCL is high for 4 us before a STOP.
    scl, sda = (b.edges(p) for p in I2C_PINS)
    before = [(t, max(e for e in scl if e[0] < t)) for t, v in sda[1:] if v]
    setup = [t - at for t, (at, level) in before if level]
    assert len(setup) == 2 and min(setup) >= 4, setup
    want = said('Write', when) + said('Read', later)
    samples = b.samples(I2C_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + said('Read', when)[-1:]))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][-3]      # the lowest bit of the year
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.0)]), want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_rtc8564_clock(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('clock')
    clock, when = I2cRegs(CLOCK, [0] * 16, wrap=16), moment(r)
    link = await I2cTargetLink(b).open(CLOCK)
    cocotb.start_soon(link.serve(clock, [7]))
    got = await i2c_controller(b, ['start'] + [('write', v) for v in [CLOCK << 1, 2]
                                               + registers(when)] + ['stop'], half=5)
    assert got == [True] * 9, got
    got = await i2c_controller(b, ['start', ('write', CLOCK << 1), ('write', 2), 'start',
                                   ('write', CLOCK << 1 | 1)]
                               + [('read', k < 6) for k in range(7)] + ['stop'], half=5)
    assert got == [True] * 3 + registers(when), got
    check(b.samples(I2C_PINS, RATE), said('Write', when) + said('Read', when))
