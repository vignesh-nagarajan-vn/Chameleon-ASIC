"""Host interface frames and addresses (docs/host-interface.md).

Transport-free: these helpers build the bytes of a SPI frame and parse the
bytes that come back, so the same code serves cocotb tests, the Python
driver and (later) the MicroPython demo board driver. A transport sends a
frame with CS_N low for its whole length and returns the MISO bytes, one per
MOSI byte.
"""

CMD_WRITE = 0x01
CMD_READ = 0x02

ID = 0x4348_0001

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

HOST_STATUS_PM_BUSY = 1 << 0
HOST_STATUS_TX_DROP = 1 << 1


def engine_addr(engine, offset):
    if not 0 <= engine < 4:
        raise ValueError('engine %d out of range' % engine)
    return 0x1000 + 0x40 * engine + offset


def global_addr(offset):
    return 0x1400 + offset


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
