"""The ST25R39xx NFC reader through the chip pins (public draw #31): registers
of space A and B, FIFO and direct commands on SPI mode 1."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, SPI_PINS, SPI_CHANNELS, spi_device, pull_up, rng,
                        stack, named, refused)

SIGROK_ID = 'st25r39xx_spi'
RATE = 16e6
IO_CONF1, IC_IDENTITY = 0x00, 0x3F
SPACE_B, FIFO_LOAD, FIFO_READ, TXREQA, STOP = 0xFB, 0x80, 0x9F, 0xC6, 0xC2


class Reader:
    def __init__(self, r):
        self.a = {IC_IDENTITY: 0x2A}
        self.b, self.fifo, self.commands = {}, [r.randrange(256) for _ in range(4)], []
        self.loaded = []

    def __call__(self, got):
        if not got:
            return 0
        space = self.b if got[0] == SPACE_B else self.a
        body = got[1:] if got[0] == SPACE_B else got
        if not body:
            return 0
        op, n = body[0], len(body)
        if op == FIFO_LOAD:
            self.loaded += body[-1:] if n > 1 else []
        elif op == FIFO_READ:
            return self.fifo.pop(0) if self.fifo else 0
        elif op >= 0xC0:
            self.commands.append(op)
        elif op & 0x40:
            return space.get((op & 0x3F) + n - 1, 0)
        elif n > 1:
            space[op + n - 2] = body[-1]
        return 0


class Spi1Link(SpiLink):
    """The host words of spi_stream, with the clock of SPI mode 1."""

    async def open(self, mhz=1.0, pins=SPI_PINS):
        sck, mosi, miso, cs = pins
        pull_up(self.b, cs)
        await self.b.load(self.engine, 'st25r39xx_spi/spi_stream_mode1.cham', 1 / (4 * mhz),
                          outs=(sck, mosi, None, cs), ins=(None, None, miso, None),
                          out_right=False, in_right=False, autopush=True, push_bits=8,
                          out_base=1, in_base=2)
        await self.b.start(self.engine)
        return self


def check(samples, want):
    got = named(SIGROK_ID, stack([('spi', {'cpha': 1}), (SIGROK_ID, {})], samples, RATE,
                                 SPI_CHANNELS))
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_st25r39xx_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('st25r39xx')
    reader = Reader(r)
    fifo = list(reader.fifo)
    cocotb.start_soon(spi_device(b, reader, cpha=1))
    link = Spi1Link(b)
    await link.open(1.5)
    await b.wait(5)
    b.begin = b.us()
    conf = [r.randrange(256) for _ in range(3)]
    corr = [r.randrange(256) for _ in range(2)]
    load = [r.randrange(256) for _ in range(6)]
    got = await link.many([[STOP], [IO_CONF1] + conf, [0x40 | IO_CONF1, 0, 0, 0],
                           [0x40 | IC_IDENTITY, 0], [SPACE_B, 0x0C] + corr,
                           [SPACE_B, 0x40 | 0x0C, 0, 0], [FIFO_LOAD] + load, [TXREQA],
                           [FIFO_READ] + [0] * 4])
    assert got[2][1:] == conf and got[3][1] == 0x2A and got[5][2:] == corr and got[8][1:] == fifo
    assert reader.loaded == load and reader.commands == [STOP, TXREQA]
    await b.wait(3)

    def line(name, data):
        return name + ' '.join('%02X' % v for v in data)
    want = [('Cmd', 'Cmd STOP'), ('Write', line('Write: IOCFG1 (00) = ', conf)),
            ('Read', line('Read: IOCFG1 (00) = ', conf)), ('Read', 'Read: ICIDENT (3F) = 2A'),
            ('WriteB', line('WriteB: CORRCONF1 (0C) = ', corr)),
            ('ReadB', line('ReadB: CORRCONF1 (0C) = ', corr)),
            ('FIFOW', line('FIFO Write: ', load)), ('Cmd', 'Cmd TXREQA'),
            ('FIFOR', line('FIFO Read: ', fifo))]
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('FIFOR', line('FIFO Read: ', load[:4]))]))
    fall = [t for t, v in b.edges(SPI_PINS[0]) if not v][-4]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[2], fall - 0.2, fall + 0.2)]), want))
