"""10BASE-T transmit through the chip pins (IEEE 802.3 clause 14), in
firmware on lane 0, written after the RTL freeze.

Lane 0's line_p and line_n drive uo_out[0] and uo_out[1]. The decoder below
works from the standard, not from the lane: Manchester with a 1 as a low to
high change in mid bit, bytes least significant bit first, 7 preamble bytes,
SFD 0xD5, then the frame and its FCS. zlib's CRC-32 checks the FCS and scapy
parses the frame. The line timing is checked against 802.3: the 50 ns grid,
TP_IDL (at least 250 ns positive, then zero), the 9.6 us gap between frames,
and the 100 ns link pulse every 8 to 24 ms."""

import os
import struct
import zlib

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, CLOCK_HZ, GATES
from chameleon import asm, host

NS = 1e9 / CLOCK_HZ           # 16.67 ns per clock
HALF = 3                      # clocks per half bit (50 ns)
BIT = 2 * HALF
PROGRAM = os.path.join(ROOT, 'programs', '10base_t', 'eth10_tx.cham')

SA = bytes([0x02, 0x00, 0x00, 0x43, 0x48, 0x4D])
ARP = (struct.pack('>HHBBH', 1, 0x0800, 6, 4, 1) + SA + bytes([192, 168, 0, 2])
       + bytes(6) + bytes([192, 168, 0, 1]))
FRAME = (b'\xff' * 6 + SA + b'\x08\x06' + ARP).ljust(60, b'\x00')
PREAMBLE = [1, 0] * 28 + [1, 0, 1, 0, 1, 0, 1, 1]   # 7 x 0x55, 0xD5, LSB first


async def start(dut):
    spi = await reset(dut)
    prog = asm.assemble_file(PROGRAM)[0]
    await spi.write(prog.base, prog.words)
    regs = [(host.L_DIV, HALF * 256), (host.L_CTRL, host.lane_ctrl(32))]
    regs += host.lane_crc_preset('a', 32, 0x04C11DB7, 0xFFFF_FFFF, 0xFFFF_FFFF,
                                 0xC704DD7B)
    for reg, value in regs:
        await spi.write(host.lane_addr(0, reg), [value])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
    await spi.write(host.xbar_out_addr(1), [host.route(host.src_lane(0, n=True))])
    await spi.write(host.engine_addr(0, host.CFG0), host.cfg_words(prog.config(), 0x100))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    return spi


def record(dut, line):
    """Differential level each clock: +1, -1, or 0 for both lines low."""
    async def probe():
        while True:
            await FallingEdge(dut.clk)
            v = int(dut.uo_out.value)
            p, n = v & 1, v >> 1 & 1
            line.append(p - n if p != n else (0 if p == 0 else 9))
    return cocotb.start_soon(probe())


def decode(line, at):
    """Manchester bits from the bit cell starting at index at, until a cell
    that is not a data bit. Returns the bits and the index after them."""
    bits = []
    while at + BIT <= len(line):
        first, second = line[at + 1], line[at + HALF + 1]
        if (first, second) == (-1, 1):
            bits.append(1)
        elif (first, second) == (1, -1):
            bits.append(0)
        else:
            break
        at += BIT
    return bits, at


def frames(line):
    """(start, end, bytes) for every frame on the line."""
    out, at = [], 0
    while True:
        try:
            start_ = next(i for i in range(at, len(line)) if line[i] == -1)
        except StopIteration:
            return out
        bits, end = decode(line, start_)
        assert bits[:64] == PREAMBLE, 'preamble and SFD'
        body = bits[64:]
        assert len(body) % 8 == 0, f'{len(body)} bits after the SFD'
        data = bytes(sum(b << k for k, b in enumerate(body[i:i + 8]))
                     for i in range(0, len(body), 8))
        out.append((start_, end, data))
        at = end
        while at < len(line) and line[at] != 0:
            at += 1


def fcs_ok(data):
    return zlib.crc32(data[:-4]) == int.from_bytes(data[-4:], 'little')


@cocotb.test()
async def chip_eth10_frames(dut):
    spi = await start(dut)
    line = []
    probing = record(dut, line)
    await ClockCycles(dut.clk, 200)
    await spi.write(host.engine_addr(0, host.TX_FIFO), [0, 0])   # two frames
    # The program checks its FIFO every 100 us between link pulses.
    await ClockCycles(dut.clk, 6000 + 2 * (72 * 8 * BIT) + 2000)
    probing.cancel()

    assert 9 not in line, 'both lines high'
    got = frames(line)
    assert len(got) == 2, [len(d) for _, _, d in got]
    for start_, end, data in got:
        assert data[:-4] == FRAME, data.hex()
        assert fcs_ok(data), 'FCS'
        # Every change of level falls on the 50 ns grid of the frame.
        for i in range(start_ + 1, end):
            if line[i] != line[i - 1]:
                assert (i - start_) % HALF == 0, f'edge off the grid at {i - start_}'
        # TP_IDL: positive for 250 to 450 ns from the last change, then zero.
        k = end
        while line[k] == 1:
            k += 1
        high = k - end + (HALF if line[end - 1] == 1 else 0)
        assert 250 <= high * NS <= 450, f'TP_IDL {high * NS:.0f} ns'
        assert line[k] == 0, 'zero differential after TP_IDL'
    gap = (got[1][0] - got[0][1]) * NS
    assert gap >= 9600, f'gap between frames {gap:.0f} ns'
    assert all(v == 0 for v in line[:got[0][0]]), 'line idles at zero before the frame'

    # Negative control: one flipped bit fails the FCS.
    data = bytearray(got[0][2])
    data[20] ^= 0x04
    assert not fcs_ok(bytes(data)), 'a flipped bit must fail the FCS'

    try:
        from scapy.layers.l2 import Ether, ARP as ScapyARP
    except ImportError:
        dut._log.warning('scapy not installed: outside parse skipped')
        return
    pkt = Ether(got[0][2][:-4])
    assert pkt.dst == 'ff:ff:ff:ff:ff:ff' and pkt.src == '02:00:00:43:48:4d', pkt.summary()
    arp = pkt[ScapyARP]
    assert (arp.op, arp.psrc, arp.pdst) == (1, '192.168.0.2', '192.168.0.1'), pkt.summary()


@cocotb.test(skip=GATES)  # 17 ms of line time: the RTL run covers it
async def chip_eth10_link_pulse(dut):
    await start(dut)
    line = []
    probing = record(dut, line)
    await ClockCycles(dut.clk, int(17e-3 * CLOCK_HZ))
    probing.cancel()
    pulses = []
    for i in range(1, len(line)):
        if line[i] == 1 and line[i - 1] != 1:
            k = i
            while k < len(line) and line[k] == 1:
                k += 1
            pulses.append((i, k - i))
    assert len(pulses) == 1, pulses
    at, width = pulses[0]
    assert round(width * NS) == 100, f'link pulse {width * NS:.0f} ns'
    assert 8e-3 <= at / CLOCK_HZ <= 24e-3, f'first pulse at {at / CLOCK_HZ * 1e3:.2f} ms'
    assert all(v == 0 for j, v in enumerate(line) if not at <= j < at + width), \
        'zero differential outside the pulse'
