"""The SPI commands of the ENC28J60 Ethernet controller through the chip pins
(public draw #14), with a register and buffer model of the bench."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'enc28j60'
RATE = 16e6
ERDPTL, ERDPTH, EWRPTL, EWRPTH = range(4)                      # bank 0
ECON2, ECON1 = 0x1E, 0x1F                                      # all banks
MACON1, MACON3 = 0x00, 0x02                                    # bank 2
NAMES = {(0, 0): 'ERDPTL', (0, 1): 'ERDPTH', (0, 2): 'EWRPTL', (0, 3): 'EWRPTH',
         (2, 0): 'MACON1', (2, 2): 'MACON3'}


class Ethernet:
    """Banks, ECON1, buffer memory with auto increment, and the dummy byte of
    the MAC registers."""

    def __init__(self):
        self.regs, self.memory, self.done = {}, {}, []

    def bank(self):
        return self.regs.get(ECON1, 0) & 3

    def key(self, address):
        return address if address >= 0x1B else (self.bank(), address)

    def pointer(self, low):
        return self.regs.get((0, low), 0) | self.regs.get((0, low + 1), 0) << 8

    def move(self, low, count):
        value = self.pointer(low) + count & 0x1FFF
        self.regs[0, low], self.regs[0, low + 1] = value & 0xFF, value >> 8

    def __call__(self, got):
        if got is None:
            if self.last == [0xFF]:
                self.regs = {}
            if self.last[:1] == [0x3A]:
                self.move(ERDPTL, len(self.last) - 1)
            return None
        self.last = got
        if not got:
            return None
        op, address, n = got[0] >> 5, got[0] & 31, len(got)
        key = self.key(address)
        if op == 0:
            mac = self.bank() == 2 and address < 0x1B
            return self.regs.get(key, 0) if n == 1 + mac else 0
        if op == 1:
            return self.memory.get(self.pointer(ERDPTL) + n - 1, 0)
        if n == 2 and op in (2, 4, 5):
            old, v = self.regs.get(key, 0), got[1]
            self.regs[key] = {2: v, 4: old | v, 5: old & ~v}[op]
        elif op == 3 and n > 1:
            self.memory[self.pointer(EWRPTL)] = got[-1]
            self.move(EWRPTL, 1)
        return None


def check(samples, want):
    ann = stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, SPI_CHANNELS)
    got = named(SIGROK_ID, ann)
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_enc28j60_and_negative(dut):
    """Reset, buffer write and read back, bank switch with bit field commands
    and a MAC register."""
    b, r = DrawBench(dut, await reset(dut)), rng('enc28j60')
    chip = Ethernet()
    cocotb.start_soon(spi_device(b, chip))
    link = await SpiLink(b).open(1.5)
    where, data = r.randrange(0x1F00), [r.randrange(256) for _ in range(6)]
    duplex, want = r.randrange(256), []

    def register(kind, title, address, value, bank=0, binary=False):
        name = {ECON1: 'ECON1', ECON2: 'ECON2'}.get(address) or NAMES[bank, address]
        return [(kind, title), ('reg-addr', 'Reg ' + name),
                ('data', ('Data 0b{:08b}' if binary else 'Data 0x{:02X}').format(value))]
    await link.xfer([0xFF])
    want.append(('src', 'System Reset Command'))
    pointers = [(EWRPTL, where & 255), (EWRPTH, where >> 8), (ERDPTL, where & 255),
                (ERDPTH, where >> 8)]
    await link.many([[0x40 | a, v] for a, v in pointers])
    for a, v in pointers:
        want += register('wcr', 'Write Control Register', a, v)
    await link.xfer([0x7A] + data)
    got = (await link.xfer([0x3A] + [0] * 6))[1:]
    assert got == data, (got, data)
    for kind, title in (('wbm', 'Write'), ('rbm', 'Read')):
        want.append((kind, title + ' Buffer Memory: Length 6'))
        want += [('data', 'Data 0x%02X' % v) for v in data]
    got = (await link.xfer([ERDPTL, 0]))[1]
    assert got == where + 6 & 255
    want += register('rcr', 'Read Control Register', ERDPTL, got)
    await link.many([[0x80 | ECON1, 0x02], [0x40 | MACON3, duplex]])
    want += register('bfs', 'Bit Field Set', ECON1, 2, binary=True)
    want += register('wcr', 'Write Control Register', MACON3, duplex, 2)
    got = (await link.xfer([MACON3, 0, 0]))[2]
    assert got == duplex and chip.bank() == 2
    want += [('rcr', 'Read Control Register'), ('reg-addr', 'Reg MACON3'), ('data', 'Dummy Byte'),
             ('data', 'Data 0x%02X' % duplex)]
    await link.xfer([0xA0 | ECON1, 0x03])
    want += register('bfc', 'Bit Field Clear', ECON1, 3, binary=True)
    assert chip.bank() == 0
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('data', 'Data 0b00000001')]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][8 + 64 + 12]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[1], rise - 0.1, rise + 0.1)]), want))
