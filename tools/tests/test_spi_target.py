"""SPI target program driven by a mode 0 controller waveform."""

import os

import pytest

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAM = os.path.join(ROOT, 'programs', 'spi_target', 'spi_target.cham')


def run_spi_target(half_period):
    sent = [0x96, 0x00, 0xff, 0x35]
    replies = [0x69, 0xff, 0x00, 0xca]
    setup = 80
    gap = 80
    start = 100
    frame = setup + 16 * half_period + gap
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=0x100, out_base=2, in_base=1,
                   out_right=0, in_right=0, pull_bits=8, autopush=1, push_bits=8)
    pending, received, samples = list(replies), [], []
    bits, decoded = [], []
    prev_clk, prev_cs = 0, 1

    def controller(mm):
        nonlocal prev_clk, prev_cs, bits
        t = mm.cycle - start
        index = t // frame if t >= 0 else -1
        within = t % frame if t >= 0 else frame - 1
        active = 0 <= index < len(sent) and within < frame - gap
        cs, clk, mosi = int(not active), 0, 0
        if active:
            bit = min(7, max(0, (within - setup) // (2 * half_period)))
            mosi = (sent[index] >> (7 - bit)) & 1
            if within >= setup:
                clk = ((within - setup) // half_period) & 1
                # Low first, then high; after the eighth high, CS rises.
        out, oe = mm.pad_out(0)
        miso = (out >> 2) & 1
        if not active and within >= frame - gap + 48:
            assert not (oe & 4), 'MISO must be released after deselection'
        if active and not prev_clk and clk:
            assert oe & 4
            bits.append(miso)
        if not prev_cs and cs:
            assert len(bits) == 8
            decoded.append(sum(b << (7 - i) for i, b in enumerate(bits)))
            bits = []
        mm.pad_in[0] = clk | (mosi << 1) | (cs << 3)
        samples.append(clk | (mosi << 1) | (miso << 2) | (cs << 3))
        prev_clk, prev_cs = clk, cs
        if pending and mm.host_push(0, pending[0]):
            pending.pop(0)
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, start + len(sent) * frame + 100, on_clock=controller)
    assert received == sent
    assert decoded == replies
    assert m.engines[0].status == model.RUNNING
    return samples, sent, replies


@pytest.mark.parametrize('half_period', [64, 80, 100])
def test_spi_target_full_duplex(half_period):
    run_spi_target(half_period)


def test_sigrok_decodes_target_waveform():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    samples, sent, replies = run_spi_target(80)
    packets = oracle.decode('spi', samples, 60_000_000,
                            {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3})
    data = [packet for _, _, packet in packets if packet[0] == 'DATA']
    assert [packet[1] for packet in data] == sent
    assert [packet[2] for packet in data] == replies


def run_selections(selections, replies, half=64, setup=80, gap=80,
                   cut=None, preload=True):
    """Mode 0 controller: each selection sends a list of bytes. `cut` ends a
    selection early after that many clock periods of its last byte."""
    phases = [(1, 0, 0, 100)]   # (cs, clk, mosi, clocks)
    for sel_index, sel in enumerate(selections):
        phases.append((0, 0, 0, setup))
        for byte_index, byte in enumerate(sel):
            last = byte_index == len(sel) - 1
            for bit in range(8):
                if cut is not None and last and sel_index == len(selections) - 1 \
                        and bit >= cut:
                    break
                mosi = (byte >> (7 - bit)) & 1
                phases.extend([(0, 0, mosi, half), (0, 1, mosi, half)])
        phases.extend([(0, 0, 0, half), (1, 0, 0, gap)])
    waveform = [(cs, clk, mosi) for cs, clk, mosi, n in phases for _ in range(n)]
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=0x100, out_base=2, in_base=1,
                   out_right=0, in_right=0, pull_bits=8, autopush=1, push_bits=8)
    pending = list(replies) if preload else []
    later = [] if preload else list(replies)
    received, samples, decoded, bits = [], [], [], []
    prev_clk = 0

    def controller(mm):
        nonlocal prev_clk
        cs, clk, mosi = waveform[mm.cycle]
        out, oe = mm.pad_out(0)
        miso = (out >> 2) & 1
        if not cs and not prev_clk and clk:
            assert oe & 4
            bits.append(miso)
            if len(bits) == 8:
                decoded.append(sum(b << (7 - i) for i, b in enumerate(bits)))
                bits.clear()
        if cs and not oe & 4:
            bits.clear()
        mm.pad_in[0] = clk | (mosi << 1) | (cs << 3)
        samples.append(clk | (mosi << 1) | (miso << 2) | (cs << 3))
        prev_clk = clk
        if pending and mm.host_push(0, pending[0]):
            pending.pop(0)
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)
            if later:   # refill one reply per received byte
                pending.append(later.pop(0))

    sim.run(m, len(waveform), on_clock=controller)
    assert m.engines[0].status == model.RUNNING
    assert not (m.pad_out(0)[1] & 4), 'MISO released after deselection'
    return samples, received, decoded


@pytest.mark.parametrize('half', [64, 100])
def test_multi_byte_selection(half):
    sent = [[0x9f, 0x00, 0x00, 0x00], [0x03, 0xa5]]
    replies = [0xff, 0xc2, 0x20, 0x17, 0x5a, 0x3c]
    _, received, decoded = run_selections(sent, replies, half)
    assert received == sum(sent, [])
    assert decoded == replies


def test_empty_tx_fifo_replies_ff():
    _, received, decoded = run_selections([[0x12, 0x34, 0x56]], [0x81])
    assert received == [0x12, 0x34, 0x56]
    assert decoded == [0x81, 0xff, 0xff]


def test_aborted_byte_is_dropped():
    # The second selection stops after 3 clocks of its second byte. Those
    # bits are dropped, and the next selection starts on a byte boundary.
    sent = [[0x11], [0x22, 0x33], [0x44]]
    phases_cut = run_selections(sent[:2], [1, 2, 3], cut=3)
    _, received, _ = phases_cut
    assert received == [0x11, 0x22]
    _, received, decoded = run_selections(sent, [1, 2, 3, 4])
    assert received == [0x11, 0x22, 0x33, 0x44]


def test_sigrok_decodes_multi_byte_selection():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    sent = [[0x9f, 0x00, 0x00], [0x05, 0x00]]
    replies = [0xff, 0xef, 0x40, 0xff, 0x02]
    samples, _, _ = run_selections(sent, replies)
    packets = oracle.decode('spi', samples, 60_000_000,
                            {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3})
    data = [p for _, _, p in packets if p[0] == 'DATA']
    assert [p[1] for p in data] == sum(sent, [])
    assert [p[2] for p in data] == replies
    transfers = [p for _, _, p in packets if p[0] == 'TRANSFER']
    assert len(transfers) == len(sent)
