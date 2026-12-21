"""Sniffing and man in the middle with no capture hardware (written after the
RTL freeze). Device A sends UART on ui_in[0]; device B listens on uo_out[2].

1. Passthrough and sniff: the crossbar forwards ui_in[0] to uo_out[2] while
   engine 0 decodes the same line, so the host sees the traffic and device B
   gets it unchanged.
2. Man in the middle: the host reroutes uo_out[2] to engine 2's UART
   transmitter and forwards each sniffed byte, changing one field on the
   way. Device B gets the altered message.
"""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

BIT = 60  # clocks per bit: 1 Mbaud


def load(folder, name, base):
    return asm.assemble_file(os.path.join(ROOT, 'programs', folder, name + '.cham'),
                             base=base)[0]


async def device_a(spi, dut, data):
    for byte in data:
        for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
            spi._pin(0, bit)
            await ClockCycles(dut.clk, BIT)
        await ClockCycles(dut.clk, 2 * BIT)


@cocotb.test()
async def chip_sniff_and_mitm(dut):
    spi = await reset(dut)
    spi._pin(0, 1)
    rx = load('uart_rx', 'uart_rx', 0x00)
    tx = load('uart_tx', 'uart_tx', 0x40)
    for p in (rx, tx):
        await spi.write(p.base, p.words)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(rx.config(), 0x3c0, in_base=0, in_right=True,
                                   autopush=True, push_bits=32))
    await spi.write(host.engine_addr(2, host.CFG0),
                    host.cfg_words(tx.config(), round(CLOCK_HZ / (8 * 1e6) * 256),
                                   pull_bits=8))
    await spi.write(host.xbar_out_addr(2), [host.route(host.src_pass(host.in_pin_ui(0)))])
    for e in (0, 2):
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])

    line_b = []

    async def device_b():
        while True:
            await FallingEdge(dut.clk)
            line_b.append((int(dut.uo_out.value) >> 2) & 1)

    probing = cocotb.start_soon(device_b())
    await ClockCycles(dut.clk, 200)

    # 1. Passthrough and passive sniff.
    first = list(b'temp=21')
    sniffed = []
    for byte in first:  # the RX FIFO holds 2 words, so drain as bytes arrive
        await device_a(spi, dut, [byte])
        sniffed += await spi.read(host.engine_addr(0, host.RX_FIFO), 1)
    assert sniffed == first, bytes(sniffed)
    split = len(line_b)

    # 2. Man in the middle: reroute device B's line to engine 2 and alter.
    await spi.write(host.xbar_out_addr(2), [host.route(host.src_engine(2, 0))])
    second = list(b'temp=21')
    forwarded = []
    for byte in second:
        await device_a(spi, dut, [byte])
        got, = await spi.read(host.engine_addr(0, host.RX_FIFO), 1)
        out = ord('9') if got == ord('2') else got   # change one field
        forwarded.append(out)
        await spi.write(host.engine_addr(2, host.TX_FIFO), [out])
    await ClockCycles(dut.clk, 20 * BIT)
    probing.cancel()

    assert bytes(forwarded) == b'temp=91'
    if oracle is not None:
        assert bytes(oracle.uart_bytes(line_b[:split], CLOCK_HZ, 1e6)) == b'temp=21'
        assert bytes(oracle.uart_bytes(line_b[split:], CLOCK_HZ, 1e6)) == b'temp=91'
