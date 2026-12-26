"""AVR in-system programming through the chip pins (public draw #16): the
chip is the programmer of an ATmega168 model."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'avr_isp'
RATE = 16e6
SIGNATURE = [0x1E, 0x94, 0x06]


class Avr:
    """Serial programming of the ATmega168 data sheet. The part answers with
    the byte it got before, and data in the fourth byte. RESET_N is CS_N. The
    low fuse byte is that of a part on its 8 MHz oscillator: SCK must be low
    and high for more than 2 CPU clocks each."""

    def __init__(self):
        self.flash, self.page = {}, {}
        self.fuses = {(0x50, 0): 0xE2, (0x58, 8): 0xDF, (0x50, 8): 0xF9, (0x58, 0): 0xFF}
        self.enabled = False

    def __call__(self, got):
        if got is None:
            self.enabled = False
            return None
        if not got:
            return 0
        frame = got[len(got) // 4 * 4:] if len(got) % 4 else got[-4:]
        if len(frame) == 2 and frame[:2] == [0xAC, 0x53]:
            self.enabled = True
        if not self.enabled or len(frame) not in (3, 4):
            return got[-1]
        op, a, c = frame[:3]
        word = (a << 8 | c, op >> 3 & 1)
        if len(frame) == 3:
            if op == 0x30:
                return SIGNATURE[c & 3]
            if (op, a) in self.fuses:
                return self.fuses[op, a]
            if op in (0x20, 0x28):
                return self.flash.get(word, 0xFF)
            return got[-1]
        if op in (0x40, 0x48):
            self.page[c & 0x3F, word[1]] = frame[3]
        elif op == 0x4C:
            for (low, high), v in self.page.items():
                self.flash[(a << 8 | c) & ~0x3F | low, high] = v
            self.page = {}
        elif op == 0xAC and a & 0x80:
            self.flash = {}
        return got[-1]


def check(samples, want):
    ann = stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, SPI_CHANNELS)
    got = named(SIGROK_ID, ann)
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_avr_isp_and_negative(dut):
    """Programming enable, signature, fuses, erase, one page and read back."""
    b, r = DrawBench(dut, await reset(dut)), rng('avr')
    avr = Avr()
    cocotb.start_soon(spi_device(b, avr))
    link = await SpiLink(b).open(1.0)
    page = r.randrange(4) << 6
    low = [(r.randrange(8) + 8 * k, r.randrange(256), r.randrange(256)) for k in range(2)]
    avr.flash[page, 0] = 0
    frame = [[0xAC, 0x53, 0, 0]] + [[0x30, 0, k, 0] for k in range(3)]
    frame += [[0x50, 0, 0, 0], [0x58, 8, 0, 0], [0x50, 8, 0, 0], [0x58, 0, 0, 0]]
    frame += [[0xAC, 0x80, 0, 0]]
    want = [('pe', 'Programming enable'), ('rsb0', 'Vendor code: 0x1e (Atmel)'),
            ('rsb1', 'Part family / memory size: 0x94'), ('rsb2', 'Part number: 0x06'),
            ('dev', 'Device: Atmel ATmega168'), ('rfb', 'Read fuse bits: 0xe2'),
            ('rhfb', 'Read fuse high bits: 0xdf'), ('refb', 'Read extended fuse bits: 0xf9'),
            ('rlb', 'Read lock bits: 0xff'), ('ce', 'Chip erase')]
    for a, x, y in low:
        frame += [[0x40, 0, a, x], [0x48, 0, a, y]]
        want += [('lpmp', 'Load program memory page %s: [0x%03x]: 0x%02x' % (h, a & 0x1F, v))
                 for h, v in (('Low', x), ('High', y))]
    frame.append([0x4C, page >> 8, page & 0xFF, 0])
    want.append(('wp', 'Write program memory page: 0x%02x' % ((page >> 8 << 3) + (page << 5
                                                                                & 0xFF << 5))))
    reads = []
    for a, x, y in low:
        at = page | a
        reads += [([0x20, at >> 8, at & 0xFF, 0], 'Low', at, x),
                  ([0x28, at >> 8, at & 0xFF, 0], 'High', at, y)]
    frame += [f for f, _, _, _ in reads]
    want += [('rp', 'Read program memory %s: [0x%03x]: 0x%02x' % (h, at, v))
             for _, h, at, v in reads]
    got = await link.xfer(sum(frame, []))
    assert got[3 * 4 + 3 - 8] == SIGNATURE[0] and got[-16:][3::4] == [v for *_, v in reads]
    assert (page, 0) not in avr.flash or low[0][0] == 0
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('rp', want[-1][1][:-1] + '?')]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][-4]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[2], rise - 0.2, rise + 0.2)]), want))
