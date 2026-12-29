"""I2C target program exercised through the Tiny Tapeout chip pins."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, with_timeout

from test import reset, ROOT, oracle, CLOCK_HZ
from i2c_bus import Controller
from chameleon import asm, host


@cocotb.test()
async def chip_i2c_target(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    spi._pin(1, 1)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_target',
                                             'i2c_target.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x100, in_base=1, in_right=False,
                         out_base=1, out_right=False, pull_bits=8)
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
    # Bit 8 marks the first byte after the address.
    assert await spi.read(host.engine_addr(1, host.RX_FIFO)) == [0x15a]
    if oracle is not None:
        packets = oracle.decode('i2c', samples, CLOCK_HZ, {'scl': 0, 'sda': 1})
        data = [packet for _, _, packet in packets]
        assert ['ADDRESS WRITE', 0x51] in data
        assert ['ADDRESS WRITE', 0x50] in data
        assert ['DATA WRITE', 0x5a] in data
        assert sum(packet[0] == 'ACK' for packet in data) == 2
        assert sum(packet[0] == 'NACK' for packet in data) == 2


@cocotb.test()
async def chip_i2c_target_register_read(dut):
    await register_read(dut, half=80)


@cocotb.test()
async def chip_i2c_target_slow_data_line(dut):
    """The same at 100 kHz, on a bus where SDA takes 1 us to rise and SCL does not. When the
    target lets SCL go after it held it, the first bit has to be on SDA already. It was not:
    an FPGA board with a weak pull-up on SDA showed it (fpga/acorn)."""
    await register_read(dut, half=300, rise=60)


async def register_read(dut, half, rise=0):
    """Write a register pointer, then a repeated START and a three-byte read.
    The target asks the host for bytes with RX word 0x200 and holds SCL low
    until they arrive. The controller is a bus model from the I2C spec."""
    spi = await reset(dut)
    spi._pin(0, 1)
    spi._pin(1, 1)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_target',
                                             'i2c_target.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x100, in_base=1, in_right=False,
                         out_base=1, out_right=False, pull_bits=8)
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    ops = [('start',), ('write', 0xa0), ('write', 0x20),
           ('start',), ('write', 0xa1), ('read', True), ('read', True),
           ('read', False), ('stop',),
           ('start',), ('write', 0xa6), ('write', 0x00), ('stop',)]
    ctrl = Controller(ops, half=half)
    samples = []
    held = [0]

    async def bus():
        drive = (False, False)
        free = rise + 1                 # for how many clocks nobody has pulled SDA low
        while not ctrl.done:
            await FallingEdge(dut.clk)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            assert not (out & oe & 3), 'open-drain lines must never drive high'
            held[0] += oe & 1
            scl = int(not (drive[0] or oe & 1))
            free = 0 if drive[1] or oe & 2 else free + 1
            sda = int(free > rise if rise else free > 0)
            spi._pin(0, scl)
            spi._pin(1, sda)
            samples.append(scl | (sda << 1))
            drive = ctrl.step((scl, sda))

    await ClockCycles(dut.clk, 120)
    task = cocotb.start_soon(bus())
    received, reads = [], [0x9c, 0x3e, 0x71]

    async def host_loop():
        # Drain RX; after the read marker, keep the TX FIFO topped up.
        to_send = []
        while not ctrl.done:
            status = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
            level = (status >> 2) & 3
            if level:
                got = await spi.read(host.engine_addr(1, host.RX_FIFO), level)
                received.extend(got)
                if 0x200 in got:
                    to_send += reads
            room = 2 - (status & 3)
            if room and to_send:
                chunk, to_send[:] = to_send[:room], to_send[room:]
                await spi.write(host.engine_addr(1, host.TX_FIFO), chunk)

    await with_timeout(cocotb.start_soon(host_loop()), 5, 'ms')
    await task
    assert received == [0x120, 0x200]
    assert ctrl.log == [('write', 0xa0, True), ('write', 0x20, True),
                        ('write', 0xa1, True), ('read', 0x9c), ('read', 0x3e),
                        ('read', 0x71), ('write', 0xa6, False),
                        ('write', 0x00, False)]
    assert held[0] > 0, 'the target stretched SCL while waiting for the host'
    assert not (int(dut.uio_oe.value) & 3), 'both lines released at the end'
    if oracle is not None:
        packets = oracle.decode('i2c', samples, CLOCK_HZ, {'scl': 0, 'sda': 1})
        kinds = [p[0] for _, _, p in packets if p[0] not in ('BITS', 'BIT')]
        assert kinds == ['START', 'ADDRESS WRITE', 'ACK', 'DATA WRITE', 'ACK',
                         'START REPEAT', 'ADDRESS READ', 'ACK',
                         'DATA READ', 'ACK', 'DATA READ', 'ACK',
                         'DATA READ', 'NACK', 'STOP',
                         'START', 'ADDRESS WRITE', 'NACK', 'DATA WRITE',
                         'NACK', 'STOP']
        values = [p[1] for _, _, p in packets
                  if p[0] in ('ADDRESS WRITE', 'ADDRESS READ', 'DATA WRITE',
                              'DATA READ')]
        assert values == [0x50, 0x20, 0x50, 0x9c, 0x3e, 0x71, 0x53, 0x00]


@cocotb.test()
async def chip_i2c_target_read_without_nack(dut, half=80):
    """Some controllers acknowledge the last byte of a read too, and then send STOP
    or a repeated START. The target has the next byte ready by then (0xff here,
    so SDA is free). One of them sends STOP in the clock of the acknowledge. The target
    must let go and take the next transfer. Real ones that do
    it are in docs/recordings.md."""
    spi = await reset(dut)
    spi._pin(0, 1)
    spi._pin(1, 1)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_target',
                                             'i2c_target.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x100, in_base=1, in_right=False,
                         out_base=1, out_right=False, pull_bits=8)
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    ops = [('start',), ('write', 0xa1), ('read', True), ('read', True), ('stop',),
           ('start',), ('write', 0xa1), ('read', True),
           ('start',), ('write', 0xa1), ('read', 'stop'),
           ('start',), ('write', 0xa0), ('write', 0x42), ('stop',)]
    replies = [[0x1e, 0x80, 0xff], [0x35, 0xff], [0x80]]
    ctrl = Controller(ops, half=half)

    async def bus():
        drive = (False, False)
        while not ctrl.done:
            await FallingEdge(dut.clk)
            oe = int(dut.uio_oe.value)
            spi._pin(0, int(not (drive[0] or oe & 1)))
            spi._pin(1, int(not (drive[1] or oe & 2)))
            drive = ctrl.step((spi.ui & 1, spi.ui >> 1 & 1))

    await ClockCycles(dut.clk, 120)
    task = cocotb.start_soon(bus())
    received, to_send, polls = [], [], 0
    while not (ctrl.done and len(received) == 4):
        status = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
        if status >> 2 & 3:
            received += await spi.read(host.engine_addr(1, host.RX_FIFO))
            if received[-1] == 0x200:
                to_send += replies.pop(0)
        if to_send and status & 3 < 2:
            await spi.write(host.engine_addr(1, host.TX_FIFO), [to_send.pop(0)])
        polls += 1
        assert polls < 200, (received, ctrl.log)
    await task
    assert received == [0x200, 0x200, 0x200, 0x142]
    assert ctrl.log == [('write', 0xa1, True), ('read', 0x1e), ('read', 0x80),
                        ('write', 0xa1, True), ('read', 0x35),
                        ('write', 0xa1, True), ('read', 0x80),
                        ('write', 0xa0, True), ('write', 0x42, True)]
    assert not (int(dut.uio_oe.value) & 3), 'both lines released at the end'
