"""Capture and replay in firmware (v1.4 ST and LD) through the chip pins.

Engine 2 captures a 1 Mbaud UART burst on ui_in[0] into program memory,
engine 0 replays it on uo_out[0]. sigrok's uart decoder must read the same
bytes from the original line, from the stored samples and from the replay.
Then one stored word is corrupted and the replay must change."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

BUFFER, WORDS = 0x200, 96
PERIOD = 16      # clocks per sample: one sample every 4 ticks at DIV 1.0
BIT = 60         # 1 Mbaud
HALTED = 2


def load(name, base):
    return asm.assemble_file(os.path.join(ROOT, 'programs', 'capture_replay',
                                          name + '.cham'), base=base)[0]


async def wait_halted(spi, engine):
    for _ in range(400):
        status = (await spi.read(host.engine_addr(engine, host.DEBUG0 + 5)))[0]
        if status & 7 == HALTED:
            return
    raise AssertionError('engine %d did not halt' % engine)


async def replay(dut, spi, idle=0xFF):
    line = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            line.append(int(dut.uo_out.value) & 1)

    recorder = cocotb.start_soon(record())
    await spi.write(host.engine_addr(0, host.TX_FIFO),
                    [((WORDS - 1) << 16) | BUFFER, idle << 24])
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await wait_halted(spi, 0)
    await ClockCycles(dut.clk, 4 * BIT)
    recorder.cancel()
    return line


@cocotb.test()
async def chip_capture_replay(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    cap, rep = load('capture', 0x000), load('replay', 0x020)
    for p in (cap, rep):
        await spi.write(p.base, p.words)
    await spi.write(host.engine_addr(2, host.CFG0),
                    host.cfg_words(cap.config(), 0x100, out_right=False,
                                   in_right=False, in_base=0))
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(rep.config(), 0x100, out_right=False,
                                   out_base=0))
    await spi.write(host.engine_addr(2, host.TX_FIFO),
                    [((WORDS - 1) << 16) | BUFFER])
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 200)

    data = list(b'Chameleon')
    original = []

    async def record_input():
        while True:
            await FallingEdge(dut.clk)
            original.append(spi.ui & 1)

    recorder = cocotb.start_soon(record_input())
    await ClockCycles(dut.clk, 2 * BIT)
    for byte in data:
        for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
            spi._pin(0, bit)
            await ClockCycles(dut.clk, BIT)
    await wait_halted(spi, 2)
    recorder.cancel()

    stored = await spi.read(BUFFER, WORDS)
    samples = [(w >> (24 - 8 * k)) & 1 for w in stored for k in range(4)]
    assert samples[0] == 0, 'capture starts on the start bit (the trigger)'
    line = await replay(dut, spi)
    if oracle is not None:
        assert oracle.uart_bytes(original, CLOCK_HZ, 1e6) == data
        # The stored samples begin at the trigger: add an idle lead to decode.
        assert oracle.uart_bytes([1] * 8 + samples, CLOCK_HZ / PERIOD, 1e6) == data
        assert oracle.uart_bytes(line, CLOCK_HZ, 1e6) == data

    # Each replayed sample lasts exactly PERIOD clocks.
    start = line.index(0, line.index(1))
    replayed = [line[start + PERIOD * k + PERIOD // 2]
                for k in range(len(samples) - 4)]
    assert replayed == samples[:len(replayed)]

    # Negative control: invert word 2 (clocks 128 to 192 after the trigger,
    # the middle of data bit 1 of 'C'). The replay must change, and sigrok
    # must see a different first byte and the same rest.
    await spi.write(BUFFER + 2, [stored[2] ^ 0x01010101])
    bad = await replay(dut, spi)
    start = bad.index(0, bad.index(1))
    assert [bad[start + PERIOD * k + PERIOD // 2] for k in range(len(replayed))] \
        != replayed
    if oracle is not None:
        got = oracle.uart_bytes(bad, CLOCK_HZ, 1e6)
        assert got[0] != data[0] and got[1:] == data[1:], got
