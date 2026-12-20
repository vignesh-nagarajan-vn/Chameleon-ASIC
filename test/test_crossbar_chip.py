"""Crossbar through the Tiny Tapeout pins (docs/architecture.md 5 and 5.1,
docs/host-interface.md 3.4)."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host


def load(name):
    return asm.assemble_file(os.path.join(ROOT, 'programs', name, name + '.cham'))[0]


@cocotb.test()
async def chip_crossbar_registers(dut):
    """Reset map, readback, and no decode outside the crossbar's 32 words."""
    spi = await reset(dut)
    assert await spi.read(host.xbar_out_addr(0), 6) == list(range(6))
    assert await spi.read(host.xbar_bidir_addr(0), 8) == [0x0101 * (8 + n) for n in range(8)]
    assert await spi.read(host.xbar_in_addr(0), 4) == [0x76543210] * 4
    assert await spi.read(host.X_FILTER_UI, 2) == [0, 0]
    assert int(dut.uio_oe.value) == 0, 'no bidirectional pin may drive after reset'

    await spi.write(host.xbar_out_addr(0) + 0x20, [0x3F])
    await spi.write(host.xbar_out_addr(0) + 0x40, [0x3F])
    assert await spi.read(host.xbar_out_addr(0)) == [0]

    # Constants reach the pads.
    await spi.write(host.xbar_out_addr(0), [host.route(host.SRC_CONST1)] * 6)
    await spi.write(host.xbar_bidir_addr(0),
                    [host.route(host.SRC_CONST0, oe_src=host.SRC_CONST1)] * 4
                    + [host.route(host.SRC_CONST0, oe_src=host.SRC_CONST1, invert=True)] * 2
                    + [host.route(host.SRC_CONST1, oe_src=host.SRC_CONST0)] * 2)
    await ClockCycles(dut.clk, 4)
    assert int(dut.uo_out.value) & 0x3F == 0x3F
    assert int(dut.uio_oe.value) == 0x3F
    assert int(dut.uio_out.value) & 0x3F == 0x30


@cocotb.test()
async def chip_crossbar_passthrough(dut):
    """ui_in[2] forwarded to uo_out[1] and, inverted, to uio[5]: 3 clocks."""
    spi = await reset(dut)
    src = host.src_pass(host.in_pin_ui(2))
    await spi.write(host.xbar_out_addr(1), [host.route(src)])
    await spi.write(host.xbar_bidir_addr(5),
                    [host.route(src, oe_src=host.SRC_CONST1, invert=True)])
    await ClockCycles(dut.clk, 8)
    pattern = [1, 0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 1, 0, 0, 1, 0]
    seen, inverted = [], []
    for k in range(len(pattern) + 3):
        # Drive on the falling edge and sample on the next one, so each step
        # spans exactly one rising edge.
        await FallingEdge(dut.clk)
        seen.append((int(dut.uo_out.value) >> 1) & 1)
        inverted.append((int(dut.uio_out.value) >> 5) & 1)
        spi._pin(2, pattern[k] if k < len(pattern) else 0)
    assert seen[3:] == pattern
    assert inverted[3:] == [1 - b for b in pattern]


@cocotb.test()
async def chip_crossbar_uart_bridge(dut):
    """Engine 2 sends UART on uo_out[1]; the same source also drives uio[3]
    open drain. The testbench wires uo_out[1] to uio[6] with short glitches
    added, and engine 3 receives it there behind a 4-clock glitch filter."""
    spi = await reset(dut)
    baud = 1_000_000
    tx, rx = load('uart_tx'), load('uart_rx')
    rx_base = 0x80
    rx = asm.assemble_file(os.path.join(ROOT, 'programs', 'uart_rx', 'uart_rx.cham'),
                           base=rx_base)[0]
    await spi.write(tx.base, tx.words)
    await spi.write(rx.base, rx.words)

    src = host.src_engine(2, 0)
    await spi.write(host.xbar_out_addr(1), [host.route(src)])
    await spi.write(host.xbar_bidir_addr(3),
                    [host.route(src, oe_src=host.SRC_CONST1, open_drain=True)])
    rx_pin = host.in_pin_uio(6)
    await spi.write(host.xbar_in_addr(3), [host.input_selects([rx_pin])])
    await spi.write(host.X_FILTER_UI, list(host.filter_words({rx_pin: 4})))

    line = []

    async def wire():
        clock = 0
        while True:
            await FallingEdge(dut.clk)
            uo, uio, oe = (int(s.value) for s in (dut.uo_out, dut.uio_out, dut.uio_oe))
            level = (uo >> 1) & 1
            line.append(level)
            # Open drain: never drives high, and releases exactly when high.
            assert (uio >> 3) & 1 == 0
            if clock > 8:
                assert (oe >> 3) & 1 == 1 - level
            # A 3-clock glitch in every 23 clocks is below the 4-clock filter.
            # It is not periodic with the 60-clock bit, so it hits every phase.
            glitch = clock % 23 < 3
            dut.uio_in.value = (level ^ glitch) << 6
            clock += 1

    await spi.write(host.engine_addr(2, host.CFG0),
                    host.cfg_words(tx.config(), round(CLOCK_HZ / (8 * baud) * 256), pull_bits=8))
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 64)
    wiring = cocotb.start_soon(wire())
    await ClockCycles(dut.clk, 64)
    await spi.write(host.engine_addr(3, host.CFG0),
                    host.cfg_words(rx.config(), 0x3C0, in_right=True, autopush=True, push_bits=32))
    await spi.write(host.engine_addr(3, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 120)

    data = [0x55, 0xC3]
    await spi.write(host.engine_addr(2, host.TX_FIFO), data)
    await ClockCycles(dut.clk, 23 * 60)
    assert await spi.read(host.engine_addr(3, host.RX_FIFO), 2) == data
    if oracle is not None:
        assert oracle.uart_bytes(line, CLOCK_HZ, baud) == data
    wiring.cancel()
