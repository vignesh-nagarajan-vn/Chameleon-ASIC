"""USB low-speed transmit through the chip pins, in firmware on lane 0.

uo_out[0] is D- (lane 0 line_p) and uo_out[1] is D+ (line_n), so the idle
line is J. sigrok's usb_signalling decoder recovers the bits; the CRC16 is
checked against crc16_usb below, which does not share code with the lane."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

BIT_CLOCKS = 40  # 1.5 Mbit/s at 60 MHz
PID_DATA0 = 0xC3


def crc16_usb(data):
    """CRC-16/USB: reflected poly 0xA001, init 0xFFFF, final XOR 0xFFFF."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc ^ 0xFFFF


def packet_words(pid, data):
    words = [0x80 | pid << 8 | (len(data) - 1) << 16]
    padded = list(data) + [0] * (-len(data) % 4)
    for k in range(0, len(padded), 4):
        words.append(sum(b << (8 * i) for i, b in enumerate(padded[k:k + 4])))
    return words


def bits_to_bytes(bits):
    return [sum(b << i for i, b in enumerate(bits[k:k + 8]))
            for k in range(0, len(bits) - 7, 8)]


@cocotb.test()
async def chip_usb_ls_data0(dut):
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_ls', 'usb_ls_tx.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.lane_addr(0, host.L_DIV), [BIT_CLOCKS * 256])
    await spi.write(host.lane_addr(0, host.L_CRC_POLY), [0x8005_0000])
    await spi.write(host.lane_addr(0, host.L_CRC_INIT), [0xFFFF_0000])
    await spi.write(host.lane_addr(0, host.L_CRC_XOROUT), [0xFFFF_0000])
    await spi.write(host.lane_addr(0, host.L_CTRL), [0x610])
    await spi.write(host.xbar_out_addr(0),
                    [host.route(host.src_lane(0)), host.route(host.src_lane(0, n=True))])

    samples = []

    async def probe():
        while True:
            await FallingEdge(dut.clk)
            uo = int(dut.uo_out.value)
            samples.append(((uo >> 1) & 1) | (uo & 1) << 1)  # bit 0 D+, bit 1 D-

    probing = cocotb.start_soon(probe())
    await spi.write(host.engine_addr(0, host.CFG0),
                    host.cfg_words(prog.config(), 0x100, autopull=True, pull_bits=32))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 8 * BIT_CLOCKS)
    assert samples[-1] == 0b10, 'idle is J: D- high, D+ low'

    # Six 0xFF bytes force stuff bits in data and checks the stuffer.
    data = [0x01, 0xFF, 0xFF, 0xFF, 0x80, 0x3C]
    await spi.write(host.engine_addr(0, host.TX_FIFO), packet_words(PID_DATA0, data))
    bits_on_wire = 8 * (2 + len(data) + 2) * 7 // 6 + 3
    await ClockCycles(dut.clk, (bits_on_wire + 16) * BIT_CLOCKS)
    probing.cancel()
    assert samples[-1] == 0b10, 'line back at J after the packet'

    if oracle is None:
        return
    out = oracle.decode('usb_signalling', samples, CLOCK_HZ, {'dp': 0, 'dm': 1},
                        {'signalling': 'low-speed'})
    kinds = [d[0] for _, _, d in out]
    assert 'ERR' not in kinds, kinds
    assert kinds.count('SOP') == 1 and kinds.count('EOP') == 1, kinds
    sop, eop = kinds.index('SOP'), kinds.index('EOP')
    bits = [int(d[1]) for _, _, d in out[sop:eop] if d[0] == 'BIT']
    assert 'STUFF BIT' in kinds[sop:eop], 'six 0xFF bytes need stuff bits'
    got = bits_to_bytes(bits)
    crc = crc16_usb(data)
    assert got == [0x80, PID_DATA0] + data + [crc & 0xFF, crc >> 8], [hex(b) for b in got]
