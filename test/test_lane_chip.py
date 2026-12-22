"""Lanes through the Tiny Tapeout pins (docs/architecture.md 4, D-27).

Lane 0 sends UART frames on uo_out[0] (crossbar source 32). The testbench
wires uo_out[0] back to ui_in[0], lane 1 takes it there (XL), and its sync
matcher and DPLL receive the bytes. The bit timing comes from LDIV only."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

BIT_CLOCKS = 60  # 1 Mbaud at 60 MHz


def load(name, base=0):
    path = os.path.join(ROOT, 'programs', 'lane_uart', name + '.cham')
    return asm.assemble_file(path, base=base)[0]


async def setup(dut, bit_clocks=BIT_CLOCKS):
    spi = await reset(dut)
    tx, rx = load('lane_uart_tx'), load('lane_uart_rx', base=0x40)
    await spi.write(tx.base, tx.words)
    await spi.write(rx.base, rx.words)
    ldiv = round(bit_clocks * 256)
    await spi.write(host.lane_addr(0, host.L_DIV), [ldiv])
    await spi.write(host.lane_addr(1, host.L_DIV), [ldiv])
    await spi.write(host.lane_addr(1, host.L_SYNC), [host.lane_sync(0b10, 2)])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])
    return spi, tx, rx


@cocotb.test()
async def chip_lane_registers(dut):
    """XL resets to no pin and reads back; lane config is write-only."""
    spi = await reset(dut)
    assert await spi.read(host.X_LANE_IN) == [0xFFFF]
    await spi.write(host.X_LANE_IN, [0x1234])
    assert await spi.read(host.X_LANE_IN) == [0x1234]
    await spi.write(host.lane_addr(0, host.L_DIV), [0x3C00])
    assert await spi.read(host.lane_addr(0, host.L_DIV)) == [0]


@cocotb.test()
async def chip_lane_uart_loop(dut, bit_clocks=BIT_CLOCKS):
    spi, tx, rx = await setup(dut, bit_clocks)
    line = []

    async def wire():
        while True:
            await FallingEdge(dut.clk)
            level = int(dut.uo_out.value) & 1
            line.append(level)
            spi._pin(0, level)

    wiring = cocotb.start_soon(wire())
    # Engine 1 receives at DIV 1.0 (a tick every slot); engine 0 at DIV 1.0.
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(rx.config(), 0x100, in_right=False, autopush=True,
                                   push_bits=8))
    await spi.write(host.engine_addr(0, host.CFG0), host.cfg_words(tx.config(), 0x100))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 4 * bit_clocks)
    assert line[-1] == 1, 'idle line is high'

    data = [0xA5, 0x00]
    await spi.write(host.engine_addr(0, host.TX_FIFO), [(1 << 9) | (b << 1) for b in data])
    await ClockCycles(dut.clk, (10 * len(data) + 4) * bit_clocks)
    status = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
    assert (status >> 2) & 3 == len(data), hex(status)
    got = await spi.read(host.engine_addr(1, host.RX_FIFO), len(data))
    assert [w & 0xFF for w in got] == data, [hex(w) for w in got]
    if oracle is not None:
        assert oracle.uart_bytes(line, CLOCK_HZ, CLOCK_HZ / bit_clocks) == data
    wiring.cancel()
