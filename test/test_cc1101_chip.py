"""The TI CC1101 radio through the chip pins (public draw #23): strobes,
single and burst access, status registers, against a model of its SPI side."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'cc1101'
RATE = 16e6
SRES, SRX, SIDLE = 0x30, 0x34, 0x36
FREQ2, FIFO, PATABLE, PARTNUM, VERSION = 0x0D, 0x3F, 0x3E, 0x30, 0x31
STATES = {0: 'IDLE', 1: 'RX', 2: 'TX'}


class Radio:
    """Registers, TX FIFO of 64 bytes and the status byte that comes with
    every header and data byte."""

    def __init__(self):
        self.regs, self.fifo, self.state, self.strobes = {}, [], 0, []

    def status(self, read):
        return self.state << 4 | (0 if read else min(15, 64 - len(self.fifo)))

    def __call__(self, got):
        if got is None:
            return None
        if not got:
            return self.status(False)
        head, n = got[0], len(got)
        address, burst, read = head & 0x3F, head >> 6 & 1, head >> 7
        if 0x30 <= address < 0x3E and not burst:
            if n == 1:
                self.strobes.append(address)
                self.state = {SRX: 1, SIDLE: 0, SRES: 0}.get(address, self.state)
            return 0
        where = address + (n - 1 if burst and address < 0x30 else 0)
        if read:
            if 0x30 <= address < 0x3E:
                return {PARTNUM: 0x00, VERSION: 0x14}.get(address, 0)
            return self.regs.get(where, 0)
        if n > 1:
            if address == FIFO:
                self.fifo.append(got[-1])
            else:
                self.regs[where - (1 if burst and address < 0x30 else 0)] = got[-1]
        return self.status(False)


def check(samples, want):
    ann = stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, SPI_CHANNELS)
    got = named(SIGROK_ID, ann)
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_cc1101_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('cc1101')
    radio, want = Radio(), []
    cocotb.start_soon(spi_device(b, radio))
    link = await SpiLink(b).open(1.5)

    def expect(status, *lines):
        state = status >> 4
        want.append(('status_reg', 'Status = %02X; STATE is %s, %d bytes free in TX FIFO' % (
            status, STATES[state], status & 15)))
        want.extend(lines)
    freq = [r.randrange(v) for v in (64, 256, 256)]        # FREQ[23:22] are always 0
    packet = [r.randrange(256) for _ in range(r.randrange(50, 53))]
    hexes = ' '.join('%02X' % v for v in freq)
    assert await link.many([[SRES], [0x40 | FREQ2] + freq, [0x3E, 0xC6]]) == [
        [0x0F], [0x0F] * 4, [0x0F] * 2]
    want.append(('strobe', 'Strobe SRES'))
    expect(0x0F)
    expect(0x0F, ('burst_write', 'Burst write: FREQ2 (0D) = ' + hexes))
    expect(0x0F, ('single_write', 'Write: PATABLE (3E) = C6'))
    got = await link.many([[0xC0 | FREQ2, 0, 0, 0], [0x80 | FREQ2 + 1, 0], [0xC0 | VERSION, 0]])
    assert [g[1:] for g in got] == [freq, [freq[1]], [0x14]], got
    for line in (('burst_read', 'Burst read: FREQ2 (0D) = ' + hexes),
                 ('single_read', 'Read: FREQ1 (0E) = %02X' % freq[1]),
                 ('status_read', 'Status read: VERSION (31) = 14')):
        # sigrok counts the bytes of a single read as TX bytes, the data sheet as RX.
        where = 'free in TX' if line[0] == 'single_read' else 'available in RX'
        want.append(('status_reg', 'Status = 0F; STATE is IDLE, 15 bytes %s FIFO' % where))
        want.append(line)
    await link.many([[0x40 | FIFO] + packet, [SRX]])
    assert radio.fifo == packet and radio.strobes == [SRES, SRX] and radio.state == 1
    samples = b.samples(SPI_PINS, RATE)
    room = 64 - len(packet)
    expect(0x0F, ('burst_write', 'Burst write: FIFO (3F) = ' + ' '.join('%02X' % v
                                                                       for v in packet)))
    want.append(('strobe', 'Strobe SRX'))
    expect(room)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('status_reg', want[0][1])]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][8 + 16]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[1], rise - 0.2, rise + 0.2)]), want))
