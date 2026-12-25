"""The ADXL345 accelerometer through the chip pins (public draw #69), SPI mode
3: the mode 1 program with its clock inverted in the crossbar."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import (DrawBench, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named, refused)
from test_st25r39xx_spi_chip import Spi1Link

SIGROK_ID = 'adxl345'
RATE = 16e6
READ, MULTIPLE = 0x80, 0x40
DEVID, OFSX, BW_RATE, POWER_CTL, DATA_FORMAT, DATAX0 = 0x00, 0x1E, 0x2C, 0x2D, 0x31, 0x32
NAMES = {DEVID: '0', OFSX: 'OFSX', BW_RATE: 'BW_RATE', POWER_CTL: 'POWER_CTL',
         DATA_FORMAT: 'DATA_FORMAT', DATAX0: 'DATAX0', 0x33: 'DATAX1', 0x34: 'DATAY0',
         0x35: 'DATAY1', 0x36: 'DATAZ0', 0x37: 'DATAZ1'}


class Sensor:
    def __init__(self):
        self.regs = [0] * 64
        self.regs[DEVID] = 0xE5

    def __call__(self, got):
        if not got:
            return None
        head, n = got[0], len(got) - 1
        where = (head & 63) + (n if head & MULTIPLE else 0) & 63
        if head & READ:
            return self.regs[where]
        if n:
            self.regs[where - (1 if head & MULTIPLE else 0)] = got[-1]
        return None


def head(read, multiple, address):
    return [('read', 'READ REG') if read else ('write', 'WRITE REG'),
            ('mb', 'MULTIPLE BYTES' if multiple else 'SINGLE BYTE'),
            ('reg-address', 'ADDRESS: 0x%02X' % address)]


def check(samples, want):
    got = named(SIGROK_ID, stack([('spi', {'cpol': 1, 'cpha': 1}), (SIGROK_ID, {})], samples, RATE,
                                 SPI_CHANNELS))
    got = [g for g in got if g[1] != 'N/A']
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_adxl345_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('adxl345')
    sensor = Sensor()
    link = await Spi1Link(b).open(1.5)
    clock = host.src_engine(link.engine, 0)
    await b.spi.write(host.xbar_bidir_addr(0), [host.route(clock, clock, invert=True)])
    await b.wait(2)
    cocotb.start_soon(spi_device(b, sensor, cpol=1, cpha=1))
    begin = b.us()
    offset, axes = r.randrange(256), [r.randrange(-512, 512) & 0xFFFF for _ in range(3)]
    raw = [v for axis in axes for v in (axis & 255, axis >> 8)]
    sensor.regs[DATAX0:DATAX0 + 6] = raw
    got = await link.many([[READ | DEVID, 0], [OFSX, offset], [BW_RATE, 0x0A],
                           [DATA_FORMAT, 0x0B], [POWER_CTL, 0x08],
                           [READ | MULTIPLE | DATAX0] + [0] * 6])
    assert got[0][1] == 0xE5 and got[-1][1:] == raw, got
    assert [sensor.regs[k] for k in (OFSX, BW_RATE, DATA_FORMAT, POWER_CTL)] == [
        offset, 0x0A, 0x0B, 0x08]

    def data(address, *lines):
        return [('reg-address', NAMES[address])] + [('reg-data', t) for t in lines]
    want = head(1, 0, DEVID) + data(DEVID, '229')
    want += head(0, 0, OFSX) + data(OFSX, 'OFSX: %f g' % (offset * 15.6 / 1000))
    want += head(0, 0, BW_RATE) + data(BW_RATE, 'Normal operation', '100.000000')
    want += head(0, 0, DATA_FORMAT) + data(
        DATA_FORMAT, 'Disable SELF_TEST', '4-wire SPI', 'INT ACT HIGH', 'Full resolution',
        'LSB mode', '+/-16 g')
    want += head(0, 0, POWER_CTL) + data(POWER_CTL, 'Unlink', 'Disable AUTO_SLEEP',
                                         'Measurement mode', 'Normal mode', '8 Hz')
    want += head(1, 1, DATAX0)
    for k, axis in enumerate(axes):
        want += data(DATAX0 + 2 * k, str(axis & 255))
        want += data(DATAX0 + 2 * k + 1, '%s: 0x%04X' % ('XYZ'[k], axis))
    samples = b.samples(SPI_PINS, RATE, start=begin)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('reg-data', 'Z: 0x0400')]))
    rise = [t for t, v in b.edges(SPI_PINS[0], begin)[1:] if v][-3]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE, start=begin,
                                           flip=[(SPI_PINS[2], rise - 0.2, rise + 0.2)]), want))
