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
