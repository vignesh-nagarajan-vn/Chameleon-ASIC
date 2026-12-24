"""Closes a hole in the tests of programs/modbus, found by changing single
instructions (docs/mutation-firmware.md, m122): the receiver did not report a
frame of more than 256 bytes as such and no test noticed."""

import cocotb

from test import reset
from blind_bench import Bench, rng, ui

BIT = 16 / 15                 # us at 937.5 kbit/s
CHAR = 11 * BIT
RX, BUF = ui(0), 0x200


def crc(data):
    c = 0xFFFF
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return [c & 0xFF, c >> 8]


@cocotb.test()
async def cross_modbus_frame_too_long(dut):
    """258 bytes without a break: status bit 32. The frame after it is good."""
    r = rng('modbus long')
    b = Bench(dut, await reset(dut))
    b.drive(RX, 1)
    await b.spi.write(BUF, [0] * 0x80)
    await b.load(1, 'modbus/modbus_rx.cham', BIT / 16, ins=[RX])
    await b.start(1)
    await b.wait(5 * CHAR)
    for data, status in (([r.randrange(256) for _ in range(256)], 32), ([1, 6, 0, 1, 0, 3], 0)):
        await b.put(1, [BUF])
        await b.wait(2 * BIT)
        for value in data + crc(data):
            bits = [0] + [value >> k & 1 for k in range(8)]
            for v in bits + [sum(bits) % 2, 1]:
                b.drive(RX, v)
                await b.wait(BIT)
        await b.wait(3.5 * CHAR)
        word = (await b.get(1, 1))[0]
        assert word >> 16 & 32 == status, hex(word)
        assert status or word == len(data) + 2, hex(word)
