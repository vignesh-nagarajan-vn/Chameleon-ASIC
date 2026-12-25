"""The ATSHA204A authentication device through the chip pins (public draw #55),
I2C: wake-up token, commands and answers with CRC, against a model. The answer
to MAC is the SHA-256 that the host computes too."""

import hashlib

import cocotb

from test import reset
from draw_bench import (DrawBench, I2cLink, I2cRegs, i2c_device, bits, I2C_PINS, I2C_CHANNELS, rng,
                        stack, texts, refused)

SIGROK_ID = 'atsha204a'
RATE = 12e6
CHIP = 0x64
READ, MAC, RANDOM = 0x02, 0x08, 0x1B


def crc(data):
    """CRC-16, polynomial 0x8005, from 0, the lowest bit of each byte first.
    The low byte goes first."""
    reg = 0
    for byte in data:
        for v in bits(byte, 8)[::-1]:
            reg = (reg << 1 ^ (0x8005 if reg >> 15 ^ v else 0)) & 0xFFFF
    return [reg & 0xFF, reg >> 8]


def packet(data):
    body = [len(data) + 3] + list(data)
    return body + crc(body)


def hexes(data):
    return ' '.join('%02x' % v for v in data)


class Device(I2cRegs):
    """Asleep until SDA was low for 60 us. Answers when the time of the
    command is over, before that it does not acknowledge."""

    def __init__(self, b, r):
        super().__init__(CHIP, [])
        self.b, self.r, self.ready, self.awake = b, r, 0, False
        self.serial = [0x01, 0x23] + [r.randrange(256) for _ in range(7)] + [0xEE]
        self.key = bytes(r.randrange(256) for _ in range(32))
        self.got, self.answer, self.misses = [], [], 0

    def start(self, address, read):
        if address != CHIP or not self.awake or read and self.b.us() < self.ready:
            self.misses += address == CHIP
            return False
        self.got = [] if not read else self.got
        return True

    async def wake(self, sda):
        while True:
            await self.b.until(sda, 0)
            low = self.b.us()
            await self.b.until(sda, 1)
            if self.b.us() - low >= 60 and not self.awake:
                self.awake, self.ready = True, self.b.us() + 100
                self.answer = packet([0x11])

    def wrote(self, byte):
        self.got.append(byte)
        return True

    def send(self):
        return self.answer.pop(0) if self.answer else 0xFF

    def stop(self):
        if len(self.got) > 2 and self.got[0] == 3:
            body, self.got = self.got[1:], []
            assert body[0] == len(body) and crc(body[:-2]) == body[-2:], body
            opcode, mode, low, high = body[1:5]
            if opcode == RANDOM:
                data = [self.r.randrange(256) for _ in range(32)]
            elif opcode == READ:
                data = (self.serial[:4] + [0] * 4 + self.serial[4:] + [0] * 2)[4 * low:][:4]
            else:
                data = mac(self.key, body[5:37], mode, low, self.serial)
            self.answer, self.ready = packet(data), self.b.us() + 60


def mac(key, challenge, mode, slot, serial):
    """Data sheet, MAC command: key, challenge, opcode, mode, slot, zeros for
    the OTP bytes, SN8, zeros, SN0 and SN1, zeros."""
    message = key + bytes(challenge) + bytes([MAC, mode, slot, 0]) + bytes(8) + bytes(3) + \
        bytes([serial[8]]) + bytes(4) + bytes(serial[:2]) + bytes(2)
    assert len(message) == 88
    return list(hashlib.sha256(message).digest())


def check(samples, want):
    got = texts(stack([('i2c', {}), (SIGROK_ID, {})], samples, RATE, I2C_CHANNELS))
    assert got == want, (got, want)


@cocotb.test(timeout_time=6, timeout_unit='ms')
async def chip_atsha204a_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut), od=I2C_PINS), rng('atsha204a')
    device = Device(b, r)
    cocotb.start_soon(i2c_device(b, device))
    cocotb.start_soon(device.wake(I2C_PINS[1]))
    # The wake-up token: address 0 at 100 kHz holds SDA low for 8 bits, 80 us.
    slow = await I2cLink(b).open(100)
    await slow.run(slow.write(0, []))
    assert device.awake
    await b.wait(100)
    link = await I2cLink(b).open(800)
    b.begin = b.us()

    async def answer(count):
        """Poll until the device answers."""
        for _ in range(20):
            got = await link.run(link.read(CHIP, count))
            if got[0][1]:
                data = [v for v, _ in got[1:]]
                assert data[0] == count and crc(data[:-2]) == data[-2:], data
                return data[1:-2]
        raise AssertionError('no answer')

    async def command(opcode, mode, where, data=()):
        body = packet([opcode, mode, where, 0] + list(data))
        got = await link.run(link.write(CHIP, [3] + body))
        assert all(ack for _, ack in got), got
        await b.wait(80)
        return ['Word addr: COMMAND', 'Count: %d' % body[0]], 'CRC: %02X %02X' % tuple(body[-2:])

    def replied(data, label='Data'):
        return ['Count: %d' % (len(data) + 3), '%s: %s' % (label, hexes(data)),
                'CRC: %02X %02X' % tuple(crc([len(data) + 3] + data))]
    assert await answer(4) == [0x11]
    # sigrok shows an answer only after a command that it has seen.
    want = ['Count: 4']
    head, tail = await command(READ, 0, 0)
    serial = await answer(7)
    assert serial == device.serial[:4]
    want += head + ['Opcode: Read', 'Zone: CONFIG, Length: 4 bytes', 'Address: 00 00', tail]
    want += replied(serial)
    challenge, slot = [r.randrange(256) for _ in range(32)], r.randrange(16)
    head, tail = await command(MAC, 0, slot, challenge)
    digest = await answer(35)
    assert digest == mac(device.key, challenge, 0, slot, device.serial)
    want += head + ['Opcode: MAC', 'Mode: 00', 'SlotID: 00 %02x' % slot,
                    'Challenge: ' + hexes(challenge), tail]
    want += replied(digest)
    samples = b.samples(I2C_PINS, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + ['CRC: 00 00']))
    at = [t for t, v in b.edges(I2C_PINS[0], b.begin)[1:] if v][-9 * 5 - 4]
    dut._log.info(refused(check, b.samples(I2C_PINS, RATE,
                                           flip=[(I2C_PINS[1], at - 0.3, at + 0.5)]), want))
