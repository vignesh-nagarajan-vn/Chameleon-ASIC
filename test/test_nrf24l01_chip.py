"""The Nordic nRF24L01+ radio through the chip pins (public draw #39):
registers, payloads and FIFO commands, against a model of its SPI side."""

import cocotb

from test import reset
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, rng, stack, named,
                        refused)

SIGROK_ID = 'nrf24l01'
RATE = 16e6
CONFIG, RF_CH, STATUS, TX_ADDR, FIFO_STATUS = 0x00, 0x05, 0x07, 0x10, 0x17
READ, WRITE, R_WID, W_TX, R_RX, FLUSH_TX, NOP = 0x00, 0x20, 0x60, 0xA0, 0x61, 0xE1, 0xFF


class Radio:
    """STATUS comes out with every command. Registers of several bytes go
    lowest byte first."""

    def __init__(self, received):
        self.regs = {STATUS: [0x0E], CONFIG: [0x08], RF_CH: [0x02], TX_ADDR: [0xE7] * 5}
        self.received, self.sent = received, []
        self.regs[STATUS] = [0x40]                   # RX_DR, pipe 0

    def __call__(self, got):
        if not got:
            return None if got is None else self.regs[STATUS][0]
        command, n = got[0], len(got)
        if command < 0x20:
            data = self.regs.get(command, [0])
            return data[(n - 1) % len(data)]
        if command < 0x40 and n > 1:
            register = command - WRITE
            if register == STATUS:
                # The RX FIFO is empty now: pipe number 111 (section 9.1).
                self.regs[STATUS] = [self.regs[STATUS][0] & ~(got[1] & 0x70) | 0x0E]
            else:
                self.regs[register] = got[1:]
        elif command == R_WID:
            return len(self.received)
        elif command == R_RX:
            return self.received[n - 1] if n <= len(self.received) else 0
        elif command == W_TX:
            self.sent = got[1:]
        elif command == FLUSH_TX:
            self.sent = []
        return 0


def check(samples, want):
    ann = stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, SPI_CHANNELS)
    got = [t for _, t in named(SIGROK_ID, ann)]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_nrf24l01_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('nrf24l01')
    word = [r.randrange(97, 123) for _ in range(r.randrange(3, 8))]
    payload = [r.randrange(97, 123) for _ in range(r.randrange(29, 33))]
    radio = Radio(word)
    cocotb.start_soon(spi_device(b, radio))
    link = await SpiLink(b).open(1.5)
    address, channel = [r.randrange(256) for _ in range(5)], r.randrange(126)

    def number(data):
        return ''.join('%02X' % v for v in reversed(data))
    got = await link.many([
        [WRITE | CONFIG, 0x0F], [WRITE | RF_CH, channel], [WRITE | TX_ADDR] + address,
        [READ | TX_ADDR] + [NOP] * 5, [R_WID, NOP]])
    assert all(g[0] == 0x40 for g in got) and got[3][1:] == address and got[4][1] == len(word), got
    want = ['Reg STATUS = "40"', 'Cmd W_REGISTER: CONFIG = "0F"', 'Reg STATUS = "40"',
            'Cmd W_REGISTER: RF_CH = "%02X"' % channel, 'Reg STATUS = "40"',
            'Cmd W_REGISTER: TX_ADDR = "%s"' % number(address), 'Cmd R_REGISTER "TX_ADDR"',
            'Reg STATUS = "40"', 'Reg TX_ADDR = "%s"' % number(address), 'Cmd R_RX_PL_WID',
            'Reg STATUS = "40"', 'Payload width = %d' % len(word)]
    got = await link.many([[R_RX] + [NOP] * len(word), [WRITE | STATUS, 0x40], [W_TX] + payload,
                           [NOP]])
    assert bytes(got[0][1:]) == bytes(word) and got[2][0] == 0x0E and got[3] == [0x0E], got
    assert radio.sent == payload and radio.regs[RF_CH] == [channel]
    want += ['Cmd R_RX_PAYLOAD', 'Reg STATUS = "40"', 'RX payload = "%s"' % bytes(word).decode(),
             'Reg STATUS = "40"', 'Cmd W_REGISTER: STATUS = "40"', 'Cmd W_TX_PAYLOAD',
             'Reg STATUS = "0E"', 'TX payload = "%s"' % bytes(payload).decode(), 'Cmd NOP',
             'Reg STATUS = "0E"']
    samples = b.samples(SPI_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['Reg STATUS = "0F"']))
    ups = [t for t, v in b.edges(SPI_PINS[0], b.begin)[1:] if v]
    # The 4th data bit of the first frame, high in 0x0F after it: turn it over.
    at = ups[11]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE, flip=[
        (SPI_PINS[1], at - 0.1, at + 0.1)]), want))
