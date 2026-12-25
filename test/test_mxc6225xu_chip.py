"""The MEMSIC MXC6225XU orientation sensor through the chip pins (public draw
#28), I2C, read and configured by i2c_transfer."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)

SIGROK_ID = 'mxc6225xu'
RATE = 12e6
SENSOR = 0x15


def status_line(v):
    """The first and the last line of the decoder's text for STATUS."""
    turn = ('vertical in upright orientation', 'rotated 90 degrees clockwise',
            'vertical in inverted orientation', 'rotated 90 degrees counterclockwise')
    return ('INT = %d' % (v >> 7), 'TILT = %d' % (v >> 4 & 1),
            'ORI[1:0] = %s: %s' % (bin(v >> 2 & 3)[2:], turn[v >> 2 & 3]),
            'OR[1:0] = %s: %s' % (bin(v & 3)[2:], turn[v & 3]))


def detection_line(v):
    return ('SHM = %d' % (v >> 6 & 1), 'threshold to %.1fg' % (0.5 + 0.5 * (v >> 4 & 3)),
            'shake count to %d ' % (16 << (v >> 2 & 3)), 'orientation count to %d ' % (16 << (v & 3)))


def check(samples, want):
    """Every item of want is the parts that one annotation must have."""
    got = [t for _, t in named(SIGROK_ID, stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE,
                                                I2C_CHANNELS))]
    assert len(got) == len(want) and all(p in g for g, w in zip(got, want) for p in w), (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_mxc6225xu_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('mxc6225xu')
    sensor = I2cRegs(SENSOR, [r.randrange(256) for _ in range(4)], wrap=4)
    cocotb.start_soon(i2c_device(b, sensor))
    link = await I2cLink(b).open(400)
    want = []
    for _ in range(2):
        x, y, status = sensor.regs[:3] = [r.randrange(256) for _ in range(3)]
        setup = r.randrange(128)
        await link.run(link.write(SENSOR, [0x03, setup]))
        got = await link.run(link.write(SENSOR, [0x00], stop=False) + link.read(SENSOR, 3))
        assert [v for v, _ in got[3:]] == [x, y, status] and sensor.regs[3] == setup
        want += [detection_line(setup), ('XOUT: %d' % x,), ('YOUT: %d' % y,), status_line(status)]
    samples = b.samples(I2C_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [status_line(status ^ 1)]))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][-10 - 5]      # a bit of YOUT
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.2)]), want))
