"""Both lanes, all four line codes, with and without stuffing and line
inversion, through the chip pins (docs/architecture.md section 4).

Engine 0 sends on lane L: a 16-bit preamble ending in the sync delimiter,
6 data bytes, then the lane's CRC16, from two host words. Lane L's line_p leaves on uo_out[L],
the testbench wires it back to ui_in[L], and XL gives it to lane L's RX.
Engine 1 arms the sync matcher on the same lane and reads the 64 bits that
follow the delimiter. The test compares them with a reference built here:
the data bits least significant first, then the CRC (poly 0x8005, init
0xFFFF, MSB-first register in line order, sent from bit 15)."""

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset
from chameleon import asm, host

# Clocks per period; a Manchester bit is two. At 16, one 32-bit word on the
# line outlasts the 384 clocks the host takes to send the next one.
LDIV = 16
# 1010 1010 1010 1100 on the line, LSB first. The delimiter ends in 0, so a
# run of ones for the stuffer starts with the data on both sides: the TX
# counts runs from the preamble on, the RX destuffer from the sync match.
PREAMBLE = 0x3555
SYNC = host.lane_sync(0xAC, 8)  # the last 8 preamble bits, newest in bit 0
CODECS = {'nrz': 0, 'nrzi': 1, 'manchester_ieee': 2, 'manchester_thomas': 3}
TX_EN, RX_EN, CRC_TX, STUFF, SYNCM, RX_INV, TX_INV = 1, 2, 4, 0x10, 0x100, 0x400, 0x800


def crc16(bits):
    reg = 0xFFFF
    for b in bits:
        fb = (reg >> 15 & 1) ^ b
        reg = (reg << 1) & 0xFFFF
        if fb:
            reg ^= 0x8005
    return reg


def stuff(bits, n=5):
    """A 0 after every n ones in a row; the stuff bit ends the run."""
    out, run = [], 0
    for b in bits:
        out.append(b)
        run = run + 1 if b else 0
        if run == n:
            out.append(0)
            run = 0
    return out


def line_bits(data):
    bits = [byte >> k & 1 for byte in data for k in range(8)]
    crc = crc16(bits)
    return bits + [crc >> (15 - k) & 1 for k in range(16)]


@cocotb.parametrize(lane=[0, 1], codec=list(CODECS), variant=['plain', 'stuffed_inverted'])
async def chip_lane_matrix(dut, lane, codec, variant):
    spi = await reset(dut)
    stuffed = variant == 'stuffed_inverted'
    mode = TX_EN | RX_EN | CRC_TX | SYNCM | CODECS[codec] << 5
    if stuffed:
        mode |= STUFF | RX_INV | TX_INV
    tx = asm.assemble_one(f"""
.program ltx
    lane sel {lane}
    lane mode {mode:#x}
.wrap_target
    pull block                ; preamble in 15:0, data bytes 0 and 1
    out lane, 16
    lane crc reset tx
    out lane, 16
    pull block                ; data bytes 2 to 5
    out lane, 32
    lane crc emit
.wrap
""", base=0x100)
    rx = asm.assemble_one(f"""
.program lrx
    lane sel {lane}
.wrap_target
    lane rx arm
    in lane, 16
    in lane, 16
    in lane, 16
    in lane, 16
.wrap
""", base=0x140)
    await spi.write(tx.base, tx.words)
    await spi.write(rx.base, rx.words)
    regs = [(host.L_DIV, LDIV * 256), (host.L_SYNC, SYNC),
            (host.L_CTRL, host.lane_ctrl(16, stuff_n=5 if stuffed else 0))]
    regs += host.lane_crc_preset('a', 16, 0x8005, 0xFFFF, 0)
    for reg, value in regs:
        await spi.write(host.lane_addr(lane, reg), [value])
    await spi.write(host.xbar_out_addr(lane), [host.route(host.src_lane(lane))])
    pins = {'lane0_p': None, 'lane1_p': None}
    pins[f'lane{lane}_p'] = host.in_pin_ui(lane)
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(**pins)])

    line = []

    async def wire():
        while True:
            await FallingEdge(dut.clk)
            level = int(dut.uo_out.value) >> lane & 1
            line.append(level)
            spi._pin(lane, level)

    wiring = cocotb.start_soon(wire())
    await spi.write(host.engine_addr(0, host.CFG0), host.cfg_words(tx.config(), 0x100))
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 40)
    await spi.write(host.engine_addr(1, host.CFG0),
                    host.cfg_words(rx.config(), 0x100, in_right=False, autopush=True))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 40)

    rng = random.Random(f'{lane}{codec}{variant}')
    # 0xFF and 0x7F bytes force stuff bits; the rest is random.
    data = [0xFF, 0x7F] + [rng.getrandbits(8) for _ in range(4)]
    words = [PREAMBLE | int.from_bytes(bytes(data[:2]), 'little') << 16,
             int.from_bytes(bytes(data[2:]), 'little')]
    mark = len(line)
    await spi.write(host.engine_addr(0, host.TX_FIFO), words)
    period = LDIV * (2 if CODECS[codec] >= 2 else 1)
    await ClockCycles(dut.clk, (16 + 64 + 16) * period + 2000)
    level = (await spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
    assert level == 2, f'{level} RX words'
    got = await spi.read(host.engine_addr(1, host.RX_FIFO), 1)
    got += await spi.read(host.engine_addr(1, host.RX_FIFO), 1)
    wiring.cancel()
    # IN_RIGHT 0: ISR = ISR << 16 | s[15:0], so the earlier 16-bit chunk is
    # in the high half; within a chunk the first bit received is bit 0.
    bits = [c >> k & 1 for w in got for c in (w >> 16, w & 0xFFFF) for k in range(16)]
    want = line_bits(data)
    assert bits == want, f'{codec} {variant}: received {got[0]:#010x} {got[1]:#010x}'

    if codec == 'nrz':
        # The line itself, so a stuffer and destuffer that both do nothing
        # cannot pass: preamble, then the data and CRC with stuff bits.
        pre = [PREAMBLE >> k & 1 for k in range(16)]
        sent = pre + (stuff(want) if stuffed else want)
        idle = 0 if stuffed else 1
        start = line.index(1 - idle, mark) - LDIV   # the first bit equals idle
        seen = [line[start + LDIV // 2 + k * LDIV] ^ (1 - idle) for k in range(len(sent))]
        assert seen == sent, 'NRZ line differs from the reference stuffer'
