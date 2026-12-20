"""SPI controller program exercised through the Tiny Tapeout chip pins."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, with_timeout

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host


@cocotb.test()
async def chip_spi_controller(dut):
    spi = await reset(dut)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'spi_controller',
                                             'spi_controller.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x400, out_right=False,
                         in_right=False, pull_bits=8, autopush=True,
                         push_bits=8, side_base=0, out_base=1, in_base=2)
    # Engine 1 drives uio[7:0]; ui_in[2] is its input pin 2.
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    outgoing, incoming = [0xa5, 0x3c], [0x5a, 0xc3]
    transactions, samples = [], []

    async def target():
        cs_prev, clk_prev, transaction = 1, 0, -1
        bits = []
        while len(transactions) < len(outgoing):
            await FallingEdge(dut.clk)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            cs = (out >> 3) & 1 if oe & 8 else 1
            clk, mosi = out & 1, (out >> 1) & 1
            if cs_prev and not cs:
                transaction += 1
                bits = []
                spi._pin(2, (incoming[transaction] >> 7) & 1)
            if not cs and not clk_prev and clk:
                assert oe & 0x0b == 0x0b
                bits.append(mosi)
            if not cs and clk_prev and not clk and len(bits) < 8:
                spi._pin(2, (incoming[transaction] >> (7 - len(bits))) & 1)
            if not cs_prev and cs:
                assert len(bits) == 8
                transactions.append(sum(bit << (7 - i) for i, bit in enumerate(bits)))
            samples.append(clk | (mosi << 1) | (((spi.ui >> 2) & 1) << 2) | (cs << 3))
            cs_prev, clk_prev = cs, clk

    listener = cocotb.start_soon(target())
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await spi.write(host.engine_addr(1, host.TX_FIFO), outgoing)
    await with_timeout(listener, 1, 'ms')
    await ClockCycles(dut.clk, 32)
    level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
    assert (level >> 2) & 3 == len(incoming)
    assert await spi.read(host.engine_addr(1, host.RX_FIFO), len(incoming)) == incoming
    assert transactions == outgoing
    if oracle is not None:
        packets = oracle.decode('spi', samples, CLOCK_HZ,
                                {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3})
        data = [packet for _, _, packet in packets if packet[0] == 'DATA']
        assert [packet[1] for packet in data] == outgoing
        assert [packet[2] for packet in data] == incoming


@cocotb.test()
async def chip_spi_stream(dut):
    spi = await reset(dut)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'spi_controller',
                                             'spi_stream.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x400, out_right=False,
                         in_right=False, pull_bits=32, autopush=True,
                         push_bits=8, side_base=0, out_base=1, in_base=2)
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    outgoing, incoming = [0x9f, 0x00], [0x00, 0xab]
    bits, selections, samples = [], [], []

    async def target():
        cs_prev, clk_prev, miso = 1, 0, 0
        while not selections or selections[-1] != 'stop':
            await FallingEdge(dut.clk)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            cs = (out >> 3) & 1 if oe & 8 else 1
            clk, mosi = out & 1, (out >> 1) & 1
            if cs_prev and not cs:
                selections.append('start')
                miso = (incoming[0] >> 7) & 1
            if not cs and not clk_prev and clk:
                bits.append(mosi)
            if not cs and clk_prev and not clk and len(bits) < 8 * len(incoming):
                byte, bit = divmod(len(bits), 8)
                miso = (incoming[byte] >> (7 - bit)) & 1
            if not cs_prev and cs:
                selections.append('stop')
            spi._pin(2, miso)
            samples.append(clk | (mosi << 1) | (miso << 2) | (cs << 3))
            cs_prev, clk_prev = cs, clk

    listener = cocotb.start_soon(target())
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await spi.write(host.engine_addr(1, host.TX_FIFO),
                    [1 << 16] + [byte << 24 for byte in outgoing])
    await with_timeout(listener, 1, 'ms')
    await ClockCycles(dut.clk, 32)
    assert selections == ['start', 'stop']
    assert len(bits) == 16
    sent = [sum(bits[8 * i + j] << (7 - j) for j in range(8)) for i in range(2)]
    assert sent == outgoing
    level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
    assert (level >> 2) & 3 == len(incoming)
    assert await spi.read(host.engine_addr(1, host.RX_FIFO), len(incoming)) == incoming
    if oracle is not None:
        packets = oracle.decode('spi', samples, CLOCK_HZ,
                                {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3})
        data = [packet for _, _, packet in packets if packet[0] == 'DATA']
        assert [packet[1] for packet in data] == outgoing
        assert [packet[2] for packet in data] == incoming
