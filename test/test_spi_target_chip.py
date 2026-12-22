"""SPI target program exercised through the Tiny Tapeout chip pins."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host


@cocotb.test()
async def chip_spi_target(dut, half=80):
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
            await ClockCycles(dut.clk, half)
            # A mode 0 controller samples MISO at the rising edge.
            assert int(dut.uio_oe.value) & 4
            result = (result << 1) | ((int(dut.uio_out.value) >> 2) & 1)
            spi._pin(0, 1)
            await ClockCycles(dut.clk, half)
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


@cocotb.test()
async def chip_spi_target_multi_byte(dut):
    """Selections of several bytes. The host refills one reply per received
    byte while the controller keeps clocking, and an empty TX FIFO sends
    0xFF. sigrok's spi decoder checks every byte pair and the selections."""
    spi = await reset(dut)
    spi._pin(3, 1)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'spi_target',
                                             'spi_target.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x100, out_right=False,
                         in_right=False, pull_bits=8, autopush=True,
                         push_bits=8, out_base=2, in_base=1)
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    selections = [[0x9f, 0x01, 0x02, 0x03, 0x04], [0x05, 0x06]]
    replies = [0xc2, 0x20, 0x17, 0x5a, 0xa5]       # the 7th byte gets 0xFF
    expected = replies + [0xff, 0xff]
    await spi.write(host.engine_addr(1, host.TX_FIFO), replies[:2])
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    samples = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            miso = (int(dut.uio_out.value) >> 2) & 1
            samples.append((spi.ui & 3) | (miso << 2) | (spi.ui & 8))

    half = 200
    decoded = []

    async def controller():
        for sel in selections:
            spi._pin(3, 0)
            await ClockCycles(dut.clk, 80)
            for byte in sel:
                value = 0
                for bit in range(7, -1, -1):
                    spi._pin(1, (byte >> bit) & 1)
                    spi._pin(0, 0)
                    await ClockCycles(dut.clk, half)
                    spi._pin(0, 1)
                    value = (value << 1) | ((int(dut.uio_out.value) >> 2) & 1)
                    await ClockCycles(dut.clk, half)
                decoded.append(value)
            spi._pin(0, 0)
            await ClockCycles(dut.clk, half)
            spi._pin(3, 1)
            await ClockCycles(dut.clk, 400)

    recorder = cocotb.start_soon(record())
    await ClockCycles(dut.clk, 120)
    bus = cocotb.start_soon(controller())
    received, to_send = [], replies[2:]
    total = sum(len(s) for s in selections)
    while len(received) < total:
        status = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
        level = (status >> 2) & 3
        if level:
            got = await spi.read(host.engine_addr(1, host.RX_FIFO), level)
            received += got
            chunk, to_send = to_send[:len(got)], to_send[len(got):]
            if chunk:
                await spi.write(host.engine_addr(1, host.TX_FIFO), chunk)
    await bus
    recorder.cancel()
    assert received == sum(selections, [])
    assert decoded == expected, [hex(b) for b in decoded]
    assert not (int(dut.uio_oe.value) & 4), 'MISO released after deselection'
    if oracle is not None:
        packets = oracle.decode('spi', samples, CLOCK_HZ,
                                {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3})
        data = [p for _, _, p in packets if p[0] == 'DATA']
        assert [p[1] for p in data] == sum(selections, [])
        assert [p[2] for p in data] == expected
        transfers = [p for _, _, p in packets if p[0] == 'TRANSFER']
        assert len(transfers) == len(selections)
