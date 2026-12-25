"""The Xicor X2444 NOVRAM through the chip pins (public draw #18). SPI with a
CS that is active high: spi_stream with an inverted route for CS."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, CS, rng, stack,
                        named, refused)

SIGROK_ID = 'x2444m'
RATE = 16e6


class Novram:
    """16 words of RAM with an EEPROM behind it, and the write enable latch.
    A store takes 50 us here and up to 10 ms in the part, and it stops all
    other functions."""

    def __init__(self, b, eeprom):
        self.b, self.ready = b, 0
        self.eeprom, self.ram = list(eeprom), [0xDEAD] * 16
        self.enabled = self.recalled = False

    def __call__(self, got):
        if got is None:
            if len(self.last) == 3 and self.last[0] & 7 == 3 and self.enabled:
                self.ram[self.last[0] >> 3 & 15] = self.last[1] << 8 | self.last[2]
            return None
        self.last = got
        if not got:
            assert self.b.us() >= self.ready, 'a command during a store'
            return None
        op, word = got[0] & 7, got[0] >> 3 & 15
        if len(got) == 1:
            if op == 5:
                self.ram, self.recalled = list(self.eeprom), True
            elif op == 4:
                self.enabled = self.recalled
            elif op == 0:
                self.enabled = False
            elif op == 1 and self.enabled:
                self.eeprom, self.enabled = list(self.ram), False
                self.ready = self.b.us() + 50
        if op & 6 == 6 and len(got) < 3:
            return self.ram[word] >> 8 * (2 - len(got)) & 0xFF
        return None


def check(samples, want):
    ann = stack([('spi', {'cs_polarity': 'active-high'}), (SIGROK_ID, {})], samples, RATE,
                SPI_CHANNELS)
    got = named(SIGROK_ID, ann)
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_x2444m_and_negative(dut):
    """Recall, read, write enable, write, store, and a write that the device
    refuses."""
    b, r = DrawBench(dut, await reset(dut)), rng('x2444m')
    memory = Novram(b, (r.randrange(1 << 16) for _ in range(16)))
    cocotb.start_soon(spi_device(b, memory, active=1))
    link = SpiLink(b)
    source = host.src_engine(link.engine, 3)
    await link.open(0.8)                         # SK high for 0.4 us (tSKH)
    b.od.pop(CS)                                 # a pull-down: not selected is low
    await b.spi.write(host.xbar_bidir_addr(CS - 8), [host.route(source, source, invert=True)])
    await b.wait(5)
    begin = b.us()
    where, other = r.sample(range(16), 2)
    old, new = memory.eeprom[where], r.randrange(1 << 16)

    def read(word):
        return [0x86 | word << 3, 0, 0]

    def write(word, value):
        return [0x83 | word << 3, value >> 8, value & 0xFF]
    got = await link.many([[0x85], read(where), write(where, new), [0x84], write(where, new),
                           read(where), [0x81]])
    await b.wait(55)
    got += await link.many([write(other, new), read(other), [0x82]])
    values = [g[1] << 8 | g[2] for g in got if len(g) == 3]
    assert values[0] == old and values[3] == new and values[5] == memory.eeprom[other]
    assert memory.eeprom[where] == new and memory.eeprom[other] != new
    want = [('rcl', 'RCL'), ('read', 'READ: 0x%x => 0x%4.4x' % (where, old)),
            ('write', 'WRITE: 0x%x => 0x%4.4x' % (where, new)), ('wren', 'WREN'),
            ('write', 'WRITE: 0x%x => 0x%4.4x' % (where, new)),
            ('read', 'READ: 0x%x => 0x%4.4x' % (where, new)), ('sto', 'STO'),
            ('write', 'WRITE: 0x%x => 0x%4.4x' % (other, new)),
            ('read', 'READ: 0x%x => 0x%4.4x' % (other, memory.eeprom[other])),
            ('sleep', 'SLEEP')]
    samples = b.samples(SPI_PINS, RATE, start=begin)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:1] + [('read', 'READ: 0x%x => 0x%4.4x' % (
        where, old ^ 2))] + want[2:]))
    rise = [t for t, v in b.edges(SPI_PINS[0], begin) if v][8 + 20]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE, start=begin,
                                           flip=[(SPI_PINS[2], rise - 0.2, rise + 0.2)]), want))
