"""WS2812 LED data through the chip pins, engine only (blind protocol
challenge: written after the RTL freeze). The test decodes the line by pulse
width and checks the timing against the WS2812B datasheet."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, CLOCK_HZ
from chameleon import asm, host

NS = CLOCK_HZ / 1e9  # clocks per ns


@cocotb.test()
async def chip_ws2812(dut):
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'ws2812', 'ws2812.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), 0x1E0, out_right=False, autopull=True))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])

    line = []

    async def probe():
        while True:
            await FallingEdge(dut.clk)
            line.append(int(dut.uo_out.value) & 1)

    probing = cocotb.start_soon(probe())
    await ClockCycles(dut.clk, 200)
    grb = [0x00, 0xFF, 0x0F, 0xA5, 0x5A, 0x80, 0x01, 0x7E, 0xC3, 0x3C, 0xF0, 0x11]
    await spi.write(host.engine_addr(0, host.TX_FIFO),
                    [int.from_bytes(bytes(grb[k:k + 4]), 'big') for k in range(0, 12, 4)])
    await ClockCycles(dut.clk, round(len(grb) * 8 * 1250 * NS) + 4000)
    probing.cancel()

    rises = [k for k in range(1, len(line)) if line[k] and not line[k - 1]]
    bits, highs, periods = [], [], []
    for n, r in enumerate(rises):
        fall = line.index(0, r)
        high = fall - r
        highs.append(high)
        bits.append(1 if high > 625 * NS else 0)
        if n + 1 < len(rises):
            periods.append(rises[n + 1] - r)
    got = [sum(b << (7 - i) for i, b in enumerate(bits[k:k + 8]))
           for k in range(0, len(bits), 8)]
    assert got == grb, [hex(b) for b in got]
    for bit, high in zip(bits, highs):
        nominal = 800 if bit else 400
        assert abs(high / NS - nominal) <= 150, (bit, high / NS)
    assert all(abs(p / NS - 1250) <= 600 for p in periods), max(periods) / NS
    assert line[rises[-1] + 2 * round(1250 * NS):].count(1) == 0, 'line rests low (reset)'
