"""I2C target program exercised through the Tiny Tapeout chip pins."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host


@cocotb.test()
async def chip_i2c_target(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    spi._pin(1, 1)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_target',
                                             'i2c_target.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x100, in_base=1, in_right=False)
    # Engine 1 drives uio[1]; the resolved bus returns on ui_in[1:0].
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    controller = {'sda_low': False}
    samples = []

    async def resolve_bus():
        while True:
            await FallingEdge(dut.clk)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            assert not (out & oe & 2), 'SDA must never be driven high'
            assert not (oe & 1), 'target must not drive SCL'
            scl = spi.ui & 1
            sda = int(not (controller['sda_low'] or (oe & 2)))
            spi._pin(1, sda)
            samples.append(scl | (sda << 1))

    resolver = cocotb.start_soon(resolve_bus())
    await ClockCycles(dut.clk, 120)
    observed = []
    for address, data in [(0xa2, 0x33), (0xa0, 0x5a)]:
        controller['sda_low'] = True  # START
        await ClockCycles(dut.clk, 80)
        for byte in (address, data):
            for bit in range(7, -1, -1):
                spi._pin(0, 0)
                controller['sda_low'] = not bool((byte >> bit) & 1)
                await ClockCycles(dut.clk, 80)
                spi._pin(0, 1)
                await ClockCycles(dut.clk, 80)
            spi._pin(0, 0)
            controller['sda_low'] = False
            await ClockCycles(dut.clk, 80)
            spi._pin(0, 1)
            await ClockCycles(dut.clk, 40)
            observed.append(int(not (int(dut.uio_oe.value) & 2)))
            await ClockCycles(dut.clk, 40)
        spi._pin(0, 0)
        controller['sda_low'] = True
        await ClockCycles(dut.clk, 80)
        spi._pin(0, 1)
        await ClockCycles(dut.clk, 80)
        controller['sda_low'] = False  # STOP
        await ClockCycles(dut.clk, 120)

    resolver.cancel()
    assert observed == [1, 1, 0, 0]
    level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
    assert (level >> 2) & 3 == 1
    assert await spi.read(host.engine_addr(1, host.RX_FIFO)) == [0x5a]
    if oracle is not None:
        packets = oracle.decode('i2c', samples, CLOCK_HZ, {'scl': 0, 'sda': 1})
        data = [packet for _, _, packet in packets]
        assert ['ADDRESS WRITE', 0x51] in data
        assert ['ADDRESS WRITE', 0x50] in data
        assert ['DATA WRITE', 0x5a] in data
        assert sum(packet[0] == 'ACK' for packet in data) == 2
        assert sum(packet[0] == 'NACK' for packet in data) == 2
