"""I2C controller through chip pins, using a simulated open-drain target."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, with_timeout

from test import reset, ROOT, oracle, CLOCK_HZ
from i2c_bus import Target
from chameleon import asm, host


@cocotb.test()
async def chip_i2c_controller(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    spi._pin(1, 1)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_controller',
                                             'i2c_controller.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x100, out_right=False,
                         in_right=True, pull_bits=16, autopush=True,
                         push_bits=32, out_base=1, in_base=1)
    # Engine 1 drives uio[1:0]; the resolved bus returns on ui_in[1:0].
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    sent, ack_bits = [0xa0, 0x5a], [0, 1]
    state = {'scl': 1, 'sda': 1, 'active': False, 'count': 0,
             'byte': 0, 'target_low': False, 'starts': 0, 'stops': 0,
             'drive_scl': False, 'stretch_left': 0, 'stretches': 0}
    samples = []

    async def target():
        while not state['stops']:
            await FallingEdge(dut.clk)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            assert not (out & oe & 3), 'open-drain outputs must not drive high'
            drive_scl = bool(oe & 1)
            if (state['active'] and state['drive_scl'] and not drive_scl
                    and not state['stretches']):
                state['stretch_left'] = 64
                state['stretches'] += 1
            scl = int(not (drive_scl or state['stretch_left']))
            if state['stretch_left']:
                state['stretch_left'] -= 1
            state['drive_scl'] = drive_scl
            sda = int(not ((oe & 2) or state['target_low']))
            if state['sda'] and not sda and scl:
                state['active'] = True
                state['starts'] += 1
            if not state['sda'] and sda and scl:
                state['active'] = False
                state['stops'] += 1
            if state['active'] and not state['scl'] and scl:
                state['count'] += 1
            if state['active'] and state['scl'] and not scl:
                if state['count'] == 8:
                    state['target_low'] = not ack_bits[state['byte']]
                elif state['count'] == 9:
                    state['target_low'] = False
                    state['count'] = 0
                    state['byte'] += 1
            spi._pin(0, scl)
            spi._pin(1, sda)
            samples.append(scl | (sda << 1))
            state['scl'], state['sda'] = scl, sda

    listener = cocotb.start_soon(target())
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await spi.write(host.engine_addr(1, host.TX_FIFO), [(~0xa05a) & 0xffff])
    await with_timeout(listener, 1, 'ms')
    await ClockCycles(dut.clk, 120)
    assert state['starts'] == state['stops'] == state['stretches'] == 1
    level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
    assert (level >> 2) & 3 == 1
    assert await spi.read(host.engine_addr(1, host.RX_FIFO)) == [2]
    if oracle is not None:
        packets = oracle.decode('i2c', samples, CLOCK_HZ, {'scl': 0, 'sda': 1})
        data = [packet for _, _, packet in packets]
        assert ['ADDRESS WRITE', sent[0] >> 1] in data
        assert ['DATA WRITE', sent[1]] in data
        assert sum(packet[0] == 'ACK' for packet in data) == 1
        assert sum(packet[0] == 'NACK' for packet in data) == 1


def write_word(byte, start=False, stop=False):
    """i2c_transfer TX word for a written byte (programs/i2c_controller)."""
    return (start << 15) | (((~byte & 0xFF) << 1) << 6) | (stop << 5)


def read_word(ack, start=False, stop=False):
    """i2c_transfer TX word for a read byte, ACK or NACK after it."""
    return (start << 15) | (int(ack) << 6) | (stop << 5)


@cocotb.test()
async def chip_i2c_controller_register_read(dut):
    """i2c_transfer writes a register pointer, then reads three bytes after a
    repeated START, from a bus-model EEPROM that stretches SCL before every
    byte it sends. A NACKed address to a missing target follows."""
    spi = await reset(dut)
    spi._pin(0, 1)
    spi._pin(1, 1)
    program = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_controller',
                                             'i2c_transfer.cham'))[0]
    await spi.write(program.base, program.words)
    cfg = host.cfg_words(program.config(), 0x100, out_right=False,
                         in_right=False, pull_bits=16, autopush=False,
                         out_base=1, in_base=1)
    await spi.write(host.engine_addr(1, host.CFG0), cfg)
    regs = [(7 * i + 3) & 0xFF for i in range(256)]
    target = Target(0x50, regs, stretch=200)
    words = [write_word(0xa0, start=True), write_word(0x40),
             write_word(0xa1, start=True), read_word(True), read_word(True),
             read_word(False, stop=True),
             write_word(0x42, start=True, stop=True)]
    samples = []
    running = [True]

    async def bus():
        drive = (False, False)
        while running[0]:
            await FallingEdge(dut.clk)
            out, oe = int(dut.uio_out.value), int(dut.uio_oe.value)
            assert not (out & oe & 3), 'open-drain lines must never drive high'
            scl = int(not (drive[0] or oe & 1))
            sda = int(not (drive[1] or oe & 2))
            spi._pin(0, scl)
            spi._pin(1, sda)
            samples.append(scl | (sda << 1))
            drive = target.step((scl, sda))

    task = cocotb.start_soon(bus())
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    received, pending = [], list(words)

    async def host_loop():
        nonlocal pending
        while len(received) < len(words):
            status = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
            room, level = 2 - (status & 3), (status >> 2) & 3
            if room and pending:
                chunk, pending = pending[:room], pending[room:]
                await spi.write(host.engine_addr(1, host.TX_FIFO), chunk)
            if level:
                received.extend(await spi.read(host.engine_addr(1, host.RX_FIFO),
                                               level))

    await with_timeout(cocotb.start_soon(host_loop()), 2, 'ms')
    await ClockCycles(dut.clk, 400)
    running[0] = False
    await task
    assert received == [0xa0 << 1, 0x40 << 1, 0xa1 << 1,
                        regs[0x40] << 1, regs[0x41] << 1,
                        (regs[0x42] << 1) | 1, (0x42 << 1) | 1]
    assert target.starts == 3 and target.stops == 2 and target.stretches == 3
    if oracle is not None:
        packets = oracle.decode('i2c', samples, CLOCK_HZ, {'scl': 0, 'sda': 1})
        kinds = [p[0] for _, _, p in packets if p[0] not in ('BITS', 'BIT')]
        assert kinds == ['START', 'ADDRESS WRITE', 'ACK', 'DATA WRITE', 'ACK',
                         'START REPEAT', 'ADDRESS READ', 'ACK',
                         'DATA READ', 'ACK', 'DATA READ', 'ACK',
                         'DATA READ', 'NACK', 'STOP',
                         'START', 'ADDRESS WRITE', 'NACK', 'STOP']
        values = [p[1] for _, _, p in packets
                  if p[0] in ('ADDRESS WRITE', 'ADDRESS READ', 'DATA WRITE',
                              'DATA READ')]
        assert values == [0x50, 0x40, 0x50, regs[0x40], regs[0x41],
                          regs[0x42], 0x21]
