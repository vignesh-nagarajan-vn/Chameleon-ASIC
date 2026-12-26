"""The Nintendo Wii Nunchuk through the chip pins (public draw #57), I2C: the
chip as the console, then as the Nunchuk."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)
from draw_links import I2cTargetLink, i2c_controller
from draw_i2c_target import serve_frames

SIGROK_ID = 'nunchuk'
RATE = 12e6
NUNCHUK = 0x52


def report(r):
    """Six plain bytes and the decoder's line. A pressed button is a 0."""
    x, y = r.randrange(256), r.randrange(256)
    ax, ay, az = (r.randrange(1024) for _ in range(3))
    z, c = r.randrange(2), r.randrange(2)
    data = [x, y, ax >> 2, ay >> 2, az >> 2,
            z | c << 1 | (ax & 3) << 2 | (ay & 3) << 4 | (az & 3) << 6]
    names = ['not pressed' if v else 'pressed' for v in (z, c)]
    return data, 'Analog stick: %d/%d, accelerometer: %d/%d/%d, Z: %s, C: %s' % (
        x, y, ax, ay, az, *names)


def scrambled(data):
    """What the device sends after the start with 0x40 0x00 and a key of zeros:
    the console takes (byte ^ 0x17) + 0x17."""
    return [(v - 0x17 & 0xFF) ^ 0x17 for v in data]


def plain(data):
    return [(v ^ 0x17) + 0x17 & 0xFF for v in data]


def line_of(data):
    """The decoder does not unscramble: this is what it says to these bytes."""
    x, y, ax, ay, az, low = data
    names = ['not pressed' if low >> k & 1 else 'pressed' for k in (0, 1)]
    return 'Analog stick: %d/%d, accelerometer: %d/%d/%d, Z: %s, C: %s' % (
        x, y, ax << 2 | low >> 2 & 3, ay << 2 | low >> 4 & 3, az << 2 | low >> 6, *names)


def check(samples, want):
    got = named(SIGROK_ID, stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS),
                'nunchuk-write', 'cmd-init', 'summary', 'warning')
    assert got == want, (got, want)


START = [('nunchuk-write', 'Nunchuk write: 0x40'), ('nunchuk-write', 'Nunchuk write: 0x00'),
         ('cmd-init', 'Initialize Nunchuk')]
# Before each read the console writes the register address 0. The decoder takes
# it for the start of a start sequence.
ASK = [('nunchuk-write', 'Nunchuk write: 0x00'),
       ('warning', 'Init sequence was 1 bytes long (2 expected)')]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_nunchuk_console_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('console')
    device = I2cRegs(NUNCHUK, [0] * 256)
    cocotb.start_soon(i2c_device(b, device))
    link = await I2cLink(b).open(400)
    await link.run(link.write(NUNCHUK, [0x40, 0x00]))
    assert device.regs[0x40] == 0
    check(b.samples(I2C_PINS, RATE), START)
    for _ in range(3):
        begin = b.us()
        data, line = report(r)
        sent = scrambled(data)
        device.regs[:6] = sent
        await link.run(link.write(NUNCHUK, [0x00]))
        got = await link.run(link.read(NUNCHUK, 6))
        assert plain([v for v, _ in got[1:]]) == data and line_of(data) == line
        # A new decoder for each read: it takes the second one from register 1.
        samples = b.samples(I2C_PINS, RATE, start=begin)
        want = ASK + [('summary', line_of(sent))]
        check(samples, want)
    dut._log.info(refused(check, samples, ASK + [('summary', line)]))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][-3]      # a bit of the last byte
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE, start=begin,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.0)]), want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_nunchuk_device(dut):
    """The chip is the Nunchuk, and sends plain bytes as the devices do that are
    started with 0xF0 0x55. The console here uses the older start."""
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('device')
    link, seen = await I2cTargetLink(b).open(NUNCHUK), []
    reports = [report(r) for _ in range(2)]
    queue = [data for data, _ in reports]
    cocotb.start_soon(serve_frames(b, link.engine, lambda first, byte: seen.append(byte),
                                   lambda: queue.pop(0)))
    await i2c_controller(b, ['start'] + [('write', v) for v in (NUNCHUK << 1, 0x40, 0)] + ['stop'],
                         half=5)
    check(b.samples(I2C_PINS, RATE), START)
    for data, line in reports:
        begin = b.us()
        await i2c_controller(b, ['start', ('write', NUNCHUK << 1), ('write', 0), 'stop'], half=5)
        got = await i2c_controller(b, ['start', ('write', NUNCHUK << 1 | 1)]
                                   + [('read', k < 5) for k in range(6)] + ['stop'], half=5)
        assert got == [True] + data, (got, data)
        check(b.samples(I2C_PINS, RATE, start=begin), ASK + [('summary', line)])
    await b.wait(100)
    assert seen == [0x40, 0, 0, 0]
