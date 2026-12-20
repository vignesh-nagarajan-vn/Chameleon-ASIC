"""UART RX through chip pins, SRAM program loading and the SPI host."""

import os

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT
from chameleon import asm, host


@cocotb.test()
async def chip_uart_rx(dut):
    spi = await reset(dut)
    spi._pin(0, 1)  # idle UART line on ui_in[0]
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'uart_rx',
                                             'uart_rx.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x3c0, in_base=0, in_right=True,
                         autopush=True, push_bits=32)
    await spi.write(host.engine_addr(0, host.CFG0), cfg)
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 120)

    # DIV 3.75 slots gives 60 chip clocks per bit (1 Mbaud at 60 MHz).
    # The second burst reproduces the old 1%-fast back-to-back failure.
    for data, bit_period in [([0xa5, 0x5a], 60), ([0, 0], 59.4)]:
        bit_index = 0
        for byte in data:
            for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
                spi._pin(0, bit)
                clocks = round((bit_index + 1) * bit_period) - round(bit_index * bit_period)
                await ClockCycles(dut.clk, clocks)
                bit_index += 1
        await ClockCycles(dut.clk, 120)
        status = (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0]
        assert (status >> 2) & 3 == len(data)
        result = await spi.read(host.engine_addr(0, host.RX_FIFO), len(data))
        assert result == data
