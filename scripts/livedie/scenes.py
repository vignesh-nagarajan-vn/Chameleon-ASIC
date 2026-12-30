"""The scenes of the picture of the chip at work that have no recording yet (playground/recordings has the
sealed protocols). Chip tests like those of test/: they drive the pins of the RTL, and a scene that does not
pass gives no recording. record.py runs them in a copy of test/ and writes every pin of every clock."""
import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import CLOCK_HZ, ROOT, UART, oracle, reset
from chameleon import asm, host, wirebreak

TEXT = [ord('H'), ord('i')]


@cocotb.test()
async def scene_uart(dut):
    """uart_tx sends "Hi" at 1 Mbaud. The letters are in the FIFO before the program starts."""
    spi = await reset(dut)
    prog = asm.assemble_file(UART)[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), round(CLOCK_HZ / 8e6 * 256), pull_bits=8, side_base=4, out_base=4))
    await spi.write(host.engine_addr(0, host.TX_FIFO), TEXT)
    line = []

    async def listen():
        while True:
            await FallingEdge(dut.clk)
            line.append(int(dut.uo_out.value) >> 4 & 1)
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    cocotb.start_soon(listen())
    await ClockCycles(dut.clk, 1700)
    assert oracle.uart_bytes(line, CLOCK_HZ, 1_000_000) == TEXT


@cocotb.test()
async def scene_usb(dut):
    """usb_ls_tx sends a DATA0 packet with "Hi" at 1.5 Mbit/s: engine 1 with lane 0."""
    import test_usb_chip as usb
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_ls', 'usb_ls_tx.cham'))[0]
    await spi.write(prog.base, prog.words)
    for reg, value in [(host.L_DIV, 40 * 256), (host.L_CRC_POLY, 0x8005_0000), (host.L_CRC_INIT, 0xFFFF_0000),
                       (host.L_CRC_XOROUT, 0xFFFF_0000), (host.L_CTRL, 0x610)]:
        await spi.write(host.lane_addr(0, reg), [value])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0)), host.route(host.src_lane(0, n=True))])
    await spi.write(host.engine_addr(1, host.CFG0), host.cfg_words(prog.config(), 0x100, autopull=True, pull_bits=32))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    samples = []

    async def listen():
        while True:
            await FallingEdge(dut.clk)
            uo = int(dut.uo_out.value)
            samples.append(uo >> 1 & 1 | (uo & 1) << 1)
    cocotb.start_soon(listen())
    await ClockCycles(dut.clk, 400)
    await spi.write(host.engine_addr(1, host.TX_FIFO), usb.packet_words(usb.PID_DATA0, TEXT))
    await ClockCycles(dut.clk, 2800)
    out = oracle.decode('usb_signalling', samples, CLOCK_HZ, {'dp': 0, 'dm': 1}, {'signalling': 'low-speed'})
    bits = [int(d[1]) for _, _, d in out if d[0] == 'BIT']
    crc = usb.crc16_usb(TEXT)
    assert usb.bits_to_bytes(bits) == [0x80, usb.PID_DATA0, *TEXT, crc & 255, crc >> 8], bits


@cocotb.test()
async def scene_break(dut):
    """A sensor answers 21. i2c_break holds the clock on that byte, the host reads it, and lets the wire go."""
    import test_i2c_break_chip as i2c
    i2c.E = 3                                              # each scene has its own engine
    b = await i2c.bench(dut)
    b.target.regs[0:2] = [21, 0x40]
    await b.arm(*wirebreak.breakpoint(b.program, 0, i2c.DEV, 0, True))

    async def look(b):
        assert await b.peek('byte') == 21
        seen = len(b.up)
        await ClockCycles(dut.clk, 6000)
        assert not any(s & 1 for s in b.up[seen:] + b.down[seen:]), 'the clock line is held'
    log, stops = await b.run(i2c.read(0, 1), look, half=60)
    assert stops == 1
    assert [v[1] for v in log if v[0] == 'read'] == [21]
    assert ('DATA READ', 21) in b.decoded(b.up)


@cocotb.test()
async def scene_pd(dut):
    """usb_pd offers 5 V at 3 A and 20 V at 5 A on the CC line of a charger, at four times the real rate as in the
    chip test: engine 2, lane 0 for the line, lane 1 for the checksum."""
    import test_usb_power_delivery_chip as pd
    first = host.engine_addr
    host.engine_addr = lambda e, reg: first(2, reg)
    port = pd.Port(dut)
    await port.start()
    offer = pd.header(pd.SOURCE_CAP, 1, 2, source=1, dfp=1)
    objects = [100 << 10 | 300, 400 << 10 | 500]          # in steps of 50 mV and 10 mA
    await port.queue(0, pd.SOP, offer, objects)
    await ClockCycles(dut.clk, 13_500)
    packets = port.check_line(1)
    assert packets[0]['crc'] and (packets[0]['header'], packets[0]['objects']) == (offer, objects)
    assert pd.sigrok(port.line, 4) == pd.expected(offer, objects)


@cocotb.test()
async def scene_registers(dut):
    """Not a picture: the host writes two random values to every setting. So blocks.py can tell by its values which
    flip-flop holds which setting, where the netlist has no name for it."""
    spi, draw = await reset(dut), random.Random(1)
    places = [(host.XBAR, 24), (host.lane_addr(0, 0), host.LANE_REGS), (host.lane_addr(1, 0), host.LANE_REGS)]
    places += [(host.engine_addr(e, host.CFG0), 4) for e in range(4)] + [(host.global_addr(host.G_IRQ_MASK), 1)]
    for _ in range(2):
        for address, count in places:
            await spi.write(address, [draw.getrandbits(32) for _ in range(count)])
    await ClockCycles(dut.clk, 20)
