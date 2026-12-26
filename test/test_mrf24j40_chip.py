"""The Microchip MRF24J40 radio through the chip pins (public draw #73): short
and long addresses, a frame out and a frame in, against a model."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'mrf24j40'
RATE = 20e6
PANIDL, PANIDH, RXFLUSH, TXNCON, TXSTAT, INTSTAT = 0x01, 0x02, 0x0D, 0x1B, 0x24, 0x31
NAMES = {PANIDL: 'PANIDL', PANIDH: 'PANIDH', RXFLUSH: 'RXFLUSH', TXNCON: 'TXNCON',
         TXSTAT: 'TXSTAT', INTSTAT: 'INTSTAT'}
RFCON0, RX_FIFO = 0x200, 0x300


class Radio:
    """A short address is 8 bits: 0, 6 bits, write. A long one is 16: 1, 10
    bits, write, 4 unused."""

    def __init__(self):
        self.short, self.long, self.sent = [0] * 64, {}, []

    def __call__(self, got):
        if not got:
            return None
        if got[0] >> 7:
            if len(got) < 2:
                return None
            word = got[0] << 8 | got[1]
            where = word >> 5 & 0x3FF
            if not word & 0x10:
                return self.long.get(where, 0)
            if len(got) == 3:
                self.long[where] = got[2]
            return None
        where = got[0] >> 1
        if not got[0] & 1:
            value = self.short[where]
            if where == INTSTAT and len(got) == 1:
                self.short[INTSTAT] = 0             # a read clears it
            return value
        if len(got) == 2:
            self.short[where] = got[1]
            if where == TXNCON and got[1] & 1:          # send: header length, length, data
                self.sent.append([self.long[k] for k in range(2 + self.long[1])])
                self.short[INTSTAT] |= 1
                self.short[TXSTAT] = 0
        return None


def short(where, value=None):
    return [where << 1 | (value is not None), value or 0]


def far(where, value=None):
    word = 0x8000 | where << 5 | (value is not None) << 4
    return [word >> 8, word & 255, value or 0]


def check(samples, want):
    got = named(SIGROK_ID, stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, SPI_CHANNELS))
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_mrf24j40_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('mrf24j40')
    radio, want = Radio(), []
    cocotb.start_soon(spi_device(b, radio))
    link = await SpiLink(b).open(2.5)
    pan, channel = r.randrange(1 << 16), r.randrange(16)
    payload = [r.randrange(256) for _ in range(r.randrange(4, 9))]
    frame = [9, 9 + len(payload)] + [r.randrange(256) for _ in range(9)] + payload
    await link.many([short(PANIDL, pan & 255), short(PANIDH, pan >> 8),
                     far(RFCON0, channel << 4 | 3)] + [far(k, v) for k, v in enumerate(frame)]
                    + [short(TXNCON, 1)])
    assert radio.short[PANIDL] | radio.short[PANIDH] << 8 == pan
    assert radio.long[RFCON0] == channel << 4 | 3 and radio.sent == [frame], radio.sent
    want += [('swrite', 'PANIDL: %#x' % (pan & 255)), ('swrite', 'PANIDH: %#x' % (pan >> 8)),
             ('lwrite', 'RFCON0: %#x' % (channel << 4 | 3))]
    want += [('lwrite', 'TX:%#x: %#x' % (k, v)) for k, v in enumerate(frame)]
    want += [('tx-frame', 'TX frame: ' + ' '.join('%02X' % v for v in frame)),
             ('swrite', 'TXNCON: 0x1')]
    got = await link.many([short(INTSTAT), short(TXSTAT)])
    assert [g[1] for g in got] == [1, 0], got
    want += [('sread', 'INTSTAT: 0x1'), ('sread', 'TXSTAT: 0x0')]
    assert radio.short[INTSTAT] == 0
    heard = [r.randrange(256) for _ in range(r.randrange(5, 9))]
    heard = [len(heard)] + heard + [r.randrange(256) for _ in range(2)]     # LQI and RSSI
    radio.long.update({RX_FIFO + k: v for k, v in enumerate(heard)})
    got = await link.many([far(RX_FIFO + k) for k in range(len(heard))] + [short(RXFLUSH, 1)])
    assert [g[2] for g in got[:-1]] == heard, got
    want += [('lread', 'RX:%#x: %#x' % (RX_FIFO + k, v)) for k, v in enumerate(heard)]
    want += [('rx-frame', 'RX frame: ' + ' '.join('%02X' % v for v in heard)),
             ('swrite', 'RXFLUSH: 0x1')]
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-2] + want[-1:]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][-16 - 3]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           flip=[(SPI_PINS[2], rise - 0.1, rise + 0.1)]), want))
