"""The LM75 temperature sensor through the chip pins (public draw #72), I2C:
the chip as the host, then as the sensor."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, i2c_device, I2C_PINS, I2C_CHANNELS, rng, stack, texts,
                        refused)
from draw_links import I2cTargetLink, i2c_controller
from draw_i2c_target import serve_frames

SIGROK_ID = 'lm75'
RATE = 12e6
TEMPERATURE, CONFIG, HYSTERESIS, LIMIT = range(4)


def raw(halves):
    """9 bits, two's complement, 0.5 degrees each."""
    return [halves >> 1 & 255, (halves & 1) << 7]


class Sensor:
    """Registers of 1 or 2 bytes behind a pointer that stays."""

    def __init__(self, address, halves):
        self.address, self.pointer, self.count, self.reading = address, 0, 0, False
        self.regs = {TEMPERATURE: raw(halves), CONFIG: [0], HYSTERESIS: raw(150), LIMIT: raw(160)}

    def start(self, address, read):
        self.count, self.reading = 0, read
        return address == self.address

    def wrote(self, byte):
        if self.count == 0:
            self.pointer = byte & 3
        elif self.pointer and self.count <= len(self.regs[self.pointer]):
            self.regs[self.pointer][self.count - 1] = byte
        self.count += 1
        return True

    def send(self):
        data = self.regs[self.pointer]
        self.count += 1
        return data[(self.count - 1) % len(data)]

    def stop(self):
        pass


def check(samples, halves):
    got = texts(stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS))
    want = [t for h in halves for t in ('Temperature: %.1f °C' % (h / 2),
                                        'Temperature: %.1f K' % (h / 2 + 273.15))]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_lm75_host_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('host')
    address, heat = r.randrange(0x48, 0x50), [r.randrange(2, 250) for _ in range(3)]
    sensor = Sensor(address, heat[0])
    cocotb.start_soon(i2c_device(b, sensor))
    link = await I2cLink(b).open(400)
    for halves in heat:                     # the pointer is at the temperature
        sensor.regs[TEMPERATURE] = raw(halves)
        got = await link.run(link.read(address, 2))
        assert [v for v, _ in got[1:]] == raw(halves), got
    stop = b.us()
    limits = [r.randrange(-110, 250) for _ in range(2)]
    for register, data in ((CONFIG, [0x02]), (HYSTERESIS, raw(limits[0])), (LIMIT, raw(limits[1]))):
        await link.run(link.write(address, [register] + data))
        assert sensor.regs[register] == data
        got = await link.run(link.write(address, [register], stop=False)
                             + link.read(address, len(data)))
        assert [v for v, _ in got[3:]] == data, got
    samples = b.samples(I2C_PINS, RATE, end=stop)
    check(samples, heat)
    dut._log.info(refused(check, samples, heat[:-1] + [heat[-1] ^ 1]))
    rises = [t for t, v in b.edges(I2C_PINS[0]) if v and t < stop]
    at = rises[-1 - 1 - 8]                  # the 0.5 degree bit of the last read
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE, end=stop,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.0)]), heat))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_lm75_sensor(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('sensor')
    address, heat = r.randrange(0x48, 0x50), [r.randrange(2, 250) for _ in range(2)]
    link, sensor = await I2cTargetLink(b).open(address), Sensor(address, heat[0])

    def wrote(first, byte):
        sensor.count = 0 if first else sensor.count
        sensor.wrote(byte)
    cocotb.start_soon(serve_frames(b, link.engine, wrote,
                                   lambda: list(sensor.regs[sensor.pointer])))
    for halves in heat:
        sensor.regs[TEMPERATURE] = raw(halves)
        got = await i2c_controller(b, ['start', ('write', address << 1 | 1), ('read', True),
                                       ('read', False), 'stop'], half=5)
        assert got == [True] + raw(halves), got
    stop = b.us()
    limit = raw(r.randrange(-110, 250))
    got = await i2c_controller(b, ['start'] + [('write', v) for v in [address << 1, LIMIT] + limit]
                               + ['start', ('write', address << 1 | 1), ('read', True),
                                  ('read', False), 'stop'], half=5)
    assert got == [True] * 5 + limit, got
    check(b.samples(I2C_PINS, RATE, end=stop), heat)
