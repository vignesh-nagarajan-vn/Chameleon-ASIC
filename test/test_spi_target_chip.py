"""SPI target program exercised through the Tiny Tapeout chip pins."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host


@cocotb.test()
async def chip_spi_target(dut):
    spi = await reset(dut)
    spi._pin(3, 1)  # CS_N idle
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'spi_target',
                                             'spi_target.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x100, out_right=False,
                         in_right=False, pull_bits=8, autopush=True,
                         push_bits=8, out_base=2, in_base=1)
    # Engine 1 output 2 is uio[2]; engine input pins 0, 1, 3 are ui_in[0,1,3].
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    sent, replies = [0x96, 0x35], [0x69, 0xca]
    await spi.write(host.engine_addr(1, host.TX_FIFO), replies)
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    samples = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            miso = (int(dut.uio_out.value) >> 2) & 1
            samples.append((spi.ui & 3) | (miso << 2) | (spi.ui & 8))

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 120)
    assert not (int(dut.uio_oe.value) & 4)

    decoded = []
    for byte in sent:
        spi._pin(3, 0)
        await ClockCycles(dut.clk, 80)
        result = 0
        for bit in range(7, -1, -1):
            spi._pin(1, (byte >> bit) & 1)
            spi._pin(0, 0)
            await ClockCycles(dut.clk, 80)
            spi._pin(0, 1)
            await ClockCycles(dut.clk, 40)
            assert int(dut.uio_oe.value) & 4
            result = (result << 1) | ((int(dut.uio_out.value) >> 2) & 1)
            await ClockCycles(dut.clk, 40)
        spi._pin(0, 0)
        await ClockCycles(dut.clk, 80)
        spi._pin(3, 1)
        await ClockCycles(dut.clk, 80)
        assert not (int(dut.uio_oe.value) & 4)
        decoded.append(result)

    recorder.cancel()
    level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
    assert (level >> 2) & 3 == len(sent)
    assert await spi.read(host.engine_addr(1, host.RX_FIFO), len(sent)) == sent
    assert decoded == replies
    if oracle is not None:
        packets = oracle.decode('spi', samples, CLOCK_HZ,
                                {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3})
        data = [packet for _, _, packet in packets if packet[0] == 'DATA']
        assert [packet[1] for packet in data] == sent
        assert [packet[2] for packet in data] == replies
