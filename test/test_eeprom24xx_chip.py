"""A 24xx EEPROM through the chip pins (public draw #2). The chip is the
memory (eeprom24xx.cham, alone, without host words) and then the controller
(i2c_transfer) of a memory model written from the 24AA02 data sheet."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)
from draw_links import i2c_controller

SIGROK_ID = 'eeprom24xx'
RATE = 12e6
MEM = 1                                       # engine of the memory
OPS = ('byte-write', 'page-write', 'cur-addr-read', 'random-read', 'seq-random-read')


class Memory(I2cRegs):
    """24AA02: a write counts up inside its page of 8 and is stored at the
    STOP. After that the device is deaf for the write time."""

    def __init__(self, b, regs, busy=250, page=8):
        super().__init__(0x50, regs)
        self.b, self.busy, self.page = b, busy, page
        self.until, self.buffer = 0, {}

    def start(self, address, read):
        self.buffer = {}
        return self.b.us() >= self.until and super().start(address, read)

    def wrote(self, byte):
        if self.first:
            self.first, self.pointer = False, byte
        else:
            self.buffer[self.pointer] = byte
            self.pointer = self.pointer // self.page * self.page + (self.pointer + 1) % self.page
        return True

    def stop(self):
        for address, byte in self.buffer.items():
            self.regs[address] = byte
        if self.buffer:
            self.until = self.b.us() + self.busy


def hexes(data):
    return ' '.join('%02X' % v for v in data)


def writes(address, data):
    kind, title = ('byte-write', 'Byte write') if len(data) == 1 else ('page-write', 'Page write')
    return kind, '%s (addr=%02X, %d byte%s): %s' % (
        title, address, len(data), 's' * (len(data) > 1), hexes(data))


def reads(address, data):
    kind, title = ('random-read', 'Random access read') if len(data) == 1 else \
        ('seq-random-read', 'Sequential random read')
    return kind, '%s (addr=%02X, %d byte%s): %s' % (
        title, address, len(data), 's' * (len(data) > 1), hexes(data))


def check(samples, want):
    ann = stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS)
    got = named(SIGROK_ID, ann, *OPS)
    assert got == want, got


async def memory_chip(dut, name):
    """The chip as the memory, with random contents. Returns bench, contents."""
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng(name)
    data = [r.randrange(256) for _ in range(256)]
    prog = await b.load(MEM, 'eeprom24xx/eeprom24xx.cham', 1 / 15, outs=I2C_PINS, ins=I2C_PINS,
                        out_right=False, in_right=False, out_base=1, in_base=1)
    await b.spi.write(prog.labels['mem'], [v << 24 for v in data])
    await b.start(MEM)
    return b, data, r


def read_ops(address, count):
    return ['start', ('write', 0xA0), ('write', address), 'start', ('write', 0xA1)] + [
        ('read', k < count - 1) for k in range(count)] + ['stop']


async def poll(b):
    """Acknowledge polling: how often the device did not answer."""
    tries = 0
    while (await i2c_controller(b, ['start', ('write', 0xA0), 'stop']))[0] is not True:
        tries += 1
        assert tries < 30, 'the memory never came back'
    return tries


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_eeprom_memory(dut):
    """Page write over the end of a page, polling, byte write, random,
    sequential and current address reads, at 400 kHz."""
    b, data, r = await memory_chip(dut, 'memory')
    page = r.randrange(31) * 8
    first, new, want = page + r.randrange(4, 8), [r.randrange(256) for _ in range(5)], []
    got = await i2c_controller(b, ['start', ('write', 0xA0), ('write', first)]
                               + [('write', v) for v in new] + ['stop'])
    assert got == [True] * 7
    want.append(writes(first, new))
    for k, v in enumerate(new):
        data[page + (first + k) % 8] = v
    assert 1 <= await poll(b) < 10
    got = await i2c_controller(b, read_ops(page, 8) + ['start', ('write', 0xA1), ('read', False),
                                                       'stop'])
    assert got == [True] * 3 + data[page:page + 8] + [True, data[page + 8]], got
    want += [reads(page, data[page:page + 8]),
             ('cur-addr-read', 'Current address read: %02X' % data[page + 8])]
    # The word address after the last byte is the first one.
    where, value = 0xFF, r.randrange(256)
    await i2c_controller(b, ['start', ('write', 0xA0), ('write', where), ('write', value), 'stop'])
    await poll(b)
    got = await i2c_controller(b, read_ops(where, 3) + read_ops(page + 1, 1)
                               + ['start', ('write', 0xA2), 'stop'])
    assert got == [True] * 3 + [value, data[0], data[1]] + [True] * 3 + [data[page + 1], False]
    want += [writes(where, [value]), reads(where, [value, data[0], data[1]]),
             reads(page + 1, [data[page + 1]])]
    check(b.samples(I2C_PINS, RATE), want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_eeprom_controller(dut):
    """The chip writes a page, polls until the memory answers and reads back."""
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('controller')
    memory = Memory(b, [r.randrange(256) for _ in range(256)])
    cocotb.start_soon(i2c_device(b, memory))
    link = await I2cLink(b).open(400)
    first = r.randrange(32) * 8
    new = [r.randrange(256) for _ in range(8)]
    got = await link.run(link.write(0x50, [first] + new))
    assert all(ack for _, ack in got)
    tries = 0
    while not (await link.run(link.write(0x50, [])))[0][1]:
        tries += 1
    assert tries
    got = await link.run(link.write(0x50, [first], stop=False) + link.read(0x50, 8)
                         + link.write(0x50, [first + 2], stop=False) + link.read(0x50, 1))
    assert [v for v, _ in got[3:11]] == new == memory.regs[first:first + 8]
    assert got[-1][0] == new[2]
    check(b.samples(I2C_PINS, RATE), [writes(first, new), reads(first, new),
                                      reads(first + 2, [new[2]])])


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_eeprom_negative(dut):
    """One wrong byte in the memory and one flipped bit on SDA are seen."""
    b, data, r = await memory_chip(dut, 'negative')
    where = r.randrange(256)
    got = await i2c_controller(b, read_ops(where, 1))
    assert got[-1] == data[where]
    good = [reads(where, [data[where]])]
    check(b.samples(I2C_PINS, RATE), good)
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE), [reads(where, [data[where] ^ 4])]))
    clock = [t for t, level in b.edges(I2C_PINS[0]) if level][-6]      # bit 4 of the byte
    span = (I2C_PINS[1], clock - 0.4, clock + 1.2)
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE, flip=[span]), good))
