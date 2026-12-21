"""ISA v1.4 through the Tiny Tapeout pins: LD and ST on the program SRAM
(docs/isa.md 4.7) and CRC preset B (isa.md 4.5, LCFG8-LCFG12).

The programs are encoded here from isa.md section 3 and 4.7 by a few lines of
Python, so this test does not depend on the assembler's v1.4 support.

1. Engine 0 plays a table it reads with LD on uo_out[4:0]. The testbench
   wires uo_out[4:0] back to ui_in[4:0]. Engine 1 captures each value with
   ST pins into memory, paced by an event flag. The host reads the capture
   and a counter stored with ST through the program memory window.
2. Lane 0 sends a USB SETUP token with CRC5 (preset A) and its data packet
   with CRC16 (preset B) on uo_out[0]. The two CRCs are checked against the
   values in any USB trace of enumeration.
"""

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset
from chameleon import host

# Encoding (isa.md section 3): op 31:27, delay 26:22, operands 17:0.
OP = {'jmp': 1, 'wait': 4, 'set': 5, 'out': 6, 'mov': 8, 'pull': 9,
      'lane': 11, 'evt': 12, 'ld': 13, 'st': 14, 'halt': 30}


def enc(op, operands=0, delay=0):
    return OP[op] << 27 | delay << 22 | operands


def mem(op, reg, off, base=0, inc=False, delay=0):
    """LD/ST: reg 17:15, base 14:13 (0 abs, 1 x, 2 y), inc 12, off 9:0."""
    return enc(op, reg << 15 | base << 13 | int(inc) << 12 | off, delay)


X, Y, OSR = 0, 1, 3      # LD and ST registers
ST_PINS = 5
BASE_Y = 2
COND_X_DEC = 2


def jmp(addr, cond=0):
    return enc('jmp', cond << 13 | addr)


TABLE = 0x100
CAPTURE = 0x120
COUNT = 0x110
VALUES = [0x15, 0x0A, 0x1F, 0x07]

PLAYER = [                                  # engine 0, at 0
    enc('set', 2 << 16 | len(VALUES) - 1),  # 0: set x, 3
    enc('set', 3 << 16 | 0),                # 1: set y, 0
    mem('ld', OSR, TABLE, base=BASE_Y, inc=True),   # 2: ld osr, [y++ + TABLE]
    enc('out', 0 << 15 | 5, delay=3),       # 3: out pins, 5 [3]
    enc('evt', 0 << 16 | 1),                # 4: evt sig 1: sample now
    enc('set', 0, delay=7),                 # 5: set pins, mask 0 (wait 8 ticks)
    jmp(2, COND_X_DEC),                     # 6: jmp x--, 2
    mem('st', Y, COUNT),                    # 7: st y, [COUNT]
    enc('halt'),                            # 8
]

CAPTURER = [                                # engine 1, at 0x40
    enc('set', 2 << 16 | len(VALUES) - 1),  # 40: set x, 3
    enc('set', 3 << 16 | 0),                # 41: set y, 0
    enc('wait', 1 << 16 | 3 << 12 | 8 | 0), # 42: wait 1 flag 0 consume
    mem('st', ST_PINS, CAPTURE, base=BASE_Y, inc=True),  # 43: st pins, [y++ + CAPTURE]
    jmp(0x42, COND_X_DEC),                  # 44: jmp x--, 42
    enc('halt'),                            # 45
]


def config(entry, **kw):
    return host.cfg_words({'entry': entry, 'wrap_bottom': None, 'wrap_top': None,
                           'side_count': 0}, 0x100, **kw)


@cocotb.test()
async def chip_ld_table_st_capture(dut):
    spi = await reset(dut)

    async def loopback():
        while True:
            await FallingEdge(dut.clk)
            out = int(dut.uo_out.value)
            for k in range(5):
                spi._pin(k, (out >> k) & 1)

    wire = cocotb.start_soon(loopback())
    await spi.write(TABLE, VALUES)
    await spi.write(0, PLAYER)
    await spi.write(0x40, CAPTURER)
    await spi.write(host.engine_addr(0, host.CFG0), config(0))
    await spi.write(host.engine_addr(1, host.CFG0), config(0x40))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 2000)
    wire.cancel()
    for e in (0, 1):
        state = (await spi.read(host.engine_addr(e, host.DEBUG0 + 5)))[0] & 7
        assert state == 2, 'engine %d state %d, not HALTED' % (e, state)
    captured = await spi.read(CAPTURE, len(VALUES))
    assert captured == VALUES, [hex(v) for v in captured]
    assert await spi.read(COUNT) == [len(VALUES)]
    hs = (await spi.read(host.global_addr(host.G_HOST_STATUS)))[0]
    assert hs == 0, 'HOST_STATUS %#x' % hs


# USB SETUP token to address 0, endpoint 0: 11 zero bits, CRC5 field 00010
# sent LSB first. GET_DESCRIPTOR(device, 64) SETUP data and its CRC16 bytes.
SETUP_DATA = [0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 0x00]
BIT_CLOCKS = 60
TX_EN, CRC_TX = 1, 4
RESET_TX, PRESET_B = 1, 4
TX_IDLE = 0


def lane(sub, arg):
    return enc('lane', sub << 15 | arg)


SENDER = [
    lane(1, TX_EN | CRC_TX),          # 0: lane mode tx, crc_tx
    enc('mov', 5 << 14 | 3 << 10),    # 1: mov osr, null: 32 zero bits
    enc('out', 5 << 15 | 1),          # 2: out lane, 1: a 0 before the token
    lane(2, RESET_TX),                # 3: lane crc reset tx (preset A)
    enc('out', 5 << 15 | 11),         # 4: out lane, 11
    lane(3, 0),                       # 5: lane crc emit (CRC5)
    lane(2, RESET_TX | PRESET_B),     # 6: lane crc reset tx preset b
    enc('pull', 1 << 17),             # 7: pull block
    enc('out', 5 << 15 | 0),          # 8: out lane, 32
    enc('pull', 1 << 17),             # 9: pull block
    enc('out', 5 << 15 | 0),          # 10: out lane, 32
    lane(3, 0),                       # 11: lane crc emit (CRC16)
    enc('wait', 1 << 16 | 4 << 12 | TX_IDLE),  # 12: wait 1 lane TX_IDLE
    enc('halt'),                      # 13
]


@cocotb.test()
async def chip_lane_crc_preset_b(dut):
    spi = await reset(dut)
    writes = [(host.L_DIV, BIT_CLOCKS * 256),
              (host.L_CTRL, host.lane_ctrl(crc_width=5, refout=True))]
    writes += host.lane_crc_preset('a', 5, 0x05, 0x1F, 0x1F, 0x0C, refout=True)
    writes += host.lane_crc_preset('b', 16, 0x8005, 0xFFFF, 0xFFFF, 0x800D, refout=True)
    for off, value in writes:
        await spi.write(host.lane_addr(0, off), [value])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
    await spi.write(0, SENDER)
    await spi.write(host.engine_addr(0, host.CFG0), config(0))
    words = [int.from_bytes(bytes(SETUP_DATA[k:k + 4]), 'little') for k in (0, 4)]
    await spi.write(host.engine_addr(0, host.TX_FIFO), words)
    line = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            line.append(int(dut.uo_out.value) & 1)

    recorder = cocotb.start_soon(record())
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, BIT_CLOCKS * 110)
    recorder.cancel()
    start = line.index(0)
    bits = [line[start + BIT_CLOCKS // 2 + k * BIT_CLOCKS] for k in range(1 + 11 + 5 + 64 + 16)]
    token, crc5 = bits[1:12], bits[12:17]
    data, crc16 = bits[17:81], bits[81:97]
    assert token == [0] * 11
    assert crc5 == [0, 1, 0, 0, 0], crc5

    def lsb_bytes(b):
        return [sum(bit << i for i, bit in enumerate(b[k:k + 8])) for k in range(0, len(b), 8)]

    assert lsb_bytes(data) == SETUP_DATA, lsb_bytes(data)
    assert lsb_bytes(crc16) == [0xDD, 0x94], [hex(v) for v in lsb_bytes(crc16)]
    # Nothing follows the CRC16: the line idles high.
    assert all(line[start + 97 * BIT_CLOCKS + BIT_CLOCKS // 2:])
