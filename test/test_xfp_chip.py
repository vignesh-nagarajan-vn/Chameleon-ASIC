"""XFP module management through the chip pins (public draw #66), I2C: the
chip as the module with its 256 bytes, then as the host."""

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, I2C_PINS, I2C_CHANNELS, rng,
                        stack, named, refused)
from draw_links import i2c_controller
from test_eeprom24xx_chip import read_ops

SIGROK_ID = 'xfp'
RATE = 12e6
MODULE = 0x50


def word(value):
    return [value >> 8 & 255, value & 255]


def module(r):
    """The bytes 0 to 187 and the decoder's lines: (last byte, line)."""
    data, lines = [0] * 256, []

    def put(at, value, name, text):
        data[at:at + len(value)] = value
        lines.append((at + len(value) - 1, '%s: %s' % (name, text)))
    put(0, [6], 'Module identifier', 'XFP')
    for at, name, celsius in ((2, 'Temp high alarm', 80), (4, 'Temp low alarm', -10),
                              (6, 'Temp high warning', 75), (8, 'Temp low warning', -5)):
        put(at, word(celsius * 256), name, '%.1f C' % celsius)
    high, low = r.randrange(50, 90), r.randrange(5, 20)
    put(18, word(high * 500), 'Bias high alarm', '%.1f mA' % (high / 1000))
    put(20, word(low * 500), 'Bias low alarm', '%.1f mA' % (low / 1000))
    lines = [(57, t) for _, t in lines[1:]]
    lines.insert(0, (0, 'Module identifier: XFP'))
    put(80, [0] * 16, 'Interrupt bits', ' '.join(['00'] * 16))
    heat, power = r.randrange(20, 60), r.randrange(4000, 9000)
    put(96, word(heat * 256 + 128), 'Module temperature', '%.1f C' % (heat + 0.5))
    put(102, word(power), 'Measured TX output power', '%.2f mW' % (power / 10000))
    put(110, [0x40, 0x40], 'General Control/Status', 'Soft TX disable, TX_Fault')
    put(127, [1], None, None)
    lines.pop()
    lines[-3:-1] = [(109, t) for _, t in lines[-3:-1]]
    put(128, [6], 'Module identifier', 'XFP')
    put(129, [0x98], 'Extended id', 'Power level 3 module, CDR')
    put(130, [7], 'Connector', 'LC')
    put(131, [0] * 8, 'Transceiver compliance', '')
    put(139, [0], 'Serial encoding support', '')
    put(140, [99], 'Minimum bit rate', '9.900 GB/s')
    put(141, [111], 'Maximum bit rate', '11.100 GB/s')
    put(142, [10], 'Link length (SMF)', '10 km')
    for at, name in ((143, 'extended, 50μm MMF'), (144, '50μm MMF'), (145, '62.5μm MMF')):
        put(at, [0], 'Link length (%s)' % name, '(standard)')
    put(146, [0], 'Link length (copper)', '(unknown)')
    put(147, [0x40], 'Device technology', '1310 nm DFB transmitter, no wavelength control, '
        'uncooled transmitter device, PIN detector, transmitter not tunable')
    name = 'CHAMELEON %04d' % r.randrange(10000)
    put(148, list(name.ljust(16).encode()), 'Vendor', name)
    put(164, [0], 'CDR support', '')
    oui = [r.randrange(1, 256) for _ in range(3)]
    put(165, oui, 'Vendor OUI', '%02X-%02X-%02X' % tuple(oui))
    part = 'XFP-10G-%03d' % r.randrange(1000)
    put(168, list(part.ljust(16).encode()), 'Vendor part number', part)
    put(184, list(b'A1'), 'Vendor revision', 'A1')
    put(186, word(1310 * 20), 'Wavelength', '1310 nm')
    return data, lines


def check(samples, want):
    got = [t for _, t in named(SIGROK_ID, stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE,
                                                I2C_CHANNELS), 'field-name-and-val')]
    assert got == want, (got, want)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_xfp_module_and_negative(dut):
    b = DrawBench(dut, await reset(dut), od=I2C_PINS)
    data, lines = module(rng('module'))
    prog = await b.load(1, 'eeprom24xx/eeprom24xx.cham', 1 / 15, outs=I2C_PINS, ins=I2C_PINS,
                        out_right=False, in_right=False, out_base=1, in_base=1)
    await b.spi.write(prog.labels['mem'], [v << 24 for v in data])
    await b.start(1)
    got = await i2c_controller(b, read_ops(0, 188), half=1.2)
    assert got == [True] * 3 + data[:188]
    samples, want = b.samples(I2C_PINS, RATE), [t for _, t in lines]
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['Wavelength: 1550 nm']))
    at = [t for t, v in b.edges(I2C_PINS[0]) if v][9 * (3 + 140) + 4]
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.4, at + 0.8)]), want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_xfp_host(dut):
    """The first 58 bytes: the identity and the alarm limits."""
    b = DrawBench(dut, await reset(dut), od=I2C_PINS)
    data, lines = module(rng('host'))
    cocotb.start_soon(i2c_device(b, I2cRegs(MODULE, data)))
    link = await I2cLink(b).open(400)
    got = await link.run(link.write(MODULE, [0], stop=False) + link.read(MODULE, 58))
    assert [v for v, _ in got[3:]] == data[:58], got
    check(b.samples(I2C_PINS, RATE), [t for at, t in lines if at < 58])
