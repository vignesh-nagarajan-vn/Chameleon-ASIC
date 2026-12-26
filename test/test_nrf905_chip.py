"""The Nordic nRF905 radio through the chip pins (public draw #60): registers,
address, payload and the fast channel command, against a model of its SPI side."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'nrf905'
RATE = 16e6
W_CONFIG, R_CONFIG, W_TX, R_TX, W_ADDR, R_ADDR, R_RX, CHANNEL = (
    0x00, 0x10, 0x20, 0x21, 0x22, 0x23, 0x24, 0x80)
POWER = ('-10 dBm', '-2 dBm', '+6 dBm', '+10 dBm')
BAND = ('433 MHz', '868 / 915 MHz')


class Radio:
    """The status byte comes with every command: bit 7 address match, bit 5
    data ready."""

    def __init__(self):
        self.config, self.tx, self.address = [0] * 10, [0] * 32, [0xE7] * 4
        self.rx, self.status = [0] * 32, 0

    def __call__(self, got):
        if got is None:
            return None
        if not got:
            return self.status
        head, n = got[0], len(got) - 1
        if head & 0xF0 == R_CONFIG:
            where, offset = self.config, head & 15
        else:
            where, offset = {R_TX: self.tx, R_ADDR: self.address, R_RX: self.rx}.get(head, []), 0
        if where:
            return where[offset + n] if offset + n < len(where) else 0
        if head & 0xF0 == CHANNEL and n == 1:
            self.config[0] = got[1]
            self.config[1] = self.config[1] & 0xF0 | (head & 0x0E) | head & 1
        elif n > 0:
            where = {W_TX: self.tx, W_ADDR: self.address}.get(head, self.config)
            where[(head & 15 if where is self.config else 0) + n - 1] = got[-1]
        return self.status


def registers(config):
    """The decoder's lines for the ten configuration bytes, from the table of
    the data sheet."""
    c = config
    fields = [
        'CH_NO = %d' % c[0],
        'AUTO_RETRAN = %d (%s) | RX_RED_PWR = %d (%s) | PA_PWR = %d (%s) | HFREQ_PLL = %d (%s) '
        '| CH_NO_8 = %d' % (
            c[1] >> 5 & 1, ('No retransmission', 'Retransmission of data packet')[c[1] >> 5 & 1],
            c[1] >> 4 & 1, ('Normal operation', 'Reduced power')[c[1] >> 4 & 1],
            c[1] >> 2 & 3, POWER[c[1] >> 2 & 3], c[1] >> 1 & 1, BAND[c[1] >> 1 & 1], c[1] & 1),
        'TX_AFW (TX addr width) = %d | RX_AFW (RX addr width) = %d' % (c[2] >> 4 & 7, c[2] & 7),
        'RW_PW (RX payload width) = %d' % c[3], 'TX_PW (TX payload width) = %d' % c[4]]
    fields += ['RX_ADDR_%d = %d' % (k, c[5 + k]) for k in range(4)]
    fields.append('CRC_MODE = 1 (16 CRC check bit) | CRC_EN = 1 (Enabled) | XOR = 3 (16 MHz) | '
                  'UP_CLK_EN = 0 (No external clock signal avail.) | UP_CLK_FREQ = 0 (4 MHz)')
    return ['CFG_REG[0x%x] -> %s' % (k, f) for k, f in enumerate(fields)]


def check(samples, want):
    got = named(SIGROK_ID, stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, SPI_CHANNELS))
    assert got == want, (got, want)


def hexes(data):
    return ''.join('%02X ' % v for v in data)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_nrf905_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('nrf905')
    radio, want = Radio(), []
    cocotb.start_soon(spi_device(b, radio))
    link = await SpiLink(b).open(1.5)

    def expect(name, lines, status=0):
        want.append(('cmd', 'CMD: ' + name))
        want.append(('reg-read', 'STAT = AM = %d | DR = %d' % (status >> 7, status >> 5 & 1)))
        want.extend(lines)
    size = r.randrange(5, 12)
    config = [r.randrange(256), r.randrange(4) << 4 | r.randrange(4) << 2 | r.randrange(4), 0x44,
              size, size] + [r.randrange(256) for _ in range(4)] + [0xD8]
    address, sent = ([r.randrange(256) for _ in range(n)] for n in (4, size))
    got = await link.many([[W_CONFIG] + config, [R_CONFIG] + [0] * 10, [W_ADDR] + address,
                           [R_ADDR] + [0] * 4])
    assert radio.config == config == got[1][1:] and radio.address == address == got[3][1:], got
    expect('W_CONFIG (WC)', [('reg-write', t) for t in registers(config)])
    expect('R_CONFIG (RC)', [('reg-read', t) for t in registers(config)])
    expect('W_TX_ADDRESS (WTA)', [('reg-write', 'Write TX addr: ' + hexes(address))])
    expect('R_TX_ADDRESS (RTA)', [('resp', 'Read TX addr: ' + hexes(address))])
    await link.many([[W_TX] + sent])
    assert radio.tx[:size] == sent
    expect('W_TX_PAYLOAD (WTP)', [('tx-data', 'Write TX payload.: ' + hexes(sent))])
    radio.status, radio.rx[:size] = 0xA0, [r.randrange(256) for _ in range(size)]
    got = await link.many([[R_RX] + [0] * size])
    assert got[0] == [0xA0] + radio.rx[:size], got
    expect('R_RX_PAYLOAD (RRP)', [('rx-data', 'Read RX payload: ' + hexes(radio.rx[:size]))], 0xA0)
    stop = b.us()
    samples = b.samples(SPI_PINS, RATE, end=stop)
    # sigrok stops with a TypeError at the channel command, so it is not in the recording.
    channel, power = r.randrange(512), r.randrange(4)
    await link.many([[CHANNEL | power << 2 | channel >> 8, channel & 0xFF]])
    assert radio.config[0] | (radio.config[1] & 1) << 8 == channel
    assert radio.config[1] >> 2 & 3 == power
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('rx-data', 'Read RX payload: ')]))
    rise = [t for t, v in b.edges(SPI_PINS[0]) if v][-16 - 3]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE,
                                           end=stop, flip=[(SPI_PINS[2], rise - 0.2, rise + 0.2)]), want))
