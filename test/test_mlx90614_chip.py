"""The Melexis MLX90614 infrared thermometer through the chip pins (public
draw #26), SMBus read word with PEC.

The chip reads the sensor and the I2C decoder confirms it. The drawn decoder
looks for a write where SMBus has a read, so it shows nothing on this bus. The
second test proves that: with the direction bit turned over, and nothing else,
it reads the same temperatures."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named)
from chameleon import oracle

SIGROK_ID = 'mlx90614'
RATE = 12e6
SENSOR = 0x5A
AMBIENT, OBJECT = 0x06, 0x07


def pec(data):
    """SMBus CRC-8, polynomial x^8 + x^2 + x + 1."""
    reg = 0
    for v in data:
        reg ^= v
        for _ in range(8):
            reg = (reg << 1 ^ (7 if reg & 0x80 else 0)) & 0xFF
    return reg


class Thermometer(I2cRegs):
    def __init__(self, words):
        super().__init__(SENSOR, [])
        self.words = words

    def wrote(self, byte):
        value = self.words[byte]
        reply = [value & 0xFF, value >> 8]
        self.reply = reply + [pec([SENSOR << 1, byte, SENSOR << 1 | 1] + reply)]
        return True

    def send(self):
        return self.reply.pop(0)


async def read(dut, label):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng(label)
    # 0.02 K per step, -20 to 100 degrees Celsius.
    words = {k: r.randrange(12_658, 18_657) for k in (AMBIENT, OBJECT)}
    cocotb.start_soon(i2c_device(b, Thermometer(words)))
    link = await I2cLink(b).open(100)
    for command, word in words.items():
        got = await link.run(link.write(SENSOR, [command], stop=False) + link.read(SENSOR, 3))
        low, high, check = [v for v, _ in got[3:]]
        assert high << 8 | low == word and check == pec(
            [SENSOR << 1, command, SENSOR << 1 | 1, low, high])
    return b.samples(I2C_PINS, RATE), words


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_mlx90614(dut):
    samples, words = await read(dut, 'mlx90614')
    got = [t for n, t in named('i2c', stack([('i2c', {})], samples, RATE, I2C_CHANNELS))
           if n == 'data-read']
    want = [v for w in words.values() for v in (w & 0xFF, w >> 8)]
    assert [int(t.split()[-1], 16) for k, t in enumerate(got) if k % 3 < 2] == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_mlx90614_decoder_fault(dut):
    samples, words = await read(dut, 'fault')
    assert not stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS)
    bus = oracle.decode('i2c', samples, RATE, I2C_CHANNELS)
    turned = [(s, e, [d[0].replace('READ', 'WRITE')] + list(d[1:])) for s, e, d in bus]
    got = named(SIGROK_ID, oracle.decode_stacked(SIGROK_ID, turned, {}, annotations=True))
    assert [t for _, t in got] == [t for w in words.values() for t in (
        'Temperature: %3.2f °C' % (w * 0.02 - 273.15), 'Temperature: %3.2f K' % (w * 0.02))], got
