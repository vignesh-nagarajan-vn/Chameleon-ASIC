"""The MEMSIC MXC6225XU orientation sensor through the chip pins (public draw
#28), I2C, read and configured by i2c_transfer."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)

SIGROK_ID = 'mxc6225xu'
RATE = 12e6
SENSOR, DETECTION = 0x15, 0x04


def status_line(v):
    """The first and the last line of the decoder's text for STATUS."""
    turn = ('vertical in upright orientation', 'rotated 90 degrees clockwise',
            'vertical in inverted orientation', 'rotated 90 degrees counterclockwise')
    return ('INT = %d' % (v >> 7), 'TILT = %d' % (v >> 4 & 1),
            'ORI[1:0] = %s: %s' % (bin(v >> 2 & 3)[2:], turn[v >> 2 & 3]),
            'OR[1:0] = %s: %s' % (bin(v & 3)[2:], turn[v & 3]))


def check(samples, want):
    """Every item of want is the parts that one annotation must have."""
    got = [t for _, t in named(SIGROK_ID, stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE,
                                                I2C_CHANNELS))]
    assert len(got) == len(want) and all(p in g for g, w in zip(got, want) for p in w), (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_mxc6225xu_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('mxc6225xu')
    sensor = I2cRegs(SENSOR, [r.randrange(256) for _ in range(5)] + [0] * 3, wrap=8)
    cocotb.start_soon(i2c_device(b, sensor))
    link = await I2cLink(b).open(400)
    want = []
    for _ in range(2):
        x, y, status = sensor.regs[:3] = [r.randrange(256) for _ in range(3)]
        got = await link.run(link.write(SENSOR, [0x00], stop=False) + link.read(SENSOR, 3))
        assert [v for v, _ in got[3:]] == [x, y, status]
        want += [('XOUT: %d' % x,), ('YOUT: %d' % y,), status_line(status)]
    stop = b.us()
    samples = b.samples(I2C_PINS, RATE, end=stop)
    # DETECTION is register 4 in the data sheet. sigrok expects it at 3 and stops
    # with an AttributeError at 4, so this write is not in the recording.
    setup = r.randrange(128)
    await link.run(link.write(SENSOR, [DETECTION, setup]))
    assert sensor.regs[DETECTION] == setup
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [status_line(status ^ 1)]))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v and t < stop][-10 - 5]      # a bit of YOUT
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE, end=stop,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.2)]), want))
