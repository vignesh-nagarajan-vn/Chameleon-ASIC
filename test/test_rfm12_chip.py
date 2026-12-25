"""The HopeRF RFM12 radio through the chip pins (public draw #29): commands of
16 bits on SPI, against a model of its registers and FIFO."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'rfm12'
RATE = 16e6


class Radio:
    """Keeps the last value of each command. 0x0000 reads the status, 0xB000
    the received byte."""

    def __init__(self, status, fifo):
        self.status, self.fifo, self.commands = status, list(fifo), []

    def __call__(self, got):
        if got is None:
            return None
        if len(got) == 2:
            self.commands.append(got[0] << 8 | got[1])
        if len(got) == 1 and got[0] == 0xB0:
            return self.fifo.pop(0)
        if len(got) < 2 and (not got or got[0] == 0):
            return self.status >> 8 * (1 - len(got)) & 0xFF
        return 0


def check(samples, want):
    got = [t for n, t in named(SIGROK_ID, stack([('spi', {}), (SIGROK_ID, {})], samples, RATE,
                                                SPI_CHANNELS)) if n in ('cmd', 'param', 'return')]
    rest = iter(got)
    missing = [w for w in want if not any(w == g for g in rest)]
    assert not missing, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_rfm12_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('rfm12')
    status = 0x8000 | r.randrange(8) << 8          # a byte is ready
    data = [r.randrange(256) for _ in range(2)]
    radio = Radio(status, data)
    cocotb.start_soon(spi_device(b, radio))
    link = await SpiLink(b).open(2.0)
    cap, freq, rate, send = r.randrange(16), r.randrange(96, 3904), r.randrange(128), r.randrange(256)
    # The decoder stops with an IndexError at a frequency setting: this frame is
    # only for the radio.
    await link.xfer([0xA0 | freq >> 8, freq & 0xFF])
    await b.wait(2)
    b.begin = b.us()
    commands = [0x80D0 | cap, 0x82D9, 0xC600 | rate, 0x94A2, 0xC2AC, 0xCA81,
                0xC483, 0x9850, 0xCC77, 0xB800 | send, 0xE196, 0x0000, 0xB000, 0xB000]
    got = await link.many([[c >> 8, c & 0xFF] for c in commands])
    assert got[11] == [status >> 8, 0] and [g[1] for g in got[12:]] == data
    assert radio.commands == [0xA000 | freq] + commands
    want = ['Configuration command', 'Frequency: 433MHz', 'Capacitance: %.1fpF' % (8.5 + cap / 2),
            'Power management', 'Data rate command',
            '%3.1fkbps' % (10000 / 29 / (rate + 1)), 'Receiver control command', 'VDI: Fast',
            'Bandwidth: 134kHz', 'LNA gain: 0dB', 'RSSI threshold: -91', 'Data filter command',
            'Clock recovery: auto mode', 'DQD threshold: 4', 'FIFO and reset command',
            'FIFO trigger level: 8', 'Reset mode: non-sensitive', 'AFC command', 'Mode: During receiving',
            'Transceiver control command', 'PLL setting command',
            'Transmitter register command', 'Data: %d' % send, 'Wake-up timer command',
            'Status read command', 'RGIT/FFIT', 'FIFO read command', 'Data: %02X' % data[0],
            'FIFO read command', 'Data: %02X' % data[1]]
    # 0x9850 sets a deviation of 15 * (5 + 1) = 90 kHz (RF12B guide, command 12).
    # The decoder forgets the 1 and shows 75 kHz, so that line is not in the list.
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['Data: %02X' % (data[1] ^ 1)]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][-3]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[2], rise - 0.2, rise + 0.2)]), want))
