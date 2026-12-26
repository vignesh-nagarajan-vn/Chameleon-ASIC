"""25-series SPI flash through the chip pins (public draw #13): the chip as
controller of a W25Q80 model, and the chip as the flash (spiflash.cham)."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, pull_up, rng,
                        stack, named, refused)
from draw_links import spi_controller

SIGROK_ID = 'spiflash'
RATE = 16e6
ID = [0xEF, 0x40, 0x14]                          # Winbond, SPI, 8 Mbit
NAMES = ('rdid', 'wren', 'rdsr', 'pp', 'read', 'se', 'warning')


class Flash:
    """The commands of the W25Q80DV data sheet that the test uses."""

    def __init__(self, b, busy=250):
        self.b, self.busy, self.memory = b, busy, {}
        self.enabled, self.until, self.work, self.shifted = False, 0, None, []

    def is_busy(self):
        return self.b.us() < self.until

    def __call__(self, got):
        if got is None:
            if self.work:
                self.work()
                self.work, self.enabled = None, False
                self.until = self.b.us() + self.busy
            return None
        if not got:
            return None
        command, n = got[0], len(got)
        address = int.from_bytes(bytes(got[1:4]), 'big')
        if command == 0x05:
            return self.is_busy() | self.enabled << 1
        if self.is_busy():
            return None
        if command == 0x9F and n <= 3:
            return ID[n - 1]
        if command == 0x06 and n == 1:
            self.enabled = True
        if command == 0x03 and n >= 4:
            return self.memory.get(address + n - 4 & 0xFFFFF, 0xFF)
        if command == 0x02 and n > 4 and self.enabled:
            data = got[4:]

            def program():
                for k, v in enumerate(data):       # wraps in the page, only clears bits
                    at = address & ~0xFF | address + k & 0xFF
                    self.memory[at] = self.memory.get(at, 0xFF) & v
            self.work = program
        if command == 0x20 and n == 4 and self.enabled:
            sector = address & ~0xFFF

            def erase():
                self.memory = {a: v for a, v in self.memory.items() if a & ~0xFFF != sector}
            self.work = erase
        return None


def command(code, address=None, data=()):
    return [code] + (list(address.to_bytes(3, 'big')) if address is not None else []) + list(data)


def check(samples, want):
    ann = stack([('spi', {}), (SIGROK_ID, {'chip': 'winbond_w25q80dv'})], samples, RATE,
                SPI_CHANNELS)
    got = named(SIGROK_ID, ann, *NAMES)
    assert got == want, (got, want)


def said(kind, address=0, data=()):
    text = {'pp': 'Page program', 'read': 'Read data'}.get(kind)
    if text:
        return kind, '%s (addr 0x%06x, %d bytes): %s' % (text, address, len(data),
                                                         bytes(data).hex(' '))
    return kind, {'wren': 'Command: Write enable (WREN)',
                  'rdsr': 'Command: Read status register (RDSR)',
                  'rdid': 'Read identification (RDID): Device = Winbond Unknown',
                  'se': 'Erase sector %d (0x%06x)' % (address, address)}[kind]


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_spiflash_controller_and_negative(dut):
    """Identification, erase, page program over the page end, status polling
    and read back, at 1 MHz."""
    b, r = DrawBench(dut, await reset(dut)), rng('controller')
    flash = Flash(b)
    cocotb.start_soon(spi_device(b, flash))
    link = await SpiLink(b).open(1.0)
    sector = r.randrange(256) << 12
    where = sector | r.randrange(16) << 8 | r.randrange(0xFB, 0x100)
    data = [r.randrange(256) for _ in range(6)]
    flash.memory[sector + 5] = 0
    want = []

    async def wait_ready():
        polls = 0
        while (await link.xfer([0x05, 0]))[1] & 1:
            polls += 1
            want.append(said('rdsr'))
        want.append(said('rdsr'))
        return polls
    assert (await link.xfer([0x9F, 0, 0, 0]))[1:] == ID
    want.append(said('rdid'))
    for kind, frame in (('se', command(0x20, sector)), ('pp', command(0x02, where, data))):
        await link.many([[0x06], frame])
        want += [said('wren'), said(kind, frame[1] << 16 | frame[2] << 8 | frame[3], frame[4:])]
        assert await wait_ready()
    page = where & ~0xFF
    back = (await link.xfer(command(0x03, where, [0] * (page + 256 - where))))[4:]
    front = (await link.xfer(command(0x03, page, [0] * 6)))[4:]
    split = page + 256 - where
    assert back == data[:split] and front[:6 - split] == data[split:], (back, front, data)
    assert sector + 5 not in flash.memory
    want += [said('read', where, back), said('read', page, front)]
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [said('read', page, front[:-1]
                                                            + [front[-1] ^ 1])]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][-3]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[2], rise - 0.2, rise + 0.2)]), want))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_spiflash_memory(dut):
    """The chip is the flash: identification, a page program without and with
    write enable, and reads, at 400 kHz."""
    b, r = DrawBench(dut, await reset(dut)), rng('memory')
    sck, mosi, miso, cs = SPI_PINS
    pull_up(b, cs, miso)
    b.drive(cs, 1)
    b.drive(sck, 0)
    prog = await b.load(1, 'spiflash/spiflash.cham', 1 / 15, outs=(None, None, miso),
                        ins=(sck, mosi, None, cs), in_right=False, out_right=False, in_base=1,
                        out_base=2)
    memory = [r.randrange(256) for _ in range(256)]
    await b.spi.write(prog.labels['mem'], memory)
    await b.start(1)
    want = []

    async def xfer(frame):
        got = await spi_controller(b, frame, half=1.25, setup=1.25)
        await b.wait(2)
        return got
    # A late first bit must show: the free line is low before an ID that begins
    # with 1, and high before a status that begins with 0.
    b.od.pop(miso)
    assert (await xfer([0x9F, 0, 0, 0]))[1:] == ID
    pull_up(b, miso)
    want.append(said('rdid'))
    where = 0x12301 + r.randrange(200)
    new = [r.randrange(256) for _ in range(4)]
    await xfer(command(0x02, where, new))                  # not enabled: no effect
    want.append(said('pp', where, new))
    assert (await xfer(command(0x03, where, [0] * 2)))[4:] == memory[where & 255:][:2]
    want.append(said('read', where, memory[where & 255:][:2]))
    await xfer([0x06])
    assert (await xfer([0x05, 0]))[1] == 2
    await xfer(command(0x02, where, new))
    assert (await xfer([0x05, 0]))[1] == 0
    memory[where & 255:(where & 255) + 4] = new
    want += [said('wren'), said('rdsr'), said('pp', where, new), said('rdsr')]
    got = (await xfer(command(0x03, where - 1, [0] * 6)))[4:]
    assert got == memory[(where & 255) - 1:][:6], got
    want.append(said('read', where - 1, got))
    got = (await xfer(command(0x03, 0xFF, [0] * 3)))[4:]
    assert got == [memory[255], memory[0], memory[1]], got
    want.append(said('read', 0xFF, got))
    check(b.samples(SPI_PINS, RATE), want)
