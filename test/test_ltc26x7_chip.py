"""The LTC2607 family of DACs through the chip pins (public draw #43), I2C:
the chip as the controller, then as the DAC."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, texts, refused)
from draw_links import I2cTargetLink, i2c_controller

SIGROK_ID = 'ltc26x7'
RATE = 12e6
VREF = 2.5
GROUND, GLOBAL = 0x10, 0x73                    # CA2 to CA0 at ground
WRITE, UPDATE_ON, OFF = 0x0, 0x3, 0x4
DAC_A, DAC_B, ALL = 0x0, 0x1, 0xF
COMMANDS = {WRITE: 'Write Input Register', UPDATE_ON: 'Write and Power Up DAC',
            OFF: 'Power Down DAC'}
WHERE = {DAC_A: 'DAC A', DAC_B: 'DAC B', ALL: 'All DACs'}


class Dac(I2cRegs):
    """Input registers and DAC registers. A write is three bytes long."""

    def __init__(self):
        super().__init__((GROUND, GLOBAL), [])
        self.input, self.value, self.on, self.data = [0, 0], [0, 0], [False, False], []

    def wrote(self, byte):
        self.data = [byte] if self.first else self.data + [byte]
        self.first = False
        if len(self.data) == 3:
            command, where = divmod(self.data[0], 16)
            for k in (0, 1) if where == ALL else (where,):
                if command in (WRITE, UPDATE_ON):
                    self.input[k] = self.data[1] << 8 | self.data[2]
                if command == UPDATE_ON:
                    self.value[k], self.on[k] = self.input[k], True
                if command == OFF:
                    self.on[k] = False
        return len(self.data) <= 3


def check(samples, chip, want):
    got = texts(stack([('i2c', {}), (SIGROK_ID, {'chip': chip, 'vref': VREF})], samples, RATE,
                      I2C_CHANNELS))
    assert got == want, (got, want)


def plan(r, width):
    """Frames for a DAC with `width` bits, and sigrok's lines for them. It
    divides by the highest code, the data sheet by one more."""
    frames, want = [], []
    for address, command, where in ((GROUND, WRITE, DAC_A), (GLOBAL, UPDATE_ON, ALL),
                                    (GROUND, UPDATE_ON, DAC_B), (GROUND, OFF, DAC_A)):
        code = r.randrange(1 << width)
        word = code << 16 - width
        frames.append((address, [command << 4 | where, word >> 8, word & 0xFF]))
        want += ['Global address' if address == GLOBAL else 'CA2=GND CA1=GND CA0=GND',
                 COMMANDS[command], WHERE[where]]
        want += ['%.6fV' % (VREF * code / ((1 << width) - 1))] * (2 if where == ALL else 1)
    return frames, want


def wrong_voltage(want):
    return want[:-1] + ['%.6fV' % (float(want[-1][:-1]) + 0.01)]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ltc26x7_host_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('host')
    dac, (chip, width) = Dac(), r.choice([('ltc2607', 16), ('ltc2617', 14), ('ltc2627', 12)])
    cocotb.start_soon(i2c_device(b, dac))
    link = await I2cLink(b).open(400)
    frames, want = plan(r, width)
    got = await link.run([w for f in frames for w in link.write(*f)])
    assert all(ack for _, ack in got), got
    codes = [d[1] << 8 | d[2] for _, d in frames]
    assert dac.value == [codes[1], codes[2]] and dac.on == [False, True]
    samples = b.samples(I2C_PINS, RATE)
    check(samples, chip, want)
    dut._log.info(refused(check, samples, chip, wrong_voltage(want)))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][9 + 9 + 2]    # a bit of the first code
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 1.0)]), chip, want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ltc26x7_dac(dut):
    """The chip is the DAC at one address; its host software has the registers."""
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('dac')
    dac = Dac()
    link = await I2cTargetLink(b).open(GROUND)
    cocotb.start_soon(link.serve(dac, []))
    frames, want = plan(r, 16)
    frames, want = [frames[0]] + frames[2:], want[:4] + want[9:]
    for address, data in frames:
        got = await i2c_controller(b, ['start'] + [('write', v) for v in [address << 1] + data]
                                   + ['stop'], half=5)
        assert got == [True] * 4, got
    await b.wait(100)
    codes = [d[1] << 8 | d[2] for _, d in frames]
    assert dac.value == [0, codes[1]] and dac.input == codes[:2] and dac.on == [False, True]
    check(b.samples(I2C_PINS, RATE), 'ltc2607', want)
