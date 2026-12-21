"""CAN 2.0A transmit through the chip pins, in firmware on lane 0 (blind
protocol challenge: written after the RTL freeze).

The expected line is built by can_frame_bits below, which shares no code
with the lane: CRC15, stuffing after 5 identical bits from SOF through the
CRC, then the fixed-form tail. sigrok's can decoder reads the same line."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

BITRATE = 500_000
BIT_CLOCKS = round(CLOCK_HZ / BITRATE)  # 120


def crc15(bits):
    crc = 0
    for b in bits:
        nxt = b ^ (crc >> 14 & 1)
        crc = crc << 1 & 0x7FFF
        if nxt:
            crc ^= 0x4599
    return crc


def can_frame_bits(ident, data):
    """Line bits of a CAN 2.0A data frame, SOF to the end of EOF."""
    def field(v, n):
        return [(v >> (n - 1 - i)) & 1 for i in range(n)]
    bits = [0] + field(ident, 11) + [0, 0, 0] + field(len(data), 4)
    for byte in data:
        bits += field(byte, 8)
    bits += field(crc15(bits), 15)
    stuffed, run, last = [], 0, None
    for b in bits:
        stuffed.append(b)
        run = run + 1 if b == last else 1
        last = b
        if run == 5:
            stuffed.append(1 - b)
            run, last = 1, 1 - b
    return stuffed + [1] * 10


@cocotb.test()
async def chip_can_tx(dut):
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'can', 'can_tx.cham'))[0]
    await spi.write(prog.base, prog.words)
    for reg, value in [(host.L_DIV, BIT_CLOCKS * 256), (host.L_CRC_POLY, 0x8B32_0000),
                       (host.L_CRC_INIT, 0), (host.L_CRC_XOROUT, 0), (host.L_CTRL, 0x250F)]:
        await spi.write(host.lane_addr(0, reg), [value])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), 0x100, autopull=True))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])

    line = []

    async def probe():
        while True:
            await FallingEdge(dut.clk)
            line.append(int(dut.uo_out.value) & 1)

    probing = cocotb.start_soon(probe())
    await ClockCycles(dut.clk, 4 * BIT_CLOCKS)
    # Five 0x00 data bits in a row and the 0x0F/0xF0 pattern force stuff bits.
    ident, data = 0x123, [0x00, 0x0F, 0xF0, 0xA5, 0x80]
    await spi.write(host.engine_addr(0, host.TX_FIFO), host.can_words(ident, data))
    expected = can_frame_bits(ident, data)
    await ClockCycles(dut.clk, (len(expected) + 8) * BIT_CLOCKS)
    probing.cancel()

    sof = line.index(0)
    got = [line[sof + BIT_CLOCKS // 2 + k * BIT_CLOCKS] for k in range(len(expected))]
    assert got == expected, 'line differs from the reference CAN encoder'
    assert all(b == 1 for b in line[sof + len(expected) * BIT_CLOCKS:]), 'bus idles recessive'

    if oracle is not None:
        out = oracle.decode('can', line, CLOCK_HZ, {'can_rx': 0},
                            {'nominal_bitrate': BITRATE})
        frames = [d for _, _, d in out]
        assert len(frames) == 1, frames
        frame_type, fullid, rtr, dlc, frame_bytes = frames[0]
        assert (fullid, dlc, list(frame_bytes)) == (ident, len(data), data), frames[0]
