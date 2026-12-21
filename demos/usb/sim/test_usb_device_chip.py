"""The v1.4 keyboard on a shared low-speed pair. Only key reports use SPI after boot."""

import cocotb
from cocotb.triggers import ClockCycles

from test import reset
from pins import BIT, PinBus, SharedPair
from sim import chip_checks, usb_init


async def run(dut, check):
    spi = await reset(dut)
    pair = SharedPair(dut)
    bus = PinBus(dut, pair)
    await usb_init.load(spi)
    await ClockCycles(dut.clk, 8 * BIT)
    try:
        await check(bus, spi)
    finally:
        for t, who, what in bus.trace[-20:]:
            dut._log.info('%10d ns %-6s %s', t, who, what)
    assert pair.conflicts == 0
    # The host releases the pair one bit after the SE0-to-J edge.
    worst = max(pair.turnarounds) / BIT + 1
    dut._log.info('%d replies, worst turnaround %.2f bits', len(pair.turnarounds), worst)
    assert worst <= 6.5, worst


@cocotb.test()
async def chip_enumerates_as_keyboard(dut):
    await run(dut, chip_checks.enumerate_keyboard)


@cocotb.test()
async def chip_refuses_bad_crc_and_repeats_a_lost_reply(dut):
    await run(dut, chip_checks.crc_and_retry)


@cocotb.test()
async def chip_naks_and_stalls(dut):
    await run(dut, chip_checks.addressing)
