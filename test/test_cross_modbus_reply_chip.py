"""FV-52: programs/modbus could answer a request too early. Fixed.

Source of the rule: "Specification and Implementation Guide for MODBUS over
serial line" (modbus.org), RTU transmission mode: frames are 3.5 character
times of silence apart.

modbus_rx gives the host the request about 3.3 characters after its end.
modbus_tx keeps its distance from its own last frame, not from the frame on the
RX pin. A host that had the reply ready and sent it at once broke the rule. Now
modbus_tx waits at least 2.5 bits before each frame.
At the 937.5 kbit/s of the other tests the host's SPI transfers take longer than
the missing time, so they do not show it. Here the rate is the nominal 19.2
kbit/s, and the request is the shortest one, "read exception status".
"""

import cocotb

from test import reset
from blind_bench import Bench, out, ui

RX, LINE = ui(0), out(0)
BUF, REPLY = 0x200, 0x280
REQUEST = bytes([17, 7])                        # read exception status


def crc(data):
    c = 0xFFFF
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = c >> 1 ^ (0xA001 if c & 1 else 0)
    return bytes([c & 0xFF, c >> 8])


async def silence(dut, extra, rate=19200):
    """Characters between a request and the reply of a host that waits `extra`
    characters after it got the request."""
    BIT = 1e6 / rate
    CHAR = 11 * BIT
    b = Bench(dut, await reset(dut))
    b.drive(RX, 1)
    await b.spi.write(REPLY, [int.from_bytes(bytes([17, 7, 0x5A]), 'little')])
    size = len((await b.load(0, 'modbus/modbus_tx.cham', BIT / 16, outs=[LINE])).words)
    await b.load(1, 'modbus/modbus_rx.cham', BIT / 16, base=size, ins=[RX])
    await b.start(0, 1)
    await b.put(1, [BUF])
    await b.wait(4 * CHAR)
    for value in REQUEST + crc(REQUEST):
        bits = [0] + [value >> k & 1 for k in range(8)]
        for v in bits + [sum(bits) % 2, 1]:
            b.drive(RX, v)
            await b.wait(BIT)
    end = b.us()
    while not await b.rx_level(1):
        await b.wait(2)
    dut._log.info('the request arrives after %.2f characters', (b.us() - end) / CHAR)
    await b.wait(extra * CHAR)
    await b.put(0, [REPLY | 3 << 16])
    await b.until(LINE, 0, 10 * CHAR)
    gap = (b.us() - end) / CHAR
    dut._log.info('the reply starts after %.2f characters', gap)
    assert await b.get(1, 1) == [len(REQUEST) + 2]
    return gap


@cocotb.test()
async def cross_modbus_reply_at_once(dut):
    """FV-52: the reply started 3.46 characters after the request."""
    assert await silence(dut, 0) >= 3.5


@cocotb.test()
async def cross_modbus_reply_waits(dut):
    """A host that waits half a character more. At 4 times the rate, to save
    time."""
    assert 3.5 <= await silence(dut, 0.5, 4 * 19200) < 4.5
