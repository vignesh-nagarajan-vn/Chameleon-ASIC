"""Host frame helpers against docs/host-interface.md section 2 and 3."""

import os

import pytest

from chameleon import asm, host

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UART = os.path.join(ROOT, 'programs', 'uart_tx', 'uart_tx.cham')


def test_write_frame_layout():
    assert host.write_frame(0x1234, [0x11223344, 0xA5]) == [
        0x01, 0x12, 0x34, 0x11, 0x22, 0x33, 0x44, 0x00, 0x00, 0x00, 0xA5]


def test_read_frame_has_turnaround_and_zero_data():
    assert host.read_frame(0x1400, 2) == [0x02, 0x14, 0x00] + [0] * 9


def test_parse_read_skips_header_and_turnaround():
    miso = [0xFF, 0xFF, 0xFF, 0xFF, 0x43, 0x48, 0x00, 0x01, 0xDE, 0xAD, 0xBE, 0xEF]
    assert host.parse_read(miso, 2) == [0x43480001, 0xDEADBEEF]
    with pytest.raises(ValueError):
        host.parse_read(miso, 3)


def test_addresses():
    assert host.engine_addr(0, host.CFG0) == 0x1000
    assert host.engine_addr(3, host.FIFO_STATUS) == 0x10E2
    assert host.global_addr(host.G_HOST_STATUS) == 0x1407
    with pytest.raises(ValueError):
        host.engine_addr(4, 0)
    with pytest.raises(ValueError):
        host.write_frame(0x10000, [])


def test_cfg_words_for_uart_tx():
    prog = asm.assemble_file(UART)[0]
    cfg = prog.config()
    words = host.cfg_words(cfg, div=0x780, pull_bits=8, side_base=4, out_base=4)
    assert words[0] == cfg['entry']
    assert words[1] == cfg['wrap_bottom'] | cfg['wrap_top'] << 16
    assert words[2] == 0x780
    # OUT_RIGHT, IN_RIGHT, PULL_BITS 8, SIDE_BASE 4, SIDE_COUNT 1, OUT_BASE 4
    assert words[3] == 0x1 | 0x2 | 1 << 4 | 4 << 8 | 1 << 12 | 4 << 16


def test_crossbar_addresses_and_route_words():
    # Values from docs/host-interface.md 3.4.
    assert host.xbar_out_addr(5) == 0x1105
    assert host.xbar_bidir_addr(0) == 0x1108
    assert host.xbar_in_addr(3) == 0x1113
    assert host.src_engine(1, 3) == 11
    assert host.src_pass(host.in_pin_uio(7)) == 52
    # The reset map.
    assert host.route(host.src_engine(1, 2), oe_src=host.src_engine(1, 2)) == 0x0A0A
    assert host.input_selects(range(8)) == 0x76543210
    assert host.route(1, oe_src=host.SRC_CONST1, open_drain=True, invert=True) == 0x33F01
    assert host.input_selects([12, None, 3]) == 0xFFFFF3FC


def test_crossbar_filter_words():
    assert host.filter_words({}) == (0, 0)
    assert host.filter_words({0: 1, 4: 8}) == (1 | 4 << 12, 0)
    assert host.filter_words({5: 2, 12: 4}) == (0, 2 | 3 << 21)


@pytest.mark.parametrize('call', [
    lambda: host.xbar_out_addr(6),
    lambda: host.xbar_bidir_addr(8),
    lambda: host.src_engine(4, 0),
    lambda: host.src_pass(13),
    lambda: host.input_selects([13]),
    lambda: host.input_selects([0] * 9),
    lambda: host.filter_words({0: 3}),
    lambda: host.route(64),
])
def test_crossbar_range_errors(call):
    with pytest.raises(ValueError):
        call()


def test_lane_addresses_and_words():
    assert host.lane_addr(0, host.L_DIV) == 0x1200
    assert host.lane_addr(1, host.L_SYNC) == 0x1286
    assert host.src_lane(0) == 32 and host.src_lane(1, n=True) == 35
    assert host.X_LANE_IN == 0x1114
    assert host.lane_input_selects() == 0xFFFF
    assert host.lane_input_selects(lane1_p=0) == 0xF0FF
    assert host.lane_sync(0b10, 2) == 0x0003_0002
    with pytest.raises(ValueError):
        host.lane_addr(2, 0)
    for bad in (7, 13):
        with pytest.raises(ValueError):
            host.lane_addr(0, bad)


def test_lane_crc_preset_b_words():
    # v1.4: preset B at LCFG8-LCFG12 (architecture.md 3.1).
    assert host.lane_addr(1, host.L_CRC_CTRL_B) == 0x128C
    assert host.crc_left(16, 0x8005) == 0x8005_0000
    assert host.crc_left(5, 0x05) == 0x2800_0000
    assert host.crc_left(32, 0x04C11DB7) == 0x04C11DB7
    assert host.lane_crc_preset('b', 16, 0x8005, 0xFFFF, 0xFFFF, 0x800D, refout=True) == [
        (8, 0x8005_0000), (9, 0xFFFF_0000), (10, 0xFFFF_0000), (11, 0x800D_0000), (12, 0x30)]
    assert host.lane_crc_preset('a', 5, 0x05, 0x1F, 0x1F, 0x0C) == [
        (1, 0x2800_0000), (2, 0xF800_0000), (3, 0xF800_0000), (4, 0x6000_0000)]
    assert host.lane_crc_preset('b', 32, 1, 0, 0)[-1] == (12, 0)
    assert host.lane_ctrl(crc_width=5, refout=True, stuff_n=6, idle_bits=8) == 0x0008_0625
    with pytest.raises(ValueError):
        host.lane_crc_preset('c', 16, 0, 0, 0)
    with pytest.raises(ValueError):
        host.crc_left(0, 1)


def test_can_words_line_order():
    # ID 0x400: SOF 0, then ID bit 10 (1) is the second bit on the line.
    w = host.can_words(0x400, [0x80])
    # Line: SOF 0, ID 10000000000, RTR 0, IDE 0, r0 0, DLC 0001.
    assert w[0] & 0x7FFFF == (1 << 1) | (1 << 18)
    assert w[0] >> 24 == 0
    assert w[1] == 1  # 0x80 sends its 1 first
    with pytest.raises(ValueError):
        host.can_words(0x800, [1])


def test_jtag_words_pack_and_unpack():
    tms = [1] * 5 + [0] * 12
    tdi = [0, 1] * 8 + [1]
    w = host.jtag_words(tms, tdi)
    assert len(w) == 2
    assert w[0] & 0x3 == 0b01           # first pair: TMS 1, TDI 0
    assert (w[0] >> 2) & 0x3 == 0b11    # second pair: TMS 1, TDI 1
    assert w[1] & 0x3 == 0b10           # 17th pair: TMS 0, TDI 1
    assert host.jtag_tdo([0x0005_0000, 0x0001_0000], 18) == [1, 0, 1] + [0] * 13 + [1, 0]


def test_uart_rx_frame():
    assert host.uart_rx_frame(0x5A) == (0x5A, False)
    assert host.uart_rx_frame(0x100) == (0, True)       # a break


def test_i2c_target_event():
    assert host.i2c_target_event(0x15A) == ('first', 0x5A)
    assert host.i2c_target_event(0x05A) == ('data', 0x5A)
    assert host.i2c_target_event(0x200) == ('read', None)


def test_i2c_transfer_words():
    # 0xA0 = 1010_0000: OE (pull low) for bits 6, 4 and 3..0, then the ACK
    # slot released. MSB first, so bit 14 is the first SDA bit.
    w = host.i2c_transfer_write(0xA0, start=True)
    assert w == 1 << 15 | 0b0_1011_1110 << 6
    assert host.i2c_transfer_write(0xFF, stop=True) == 1 << 5
    assert host.i2c_transfer_read(True, stop=True) == 1 << 6 | 1 << 5
    assert host.i2c_transfer_result(0x5A << 1) == (0x5A, True)
    assert host.i2c_transfer_result(0x5A << 1 | 1) == (0x5A, False)


@pytest.mark.parametrize('ident, extended, remote, dlc, data', [
    (0x123, False, False, 0, b''), (0x7FF, False, False, 1, b'\x80'),
    (0x400, False, True, 5, b''), (0, False, False, 8, bytes(range(8))),
    (0x18DAF110, True, False, 1, b'\x01'), (0x1FFFFFFF, True, True, 0, b''),
    (1, True, False, 8, b'\xff' * 8), (0x55, False, False, 12, b'12345678')])
def test_can_node_words(ident, extended, remote, dlc, data):
    """The sender's words hold the frame right-aligned at 0x3EF, and the FIFO
    word points at its SOF."""
    addr, words, desc = host.can_node_tx_words(ident, data, extended, remote, dlc)
    assert addr == desc & 0x3FF and addr + len(words) == 0x3F0
    bits = ''.join(f'{w:032b}'[::-1] for w in words)
    skip = 4 * (desc >> 16)
    # The program skips `skip` bits, then one more, and sends 3 with SOF first.
    assert len(bits) % 4 == 0 and skip < 32
    line = bits[skip:].lstrip('1')
    arb = f'{ident >> 18:011b}11{ident & 0x3FFFF:018b}' if extended else f'{ident:011b}'
    assert line == '0' + arb + f'{remote:b}00{dlc:04b}' + ''.join(f'{b:08b}' for b in data)
    assert len(bits) - skip - len(line) == 1


def test_can_needs_60_clocks_a_bit():
    assert host.can_rx_div(60) == 0x100
    with pytest.raises(ValueError):
        host.can_rx_div(59)
