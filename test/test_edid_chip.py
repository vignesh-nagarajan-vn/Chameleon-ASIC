"""EDID, the data that a display has for its source (DDC, I2C), through the
chip pins (public draw #52): the chip as the display, alone, and as the source."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)
from draw_links import i2c_controller
from test_eeprom24xx_chip import read_ops

SIGROK_ID = 'edid'
RATE = 12e6
DDC = 0x50


def block(r):
    """128 bytes of EDID 1.3 with one mode, 1024 x 768 at 60 Hz, a name, the
    range limits (EDID 1.3 asks for both) and an unused descriptor. VESA E-EDID,
    section 3."""
    maker = [r.randrange(1, 27) for _ in range(3)]
    letters = maker[0] << 10 | maker[1] << 5 | maker[2]
    product, serial = r.randrange(1 << 16), r.randrange(1 << 24)
    name = [r.randrange(65, 91) for _ in range(12)] + [10]
    data = [0] + [0xFF] * 6 + [0]
    data += [letters >> 8, letters & 0xFF, product & 0xFF, product >> 8]
    data += list(serial.to_bytes(4, 'little')) + [r.randrange(1, 53), r.randrange(10, 34)]
    data += [1, 3, 0x80, 30, 23, 120, 0x0A]
    data += [0xEE, 0x91, 0xA3, 0x54, 0x4C, 0x99, 0x26, 0x0F, 0x50, 0x54]
    data += [0x21, 0x08, 0x00] + [1] * 16
    # 65 MHz; 1024 + 320 pixels; 768 + 38 lines; front porches and pulses.
    data += [0x64, 0x19, 0x00, 0x40, 0x41, 0x00, 0x26, 0x30, 0x18, 0x88, 0x36, 0x00, 0x2C, 0xE6,
             0x10, 0x00, 0x00, 0x18]
    data += [0, 0, 0, 0xFC, 0] + name
    # 50 to 75 Hz, 30 to 60 kHz, 80 MHz.
    data += [0, 0, 0, 0xFD, 0, 50, 75, 30, 60, 8, 0, 10] + [32] * 6
    data += [0, 0, 0, 0x10, 0] + [0] * 13 + [0]
    data.append(-sum(data) & 0xFF)
    assert len(data) == 128
    want = ['Header pattern', 'Product 0x%04x' % product, 'Serial %d' % serial,
            'Version 1', 'Revision 3', 'Extensions present: 0', 'Checksum: %d (OK)' % data[-1],
            ''.join(map(chr, name[:-1]))]
    return data, ''.join(chr(64 + v) for v in maker), want


def check(samples, maker, want):
    ann = [t for _, t in named(SIGROK_ID, stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE,
                                                I2C_CHANNELS), 'field')]
    # The decoder adds the company to the letters of the maker, if it knows it.
    assert sum(t[:3] == maker for t in ann) >= 1, (ann, maker)
    lost = [w for w in want if not any(w == t or w == t.split(': ')[-1].strip() for t in ann)]
    assert not lost, (ann, lost)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_edid_display_and_negative(dut):
    """eeprom24xx.cham with the EDID in its memory: no host words at all."""
    b = DrawBench(dut, await reset(dut), od=I2C_PINS)
    data, maker, want = block(rng('display'))
    prog = await b.load(1, 'eeprom24xx/eeprom24xx.cham', 1 / 15, outs=I2C_PINS, ins=I2C_PINS,
                        out_right=False, in_right=False, out_base=1, in_base=1)
    await b.spi.write(prog.labels['mem'], [v << 24 for v in data])
    await b.start(1)
    got = await i2c_controller(b, read_ops(0, 128), half=1.2)
    assert got == [True] * 3 + data
    samples = b.samples(I2C_PINS, RATE)
    check(samples, maker, want)
    dut._log.info(refused(check, samples, maker, want[:4] + ['Revision 4']))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][9 * (3 + 40) + 4]
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 0.8)]), maker, want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_edid_source(dut):
    """The first 20 bytes, at the DDC rate of 100 kHz."""
    b = DrawBench(dut, await reset(dut), od=I2C_PINS)
    data, maker, want = block(rng('source'))
    cocotb.start_soon(i2c_device(b, I2cRegs(DDC, data)))
    link = await I2cLink(b).open(100)
    got = await link.run(link.write(DDC, [0], stop=False) + link.read(DDC, 20))
    assert [v for v, _ in got[3:]] == data[:20], got
    check(b.samples(I2C_PINS, RATE), maker, want[:5])
