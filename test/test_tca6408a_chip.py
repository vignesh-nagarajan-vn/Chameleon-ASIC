"""The TCA6408A 8-bit I/O expander through the chip pins (public draw #74),
I2C: the chip as the host, then as the expander."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, texts, refused)
from draw_links import I2cTargetLink, i2c_controller

SIGROK_ID = 'tca6408a'
RATE = 12e6
INPUT, OUTPUT, POLARITY, DIRECTION = range(4)
NAME = ('Input port', 'Output port', 'Polarity inversion register', 'Configuration register')
VALUE = ('State of inputs', 'Outputs set', 'Polarity inverted', 'Configuration')


class Expander(I2cRegs):
    """The pointer does not move. Pins that are inputs show `outside`."""

    def __init__(self, address, outside):
        super().__init__(address, [0, 0xFF, 0, 0xFF], wrap=4)
        self.outside = outside

    def wrote(self, byte):
        if self.first:
            self.first, self.pointer = False, byte & 3
        elif self.pointer != INPUT:
            self.regs[self.pointer] = byte
        return True

    def send(self):
        if self.pointer == INPUT:
            level = self.outside & self.regs[DIRECTION] | self.regs[OUTPUT] & ~self.regs[DIRECTION]
            return (level ^ self.regs[POLARITY] & self.regs[DIRECTION]) & 255
        return self.regs[self.pointer]


def said(register, value):
    return [NAME[register], '%s: %02X' % (VALUE[register], value)]


def check(samples, want):
    got = texts(stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS))
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_tca6408a_host_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('host')
    address, want = r.choice((0x20, 0x21)), []
    device = Expander(address, r.randrange(256))
    cocotb.start_soon(i2c_device(b, device))
    link = await I2cLink(b).open(400)
    values = {OUTPUT: r.randrange(256), POLARITY: r.randrange(256), DIRECTION: r.randrange(256)}
    for register, value in values.items():
        got = await link.run(link.write(address, [register, value]))
        assert all(ack for _, ack in got) and device.regs[register] == value
        want += said(register, value)
    level = (device.outside & values[DIRECTION] | values[OUTPUT] & ~values[DIRECTION]) & 255
    level ^= values[POLARITY] & values[DIRECTION]       # only inputs are inverted
    got = await link.run(link.write(address, [INPUT], stop=False) + link.read(address, 1))
    assert got[3][0] == level, got
    want += said(INPUT, level)
    samples = b.samples(I2C_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + said(INPUT, level ^ 1)[1:]))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][-3]      # the lowest bit of the last byte
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.0)]), want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_tca6408a_expander(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('expander')
    address, value, outside = r.choice((0x20, 0x21)), r.randrange(256), r.randrange(256)
    device = Expander(address, outside)
    link = await I2cTargetLink(b).open(address)
    cocotb.start_soon(link.serve(device, [1, 1]))
    got = await i2c_controller(b, ['start'] + [('write', v) for v in (address << 1, OUTPUT, value)]
                               + ['stop'], half=5)
    assert got == [True] * 3, got
    want = said(OUTPUT, value)
    for register, answer in ((OUTPUT, value), (INPUT, outside)):
        got = await i2c_controller(b, ['start', ('write', address << 1), ('write', register),
                                       'start', ('write', address << 1 | 1), ('read', False),
                                       'stop'], half=5)
        assert got == [True] * 3 + [answer], got
        want += said(register, answer)
    assert device.regs[OUTPUT] == value
    check(b.samples(I2C_PINS, RATE), want)
