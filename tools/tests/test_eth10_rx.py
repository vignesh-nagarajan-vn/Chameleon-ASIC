"""programs/10base_t/eth10_rx.cham on the golden model, with the link partner
of test/eth10_partner.py as the sender. The chip runs the same program in
test/test_eth10_rx_chip.py."""

import os
import random
import sys

import pytest

from chameleon import asm, host, model
from chameleon.lane import crc_feed

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'test'))
import eth10_partner as partner  # noqa: E402

CLOCK_NS = 1000 / 60
BUFFER = 0x100


def receive(line_edges):
    """Run eth10_rx on the line; returns (RX words, model, program)."""
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', '10base_t', 'eth10_rx.cham'))[0]
    m = model.Model()
    for reg, value in host.eth10_rx_lane_regs():
        m.lane_cfg(1, reg, value)
    m.load_program(1, prog, start=True)
    m.host_push(1, host.eth10_rx_buffer(BUFFER, 0x180))
    todo, level, got = list(line_edges), 0, []
    pipe = [0, 0, 0]                    # pad to lane input: 3 clocks
    for clock in range(int(line_edges[-1][0] / CLOCK_NS) + 1200):
        while todo and todo[0][0] <= (clock - 400) * CLOCK_NS:
            level = todo.pop(0)[1]
        pipe = pipe[1:] + [level]
        m.pad_in[1] = level
        m.lane_in[1] = (pipe[0], 0)
        m.step()
        word = m.host_pop(1)
        if word is not None:
            got.append(word)
    return got, m, prog


def stored(m, length):
    words = m.mem[BUFFER:BUFFER + (length + 3) // 4]
    return b''.join(w.to_bytes(4, 'little') for w in words)[:length]


def test_residue_is_the_crc32_residue_fed_a_zero():
    assert host.ETH10_RX_RESIDUE == crc_feed(0xC704DD7B, 0, 0x04C11DB7)


@pytest.mark.parametrize('length,ppm', [(64, 100), (65, -100), (66, 200), (67, -200)])
def test_frame(length, ppm):
    rng = random.Random(length)
    f = partner.with_fcs(rng.randbytes(length - 4))
    got, m, _ = receive(partner.frame_edges(f, ppm=ppm, jitter_ns=8, rng=rng))
    assert [host.eth10_rx_frame(w, BUFFER) for w in got] == [(length, True, False)]
    assert stored(m, length) == f


def test_flipped_bit_is_an_fcs_error():
    f = bytearray(partner.with_fcs(b'chameleon'))
    f[30] ^= 1
    got, m, _ = receive(partner.frame_edges(f))
    assert [host.eth10_rx_frame(w, BUFFER) for w in got] == [(64, False, False)]
    assert stored(m, 64) == bytes(f)


def test_no_sfd_is_not_delivered():
    # The first octet, 0x02, starts 0, 1: a preamble followed by 1, 1 would
    # be an SFD to any receiver.
    f = partner.with_fcs(b'\x02hameleon')
    got, m, prog = receive(partner.edges(partner.PREAMBLE + b'\x55' + f))
    assert got == [] and m.mem[prog.labels['no_sfd']] == 1


def test_sfd_pattern_in_a_frame_without_sfd_is_an_fcs_error():
    f = partner.with_fcs(b'chameleon')      # 'c' starts 1, 1
    got, _, _ = receive(partner.edges(partner.PREAMBLE + b'\x55' + f))
    assert [host.eth10_rx_frame(w, BUFFER)[1] for w in got] == [False]


def test_link_pulse_is_counted():
    got, m, prog = receive(partner.LINK_PULSE)
    assert got == [] and m.mem[prog.labels['pulses']] == 1
    assert m.mem[prog.labels['no_sfd']] == 0
