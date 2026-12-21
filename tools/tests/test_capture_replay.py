"""Capture and replay (programs/capture_replay) on the golden model."""

import os

import pytest

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CAPTURE = os.path.join(ROOT, 'programs', 'capture_replay', 'capture.cham')
REPLAY = os.path.join(ROOT, 'programs', 'capture_replay', 'replay.cham')
BUFFER, WORDS = 0x200, 24
PERIOD = 16        # clocks per sample at DIV 1.0: 4 ticks of 4 clocks


def uart_line(data, bit_clocks, lead=50):
    line = [1] * lead
    for byte in data:
        for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
            line += [bit] * bit_clocks
    return line


def run(line, corrupt=None):
    m = model.Model()
    (cap,) = asm.assemble_file(CAPTURE)
    (rep,) = asm.assemble_file(REPLAY, base=0x20)
    m.load_program(2, cap, start=True, div=0x100, in_base=0, in_right=0,
                   out_right=0, pull_bits=32)
    m.load_program(0, rep, div=0x100, out_base=0, out_right=0, pull_bits=32)
    m.host_push(2, ((WORDS - 1) << 16) | BUFFER)

    def drive(mm):
        mm.pad_in[2] = line[mm.cycle] if mm.cycle < len(line) else 1

    sim.run(m, WORDS * PERIOD * 4 + len(line) // 2, on_clock=drive)
    assert m.engines[2].status == model.HALTED
    stored = m.mem[BUFFER:BUFFER + WORDS]
    if corrupt is not None:
        m.mem[BUFFER + corrupt[0]] ^= corrupt[1]
    m.host_push(0, ((WORDS - 1) << 16) | BUFFER)
    m.host_push(0, 0xFF << 24)     # idle high before the first sample
    m.start(0)
    trace = sim.run(m, WORDS * PERIOD * 4 + 200, engines=(0,))
    assert m.engines[0].status == model.HALTED
    return stored, trace.pin(0, 0)


def edges(line):
    """Edges after the line first reads high (the replay pin starts at its
    reset value 0 and goes to the idle level first)."""
    first = line.index(1)
    return [i for i in range(first + 1, len(line)) if line[i] != line[i - 1]]


def test_replay_reproduces_edges_at_sample_spacing():
    line = uart_line([0x55, 0xa3], 32)
    stored, out = run(line)
    # Every stored sample is the line as it was, one sample per 16 clocks.
    samples = [(w >> (24 - 8 * k)) & 1 for w in stored for k in range(4)]
    a, b = edges(line), edges(out)
    assert len(a) == len(b)
    offset = b[0] - a[0]
    assert all(abs((y - x) - offset) <= PERIOD for x, y in zip(a, b))
    # Replay holds each sample for exactly 16 clocks.
    start = b[0]
    replayed = [out[start + PERIOD * k + PERIOD // 2] for k in range(len(samples) - 8)]
    assert replayed == samples[:len(replayed)]


def test_corrupt_word_changes_replay():
    line = uart_line([0x55, 0xa3], 32)
    _, good = run(line)
    _, bad = run(line, corrupt=(3, 0x01000000))
    assert good != bad


def test_sigrok_decodes_capture_and_replay_alike():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    data = [0x43, 0x68]
    line = uart_line(data, 32)
    _, out = run(line)
    rate = 60_000_000 / 32
    assert oracle.uart_bytes(line, 60_000_000, rate) == data
    assert oracle.uart_bytes(out, 60_000_000, rate) == data
