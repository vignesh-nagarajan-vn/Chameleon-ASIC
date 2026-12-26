"""The ADE7758 energy meter through the chip pins (public draw #46): registers
of 8, 12, 16 and 24 bits on SPI mode 1, against a model of the meter."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, SPI_PINS, SPI_CHANNELS, spi_device, pull_up, rng,
                        stack, named, refused)

SIGROK_ID = 'ade77xx'
RATE = 16e6
WIDTH = {'AWATTHR': (0x01, 16), 'AIRMS': (0x0A, 24), 'OPMODE': (0x13, 8), 'Mask': (0x18, 24),
         'LINECYC': (0x1C, 16), 'AVRMSGAIN': (0x24, 12), 'Version': (0x7F, 8)}


class Meter:
    def __init__(self, regs):
        self.regs = regs                       # address: bytes, highest first

    def __call__(self, got):
        if not got:
            return 0
        address, n = got[0] & 0x7F, len(got)
        if got[0] & 0x80:
            if n > 1:
                self.regs[address][n - 2] = got[-1]
            return 0
        data = self.regs[address]
        return data[n - 1] if n <= len(data) else 0


class MeterLink(SpiLink):
    """The host words of spi_stream, SPI mode 1, with the pauses of the meter."""

    async def open(self):
        sck, mosi, miso, cs = SPI_PINS
        pull_up(self.b, cs)
        await self.b.load(self.engine, 'ade77xx/ade77xx_spi.cham', 1 / 6,
                          outs=(sck, mosi, None, cs), ins=(None, None, miso, None),
                          out_right=False, in_right=False, autopush=True, push_bits=8,
                          out_base=1, in_base=2)
        await self.b.start(self.engine)
        return self


def check_times(b):
    """Table 2 of the data sheet (Rev. E), in us: SCLK high and low 0.05, CS to
    the first falling edge 0.05, 4 from the command to the data (t9), 0.4
    between bytes (t7), CS stays low 0.1 after the last falling edge (t8)."""
    clock = b.edges(SPI_PINS[0], b.begin)[1:]
    selected = b.edges(SPI_PINS[3], b.begin)[1:]
    count = 0
    for (low, _), (high, _) in zip(selected[::2], selected[1::2]):
        edges = [e for e in clock if low <= e[0] <= high]
        ups, downs = [t for t, v in edges if v], [t for t, v in edges if not v]
        assert len(ups) == len(downs) and len(ups) % 8 == 0
        assert min(d - u for u, d in zip(ups, downs)) >= 0.05
        gaps = [u - d for d, u in zip(downs, ups[1:])]
        assert min(gaps) >= 0.05 and downs[0] - low >= 0.05 and high - downs[-1] >= 0.1
        assert min(gaps[7::8]) >= 4, gaps[7::8]
        count += 1
    return count


def check(samples, want):
    got = named(SIGROK_ID, stack([('spi', {'cpha': 1}), (SIGROK_ID, {})], samples, RATE,
                                 SPI_CHANNELS))
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ade77xx_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('ade77xx')
    values = {name: r.randrange(1 << width) for name, (_, width) in WIDTH.items()}

    def data(name, value):
        size = -(-WIDTH[name][1] // 8)
        return list(value.to_bytes(size, 'big'))
    meter = Meter({a: data(name, values[name]) for name, (a, _) in WIDTH.items()})
    cocotb.start_soon(spi_device(b, meter, cpha=1))
    link = await MeterLink(b).open()
    await b.wait(5)
    b.begin = b.us()
    frames, want, expect = [], [], []
    for name in ('OPMODE', 'Mask', 'LINECYC', 'AVRMSGAIN'):
        address, width = WIDTH[name]
        values[name] = r.randrange(1 << width)
        frames.append([0x80 | address] + data(name, values[name]))
        want.append(('write', '%s: %#x' % (name, values[name])))
        expect.append(None)
    for name, (address, _) in WIDTH.items():
        frames.append([address] + [0] * len(data(name, 0)))
        want.append(('read', '%s: %#x' % (name, values[name])))
        expect.append(data(name, values[name]))
    got = await link.many(frames)
    assert all(e is None or g[1:] == e for g, e in zip(got, expect)), got
    assert check_times(b) == len(frames)
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [(
        'read', 'Version: %#x' % (values['Version'] ^ 1))]))
    at = [t for t, v in b.edges(SPI_PINS[0], b.begin)[1:] if not v][11]      # a bit of OPMODE
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[1], at - 0.1, at + 0.1)]), want))
