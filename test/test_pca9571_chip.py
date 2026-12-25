"""The PCA9571 8-bit output expander through the chip pins (public draw #61),
I2C: the chip as the host, then as the expander."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2C_PINS, I2C_CHANNELS, i2c_device, rng, stack, texts,
                        refused)
from draw_links import I2cTargetLink, i2c_controller
from draw_i2c_target import serve_frames

SIGROK_ID = 'pca9571'
RATE = 12e6
EXPANDER = 0x25


class Expander:
    def __init__(self):
        self.port, self.history = 0xFF, []

    def start(self, address, read):
        return address == EXPANDER

    def wrote(self, byte):
        self.port = byte
        self.history.append(byte)
        return True

    def send(self):
        return self.port

    def stop(self):
        pass


def check(samples, want):
    got = texts(stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS))
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_pca9571_host_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('host')
    device, ports = Expander(), [r.randrange(255) for _ in range(5)]
    cocotb.start_soon(i2c_device(b, device))
    link = await I2cLink(b).open(400)
    got = await link.run(link.read(EXPANDER, 1))
    assert got[1][0] == 0xFF, got
    await link.run(link.write(EXPANDER, ports[:4]))
    assert device.history == ports[:4]
    await link.run(link.write(EXPANDER, ports[4:]))
    got = await link.run(link.read(EXPANDER, 1))
    assert got[1][0] == ports[4], got
    want = ['Outputs read: FF'] + ['Outputs set: %02X' % v for v in ports]
    want.append('Outputs read: %02X' % ports[4])
    samples = b.samples(I2C_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['Outputs read: FF']))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][-3]      # the lowest bit of the last byte
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.0)]), want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_pca9571_expander(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('expander')
    link, device = await I2cTargetLink(b).open(EXPANDER), Expander()
    cocotb.start_soon(serve_frames(b, link.engine, lambda first, byte: device.wrote(byte),
                                   lambda: [device.port]))
    ports = [r.randrange(255) for _ in range(4)]
    want = []
    for part in (ports[:3], ports[3:]):
        got = await i2c_controller(b, ['start', ('write', EXPANDER << 1)]
                                   + [('write', v) for v in part] + ['stop'], half=5)
        assert got == [True] * (1 + len(part)), got
        got = await i2c_controller(b, ['start', ('write', EXPANDER << 1 | 1), ('read', False),
                                       'stop'], half=5)
        assert got == [True, part[-1]], got
        want += ['Outputs set: %02X' % v for v in part] + ['Outputs read: %02X' % part[-1]]
    assert device.history == ports
    check(b.samples(I2C_PINS, RATE), want)
