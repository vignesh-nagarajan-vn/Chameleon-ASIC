# SPDX-License-Identifier: Apache-2.0
"""Gate G1 tests for the Chameleon top module.

These check the temporary G1 pin behavior (docs/PLAN.md section 9, day 1):
a rising edge on ui_in[0] sends uio_in as an 8N1 UART frame on uo_out[4] at
115200 baud from the 60 MHz clock. The same tests run on the RTL and, with
GATES=yes, on the hardened gate-level netlist.
"""

import os
import random
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

CLOCK_PS = 16_666  # 60 MHz (even, so each half period is a whole picosecond count)
BIT_CYCLES = 521  # round(60e6 / 115200)
TX_BIT = 4
BUSY_BIT = 0

# The sigrok oracle lives in tools/chameleon (PLAN section 6, L3).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
try:
    from chameleon import oracle
except ImportError:  # pysigrok not installed
    oracle = None


async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, CLOCK_PS, unit="ps").start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)


def tx(dut):
    return (int(dut.uo_out.value) >> TX_BIT) & 1


def busy(dut):
    return (int(dut.uo_out.value) >> BUSY_BIT) & 1


async def send(dut, byte):
    dut.uio_in.value = byte
    dut.ui_in.value = 1
    await ClockCycles(dut.clk, 4)
    dut.ui_in.value = 0


async def receive(dut, timeout_cycles=200):
    """UART receiver: wait for the start edge, then sample mid-bit."""
    for _ in range(timeout_cycles):
        await FallingEdge(dut.clk)
        if tx(dut) == 0:
            break
    else:
        raise AssertionError("no start bit")
    await ClockCycles(dut.clk, BIT_CYCLES // 2, rising=False)
    assert tx(dut) == 0, "start bit not low at mid-bit"
    value = 0
    for i in range(8):
        await ClockCycles(dut.clk, BIT_CYCLES, rising=False)
        value |= tx(dut) << i
    await ClockCycles(dut.clk, BIT_CYCLES, rising=False)
    assert tx(dut) == 1, "stop bit not high"
    return value


@cocotb.test()
async def test_idle_after_reset(dut):
    await reset(dut)
    assert dut.uio_oe.value == 0, "G1 drives no bidirectional pins"
    for _ in range(100):
        await RisingEdge(dut.clk)
        assert tx(dut) == 1, "TX must idle high"
        assert busy(dut) == 0


@cocotb.test()
async def test_uart_bytes(dut):
    await reset(dut)
    rng = random.Random(1)
    for byte in [0x00, 0xFF, 0x55, 0xA5] + [rng.randrange(256) for _ in range(4)]:
        await send(dut, byte)
        got = await receive(dut)
        assert got == byte, f"sent 0x{byte:02X}, received 0x{got:02X}"
        # Line returns to idle and busy clears within a bit time.
        await ClockCycles(dut.clk, BIT_CYCLES)
        assert busy(dut) == 0
        assert tx(dut) == 1


@cocotb.test()
async def test_frame_length(dut):
    """The frame is exactly 10 bit times, measured from start edge to idle."""
    await reset(dut)
    await send(dut, 0x00)
    while tx(dut) == 1:
        await RisingEdge(dut.clk)
    low = 0
    while tx(dut) == 0:
        await RisingEdge(dut.clk)
        low += 1
    assert low == 9 * BIT_CYCLES, f"start plus 8 zero bits lasted {low} cycles"
    high = 0
    while busy(dut) == 1:
        await RisingEdge(dut.clk)
        high += 1
    assert high == BIT_CYCLES, f"stop bit lasted {high} cycles"


@cocotb.test(skip=oracle is None)
async def test_sigrok_oracle(dut):
    """The upstream sigrok uart decoder reads the TX line as the bytes sent,
    back to back, sampled every clock."""
    await reset(dut)
    line = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            line.append(tx(dut))

    recorder = cocotb.start_soon(record())
    data = [0x00, 0xFF, 0xA5, 0x5A, 0x31, 0x80]
    for byte in data:
        await send(dut, byte)
        await RisingEdge(dut.clk)
        while busy(dut) == 1:
            await RisingEdge(dut.clk)
    await ClockCycles(dut.clk, BIT_CYCLES)
    recorder.cancel()
    clock_hz = 1e12 / CLOCK_PS
    got = oracle.uart_bytes(line, clock_hz, clock_hz / BIT_CYCLES)
    assert got == data, f"sigrok decoded {[hex(b) for b in got]}"
