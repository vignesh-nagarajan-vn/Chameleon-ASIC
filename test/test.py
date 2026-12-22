# SPDX-License-Identifier: Apache-2.0
"""Chip tests through the Tiny Tapeout pins only, with the IHP SRAM macro's
behavioural model (test/sram_model). The same tests run on the RTL and, with
GATES=yes, on the hardened gate-level netlist.

A bit-banged SPI host (mode 0, 5 MHz: 6 clocks per SCK half period) talks to
the chip through the Tiny Tapeout pins only, using the frame helpers in
tools/chameleon/host.py and the protocol in docs/host-interface.md. The
uart_tx program is assembled by tools/chameleon/asm.py, loaded into the SRAM
macro over SPI, and its TX pin (uo_out[4], through the temporary pin map in
hw/src/chip.ml) is decoded by the upstream sigrok uart decoder.
"""

import os
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

# The assembler, host helpers and sigrok oracle live in tools/chameleon.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))

from chameleon import asm, host  # noqa: E402

try:
    from chameleon import oracle  # noqa: E402
except ImportError:  # pysigrok not installed
    oracle = None

CLOCK_PS = 16_666  # 60 MHz
CLOCK_HZ = 1e12 / CLOCK_PS
HALF = 6  # clocks per SCK half period: 5 MHz
TX_BIT = 4
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
GATES = os.environ.get('GATES') == 'yes'
UART = os.path.join(ROOT, 'programs', 'uart_tx', 'uart_tx.cham')

CS_N, SCK, MOSI = 7, 6, 5
MISO, IRQ = 7, 6


class Spi:
    def __init__(self, dut):
        self.dut = dut
        self.ui = 1 << CS_N

    def _pin(self, k, v):
        self.ui = (self.ui | (1 << k)) if v else (self.ui & ~(1 << k))
        self.dut.ui_in.value = self.ui

    async def xfer(self, out):
        """One frame: CS_N low for all of [out]; returns the MISO bytes."""
        dut = self.dut
        self._pin(CS_N, 0)
        await ClockCycles(dut.clk, HALF)
        got = []
        for byte in out:
            b = 0
            for k in range(8):
                self._pin(MOSI, (byte >> (7 - k)) & 1)
                await ClockCycles(dut.clk, HALF)
                self._pin(SCK, 1)
                b = (b << 1) | ((int(dut.uo_out.value) >> MISO) & 1)
                await ClockCycles(dut.clk, HALF)
                self._pin(SCK, 0)
            got.append(b)
        await ClockCycles(dut.clk, HALF)
        self._pin(CS_N, 1)
        await ClockCycles(dut.clk, 2 * HALF)
        return got

    async def write(self, addr, words):
        await self.xfer(host.write_frame(addr, words))

    async def read(self, addr, count=1):
        return host.parse_read(await self.xfer(host.read_frame(addr, count)), count)


async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, CLOCK_PS, unit='ps').start())
    dut.ena.value = 1
    dut.ui_in.value = 1 << CS_N
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 10)
    return Spi(dut)


@cocotb.test()
async def chip_id_and_program_memory(dut):
    """ID reads back, and the SRAM macro holds what the host writes."""
    spi = await reset(dut)
    assert await spi.read(host.global_addr(host.G_ID)) == [host.ID]
    words = [0x0123_4567, 0x89AB_CDEF, 0xFFFF_FFFF, 0, 0x5555_AAAA]
    await spi.write(0x3F0, words)
    assert await spi.read(0x3F0, len(words)) == words
    status = (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0]
    assert status == 0, hex(status)


async def run_uart(dut, spi, baud, data):
    prog = asm.assemble_file(UART)[0]
    div = round(CLOCK_HZ / (4 * 2 * baud) * 256)
    e = 0
    await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_STOP])
    await spi.write(prog.base, prog.words)
    assert await spi.read(prog.base, len(prog.words)) == prog.words
    cfg = host.cfg_words(prog.config(), div, pull_bits=8, side_base=TX_BIT, out_base=TX_BIT)
    await spi.write(host.engine_addr(e, host.CFG0), cfg)
    assert await spi.read(host.engine_addr(e, host.CFG0), 4) == cfg

    line = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            line.append((int(dut.uo_out.value) >> TX_BIT) & 1)

    await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 64)
    recorder = cocotb.start_soon(record())
    pending = list(data)
    while pending:
        status = (await spi.read(host.engine_addr(e, host.FIFO_STATUS)))[0]
        room = 2 - (status & 3)
        if room:
            chunk, pending = pending[:room], pending[room:]
            await spi.write(host.engine_addr(e, host.TX_FIFO), chunk)
    # Drain: wait for an empty TX FIFO, then for the last frame.
    while (await spi.read(host.engine_addr(e, host.FIFO_STATUS)))[0] & 3:
        pass
    bit_clocks = CLOCK_HZ / baud
    await ClockCycles(dut.clk, int(12 * bit_clocks))
    recorder.cancel()
    hs = (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0]
    assert hs == 0, 'HOST_STATUS %#x' % hs
    return line


@cocotb.test(skip=oracle is None)
async def chip_uart_tx_sigrok(dut, runs=None):
    """uart_tx loaded over SPI into the SRAM macro: sigrok decodes the bytes
    pushed into the TX FIFO at 1 Mbaud and 115200 baud."""
    spi = await reset(dut)
    todo = runs or [(1_000_000, [0x55, 0x00, 0xFF, 0xA3, 0x3C])]
    if not GATES and runs is None:  # 115200 baud is slow at gate level; the RTL run covers it
        todo.append((115_200, [0x48, 0x69, 0x0A]))
    for baud, data in todo:
        line = await run_uart(dut, spi, baud, data)
        got = oracle.uart_bytes(line, CLOCK_HZ, baud)
        assert got == data, '%d baud: sigrok decoded %s' % (baud, [hex(b) for b in got])
        dut._log.info('%d baud: sigrok decoded %s', baud, [hex(b) for b in got])


@cocotb.test()
async def chip_debug_and_flags(dut):
    """DEBUG reads, host flag writes and the IRQ pin through the chip pins."""
    spi = await reset(dut)
    prog = asm.assemble_one('.program irq\n    evt irq 3\n    halt\n', base=0x100)
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(2, host.CFG0), [prog.base])
    await spi.write(host.global_addr(host.G_IRQ_MASK), [1 << 2])
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 32)
    status = (await spi.read(host.engine_addr(2, host.DEBUG0 + 5)))[0]
    assert status & 7 == 2, 'engine 2 should be HALTED, STATUS %#x' % status
    assert (await spi.read(host.global_addr(host.G_IRQ_STATUS)))[0] == 1 << 2
    assert (int(dut.uo_out.value) >> IRQ) & 1 == 1
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_STICKY_CLEAR])
    await ClockCycles(dut.clk, 4)
    assert (int(dut.uo_out.value) >> IRQ) & 1 == 0
    await spi.write(host.global_addr(host.G_FLAGS_SET), [0xA5])
    await spi.write(host.global_addr(host.G_FLAGS_CLR), [0x05])
    assert (await spi.read(host.global_addr(host.G_FLAGS)))[0] == 0xA0
