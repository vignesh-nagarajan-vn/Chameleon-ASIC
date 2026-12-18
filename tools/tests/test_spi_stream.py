"""Multi-byte SPI mode 0 transfers under one chip-select assertion."""

import os

import pytest

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAM = os.path.join(ROOT, 'programs', 'spi_controller', 'spi_stream.cham')


def run_stream(outgoing, incoming, div=0x300):
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=div, side_base=0, out_base=1,
                   in_base=2, out_right=0, in_right=0, pull_bits=32,
                   autopush=1, push_bits=8)
    pending = [(len(outgoing) - 1) << 16] + [b << 24 for b in outgoing]
    received, bits, samples, selections = [], [], [], []
    state = {'cs': 1, 'clk': 0, 'miso': 0, 'index': 0, 'stalled': False}

    def target(mm):
        out, oe = mm.pad_out(0)
        cs = ((out >> 3) & 1) if oe & 8 else 1
        clk, mosi = out & 1, (out >> 1) & 1
        if state['cs'] and not cs:
            selections.append('start')
            state['miso'] = (incoming[0] >> 7) & 1
        if not cs and not state['clk'] and clk:
            assert oe & 0x0b == 0x0b
            bits.append(mosi)
        if not cs and state['clk'] and not clk:
            state['index'] = len(bits)
            if state['index'] < 8 * len(incoming):
                byte, bit = divmod(state['index'], 8)
                state['miso'] = (incoming[byte] >> (7 - bit)) & 1
        if not state['cs'] and cs:
            selections.append('stop')
        if not cs and mm.engines[0].stalled:
            state['stalled'] = True
            assert not clk, 'SCK must stay low while waiting for a TX word'
        mm.pad_in[0] = state['miso'] << 2
        samples.append(clk | (mosi << 1) | (state['miso'] << 2) | (cs << 3))
        state['cs'], state['clk'] = cs, clk
        # Intentionally leave pauses in the producer to exercise a drained TX FIFO.
        if pending and mm.cycle % 137 == 0 and mm.host_push(0, pending[0]):
            pending.pop(0)
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, 2500 + 500 * len(outgoing), on_clock=target)
    assert selections == ['start', 'stop']
    assert state['stalled'], 'test must exercise an empty TX FIFO under selection'
    assert len(bits) == 8 * len(outgoing)
    sent = [sum(bits[8 * i + j] << (7 - j) for j in range(8))
            for i in range(len(outgoing))]
    assert sent == outgoing
    assert received == incoming
    assert m.engines[0].status == model.RUNNING
    return samples


@pytest.mark.parametrize('outgoing,incoming', [([0x9f], [0x00]),
                                                ([0x9f, 0, 0], [0, 0xab, 0xcd]),
                                                ([0xff] * 5, [0, 1, 2, 3, 4])])
def test_stream_under_one_selection(outgoing, incoming):
    run_stream(outgoing, incoming)


def test_sigrok_decodes_stream():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    outgoing, incoming = [0x9f, 0, 0], [0, 0xab, 0xcd]
    samples = run_stream(outgoing, incoming)
    packets = oracle.decode('spi', samples, 60_000_000,
                            {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3})
    data = [packet for _, _, packet in packets if packet[0] == 'DATA']
    assert [packet[1] for packet in data] == outgoing
    assert [packet[2] for packet in data] == incoming
