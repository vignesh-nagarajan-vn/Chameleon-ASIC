"""Host interface frames and addresses (docs/host-interface.md).

Transport-free: these helpers build the bytes of a SPI frame and parse the
bytes that come back, so the same code serves cocotb tests, the Python
driver and (later) the MicroPython demo board driver. A transport sends a
frame with CS_N low for its whole length and returns the MISO bytes, one per
MOSI byte.
"""

CMD_WRITE = 0x01
CMD_READ = 0x02

# "CH" and interface version 2: the v1.4 chip (host-interface.md 3.3). The
# rtl-freeze chip reads 0x4348_0001.
ID = 0x4348_0002

# Program memory, word addresses 0x0000-0x03FF.
PM_WORDS = 1024

# Engine block e: 0x1000 + 0x40 e.
CFG0, CFG1, CFG2, CFG3 = 0x00, 0x01, 0x02, 0x03
CONTROL = 0x08
DEBUG0 = 0x10
TX_FIFO = 0x20
RX_FIFO = 0x21
FIFO_STATUS = 0x22

CTRL_START = 1 << 0
CTRL_STOP = 1 << 1
CTRL_RESUME = 1 << 2
CTRL_FIFO_CLEAR = 1 << 3
CTRL_STICKY_CLEAR = 1 << 4

# Global registers: 0x1400 + offset.
G_ID, G_FLAGS, G_FLAGS_SET, G_FLAGS_CLR = 0, 1, 2, 3
G_IRQ_MASK, G_IRQ_STATUS, G_CYCLES, G_HOST_STATUS = 4, 5, 6, 7

# Crossbar registers: 0x1100 + offset (host-interface.md 3.4).
XBAR = 0x1100
X_FILTER_UI, X_FILTER_UIO = XBAR + 0x18, XBAR + 0x19
SRC_CONST0, SRC_CONST1 = 62, 63
X_LANE_IN = XBAR + 0x14

# Lane config registers: 0x1200 + 0x80 lane + offset (host-interface.md 3.5,
# architecture.md 3.1). Write-only.
LANE = 0x1200
L_DIV, L_CRC_POLY, L_CRC_INIT, L_CRC_XOROUT, L_CRC_RESIDUE = 0, 1, 2, 3, 4
L_CTRL, L_SYNC = 5, 6
# CRC preset B (v1.4, D-28): poly, init, final XOR and residue at 8 to 11 in
# preset A's layout, width and output reflection at 12.
L_CRC_POLY_B, L_CRC_INIT_B, L_CRC_XOROUT_B, L_CRC_RESIDUE_B, L_CRC_CTRL_B = 8, 9, 10, 11, 12
LANE_REGS = 13  # LCFG0 to LCFG12
FILTER_CODES = {0: 0, 1: 1, 2: 2, 4: 3, 8: 4}  # clocks: register code

HOST_STATUS_PM_BUSY = 1 << 0
HOST_STATUS_TX_DROP = 1 << 1


def engine_addr(engine, offset):
    if not 0 <= engine < 4:
        raise ValueError('engine %d out of range' % engine)
    return 0x1000 + 0x40 * engine + offset


def global_addr(offset):
    return 0x1400 + offset


def _check(name, value, limit):
    if not 0 <= value < limit:
        raise ValueError('%s %d out of range' % (name, value))
    return value


def xbar_out_addr(n):
    """Route register of output pin uo_out[n]."""
    return XBAR + _check('output pin', n, 6)


def xbar_bidir_addr(n):
    """Route register of bidirectional pin uio[n]."""
    return XBAR + 0x08 + _check('bidirectional pin', n, 8)


def xbar_in_addr(engine):
    """Input select register of an engine."""
    return XBAR + 0x10 + _check('engine', engine, 4)


def in_pin_ui(n):
    """Input pin number of ui_in[n]."""
    return _check('ui_in', n, 5)


def in_pin_uio(n):
    """Input pin number of uio[n]."""
    return 5 + _check('uio', n, 8)


def src_engine(engine, pin):
    """Source code of an engine pin. As an oe_src it means the pin's output
    enable."""
    return 8 * _check('engine', engine, 4) + _check('engine pin', pin, 8)


def src_lane(lane, n=False):
    """Source code of a lane's line_p (or line_n). As an oe_src it means the
    lane's oe."""
    return 32 + 2 * _check('lane', lane, 2) + int(n)


def lane_addr(lane, offset):
    if offset == 7:
        raise ValueError('lane register 7 is reserved')
    return LANE + 0x80 * _check('lane', lane, 2) + _check('lane register', offset, LANE_REGS)


def crc_left(width, value):
    """A catalogue CRC value (poly, init, final XOR, residue) in the lane's
    left-aligned register form (architecture.md 4.5)."""
    _check('CRC width', width - 1, 32)
    return (value << (32 - width)) & 0xFFFF_FFFF


def lane_crc_preset(preset, width, poly, init, xorout, residue=0, refout=False):
    """(offset, word) pairs for one CRC preset, 'a' or 'b', from catalogue
    values. Preset A keeps its width and reflection in LCFG5 with the stuffing
    and idle settings, so for A use lane_ctrl() for that register."""
    regs = {'a': (L_CRC_POLY, L_CRC_INIT, L_CRC_XOROUT, L_CRC_RESIDUE),
            'b': (L_CRC_POLY_B, L_CRC_INIT_B, L_CRC_XOROUT_B, L_CRC_RESIDUE_B)}
    if preset not in regs:
        raise ValueError('CRC preset must be a or b')
    pairs = [(off, crc_left(width, v))
             for off, v in zip(regs[preset], (poly, init, xorout, residue))]
    if preset == 'b':
        pairs.append((L_CRC_CTRL_B, (width & 31) | int(refout) << 5))
    return pairs


def lane_ctrl(crc_width=0, refout=False, stuff_n=0, stuff_kind=0, idle_bits=0):
    """LCFG5: preset A's width and reflection, stuffing and RX idle bits."""
    _check('CRC width', crc_width, 33)
    _check('stuff run', stuff_n, 16)
    _check('stuff kind', stuff_kind, 4)
    _check('idle bits', idle_bits, 256)
    return ((crc_width & 31) | int(refout) << 5 | stuff_n << 8 | stuff_kind << 12
            | idle_bits << 16)


def lane_input_selects(lane0_p=None, lane0_n=None, lane1_p=None, lane1_n=None):
    """XL word: the input pin of each lane input; None reads 0."""
    word = 0
    for k, p in enumerate([lane0_p, lane0_n, lane1_p, lane1_n]):
        word |= (15 if p is None else _check('input pin', p, 13)) << (4 * k)
    return word


def lane_sync(pattern, bits):
    """Lane SYNC word for the last `bits` received bits; pattern bit 0 is
    the newest bit (architecture.md 4.5)."""
    _check('sync bits', bits, 17)
    mask = (1 << bits) - 1
    return (mask << 16) | (pattern & mask)


def src_pass(in_pin):
    """Source code that forwards an input pin."""
    return 40 + _check('input pin', in_pin, 13)


def route(src, oe_src=None, open_drain=False, invert=False):
    """Route register word. oe_src and open_drain only act on bidirectional
    pins."""
    word = _check('src', src, 64) | int(open_drain) << 16 | int(invert) << 17
    if oe_src is not None:
        word |= _check('oe_src', oe_src, 64) << 8
    return word


def input_selects(pins):
    """Input select word: pins[k] is the input pin number on engine input k.
    Missing or None entries read 0."""
    pins = list(pins)
    if len(pins) > 8:
        raise ValueError('an engine has 8 inputs')
    word = 0
    for k, p in enumerate(pins + [None] * (8 - len(pins))):
        word |= (15 if p is None else _check('input pin', p, 13)) << (4 * k)
    return word


def filter_words(clocks):
    """(XF_UI, XF_UIO) from a dict of input pin number to filter clocks."""
    word = 0
    for pin, n in clocks.items():
        if n not in FILTER_CODES:
            raise ValueError('filter of %r clocks: use 0, 1, 2, 4 or 8' % (n,))
        word |= FILTER_CODES[n] << (3 * _check('input pin', pin, 13))
    return word & 0x7FFF, word >> 15


def _word_bytes(w):
    w &= 0xFFFFFFFF
    return [(w >> 24) & 0xFF, (w >> 16) & 0xFF, (w >> 8) & 0xFF, w & 0xFF]


def _header(cmd, addr):
    if not 0 <= addr <= 0xFFFF:
        raise ValueError('address 0x%x out of range' % addr)
    return [cmd, (addr >> 8) & 0xFF, addr & 0xFF]


def write_frame(addr, words):
    """WRITE frame: words go to addr, addr + 1, ... (or all to a FIFO port)."""
    out = _header(CMD_WRITE, addr)
    for w in words:
        out += _word_bytes(w)
    return out


def read_frame(addr, count):
    """READ frame for count words: header, turnaround byte, then 4 bytes per
    word of zeros on MOSI."""
    return _header(CMD_READ, addr) + [0] * (1 + 4 * count)


def parse_read(miso, count):
    """The words of a READ frame from the MISO bytes the transport returned."""
    data = list(miso)[4:]
    if len(data) < 4 * count:
        raise ValueError('expected %d bytes of data, got %d' % (4 * count, len(data)))
    words = []
    for k in range(count):
        b = data[4 * k:4 * k + 4]
        words.append((b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3])
    return words


def cfg_words(program_config, div, out_right=True, in_right=True, autopull=False,
              autopush=False, pull_bits=32, push_bits=32, side_base=0, out_base=0,
              in_base=0):
    """CFG0 to CFG3 for one engine (docs/architecture.md 3.1).

    program_config is the assembler's Program.config(): entry, wrap_bottom,
    wrap_top and side_count. div is the 16.8 fixed-point divider."""
    codes = {32: 0, 8: 1, 16: 2}
    entry = program_config['entry']
    wrap_bottom = program_config['wrap_bottom']
    wrap_top = program_config['wrap_top']
    if wrap_bottom is None:
        wrap_bottom = 0
    if wrap_top is None:
        wrap_top = 0x3FF
    cfg3 = (int(out_right) | int(in_right) << 1 | int(autopull) << 2
            | int(autopush) << 3 | codes[pull_bits] << 4 | codes[push_bits] << 6
            | side_base << 8 | program_config['side_count'] << 12
            | out_base << 16 | in_base << 20)
    return [entry, wrap_bottom | wrap_top << 16, div & 0xFFFFFF, cfg3]


def line_order_words(bits):
    """Pack a list of line bits into words, first bit in bit 0, for an
    engine that queues them with OUT lane and OUT_RIGHT = 1."""
    words = []
    for k in range(0, len(bits), 32):
        words.append(sum(b << i for i, b in enumerate(bits[k:k + 32])))
    return words


def can_words(ident, data):
    """Host words for programs/can/can_tx.cham: a CAN 2.0A data frame with an
    11-bit ID and 1 to 8 data bytes, fields MSB first in line order."""
    if not 0 <= ident < 1 << 11 or not 1 <= len(data) <= 8:
        raise ValueError('CAN 2.0A frame needs an 11-bit ID and 1 to 8 bytes')
    def field(v, n):
        return [(v >> (n - 1 - i)) & 1 for i in range(n)]
    header = [0] + field(ident, 11) + [0, 0, 0] + field(len(data), 4)
    word0 = line_order_words(header)[0] | (len(data) - 1) << 24
    bits = [b for byte in data for b in field(byte, 8)]
    return [word0] + line_order_words(bits)


def jtag_words(tms, tdi):
    """Pack TMS and TDI bit lists for programs/jtag: 16 pairs per word,
    first pair in bits 1:0, TMS in the even bit. Pads with TMS and TDI held
    at their last values."""
    assert len(tms) == len(tdi)
    pad = (-len(tms)) % 16
    tms = list(tms) + [tms[-1] if tms else 0] * pad
    tdi = list(tdi) + [0] * pad
    words = []
    for k in range(0, len(tms), 16):
        w = 0
        for i in range(16):
            w |= (tms[k + i] & 1) << (2 * i) | (tdi[k + i] & 1) << (2 * i + 1)
        words.append(w)
    return words


def jtag_tdo(words, count):
    """Unpack the TDO bits the jtag program returns, first bit first."""
    bits = []
    for w in words:
        bits += [(w >> (16 + i)) & 1 for i in range(16)]
    return bits[:count]


SWD_RAW = 0x100  # programs/swd: the next word is 32 raw bits


def swd_request(apndp, rnw, addr):
    """SWD request byte, bit 0 first on the wire: start, APnDP, RnW, A[3:2],
    even parity over those four, stop, park."""
    a2, a3 = (addr >> 2) & 1, (addr >> 3) & 1
    bits = [1, apndp & 1, rnw & 1, a2, a3]
    bits += [sum(bits[1:5]) % 2, 0, 1]
    return sum(b << i for i, b in enumerate(bits))


def swd_line_reset():
    """Raw words for programs/swd: line reset, JTAG-to-SWD (0xE79E), line
    reset, idle."""
    out = []
    for w in (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFE79E, 0xFFFFFFFF, 0xFFFFFFFF, 0):
        out += [SWD_RAW, w]
    return out



# RX and TX words of the Must-tier firmware (changed 2026-12-21; each
# program's README has the table). Host firmware decodes them here, so a
# format change is made in one place.

def uart_rx_frame(word):
    """programs/uart_rx RX word -> (byte, framing_error). Bit 8 is set when
    the stop bit was low; a break reads as (0, True), once per break."""
    return word & 0xFF, bool(word >> 8 & 1)


I2C_TARGET_READ = 0x200


def i2c_target_event(word):
    """programs/i2c_target RX word -> (kind, byte). kind is 'read' (0x200:
    the controller addressed a read; queue the reply bytes), 'first' (bit 8:
    the first byte after the write address, often a register pointer) or
    'data' (a later byte of the same write)."""
    if word & I2C_TARGET_READ:
        return 'read', None
    return ('first' if word & 0x100 else 'data'), word & 0xFF


def i2c_transfer_write(byte, start=False, stop=False):
    """programs/i2c_controller/i2c_transfer TX word that sends `byte` and
    releases SDA for the target's ACK. START (repeated after a byte) comes
    before it, STOP after it."""
    oe = (~byte & 0xFF) << 1          # pull SDA low for each 0 bit
    return int(start) << 15 | oe << 6 | int(stop) << 5


def i2c_transfer_read(ack, start=False, stop=False):
    """i2c_transfer TX word that releases SDA for 8 bits and then ACKs
    (ack=True) or NACKs the byte read."""
    return int(start) << 15 | int(ack) << 6 | int(stop) << 5


def i2c_transfer_result(word):
    """i2c_transfer RX word -> (byte, acked): the 8 SDA bits seen and
    whether the ninth bit was low (ACK)."""
    return (word >> 1) & 0xFF, not word & 1


# programs/10base_t/eth10_rx.cham. The fall at the end of TP_IDL decodes as
# one more 0 bit, so CRC_OK compares with the CRC-32 residue 0xC704DD7B fed
# one 0 bit.
ETH10_RX_RESIDUE = 0x8AC8A741


def eth10_tx_lane_regs():
    """(offset, word) pairs for the lane eth10_tx runs on (lane 0)."""
    return [(L_DIV, 0x300), (L_CTRL, lane_ctrl(32))] + \
        lane_crc_preset('a', 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, 0xC704DD7B)


def eth10_rx_lane_regs():
    """(offset, word) pairs for the lane eth10_rx runs on (lane 1)."""
    return [(L_DIV, 0x2FF), (L_CTRL, lane_ctrl(32)), (L_SYNC, lane_sync(0xAAAB, 16))] + \
        lane_crc_preset('a', 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, ETH10_RX_RESIDUE)


def eth10_rx_buffer(base, words):
    """eth10_rx TX word that hands the program a free buffer. A 1518-byte
    frame needs 380 words."""
    _check('buffer end', base + words, PM_WORDS + 1)
    return base | (base + words) << 16


def eth10_rx_frame(word, base):
    """eth10_rx RX word -> (bytes stored with the FCS, fcs_ok, too_long) for
    a frame in the buffer at `base`."""
    extra = word >> 16 & 7
    too_long = extra == 4
    length = 4 * ((word & 0xFFFF) - base) + (0 if too_long else extra)
    return length, bool(word >> 31) and not too_long, too_long


# programs/can/can_rx.cham: the lane finds a frame after 10 recessive bits.
def can_rx_lane_regs(bit_clocks):
    """(offset, word) pairs for lane 1, at `bit_clocks` clocks per bit (may
    be fractional). Engine DIV: can_rx_div."""
    return [(L_DIV, round(bit_clocks * 256)), (L_CTRL, lane_ctrl(15, False, 5, 2, 8)),
            (L_SYNC, lane_sync(0x7FE, 11))] + \
        lane_crc_preset('a', 15, 0x4599, 0, 0, 0)


def can_rx_div(bit_clocks):
    """Engine DIV for 15 ticks per bit. DIV below 1.0 acts as 1.0, so a bit
    shorter than 60 clocks would drift against the lane."""
    if bit_clocks < 60:
        raise ValueError('can_rx and can_node_tx need 60 clocks per bit')
    return round(bit_clocks * 256 / 60)


def _line_bits(word):
    return f'{word:032b}'[::-1]


def _can_rx_header(words):
    """(header bits, words they take, first data bit, extended, remote, dlc)."""
    extended = bool(words[0] >> 12 & 1)
    bits = _line_bits(words[0]) + (_line_bits(words[1])[:16] if extended else '')
    first = 38 if extended else 18
    remote = bits[31 if extended else 11] == '1'
    return bits, 1 + extended, first, extended, remote, int(bits[first - 4:first], 2)


def can_rx_words(words):
    """How many words of a can_rx slot to read, given its first one (or, for
    an extended ID, its first two)."""
    if len(words) == 1 and words[0] >> 12 & 1:
        return 2
    _, used, _, _, remote, dlc = _can_rx_header(words)
    return used + (0 if remote else (min(dlc, 8) + 3) // 4)


def can_rx_frame(words):
    """The words of a can_rx slot -> (id, extended, remote, dlc, data)."""
    bits, used, first, extended, remote, dlc = _can_rx_header(words)
    count = 0 if remote else min(dlc, 8)
    for i in range(0, count, 4):
        bits += _line_bits(words[used + i // 4])[-8 * min(4, count - i):]
    ident = int(bits[:11] + (bits[13:31] if extended else ''), 2)
    data = bytes(int(bits[first + 8 * i:first + 8 * i + 8], 2) for i in range(count))
    return ident, extended, remote, dlc, data


# programs/can/can_node_tx.cham: a sender that arbitrates and retries.
CAN_NODE_TX_END = 0x3F0


def can_node_tx_words(ident, data=b'', extended=False, remote=False, dlc=None):
    """(address, words, TX FIFO word) for one frame: write the words, then
    push the FIFO word. Wait for the RX FIFO word before the next frame."""
    _check('CAN id', ident, 1 << (29 if extended else 11))
    dlc = len(data) if dlc is None else dlc
    if len(data) > 8 or remote and data:
        raise ValueError('CAN data')
    bits = f'0{ident >> 18:011b}11{ident & 0x3FFFF:018b}{remote:b}00' if extended \
        else f'0{ident:011b}{remote:b}00'
    bits += f'{dlc:04b}' + ''.join(f'{b:08b}' for b in data)
    start = 128 - len(bits)
    bits = bits.rjust(128, '1')
    first = start // 32
    words = [int(bits[32 * i:32 * i + 32][::-1], 2) for i in range(first, 4)]
    addr = CAN_NODE_TX_END - 4 + first
    return addr, words, addr | (start % 32 // 4) << 16


def can_node_tx_lane_regs(bit_clocks):
    """(offset, word) pairs for lane 0. LDIV is 60 times the engine DIV."""
    return [(L_DIV, 60 * can_rx_div(bit_clocks)), (L_CTRL, lane_ctrl(15, False, 5, 2))] + \
        lane_crc_preset('a', 15, 0x4599, 0, 0, 0)
