"""programs/uart_tx: the model's TX waveform decodes as 8N1 with the bytes
that were sent (isa.md section 6)."""

import os

from hypothesis import given, settings, strategies as st

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
UART = os.path.join(ROOT, 'programs', 'uart_tx', 'uart_tx.cham')


def decode_8n1(line, period):
    """Plain 8N1 decoder: sample mid-bit from each falling edge."""
    out = []
    n = len(line)
    i = 0
    while i < n and line[i] == 0:     # wait for idle before the first frame
        i += 1
    while True:
        while i < n and line[i] == 1:
            i += 1
        if i >= n or i + 9.5 * period >= n:
            return out
        start = i

        def at(bit):
            return line[int(start + (bit + 0.5) * period)]
        assert at(0) == 0, 'start bit glitch at clock %d' % start
        byte = 0
        for b in range(8):
            byte |= at(1 + b) << b
        assert at(9) == 1, 'framing error at clock %d' % start
        out.append(byte)
        i = int(start + 9.5 * period)


def run_uart(data, div, clocks=None):
    m = model.Model()
    (p,) = asm.assemble_file(UART)
    m.load_program(0, p, start=True, div=div, pull_bits=8, out_right=1,
                   side_base=0, out_base=0)
    pending = list(data)

    def feed(mm):
        while pending and mm.host_push(0, pending[0]):
            pending.pop(0)

    period = 8.0 * div / 256        # clocks per bit: 2 ticks of DIV slots
    if clocks is None:
        clocks = int((len(data) + 2) * 10 * period + 64)
    tr = sim.run(m, clocks, engines=(0,), on_clock=feed)
    run_uart.trace = tr
    return tr.pin(0, 0), period, m


@settings(max_examples=60, deadline=None)
@given(st.lists(st.integers(0, 255), min_size=1, max_size=8),
       st.integers(0x100, 0x1800))
def test_uart_bytes_round_trip(data, div):
    line, period, m = run_uart(data, div)
    assert decode_8n1(line, period) == data
    assert m.engines[0].status == model.RUNNING
    assert line[-1] == 1                       # back to idle


def test_uart_115200():
    div = int(round(60e6 / (8 * 115200) * 256))   # 16.8 fixed point
    data = list(b'Chameleon\x00\xff\x55')
    line, period, _ = run_uart(data, div)
    assert decode_8n1(line, period) == data


def test_uart_exact_bit_timing():
    # Integer DIV: every bit lasts exactly 2 ticks = 8 * DIV clocks.
    d = 3
    line, period, _ = run_uart([0x55, 0x55], d * 0x100)
    oe = run_uart.trace.oe[0]
    edges = [c for c in range(1, len(line)) if line[c] != line[c - 1]]
    # Start in slot clock 0, first tick at clock 4 (R11): `set pindirs side
    # 1` drives pin and enable, at the pad 2 clocks later. Tick k is at
    # clock 4 + 4 * d * k; the start bit (`set x` side 0) is tick 2.
    assert edges[0] == 6
    assert [c for c in range(1, len(oe)) if oe[c] != oe[c - 1]] == [6]
    assert edges[1] == 4 + 8 * d + 2
    # 0x55 back to back: every bit toggles, 10 bits per frame, stop bit
    # then start bit with no idle in between.
    gaps = [b - a for a, b in zip(edges[1:], edges[2:])]
    assert gaps[:19] == [8 * d] * 19


def test_uart_idles_high_without_data():
    line, _, m = run_uart([], 0x200, clocks=400)
    assert line == [0] * 6 + [1] * (len(line) - 6)
    assert m.engines[0].stalled
