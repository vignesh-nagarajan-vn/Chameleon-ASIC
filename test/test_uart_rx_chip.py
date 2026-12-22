"""UART RX through chip pins, SRAM program loading and the SPI host."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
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


def frame(byte, stop=1):
    return [0] + [(byte >> i) & 1 for i in range(8)] + [stop]


@cocotb.test()
async def chip_uart_rx_framing_error(dut, bit_clocks=60):
    """A low stop bit sets bit 8 of the RX word; a break gives one such word.
    The sigrok uart decoder, which shares no code with the program, must
    flag the same frames as invalid."""
    spi = await reset(dut)
    spi._pin(0, 1)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'uart_rx',
                                             'uart_rx.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), bit_clocks * 16,  # 4 ticks a bit
                         in_base=0, in_right=True,
                         autopush=True, push_bits=32)
    await spi.write(host.engine_addr(0, host.CFG0), cfg)
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 120)

    line = []
    received = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            line.append(spi.ui & 1)

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 2 * 60)   # idle line before the first frame
    bursts = [frame(0xa5) + frame(0x3c, stop=0) + [1],
              frame(0x5a) + [0] * 25 + [1, 1],     # a break of 25 bit times
              frame(0x7e)]
    for bits in bursts:
        for bit in bits + [1] * 2:
            spi._pin(0, bit)
            await ClockCycles(dut.clk, bit_clocks)
        status = (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0]
        level = (status >> 2) & 3
        received += await spi.read(host.engine_addr(0, host.RX_FIFO), level)
    recorder.cancel()
    assert received == [0xa5, 0x13c, 0x5a, 0x100, 0x7e], [hex(w) for w in received]
    if oracle is not None:
        opt = {'baudrate': CLOCK_HZ / bit_clocks, 'data_bits': 8,
               'parity': 'none', 'stop_bits': 1.0, 'bit_order': 'lsb-first'}
        frames = [d[2] for _, _, d in oracle.decode('uart', line, CLOCK_HZ,
                                                    {'rx': 0}, opt)
                  if d[0] == 'FRAME']
        assert [(value, valid) for value, valid in frames] == [
            (0xa5, True), (0x3c, False), (0x5a, True), (0x00, False),
            (0x7e, True)], frames
        # The chip and the decoder agree frame by frame.
        assert [w & 0xff for w in received] == [v for v, _ in frames]
        assert [bool(w & 0x100) for w in received] == [not ok for _, ok in frames]
