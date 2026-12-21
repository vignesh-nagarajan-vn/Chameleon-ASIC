"""Exercise UART RX with externally generated 8N1 input waveforms."""

import os

import pytest
from hypothesis import given, settings, strategies as st

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UART_RX = os.path.join(ROOT, 'programs', 'uart_rx', 'uart_rx.cham')


def run_uart_rx(data, div, phase, period_scale=1):
    period = 16 * div / 256 * period_scale
    start = 100 + phase

    def line(clock):
        bit = int((clock - start) / period) if clock >= start else -1
        if bit < 0 or bit >= 10 * len(data):
            return 1
        byte, offset = divmod(bit, 10)
        if offset == 0:
            return 0
        if offset == 9:
            return 1
        return (data[byte] >> (offset - 1)) & 1

    m = model.Model()
    (program,) = asm.assemble_file(UART_RX)
    m.load_program(0, program, start=True, div=div, in_base=0, in_right=1,
                   autopush=1, push_bits=32)
    received = []

    def feed(mm):
        mm.pad_in[0] = line(mm.cycle)
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, int(start + (len(data) * 10 + 3) * period), on_clock=feed)
    assert received == data
    assert m.engines[0].status == model.RUNNING


@pytest.mark.parametrize('div', [0x100, 0x200, 0x300, 0x4e2])
@pytest.mark.parametrize('phase', range(8))
def test_receive_back_to_back_frames(div, phase):
    run_uart_rx([0x00, 0xff, 0xa5, 0x5a, 0x01, 0x80], div, phase)


def test_fast_sender_back_to_back_zero_bytes():
    # The old half-bit sampling loop decoded the second byte as 0x80.
    run_uart_rx([0, 0], 0x300, 0, period_scale=0.99)


@pytest.mark.parametrize('phase', range(12))
@pytest.mark.parametrize('scale', [0.99, 1.01])
def test_baud_mismatch_across_start_phases(phase, scale):
    run_uart_rx([0x00, 0xff, 0xa5, 0x5a], 0x300, phase, period_scale=scale)


@settings(max_examples=40, deadline=None)
@given(st.lists(st.integers(0, 255), min_size=1, max_size=5),
       st.integers(0, 11), st.sampled_from([0.99, 1.0, 1.01]))
def test_receive_with_small_baud_mismatch(data, phase, scale):
    run_uart_rx(data, 0x300, phase, period_scale=scale)


def run_line(bits, div, phase=0, period_scale=1):
    """Drive a line given as one level per bit period; return RX words."""
    period = 16 * div / 256 * period_scale
    start = 100 + phase
    m = model.Model()
    (program,) = asm.assemble_file(UART_RX)
    m.load_program(0, program, start=True, div=div, in_base=0, in_right=1,
                   autopush=1, push_bits=32)
    received = []

    def feed(mm):
        bit = int((mm.cycle - start) / period) if mm.cycle >= start else -1
        mm.pad_in[0] = bits[bit] if 0 <= bit < len(bits) else 1
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, int(start + (len(bits) + 3) * period), on_clock=feed)
    assert m.engines[0].status == model.RUNNING
    return received


def frame(byte, stop=1):
    return [0] + [(byte >> i) & 1 for i in range(8)] + [stop]


@pytest.mark.parametrize('div', [0x100, 0x300, 0x4e2])
@pytest.mark.parametrize('phase', range(6))
def test_framing_error_sets_bit_8(div, phase):
    bits = frame(0xa5) + frame(0x3c, stop=0) + [1] + frame(0x5a)
    assert run_line(bits, div, phase) == [0xa5, 0x13c, 0x5a]


@pytest.mark.parametrize('scale', [0.99, 1.0, 1.01])
def test_break_gives_one_framing_error(scale):
    bits = frame(0x81) + [0] * 25 + [1, 1] + frame(0x7e)
    assert run_line(bits, 0x300, 3, scale) == [0x81, 0x100, 0x7e]


def test_good_frames_have_bit_8_clear():
    # Back-to-back frames 1% fast: the stop-bit check must not delay the
    # next start detection.
    data = [0x00, 0x00, 0xff, 0x00]
    bits = sum((frame(b) for b in data), [])
    assert run_line(bits, 0x300, 0, 0.99) == data
