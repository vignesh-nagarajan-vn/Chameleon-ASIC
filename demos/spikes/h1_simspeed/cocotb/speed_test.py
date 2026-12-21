"""cocotb overhead on top of the simulator, for the H1 bridge design.

Three ways a Python bridge can drive the USB pins:
  per_clock: await every rising edge (worst case)
  per_bit:   one Timer per 40-clock bit (a bit-level host in Python)
  per_packet: one Timer per ~100-bit packet (bit work done outside Python)
"""
import time

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

PERIOD_NS = 16  # about 60 MHz, integer ns for the clock


async def setup(dut):
    cocotb.start_soon(Clock(dut.clk, PERIOD_NS, unit='ns').start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await Timer(20 * PERIOD_NS, unit='ns')
    dut.rst_n.value = 1


def report(dut, name, clocks, t0):
    s = time.perf_counter() - t0
    dut._log.info(f'G5 {name}: {clocks} clocks in {s:.2f} s = {clocks / s / 1e6:.3f} M clocks/s')


@cocotb.test()
async def per_packet(dut):
    await setup(dut)
    n, t0 = 2_000_000, time.perf_counter()
    for k in range(n // 4000):
        dut.ui_in.value = k & 3
        await Timer(4000 * PERIOD_NS, unit='ns')
    report(dut, 'per_packet (1 await / 4000 clocks)', n, t0)


@cocotb.test()
async def per_bit(dut):
    await setup(dut)
    n, t0 = 1_000_000, time.perf_counter()
    for k in range(n // 40):
        dut.ui_in.value = k & 3
        await Timer(40 * PERIOD_NS, unit='ns')
    report(dut, 'per_bit (1 await / 40 clocks)', n, t0)


@cocotb.test()
async def per_clock(dut):
    await setup(dut)
    n, t0 = 200_000, time.perf_counter()
    for k in range(n):
        await RisingEdge(dut.clk)
        if k % 40 == 0:
            dut.ui_in.value = (k // 40) & 3
    report(dut, 'per_clock (1 await / clock)', n, t0)
