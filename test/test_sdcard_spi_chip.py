"""An SD card in SPI mode through the chip pins (public draw #70): start-up, a
block written and read back, against a model that checks both CRCs."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import (DrawBench, SpiLink, spi_device, SPI_PINS, SPI_CHANNELS, bits, rng, stack,
                        named, refused)

SIGROK_ID = 'sdcard_spi'
RATE = 24e6
BLOCK = 16


def crc7(data):
    crc = 0
    for v in (v for byte in data for v in bits(byte, 8)):
        crc = (crc << 1 ^ (0x09 if crc >> 6 ^ v else 0)) & 0x7F
    return crc


def crc16(data):
    crc = 0
    for v in (v for byte in data for v in bits(byte, 8)):
        crc = (crc << 1 ^ (0x1021 if crc >> 15 ^ v else 0)) & 0xFFFF
    return [crc >> 8, crc & 255]


def token(command, argument=0):
    data = [0x40 | command] + list(argument.to_bytes(4, 'big'))
    return data + [crc7(data) << 1 | 1]


class Card:
    """A standard capacity card. The answer comes one byte after the command."""

    def __init__(self):
        self.memory, self.idle, self.app, self.block = {}, True, False, 512
        self.log, self.out, self.write, self.starting = [], [], None, 1

    def __call__(self, got):
        if not got:
            self.out, self.write = [], None
            return 0xFF
        if len(got) == 6:
            self.command(got)
        elif self.write is not None and 0xFE in got[6:]:
            start = got.index(0xFE, 6) + 1
            data = got[start:]
            if len(data) == self.block + 2:
                assert crc16(data[:-2]) == data[-2:], 'CRC16'
                self.memory[self.write] = data[:-2]
                self.write, self.out = None, [0x05, 0, 0, 0]
        return self.out.pop(0) if self.out else 0xFF

    def command(self, got):
        assert token(got[0] & 63, int.from_bytes(bytes(got[1:5]), 'big')) == got, 'CRC7'
        command, argument = got[0] & 63, int.from_bytes(bytes(got[1:5]), 'big')
        self.log.append(('A' if self.app else '') + str(command))
        app, self.app, extra = self.app, command == 55, []
        if command == 0:
            self.idle = True
        elif command == 8:
            extra = [0, 0, 1, argument & 255]
        elif command == 41 and app:
            self.starting -= 1
            self.idle = self.starting >= 0
        elif command == 16:
            self.block = argument
        elif command == 24:
            self.write = argument
        elif command == 17:
            data = self.memory[argument]
            extra = [0xFF, 0xFE] + data + crc16(data)
        self.out = [0xFF, int(self.idle)] + extra


def check(samples, want):
    ann = stack([('spi', {}), (SIGROK_ID, {})], samples, RATE, SPI_CHANNELS)
    got = [g for g in named(SIGROK_ID, ann) if not g[0].startswith('bit')]
    assert got == want, (got, want)


@cocotb.test(timeout_time=8, timeout_unit='ms')
async def chip_sdcard_spi_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('sdcard')
    card = Card()
    cocotb.start_soon(spi_device(b, card))
    # Start as the specification asks (6.4.1): 74 clocks or more with CS_N high,
    # and at most 400 kHz until the card is ready.
    link, cs = await SpiLink(b).open(0.38), SPI_PINS[3]
    chip_select = host.src_engine(link.engine, 3)
    await b.spi.write(host.xbar_bidir_addr(3), [host.route(host.SRC_CONST1)])
    await link.xfer([0xFF] * 10)
    assert b.pin(cs) == 1 and not card.log
    await b.spi.write(host.xbar_bidir_addr(3), [host.route(chip_select, chip_select)])
    clocks = [t for t, v in b.edges(SPI_PINS[0]) if v]
    assert len(clocks) >= 74 and min(q - p for p, q in zip(clocks, clocks[1:])) >= 2.5
    begin = b.us()
    address = 512 * r.randrange(1 << 12)
    data, wait = [r.randrange(256) for _ in range(BLOCK)], [0xFF] * 3
    got = await link.many([token(0) + wait, token(8, 0x1AA) + wait * 2]
                          + [token(55) + wait, token(41) + wait] * 2 + [token(16, BLOCK) + wait])
    assert [g[7] for g in got] == [1, 1, 1, 1, 1, 0, 0] and got[1][8:12] == [0, 0, 1, 0xAA], got
    link = await SpiLink(b).open(2.5)
    got = await link.many([token(24, address) + wait + [0xFE] + data + crc16(data) + wait * 2])
    sent = got[0][6 + 3 + 1 + BLOCK + 2:]
    assert sent[0] & 0x1F == 0x05 and sent[1:4] == [0] * 3 and sent[-1] == 0xFF, sent
    assert card.memory == {address: data}
    middle = b.us()
    got = await link.many([token(16, BLOCK) + wait, token(17, address) + [0xFF] * (BLOCK + 7)])
    reply = got[1][got[1].index(0xFE) + 1:]
    assert reply[:BLOCK] == data and reply[BLOCK:BLOCK + 2] == crc16(data), got
    assert card.log == ['0', '8', '55', 'A41', '55', 'A41', '16', '24', '16', '17'], card.log

    def said(name, text, answer):
        return [(name, text), ('r1', 'R1: 0x%02x' % answer)]
    length = said('cmd16', 'CMD16 (SET_BLOCKLEN): Set the block length to %d bytes' % BLOCK, 0)
    want = said('cmd0', 'CMD0 (GO_IDLE_STATE): Reset the SD card', 1)
    want += said('cmd8', 'CMD8: ' + ' '.join('%02x' % v for v in token(8, 0x1AA)), 1)
    for answer in (1, 0):
        want += said('cmd55', 'CMD55 (APP_CMD): Next command is an application-specific command',
                     1)
        want += said('acmd41', 'ACMD41 (SD_SEND_OP_COND): Send HCS info and activate the card init '
                     'process', answer)
    want += length + said('cmd24', 'CMD24 (WRITE_BLOCK): Write a block to address 0x%04x' % address,
                          0)
    want += [('cmd24', t) for t in ('Start Block', 'Block data: %s' % data, 'Data Response',
                                    'Card is busy')]
    check(b.samples(SPI_PINS, RATE, start=begin, end=middle), want)
    # A new decoder for the read: it takes all answers after a write for writes.
    want = length + said('cmd17', 'CMD17 (READ_SINGLE_BLOCK): Read a block from address 0x%04x'
                         % address, 0)
    want += [('cmd17', t) for t in ('Start Block', 'Block data: %s' % data, 'CRC')]
    samples = b.samples(SPI_PINS, RATE, start=middle)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-2] + [('cmd17', 'Block data: []'), want[-1]]))
    rise = [t for t, v in b.edges(SPI_PINS[0], middle)[1:] if v][-8 * 12]
    dut._log.info(refused(check, b.samples(SPI_PINS, RATE, start=middle,
                                           flip=[(SPI_PINS[2], rise - 0.1, rise + 0.1)]), want))
