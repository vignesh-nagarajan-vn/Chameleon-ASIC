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


def usb_ls_symbols(pid, data, bad_crc=False):
    """Line symbols of one low-speed packet, built without the lane: each is
    (D+, D-). SYNC, PID, data, CRC16, bit stuffing after six ones, NRZI
    (a 0 toggles J/K), then EOP: SE0 for 2 bits and J."""
    crc = crc16_usb(data) ^ (0x0001 if bad_crc else 0)
    raw = []
    for byte in [0x80, pid] + list(data) + [crc & 0xFF, crc >> 8]:
        raw += [(byte >> i) & 1 for i in range(8)]
    stuffed, ones = [], 0
    for b in raw:
        stuffed.append(b)
        ones = ones + 1 if b else 0
        if ones == 6:
            stuffed.append(0)
            ones = 0
    j, k = (0, 1), (1, 0)  # low-speed J: D- high
    level, out = j, []
    for b in stuffed:
        if b == 0:
            level = k if level == j else j
        out.append(level)
    return out + [(0, 0), (0, 0), j]


@cocotb.test()
async def chip_usb_ls_rx(dut, period=1.01):
    """Lane 1 receives packets driven on ui_in[0] (D-) and ui_in[1] (D+): a
    good DATA1 packet, then one with a wrong CRC. The lane recovers the
    clock, decodes NRZI, destuffs and checks the CRC16."""
    spi = await reset(dut)
    spi._pin(0, 1)  # idle J
    spi._pin(1, 0)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_ls', 'usb_ls_rx.cham'))[0]
    await spi.write(prog.base, prog.words)
    for reg, value in [(host.L_DIV, BIT_CLOCKS * 256), (host.L_SYNC, host.lane_sync(0x01, 8)),
                       (host.L_CRC_POLY, 0x8005_0000), (host.L_CRC_INIT, 0xFFFF_0000),
                       (host.L_CRC_RESIDUE, 0x800D_0000), (host.L_CTRL, 0x610)]:
        await spi.write(host.lane_addr(1, reg), [value])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0),
                                                             lane1_n=host.in_pin_ui(1))])
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(prog.config(), 0x100, in_right=False, autopush=True,
                                   push_bits=32))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 8 * BIT_CLOCKS)

    async def send(symbols, period):
        t = 0.0
        for dp, dm in symbols:
            spi._pin(0, dm)
            spi._pin(1, dp)
            t_next = t + period
            await ClockCycles(dut.clk, round(t_next) - round(t))
            t = t_next

    async def read_words(n):
        words = []
        for _ in range(50):
            status = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0]
            level = (status >> 2) & 3
            if level:
                words += await spi.read(host.engine_addr(1, host.RX_FIFO), level)
            if len(words) >= n:
                return words
            await ClockCycles(dut.clk, 100)
        dbg = await spi.read(host.engine_addr(1, 0x10), 8)
        raise AssertionError('RX FIFO gave %r, debug %r' % ([hex(w) for w in words],
                                                           [hex(w) for w in dbg]))

    data = [0xDE, 0xFF, 0xFF]  # 0xFF bytes force stuff bits
    pid_data1 = 0x4B
    crc = crc16_usb(data)
    packet = [pid_data1] + data + [crc & 0xFF, crc >> 8]
    # A sender 1% slow by default, so the DPLL has to track it.
    await send(usb_ls_symbols(pid_data1, data), BIT_CLOCKS * period)
    await ClockCycles(dut.clk, 4 * BIT_CLOCKS)
    words = await read_words(3)
    assert words[0] == int.from_bytes(bytes(packet[:4]), 'big'), [hex(w) for w in words]
    assert words[1] == int.from_bytes(bytes(packet[4:]), 'big'), [hex(w) for w in words]
    assert words[2] & 0xFF == len(packet)
    assert words[2] >> 15 & 1 == 1, 'CRC_OK after a good packet: %#x' % words[2]
    assert words[2] >> 14 & 1 == 0, 'no stuff error'

    await send(usb_ls_symbols(pid_data1, data, bad_crc=True), BIT_CLOCKS)
    await ClockCycles(dut.clk, 4 * BIT_CLOCKS)
    words = await read_words(3)
    assert words[2] & 0xFF == len(packet)
    assert words[2] >> 15 & 1 == 0, 'CRC_OK must be 0 for a bad CRC: %#x' % words[2]


PID_SETUP, PID_IN, PID_ACK = 0x2D, 0x69, 0xD2
SETUP_DATA = [0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x12, 0x00]  # GET_DESCRIPTOR device


def token_word(pid, addr, ep):
    return 0x80 | pid << 8 | 1 << 16 | (addr | ep << 7) << 18


def data_words(pid, data):
    words = [0x80 | pid << 8 | (len(data) - 1) << 18]
    padded = list(data) + [0] * (-len(data) % 4)
    for k in range(0, len(padded), 4):
        words.append(sum(b << (8 * i) for i, b in enumerate(padded[k:k + 4])))
    return words


def handshake_word(pid):
    return 0x80 | pid << 8 | 2 << 16


async def usb_packets_run(dut, crc5_init):
    """usb_ls_packets.cham sends SETUP, DATA0, ACK and IN on uo_out[1:0];
    returns sigrok usb_packet's output for the line."""
    spi = await reset(dut)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_ls', 'usb_ls_packets.cham'))[0]
    await spi.write(prog.base, prog.words)
    writes = [(host.L_DIV, BIT_CLOCKS * 256), (host.L_CTRL, host.lane_ctrl(16, stuff_n=6))]
    writes += host.lane_crc_preset('a', 16, 0x8005, 0xFFFF, 0xFFFF)
    writes += host.lane_crc_preset('b', 5, 0x05, crc5_init, 0x1F)
    for off, value in writes:
        await spi.write(host.lane_addr(0, off), [value])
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
    # Host SPI moves a word in about 37 bit times, slower than the line, so
    # each packet goes in one SPI frame (at most 3 words: the engine pops the
    # first at once, the 2-deep FIFO holds the rest). The next frame waits
    # until the FIFO is empty and the packet is on the wire.
    packets = [[token_word(PID_SETUP, 5, 0)], data_words(PID_DATA0, SETUP_DATA),
               [handshake_word(PID_ACK)], [token_word(PID_IN, 5, 1)]]
    for words in packets:
        await spi.write(host.engine_addr(0, host.TX_FIFO), words)
        while (await spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3:
            await ClockCycles(dut.clk, BIT_CLOCKS)
        await ClockCycles(dut.clk, (32 * len(words) + 8) * BIT_CLOCKS)
    host_status = (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0]
    assert not host_status & host.HOST_STATUS_TX_DROP, 'no TX word dropped'
    probing.cancel()
    assert samples[-1] == 0b10, 'line back at J after the packets'
    low = oracle.decode('usb_signalling', samples, CLOCK_HZ, {'dp': 0, 'dm': 1},
                        {'signalling': 'low-speed'})
    errs = [s // BIT_CLOCKS for s, _, d in low if d[0] == 'ERR']
    assert not errs, 'usb_signalling errors at bits %r' % errs
    return [d for _, _, d in oracle.decode_stacked('usb_packet', low)]


@cocotb.test(skip=oracle is None)
async def chip_usb_ls_packets(dut):
    """One lane, two CRCs (ISA v1.4): the tokens end in a CRC5 from preset
    B, the data packet in a CRC16 from preset A, the ACK in no CRC. sigrok's
    usb_packet decoder checks both CRCs with its own code."""
    out = await usb_packets_run(dut, crc5_init=0x1F)
    packets = [d[1][1] for d in out if d[0] == 'PACKET']
    assert packets == ['SETUP', 'DATA0', 'ACK', 'IN'], packets
    fields = [(d[0], d[1]) for d in out if d[0] != 'PACKET']
    assert fields.count(('ADDR', 5)) == 2
    assert ('EP', 0) in fields and ('EP', 1) in fields
    assert [k for k, _ in fields].count('CRC5') == 2, fields
    assert ('DATABYTES', SETUP_DATA) in fields
    assert 'CRC16' in [k for k, _ in fields], fields
    assert not [k for k, _ in fields if 'ERROR' in k], fields


@cocotb.test(skip=oracle is None)
async def chip_usb_ls_packets_wrong_preset_b(dut):
    """Check that must fail: a wrong init value in preset B only breaks the
    tokens' CRC5. The data packet's CRC16 (preset A) stays good."""
    out = await usb_packets_run(dut, crc5_init=0x00)
    kinds = [d[0] for d in out]
    assert kinds.count('CRC5 ERROR') == 2, kinds
    assert 'CRC5' not in kinds
    assert 'CRC16' in kinds and 'CRC16 ERROR' not in kinds, kinds
