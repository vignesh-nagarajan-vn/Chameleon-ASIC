"""Lane model tests (architecture.md section 4, isa.md section 4.5).

Expected values come from the spec text and from published CRC catalogue
check values (the CRC of the ASCII string "123456789"), not from the
model's code:

    CRC-16/USB    poly 0x8005, init 0xFFFF, xorout 0xFFFF, reflected, 0xB4C8
    CRC-5/USB     poly 0x05,   init 0x1F,   xorout 0x1F,   reflected, 0x19
    CRC-15/CAN    poly 0x4599, init 0,      xorout 0,      MSB first, 0x059E
    CRC-32        poly 0x04C11DB7, init and xorout 0xFFFFFFFF, reflected,
                  0xCBF43926

A reflected CRC is fed LSB first per byte; the lane's register takes bits
in line order (architecture.md 4.5), so the line carries bytes LSB first.
"""

from chameleon import asm, model
from chameleon.lane import (Lane, TX_IDLE, TX_READY, RX_AVAIL, SYNC, SE0,
                            RX_IDLE, STUFF_ERR, CRC_OK)

CHECK = b'123456789'

TX_EN, RX_EN, CRC_TX, CRC_RX, STUFF = 1, 2, 4, 8, 16
NRZI, MAN_IEEE, MAN_THOMAS = 1 << 5, 2 << 5, 3 << 5
DIFF, SYNCM, LOOP, RX_INV, TX_INV = 1 << 7, 1 << 8, 1 << 9, 1 << 10, 1 << 11


def left(v, w):
    return (v << (32 - w)) & 0xFFFFFFFF


CRC16_USB = dict(poly=left(0x8005, 16), init=left(0xFFFF, 16),
                 xorout=left(0xFFFF, 16), residue=0x800D0000, width=16,
                 refout=1)
CRC5_USB = dict(poly=left(0x05, 5), init=left(0x1F, 5), xorout=left(0x1F, 5),
                residue=0x60000000, width=5, refout=1)
CRC15_CAN = dict(poly=left(0x4599, 15), init=0, xorout=0, residue=0,
                 width=15, refout=0)
CRC32 = dict(poly=0x04C11DB7, init=0xFFFFFFFF, xorout=0xFFFFFFFF,
             residue=0xC704DD7B, width=32, refout=1)


def set_preset(lane, which, p, ctrl_extra=0):
    base = 1 if which == 0 else 8
    lane.write_cfg(base + 0, p['poly'])
    lane.write_cfg(base + 1, p['init'])
    lane.write_cfg(base + 2, p['xorout'])
    lane.write_cfg(base + 3, p['residue'])
    lane.write_cfg(5 if which == 0 else 12,
                   (p['width'] & 31) | p['refout'] << 5 | ctrl_extra)


def lsb_bits(data):
    return [(b >> i) & 1 for b in data for i in range(8)]


def msb_bits(data):
    return [(b >> (7 - i)) & 1 for b in data for i in range(8)]


class Rig:
    """One lane, stepped clock by clock. LDIV 2.0 unless given."""

    def __init__(self, mode, ldiv=0x200, ctrl=0, sync=0):
        self.lane = Lane()
        self.lane.write_cfg(0, ldiv)
        if ctrl:
            self.lane.write_cfg(5, ctrl)
        if sync:
            self.lane.write_cfg(6, sync)
        self.out = []          # (p, n, oe) visible in the next clock
        self.status = []
        # The mode write and any command a test gives before its first
        # step() act at the end of clock 0, so the first TX boundary is in
        # clock 1.
        self.lane.write_mode(mode)

    def step(self, rx_p=0, rx_n=0):
        self.lane.step(rx_p, rx_n)
        ln = self.lane
        self.out.append((ln.tx_p, ln.tx_n, ln.tx_oe))
        self.status.append(ln.status())

    def run(self, clocks, rx=None):
        for _ in range(clocks):
            self.step(*(rx() if rx else (0, 0)))

    def feed_bits(self, bits, clocks_per_push=1):
        """Queue bits as room allows, one push per clock."""
        bits = list(bits)
        while bits:
            if self.lane.tx_room >= 8:
                chunk, bits = bits[:8], bits[8:]
                self.lane.push_tx(sum(b << i for i, b in enumerate(chunk)),
                                  len(chunk))
            self.step()

    def symbols(self, first, count, period=2):
        """Line values (p) of `count` symbols, the first one sent at the
        boundary in clock `first`."""
        return [self.out[first + k * period][0] for k in range(count)]


# ---------------------------------------------------------- bit clock, queue

def test_first_boundary_and_period():
    r = Rig(TX_EN)
    r.lane.push_tx(0b0101, 4)          # also acts at the end of clock 0
    r.run(10)
    # Boundaries at 1, 3, 5, 7 (LDIV 2.0, first in the first tx_en clock).
    assert [o[0] for o in r.out[1:9]] == [1, 1, 0, 0, 1, 1, 0, 0]


def test_fractional_ldiv_and_minimum():
    r = Rig(TX_EN, ldiv=0x280)          # 2.5 clocks per bit
    r.lane.push_tx(0xAAAA, 16)          # first bit 0: the idle 1 changes
    r.run(30)
    p = [o[0] for o in r.out]
    changes = [c for c in range(1, 30) if p[c] != p[c - 1]]
    # The engine divider rule: boundaries at 1, 3, 6, 8, 11, 13, ...
    assert changes[:6] == [1, 3, 6, 8, 11, 13]
    r = Rig(TX_EN, ldiv=0x100)          # below 2.0 acts as 2.0
    r.lane.push_tx(0x5555, 8)
    r.run(12)
    p = [o[0] for o in r.out]
    assert [c for c in range(2, 12) if p[c] != p[c - 1]] == [3, 5, 7, 9, 11]


def test_queue_order_lsb_first_and_room():
    r = Rig(0)
    r.lane.push_tx(0b1101, 4)
    r.lane.push_tx(0xFFFFF, 20)
    r.step()
    assert r.lane.tx_room == 8
    assert (r.status[-1] >> TX_READY) & 1
    r.lane.push_tx(1, 1)
    r.step()
    assert r.lane.tx_room == 7 and not (r.status[-1] >> TX_READY) & 1
    r.lane.write_mode(TX_EN)
    r.step()                            # clock 3; first boundary in 4
    r.run(8)
    assert r.symbols(4, 4) == [1, 0, 1, 1]


def test_bit_queued_into_empty_queue_waits_for_a_boundary():
    r = Rig(TX_EN)
    r.run(1)                            # clock 0
    r.lane.push_tx(0, 1)                # in clock 1, a boundary: idle
    r.run(5)
    assert [o[0] for o in r.out[1:6]] == [1, 1, 0, 0, 1]


# ---------------------------------------------------------- line, oe, idle

def test_usb_end_of_packet_and_oe():
    r = Rig(TX_EN | DIFF)
    ln = r.lane
    ln.push_tx(0b01, 2)
    ln.write_line(1)                    # se0
    ln.push_tx(0, 2)
    ln.write_line(2)                    # idle
    ln.push_tx(0, 1)
    ln.write_line(0)                    # normal
    r.run(14)
    sym = [r.out[1 + 2 * k] for k in range(7)]
    assert sym == [(1, 0, 1), (0, 1, 1), (0, 0, 1), (0, 0, 1), (1, 0, 1),
                   (1, 0, 0), (1, 0, 0)]


def test_line_override_on_empty_queue_from_next_boundary():
    r = Rig(TX_EN)
    r.run(3)
    r.lane.write_line(1)                # se0, in clock 3 (a boundary)
    r.run(4)
    assert r.out[3] == (1, 0, 0)        # acts from the next boundary
    assert r.out[5] == (0, 0, 1)
    assert (r.status[-1] >> TX_IDLE) & 1   # nothing queued


def test_tx_idle_after_last_period():
    r = Rig(TX_EN)
    r.lane.push_tx(0b11, 2)             # boundaries 1 and 3, idle at 5
    r.run(6)
    idle = [(s >> TX_IDLE) & 1 for s in r.status]
    assert idle[:6] == [0, 0, 0, 0, 0, 1]


def test_tx_inv_not_on_se0():
    r = Rig(TX_EN | TX_INV | DIFF)
    r.lane.push_tx(0b10, 2)
    r.lane.write_line(1)
    r.lane.push_tx(0, 1)
    r.lane.write_line(0)
    r.run(8)
    assert [r.out[c] for c in (1, 3, 5, 7)] == [
        (1, 0, 1), (0, 1, 1), (0, 0, 1), (0, 1, 0)]


# ---------------------------------------------------------- stuffing, codecs

def test_stuff_six_ones_and_after_last_bit():
    r = Rig(TX_EN | STUFF, ctrl=6 << 8)        # USB: 6 ones
    r.lane.push_tx(0xFF, 8)
    r.run(24)
    assert r.symbols(1, 11) == [1, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1]
    r = Rig(TX_EN | STUFF, ctrl=6 << 8)
    r.lane.push_tx(0x3F, 6)                    # the stuff bit is still sent
    r.run(20)
    assert r.symbols(1, 8) == [1, 1, 1, 1, 1, 1, 0, 1]
    assert r.out[13][2] == 1 and r.out[15][2] == 0


def test_stuff_identical_bits_new_run_after_stuff():
    r = Rig(TX_EN | STUFF, ctrl=(5 << 8) | (2 << 12))   # CAN: 5 identical
    bits = [1, 1, 1, 1, 1, 0, 0, 0, 0, 1]
    r.lane.push_tx(sum(b << i for i, b in enumerate(bits)), len(bits))
    r.run(30)
    # The stuff 0 starts a run of one zero; four data zeros make five.
    assert r.symbols(1, 12) == [1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 1, 1]


def test_stuff_zeros_kind_ignores_ones():
    r = Rig(TX_EN | STUFF, ctrl=(3 << 8) | (1 << 12))
    r.lane.push_tx(0b0001000111, 10)
    r.run(30)
    assert r.symbols(1, 11) == [1, 1, 1, 0, 0, 0, 1, 1, 0, 0, 0]


def test_nrzi_zero_is_a_transition_and_restarts_at_idle():
    r = Rig(TX_EN | NRZI)
    r.lane.push_tx(0b0010, 4)                  # bits 0 1 0 0
    r.lane.write_line(2)
    r.lane.push_tx(0, 1)                       # forced idle symbol
    r.lane.write_line(0)
    r.lane.push_tx(0b0, 1)
    r.run(16)
    assert r.symbols(1, 6) == [0, 0, 1, 0, 1, 0]


def test_manchester_both_conventions():
    for codec, first_of_0 in ((MAN_IEEE, 1), (MAN_THOMAS, 0)):
        r = Rig(TX_EN | codec)
        r.lane.push_tx(0b10, 2)
        r.run(12)
        halves = r.symbols(1, 6)
        assert halves[:4] == [first_of_0, 1 - first_of_0,
                              1 - first_of_0, first_of_0]
        assert halves[4:] == [1, 1]            # idle lasts two periods


# ---------------------------------------------------------- TX CRC

def run_tx(mode, bits, preset=CRC16_USB, ctrl_extra=0, emit=True, clocks=None):
    r = Rig(mode | TX_EN | CRC_TX)
    set_preset(r.lane, 0, preset, ctrl_extra)
    r.lane.crc_reset(1)
    r.feed_bits(bits)
    if emit:
        r.lane.crc_emit()
    r.run(clocks or 2 * (len(bits) + preset['width']) + 10)
    return r


def test_tx_crc16_usb_check_value():
    r = run_tx(0, lsb_bits(CHECK))
    line = r.symbols(1, 72 + 16)
    assert line[:72] == lsb_bits(CHECK)
    assert line[72:] == [(0xB4C8 >> i) & 1 for i in range(16)]


def test_tx_crc15_can_check_value():
    r = run_tx(0, msb_bits(CHECK), CRC15_CAN)
    line = r.symbols(1, 72 + 15)
    assert line[72:] == [(0x059E >> (14 - i)) & 1 for i in range(15)]


def test_emit_waits_and_blocks_a_second_emit():
    r = Rig(TX_EN | CRC_TX)
    set_preset(r.lane, 0, CRC5_USB)
    r.lane.crc_reset(1)
    r.lane.push_tx(0xFF, 8)
    r.lane.crc_emit()
    r.step()
    assert r.lane.crc_emit_ready() == 0
    r.run(40)
    assert r.lane.crc_emit_ready() == 1


def test_bits_after_emit_not_fed():
    r = Rig(TX_EN | CRC_TX)
    set_preset(r.lane, 0, CRC16_USB)
    r.lane.crc_reset(1)
    r.feed_bits(lsb_bits(CHECK))
    r.lane.crc_emit()
    r.step()
    r.feed_bits(lsb_bits(b'\xA5\x5A'))
    r.run(80)
    r.lane.crc_emit()                  # same register: not fed since
    r.run(60)
    crc = [(0xB4C8 >> i) & 1 for i in range(16)]
    line = r.symbols(1, 72 + 16 + 16 + 16)
    assert line[72:88] == crc
    assert line[88:104] == lsb_bits(b'\xA5\x5A')
    assert line[104:120] == crc


def test_tx_reset_marker_waits_for_queued_packet():
    # Packet 1 is still queued when the reset for packet 2 is issued.
    r = Rig(TX_EN | CRC_TX)
    set_preset(r.lane, 0, CRC5_USB)
    a, b = [1, 0, 1, 1, 0, 0, 1, 0], [0, 1, 1, 1, 0, 1, 0, 0]
    r.lane.crc_reset(1)
    r.lane.push_tx(sum(x << i for i, x in enumerate(a)), 8)
    r.lane.crc_emit()
    r.lane.crc_reset(1)
    r.lane.crc_reset(1)                # several resets act as one
    r.lane.push_tx(sum(x << i for i, x in enumerate(b)), 8)
    r.step()
    while not r.lane.crc_emit_ready():   # an engine stalls here
        r.step()
    r.lane.crc_emit()
    r.run(60)
    line = r.symbols(1, 26)
    assert line[:8] == a and line[13:21] == b
    assert line[8:13] == crc_ref_bits(a, CRC5_USB)
    assert line[21:26] == crc_ref_bits(b, CRC5_USB)


def crc_ref_bits(bits, p):
    """Independent reference: the textbook MSB-first CRC on the bit list,
    for checking CRCs that have no catalogue check value."""
    w = p['width']
    poly = p['poly'] >> (32 - w)
    reg = p['init'] >> (32 - w)
    for b in bits:
        fb = ((reg >> (w - 1)) & 1) ^ b
        reg = (reg << 1) & ((1 << w) - 1)
        if fb:
            reg ^= poly
    reg ^= p['xorout'] >> (32 - w)
    return [(reg >> (w - 1 - i)) & 1 for i in range(w)]


def test_crc_ref_matches_catalogue():
    bits = lsb_bits(CHECK)
    assert crc_ref_bits(bits, CRC5_USB) == [(0x19 >> i) & 1 for i in range(5)]


# ---------------------------------------------------------- RX

def loop_rig(mode, ctrl=0, sync=0, ldiv=0x200):
    """Loop mode; rx arm in clock 1, after the mode write of clock 0."""
    r = Rig(mode | TX_EN | RX_EN | LOOP, ldiv=ldiv, ctrl=ctrl, sync=sync)
    r.step()
    r.lane.rx_arm()
    r.step()
    return r


def find(seq, sub):
    for k in range(len(seq) - len(sub) + 1):
        if seq[k:k + len(sub)] == sub:
            return k
    return -1


def test_loop_nrz_rx_buffer_and_avail():
    r = loop_rig(0)
    r.lane.push_tx(0xA5, 8)
    r.run(30)
    assert r.lane.rx_count >= 8
    # Bits before the queued ones are idle ones (line 1) after arm.
    data = r.lane.rx_data
    bits = [(data >> i) & 1 for i in range(r.lane.rx_count)]
    assert find(bits, [1, 1, 0, 1, 0, 0, 1, 0, 1]) >= 0   # idle, then A5
    assert (r.status[-1] >> RX_AVAIL) & 1


def test_take_rx():
    r = loop_rig(0)
    r.lane.push_tx(0xF0, 8)
    r.run(30)
    n = r.lane.rx_count
    v = r.lane.rx_data
    r.lane.take_rx(3)
    r.step()
    assert r.lane.rx_count <= n - 3 + 1
    assert r.lane.rx_data & 1 == (v >> 3) & 1


def nrz_wave(bits, period, start_idle=20, jitter=None):
    wave = [1] * start_idle
    for k, b in enumerate(bits):
        n = period + (jitter[k % len(jitter)] if jitter else 0)
        wave += [b] * n
    return wave + [1] * (4 * period)


def run_rx(mode, wave, ctrl=0, sync=0, ldiv=0x800, arm_at=2):
    r = Rig(mode | RX_EN, ldiv=ldiv, ctrl=ctrl, sync=sync)
    for c, v in enumerate(wave):
        if c == arm_at:
            r.lane.rx_arm()
        r.step(v, 1 - v)
    return r


def rx_bits(lane):
    return [(lane.rx_data >> i) & 1 for i in range(lane.rx_count)]


def test_rx_nrz_external_with_jitter():
    sent = [0, 1, 1, 0, 1, 0, 0, 0, 1, 1, 1, 0]
    for jitter in (None, [1, -1, 0, 1, -1, -1]):
        r = run_rx(0, nrz_wave(sent, 8, jitter=jitter), sync=left(1, 1) | 0)
        got = rx_bits(r.lane)
        k = got.index(0)
        assert got[k:k + len(sent)] == sent, jitter


def test_rx_sync_usb_nrzi_and_destuff():
    # Sync KJKJKJKK is NRZI 00000001. Its last 1 starts the stuff run, so
    # five data ones make six and a stuff 0 follows (USB, arch 4.5).
    data = [1, 1, 1, 1, 1, 1, 1, 0]
    line_bits = [0] * 7 + [1] + data[:5] + [0] + data[5:]   # stuffed
    level, wave = 1, [1] * 24
    for b in line_bits:
        if b == 0:
            level ^= 1
        wave += [level] * 8
    wave += [level] * 40
    r = run_rx(NRZI | SYNCM | STUFF, wave, ctrl=6 << 8,
               sync=(0xFF << 16) | 0x01)
    assert (r.status[-1] >> SYNC) & 1
    assert rx_bits(r.lane)[:8] == data
    assert not (r.status[-1] >> STUFF_ERR) & 1


def test_rx_stuff_error():
    bits = [0] * 7 + [1] + [1] * 8                # seven ones, no stuff bit
    level, wave = 1, [1] * 24
    for b in bits:
        if b == 0:
            level ^= 1
        wave += [level] * 8
    wave += [level] * 24
    r = run_rx(NRZI | SYNCM | STUFF, wave, ctrl=6 << 8,
               sync=(0xFF << 16) | 0x01)
    assert (r.status[-1] >> STUFF_ERR) & 1


def test_sync_ignores_bits_from_before_arm():
    # A pattern that needs 4 bits must not match with 2 bits since arm.
    r = loop_rig(SYNCM, sync=(0xF << 16) | 0b1111)
    assert not (r.status[-1] >> SYNC) & 1
    r.run(10)          # idle ones arrive: four of them match after arm
    assert (r.status[-1] >> SYNC) & 1


def test_sync_off_accepts_at_once():
    r = loop_rig(0)
    assert (r.status[-1] >> SYNC) & 1


def xfer(r, tx_bits, n_rx, take=True, stop_at=None):
    """Queue tx_bits as room allows and collect received bits, taking 8 at
    a time as an engine would, until n_rx bits have arrived (or until clock
    `stop_at`). Returns (bits, clock, status, crc) at the clock the last
    of them arrived: later idle bits keep arriving in NRZ and NRZI."""
    pending, got = list(tx_bits), []
    for _ in range(20000):
        if pending and r.lane.tx_room >= 8:
            chunk, pending = pending[:8], pending[8:]
            r.lane.push_tx(sum(b << i for i, b in enumerate(chunk)),
                           len(chunk))
        if take and r.lane.rx_count >= 8:
            got += rx_bits(r.lane)[:8]
            r.lane.take_rx(8)
        r.step()
        clock = len(r.out) - 1
        done = (clock == stop_at if stop_at is not None
                else len(got) + r.lane.rx_count >= n_rx)
        if done:
            bits = (got + rx_bits(r.lane))[:n_rx]
            return bits, clock, r.status[-1], r.lane.crc_read()
    raise AssertionError('no bits')


def sync_rig(mode, preset, rx_reset=2, ctrl=0):
    r = loop_rig(mode | CRC_RX | SYNCM, sync=(0xFF << 16) | 0x7E, ctrl=ctrl)
    set_preset(r.lane, 0, CRC16_USB)
    set_preset(r.lane, 1, preset)
    r.lane.crc_reset(rx_reset)
    return r


FLAG = [0, 1, 1, 1, 1, 1, 1, 0]          # 0x7E, symmetric in line order


def test_rx_crc16_check_value_and_crc_ok():
    data = lsb_bits(CHECK)
    crc = [(0xB4C8 >> i) & 1 for i in range(16)]
    r = sync_rig(0, CRC16_USB)
    bits, _, status, value = xfer(r, FLAG + data, 72)
    assert bits == data and value == 0xB4C8
    assert not (status >> CRC_OK) & 1
    r = sync_rig(0, CRC16_USB)
    bits, _, status, _ = xfer(r, FLAG + data + crc, 88)
    assert bits == data + crc and (status >> CRC_OK) & 1


def test_rx_crc32_and_crc15():
    for p, bits, val in ((CRC32, lsb_bits(CHECK), 0xCBF43926),
                         (CRC15_CAN, msb_bits(CHECK), 0x059E)):
        r = sync_rig(0, p, rx_reset=2 | 4)
        got, _, _, value = xfer(r, FLAG + bits, 72)
        assert got == bits and value == val, hex(value)


def test_rx_full_drops_bits_but_feeds_crc():
    data = lsb_bits(CHECK)
    _, clock, _, _ = xfer(sync_rig(0, CRC16_USB), FLAG + data, 72)
    r = sync_rig(0, CRC16_USB)
    _, _, _, value = xfer(r, FLAG + data, 72, take=False, stop_at=clock)
    assert r.lane.rx_count == 32
    assert rx_bits(r.lane) == data[:32]
    assert value == 0xB4C8


def test_rx_idle_counts_bit_periods():
    e = 60
    wave = [1] * e + [0] * 8 + [1] * 60
    r = Rig(RX_EN, ldiv=0x800, ctrl=4 << 16)
    idle = []
    for v in wave:
        r.step(v, 0)
        idle.append((r.status[-1] >> RX_IDLE) & 1)
    assert idle[e - 1] == 1 and idle[e] == 0
    # The next edge is at e + 8; four periods of 8 after it RX_IDLE returns.
    assert idle[e + 8 + 4 * 8 + 1] == 1 and idle[e + 8 + 3 * 8] == 0


def test_se0_status_needs_diff():
    r = Rig(RX_EN | DIFF)
    r.step(1, 0)                       # the mode acts at the end of clock 0
    r.step(0, 0)
    assert (r.status[-1] >> SE0) & 1
    r.step(0, 1)
    assert not (r.status[-1] >> SE0) & 1
    r = Rig(RX_EN)
    r.step(1, 0)
    r.step(0, 0)
    assert not (r.status[-1] >> SE0) & 1


def test_manchester_loop_aligns_from_preamble():
    for codec in (MAN_IEEE, MAN_THOMAS):
        # Preamble 1010..., then a start delimiter ending 1, 1: the newest
        # bit is pattern bit 0, so the last 8 bits 10101011 read 0xAB.
        r = loop_rig(codec | SYNCM, sync=(0xFF << 16) | 0xAB)
        pre = [1, 0] * 8 + [1, 0, 1, 0, 1, 0, 1, 1]
        data = [0, 1, 1, 0, 0, 1, 0, 1, 1, 1, 0, 0]
        bits, _, status, _ = xfer(r, pre + data, 12)
        assert (status >> SYNC) & 1, codec
        assert bits == data, codec


def test_loop_stuff_nrzi_round_trip():
    data = [1] * 13 + [0, 1, 1, 0] + [1] * 7
    r = loop_rig(NRZI | STUFF | SYNCM, ctrl=6 << 8, sync=(0xFF << 16) | 0x01)
    bits, _, status, _ = xfer(r, [0] * 7 + [1] + data, len(data))
    assert bits == data
    assert not (status >> STUFF_ERR) & 1


# ---------------------------------------------------------- presets (4.5)

def preset_rig():
    r = loop_rig(CRC_TX | CRC_RX | SYNCM, sync=(0xFF << 16) | 0x7E)
    set_preset(r.lane, 0, CRC16_USB)
    set_preset(r.lane, 1, CRC5_USB)
    r.step()
    return r


def test_presets_reset_to_a():
    r = preset_rig()
    assert r.lane.tx_preset == 0 and r.lane.rx_preset == 0


def test_rx_preset_b_at_once():
    r = preset_rig()
    r.lane.write_cfg(9, left(0x0B, 5))         # B init 01011, xorout 1F
    r.lane.crc_reset(2 | 4)                    # rx, preset b
    r.step()
    # IN crc with B: (01011 ^ 11111) = 10100, reflected over 5 bits 00101.
    assert r.lane.crc_read() == 0b00101
    r.lane.crc_reset(2)                        # rx, preset a: 0xFFFF ^ 0xFFFF
    r.step()
    assert r.lane.crc_read() == 0


def test_rx_preset_b_check_value_and_residue():
    data = lsb_bits(CHECK)
    crc5 = [(0x19 >> i) & 1 for i in range(5)]
    r = sync_rig(0, CRC5_USB, rx_reset=2 | 4)
    _, _, _, value = xfer(r, FLAG + data, 72)
    assert value == 0x19                         # B's width and reflection
    r = sync_rig(0, CRC5_USB, rx_reset=2 | 4)
    _, _, status, _ = xfer(r, FLAG + data + crc5, 77)
    assert (status >> CRC_OK) & 1                # B's residue
    r = sync_rig(0, CRC5_USB, rx_reset=2)        # preset A: CRC16
    _, _, _, value = xfer(r, FLAG + data, 72)
    assert value == 0xB4C8


def test_tx_preset_travels_with_the_marker():
    # Packet 1 uses A (CRC16); the reset to B is issued while it is queued.
    r = Rig(TX_EN | CRC_TX)
    set_preset(r.lane, 0, CRC16_USB)
    set_preset(r.lane, 1, CRC5_USB)
    a, b = [1, 0, 1, 1, 0, 0, 1, 0], [0, 1, 1, 1, 0, 1, 0, 0]
    r.lane.crc_reset(1)
    r.lane.push_tx(sum(x << i for i, x in enumerate(a)), 8)
    r.lane.crc_emit()
    r.lane.crc_reset(1)                        # A again ...
    r.lane.crc_reset(1 | 4)                    # ... then B: the last wins
    r.lane.push_tx(sum(x << i for i, x in enumerate(b)), 8)
    r.step()
    r.run(40)
    r.lane.crc_emit()
    r.run(60)
    line = r.symbols(1, 8 + 16 + 8 + 5)
    assert line[8:24] == crc_ref_bits(a, CRC16_USB)
    assert line[24:32] == b
    assert line[32:37] == crc_ref_bits(b, CRC5_USB)


def test_tx_preset_waits_for_its_bit():
    # A TX reset to B with no bit queued after it has not acted yet, so the
    # emit after the queued packet still uses A (isa.md 4.5, TX).
    r = Rig(TX_EN | CRC_TX)
    set_preset(r.lane, 0, CRC16_USB)
    set_preset(r.lane, 1, CRC5_USB)
    a = [1, 0, 1, 1, 0, 0, 1, 0]
    r.lane.crc_reset(1)
    r.lane.push_tx(sum(x << i for i, x in enumerate(a)), 8)
    r.step()
    r.run(5)                                   # the packet is being sent
    r.lane.crc_reset(1 | 4)
    r.lane.crc_emit()
    r.run(60)
    assert r.symbols(1, 8 + 16)[8:] == crc_ref_bits(a, CRC16_USB)


def test_second_emit_repeats_the_crc():
    # B-02 (V-42): the TX CRC is not fed after an emit (architecture.md
    # 4.5), so a second emit with no TX reset between sends the same CRC.
    # The final XOR makes the CRC 01101: it starts with a 0, after the
    # idle line, and differs from the final XOR sent alone.
    a = [1, 1, 1]
    raw = crc_ref_bits(a, dict(CRC5_USB, xorout=0))
    want = [0, 1, 1, 0, 1]
    x = 0
    for i in range(5):
        x = x << 1 | (raw[i] ^ want[i])
    assert x != 0b01101
    p = dict(CRC5_USB, xorout=left(x, 5))
    r = Rig(TX_EN | CRC_TX)
    set_preset(r.lane, 0, p)
    r.lane.crc_reset(1)
    r.lane.push_tx(0b111, 3)
    r.lane.crc_emit()
    r.step()
    r.run(40)
    r.lane.crc_emit()
    r.run(40)
    line = r.symbols(1, 40)
    assert line[3:8] == want == crc_ref_bits(a, p)
    rest = line[8:]
    while rest and rest[0] == 1:        # the idle line between the emits
        rest = rest[1:]
    assert rest[:5] == want


def test_rx_reset_does_not_change_tx_preset():
    r = preset_rig()
    r.lane.crc_reset(2 | 4)
    r.step()
    assert r.lane.tx_preset == 0 and r.lane.rx_preset == 1


def test_engine_crc_reset_rx_preset_b_in_crc():
    # Engine level: `lane crc reset rx preset b` then `in crc` reads B.
    m = model.Model()
    for addr, v in ((1, CRC16_USB['poly']), (2, CRC16_USB['init']),
                    (3, CRC16_USB['xorout']), (5, 16 | 1 << 5),
                    (8, CRC5_USB['poly']), (9, left(0x0A, 5)),
                    (10, 0), (12, 5 | 1 << 5)):
        m.lanes[0].write_cfg(addr, v)
    p = asm.assemble_one('.program t\nlane crc reset rx preset b\n'
                         'in crc, 32\nmov x, isr\nlane crc reset rx\n'
                         'in crc, 32\nhalt\n')
    m.load_program(0, p, start=True)
    m.run(60)
    eng = m.engines[0]
    # B: init 0b01010, reflected over 5 bits 0b01010; A: 0xFFFF ^ 0xFFFF.
    assert eng.x == 0x0A and eng.isr == 0 and m.lanes[0].rx_preset == 0
    m2 = model.Model()
    for addr, v in ((8, CRC5_USB['poly']), (9, left(0x0B, 5)), (12, 5)):
        m2.lanes[0].write_cfg(addr, v)
    p = asm.assemble_one('.program t\nlane crc reset rx preset b\n'
                         'in crc, 32\nhalt\n')
    m2.load_program(0, p, start=True)
    m2.run(40)
    assert m2.engines[0].isr == 0x0B            # B, not reflected


# ------------------------------------------- DPLL as measured on the RTL
# The spec leaves the DPLL's clock-level timing open (architecture.md 4.5:
# "within a quarter period", "at the middle of the period"). These tests
# pin the timing the RTL showed when probed (ai-log V-33 to V-37); the
# numbers are measurements, not derived from the model.

def rx_sample_clocks(ldiv, edge=40, clocks=80):
    """Clocks in which a bit enters the RX buffer: line 1, then 0 from
    `edge`; RX_IDLE is always 1 (IDLE_BITS 0), so the edge is used."""
    r = Rig(RX_EN, ldiv=ldiv)
    r.lane.rx_arm()
    out = []
    for c in range(clocks):
        before = r.lane.rx_count
        r.step(1 if c < edge else 0, 0)
        if r.lane.rx_count > before and c >= edge:
            out.append(c - edge)
    return out


def test_dpll_sample_points_after_an_edge():
    # V-37: offsets from the edge clock of the clocks that sample a bit.
    measured = {
        0x200: [1, 3, 5],
        0x280: [1, 4, 6, 9, 11],
        0x2C0: [1, 4, 7, 10, 12, 15],
        0x300: [2, 5, 8, 11],
        0x400: [2, 6, 10],
        0x5C0: [3, 9, 15, 21, 26, 32],
        0x800: [4, 12, 20],
    }
    for ldiv, offsets in measured.items():
        got = rx_sample_clocks(ldiv)
        assert got[:len(offsets)] == offsets, (hex(ldiv), got)


def rx_idle_back(ldiv, k, first=30, clocks=90):
    """IDLE_BITS 3. A used edge at `first` (RX_IDLE is 1 before it), then
    an edge `k` clocks later. Returns the first clock after which RX_IDLE
    is 1 again."""
    r = Rig(RX_EN, ldiv=ldiv, ctrl=3 << 16)
    for c in range(clocks):
        r.step(0 if first <= c < first + k else 1, 0)
        if c > first + k and (r.status[-1] >> RX_IDLE) & 1:
            return c
    return None


def test_dpll_edge_window():
    # V-35: the clock after which RX_IDLE comes back shows whether the
    # second edge restarted the period. Measured on the RTL for LDIV 2.5,
    # 4.0, 5.75 and 8.0 (edge pairs k clocks apart).
    measured = {
        0x5C0: {1: 48, 2: 47, 3: 47, 4: 47, 5: 52, 6: 53, 7: 54, 8: 53,
                9: 53, 10: 53, 11: 58},
        0x280: {1: 37, 2: 40, 3: 40, 4: 40, 5: 42, 6: 42, 7: 45},
        0x400: {1: 43, 2: 42, 3: 42, 4: 46, 5: 47, 6: 46, 7: 46},
        0x800: {1: 55, 2: 56, 3: 54, 7: 61, 8: 62, 9: 63, 10: 64, 11: 62},
    }
    for ldiv, table in measured.items():
        for k, back in table.items():
            assert rx_idle_back(ldiv, k) == back, (hex(ldiv), k)


def test_idle_count_resets_to_255_and_the_line_to_idle():
    # V-49 (replaces V-32): the RTL resets the idle count to 255 and the
    # previous line value to 1. A line high after reset is no edge, so
    # RX_IDLE is 1 even with IDLE_BITS 200. A line low after reset is an
    # edge in clock 0 (RX still off), which clears the count: with LDIV
    # 3.0 and IDLE_BITS 3, RX_IDLE comes back after clock 7 (periods end in
    # 1, 4 and 7). V-32 measured the second case only.
    high = Rig(RX_EN, ldiv=0x300, ctrl=200 << 16)
    high.run(20, rx=lambda: (1, 0))
    assert all((st >> RX_IDLE) & 1 for st in high.status)
    low = Rig(RX_EN, ldiv=0x300, ctrl=3 << 16)
    low.run(10)
    assert [(st >> RX_IDLE) & 1 for st in low.status] == [0] * 7 + [1] * 3


def rx_idle_after_rx_off(off, on, k, clocks=60):
    """LDIV 3.0, IDLE_BITS k, RX on from clock 1, a used edge in clock 10
    (periods then end in 13, 16, 19, 22, ...). MODE writes turn RX off at
    the end of clock `off` and on at the end of clock `on`. Returns the
    first clock after which RX_IDLE is 1 again."""
    r = Rig(RX_EN, ldiv=0x300, ctrl=k << 16)
    for c in range(clocks):
        if c == off:
            r.lane.write_mode(0)
        if c == on:
            r.lane.write_mode(RX_EN)
        r.step(1 if c >= 10 else 0, 0)
        if c > 10 and (r.status[-1] >> RX_IDLE) & 1:
            return c
    return None


def test_rx_off_restarts_the_dpll_phase():
    # V-49: while RX is off the DPLL phase restarts, so the first clock with
    # RX on ends a period, and the idle count counts it. The model first
    # held the phase (lockstep core, seed 1, scenario 9, clock 4023).
    # Measured on the RTL: the clocks after which the count reaches k.
    measured = {
        (20, 21): [13, 16, 19, 22, 25, 28],
        (21, 22): [13, 16, 19, 23, 26, 29],
        (19, 20): [13, 16, 19, 21, 24, 27],
        (20, 30): [13, 16, 19, 31, 34, 37],
    }
    for (off, on), back in measured.items():
        got = [rx_idle_after_rx_off(off, on, k) for k in range(1, 7)]
        assert got == back, (off, on, got)


def test_edge_with_rx_off_clears_the_idle_count():
    # V-49: an edge while RX is off still clears the idle count. LDIV 3.0,
    # RX off from clock 21 to 28, the line falls in clock 24. Measured on
    # the RTL, RX_IDLE after clocks 18 to 39 for IDLE_BITS 1, 2 and 3.
    measured = {
        1: '1111110000011111111111',
        2: '1111110000000011111111',
        3: '0111110000000000011111',
    }
    for k, want in measured.items():
        r = Rig(RX_EN, ldiv=0x300, ctrl=k << 16)
        for c in range(40):
            if c == 20:
                r.lane.write_mode(0)
            if c == 28:
                r.lane.write_mode(RX_EN)
            r.step(1 if 10 <= c < 24 else 0, 0)
        got = ''.join(str((st >> RX_IDLE) & 1) for st in r.status[18:40])
        assert got == want, (k, got)


def test_rx_arm_drops_the_bit_of_its_clock():
    # V-36: with LDIV 4.0 and a steady line, bits are sampled in clocks 3,
    # 7, 11, ... An rx arm in clock 11 clears the bit sampled in clock 11,
    # so the sync pattern "1 then 0" is not complete when the 0 after the
    # edge in clock 12 arrives (clock 14).
    def run(arm_clock):
        r = Rig(RX_EN | SYNCM, ldiv=0x400, sync=(3 << 16) | 2)
        for c in range(20):
            if c == arm_clock:
                r.lane.rx_arm()
            r.step(1 if c < 12 else 0, 0)
        return (r.status[-1] >> SYNC) & 1
    assert run(10) == 1
    assert run(11) == 0


def test_se0_status_follows_the_inputs_of_its_clock():
    # V-34: SE0 status reads the line inputs of the same clock, before any
    # engine reads the status; present() sets them.
    r = Rig(RX_EN | DIFF)
    r.step(1, 0)
    r.lane.present(0, 0)
    assert (r.lane.status() >> SE0) & 1
    r.lane.present(1, 0)
    assert not (r.lane.status() >> SE0) & 1


def test_bits_queued_without_stuff_restart_the_run():
    # V-28 (RTL): a bit queued while MODE.stuff is 0 resets the run count,
    # so only stuffed bits count. STUFF_N 3, ones: two unstuffed ones, then
    # four stuffed ones; the stuff bit follows the third stuffed one.
    r = Rig(TX_EN, ctrl=3 << 8)
    r.lane.push_tx(0b11, 2)
    r.lane.write_mode(TX_EN | STUFF)
    r.lane.push_tx(0b1111, 4)
    r.run(20)
    assert r.symbols(1, 7) == [1, 1, 1, 1, 1, 0, 1]


def test_tx_inv_reaches_the_line_at_the_next_boundary():
    # V-39 (RTL): the line registers load at TX boundaries only, with
    # tx_inv as MODE has it then. LDIV 4.0: boundaries in 1, 5, 9, ...
    r = Rig(TX_EN, ldiv=0x400)
    r.lane.push_tx(0, 4)
    r.run(2)                         # clocks 0 and 1; zeros from clock 1
    r.lane.write_mode(TX_EN | TX_INV)
    r.run(6)                         # the write acts at the end of clock 2
    assert [o[0] for o in r.out[1:5]] == [0, 0, 0, 0]
    assert r.out[5][0] == 1


# V-50: decoder, destuffer and sync state, measured on the RTL lane with
# iverilog probes (lockstep core, seed 3, scenario 15, clock 390).

def rx_run(line, ctrl, events, ldiv=0x800):
    """RX with the line high for two setup clocks, then line[c] in clock c.
    events maps a clock to ('mode', m) or ('arm',) commands, acting at the
    end of that clock. Returns (rx_count, rx_data) after the last clock."""
    lane = Lane()
    lane.write_cfg(0, ldiv)
    lane.write_cfg(5, ctrl)
    lane.step(1, 0)
    lane.step(1, 0)
    for c, x in enumerate(line):
        for e in events.get(c, []):
            if e[0] == 'mode':
                lane.write_mode(e[1])
            else:
                lane.rx_arm()
        lane.step(x, 0)
    return lane.rx_count, lane.rx_data


def manchester_thomas(bits, half):
    return [v for b in bits for v in [b] * half + [1 - b] * half]


def test_rx_arm_drops_a_held_manchester_half():
    # Samples fall in clocks 5, 12, 20, 28, ...: 5 is a first half, 12 its
    # second. An arm from clock 5 to 11 drops the held first half (the RTL
    # arms after the sample of its clock, V-36), so that bit is lost.
    line = manchester_thomas([1, 0, 0, 1, 1, 0, 1, 0], 8)
    measured = {4: (8, 89), 5: (7, 44), 11: (7, 44), 12: (7, 44),
                20: (6, 23)}
    for arm, want in measured.items():
        got = rx_run(line, 200 << 16,
                     {0: [('mode', RX_EN | MAN_THOMAS)], arm: [('arm',)]})
        assert got == want, (arm, got)


def test_nrzi_previous_sample_resets_to_idle():
    # The first NRZI sample compares with 1, the idle level.
    for first, want in ((0, (3, 0)), (1, (3, 1))):
        line = [first] * 8 + [1 - first] * 8 + [first] * 8
        got = rx_run(line, 200 << 16, {0: [('mode', RX_EN | NRZI), ('arm',)]})
        assert got == want, (first, got)


def test_manchester_half_tracked_through_a_codec_change():
    # NRZ until the switch: the Manchester decoder still takes every
    # sample, so the first Manchester sample can pair with an NRZ one.
    line = [1] * 16 + [0] * 8 + [1] * 8 + [0] * 8
    for sw, want in ((14, (4, 15)), (19, (4, 15)), (20, (4, 11))):
        got = rx_run(line, 200 << 16, {0: [('mode', RX_EN), ('arm',)],
                                       sw: [('mode', RX_EN | MAN_THOMAS)]})
        assert got == want, (sw, got)


def test_stuff_bit_decided_with_the_current_mode():
    # STUFF_N 1, kind zeros. A 0 arrives with STUFF off; STUFF goes on
    # before the next bit, which is then removed as a stuff bit.
    line = [1] * 8 + [0] * 8 + [1] * 16 + [0] * 8 + [1] * 8
    got = rx_run(line, (200 << 16) | (1 << 12) | (1 << 8),
                 {0: [('mode', RX_EN), ('arm',)], 18: [('mode', RX_EN | STUFF)]})
    assert got == (4, 5)


def test_sync_match_needs_sync_set_now():
    # Armed with sync on; sync cleared in MODE before the pattern arrives:
    # SYNC never sets and nothing is stored. Set again in time, it matches.
    pattern = [(0xA5 >> i) & 1 for i in range(7, -1, -1)]
    bits = [0, 1, 1, 0] + pattern + [1, 0, 1, 1, 0, 0, 1, 0]
    line = [1] * 40 + [b for b in bits for _ in range(4)] + [1] * 20

    def run(events):
        lane = Lane()
        for c, x in enumerate(line):
            if c == 0:
                lane.write_cfg(0, 0x400)
            if c == 1:
                lane.write_cfg(6, (0x00FF << 16) | 0x00A5)
            if c == 2:
                lane.write_cfg(5, 200 << 16)
            if c == 10:
                lane.rx_arm()
            if c in events:
                lane.write_mode(events[c])
            lane.step(x, 1 - x)
        return lane.status(), lane.rx_count

    on, off = RX_EN | SYNCM, RX_EN
    assert run({3: on}) == (0x8f, 13)
    assert run({3: on, 20: off}) == (0x83, 0)
    assert run({3: on, 20: off, 60: on}) == (0x8f, 13)
    assert run({3: on, 20: off, 100: on}) == (0x83, 0)


# V-52: TX encoder state across MODE changes, measured on the RTL lane
# (lockstep core, seed 3, scenario 19, clock 3440, and a random lane probe).

def tx_trace(ldiv, events, clocks=48):
    """TX line from clock 0. events maps a clock to commands acting at the
    end of that clock: ('mode', m), ('push', value, n), ('line', s).
    Returns the tx_p and tx_n strings."""
    lane = Lane()
    lane.write_cfg(0, ldiv)
    p = n = ''
    for c in range(clocks):
        for e in events.get(c, []):
            if e[0] == 'mode':
                lane.write_mode(e[1])
            elif e[0] == 'push':
                lane.push_tx(e[1], e[2])
            else:
                lane.write_line(e[1])
        lane.step(1, 0)
        p += str(lane.tx_p)
        n += str(lane.tx_n)
    return p, n


def man_tx(change_at, change, data=0x5a3c):
    """Manchester (G. E. Thomas), LDIV 4.0, 16 bits; symbols start in
    clocks 10, 18, 26, ...; MODE becomes `change` at the end of change_at."""
    return tx_trace(0x400, {1: [('mode', TX_EN | MAN_THOMAS)],
                            2: [('push', data, 16)],
                            change_at: [('mode', change)]})


def test_manchester_symbol_keeps_tx_inv_and_diff_of_its_first_half():
    inv = TX_EN | MAN_THOMAS | TX_INV
    # Set before the symbol of clock 18: it applies from 18.
    assert man_tx(17, inv)[0] == \
        '111111111100001111111100000000111100001111000011'
    # Set in clock 18, mid-symbol: the second half (22) keeps the old
    # tx_inv; the next symbol (26) takes the new one.
    assert man_tx(18, inv)[0] == \
        '111111111100001111000011110000111100001111000011'
    p, n = man_tx(26, TX_EN | MAN_THOMAS | DIFF)
    assert p == '111111111100001111000011111111000011110000111100'
    assert n == '000000000000000000000000000000000000001111000011'


def test_nrzi_level_moves_with_every_data_bit():
    # Manchester, then NRZI from the symbol of clock 22: the NRZI level
    # counts the 0 bits sent in Manchester too.
    p, _ = man_tx(20, TX_EN | NRZI, data=0x5555)
    assert p == '111111111111110000000000001111111100000000111111'


def test_tx_off_drops_the_rest_of_a_manchester_symbol():
    # TX off for clock 21, in the first half of the symbol of clock 18. With
    # TX on again the next symbol starts in clock 22; the second half of the
    # interrupted one is not sent.
    p, _ = tx_trace(0x400, {1: [('mode', TX_EN | MAN_THOMAS)],
                            2: [('push', 0x5a3c, 16)],
                            20: [('mode', MAN_THOMAS)],
                            21: [('mode', TX_EN | MAN_THOMAS)]})
    assert p == '111111111100001111000111110000111100001111000011'


def test_nrzi_level_is_1_after_se0():
    # NRZI: a 0 (level 0), two SE0 symbols, then 0 0 1. After SE0 the level
    # is 1, so the first 0 goes to 0, the second back to 1.
    p, _ = tx_trace(0x200, {1: [('mode', TX_EN | NRZI)],
                            2: [('push', 0, 1)],
                            3: [('line', 1)],
                            4: [('push', 0, 2)],
                            5: [('line', 0)],
                            6: [('push', 0b100, 3)]}, clocks=24)
    assert p == '111100000000111111111111'
