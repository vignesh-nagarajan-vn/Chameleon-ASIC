"""SPI controller waveform and full-duplex data against a simple target."""

import os

import pytest

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAM = os.path.join(ROOT, 'programs', 'spi_controller', 'spi_controller.cham')


def run_transaction(div):
    outgoing = [0xa5, 0x00, 0xff, 0x81]
    incoming = [0x3c, 0x55, 0x80, 0x01]
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=div, side_base=0, out_base=1,
                   in_base=2, out_right=0, in_right=0, pull_bits=8,
                   autopush=1, push_bits=8)
    pending = list(outgoing)
    received, transfers = [], []
    samples = []
    state = {'cs': 1, 'clk': 0, 'bits': [], 'index': -1, 'miso': 0}

    def target(mm):
        out, oe = mm.pad_out(0)
        cs, clk, mosi = (out >> 3) & 1, out & 1, (out >> 1) & 1
        if not (oe & 8):
            cs = 1  # external pull-up before the controller enables CS_N
        if state['cs'] and not cs:
            state['index'] += 1
            state['bits'] = []
            state['miso'] = (incoming[state['index']] >> 7) & 1
        if not cs and not state['clk'] and clk:
            assert oe & 0x0b == 0x0b
            state['bits'].append(mosi)
        if not state['cs'] and cs:
            assert len(state['bits']) == 8
            transfers.append(sum(b << (7 - i) for i, b in enumerate(state['bits'])))
        n = len(state['bits'])
        if not cs and state['clk'] and not clk and n < 8:
            state['miso'] = (incoming[state['index']] >> (7 - n)) & 1
        mm.pad_in[0] = state['miso'] << 2
        samples.append((clk << 0) | (mosi << 1) | (state['miso'] << 2) | (cs << 3))
        state['cs'], state['clk'] = cs, clk
        if pending and mm.host_push(0, pending[0]):
            pending.pop(0)
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, int(1000 + len(outgoing) * 40 * 4 * div / 256), on_clock=target)
    assert transfers == outgoing
    assert received == incoming
    assert m.engines[0].status == model.RUNNING
    return samples, outgoing, incoming


@pytest.mark.parametrize('div', [0x200, 0x300, 0x480])
def test_full_duplex_transactions(div):
    run_transaction(div)


def test_sigrok_decodes_controller_waveform():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    samples, outgoing, incoming = run_transaction(0x300)
    packets = oracle.decode('spi', samples, 60_000_000,
                            {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3})
    data = [packet for _, _, packet in packets if packet[0] == 'DATA']
    assert [packet[1] for packet in data] == outgoing
    assert [packet[2] for packet in data] == incoming
