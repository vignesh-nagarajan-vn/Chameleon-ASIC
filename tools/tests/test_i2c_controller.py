"""I2C controller program with a simple open-drain target."""

import os

import pytest

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAM = os.path.join(ROOT, 'programs', 'i2c_controller', 'i2c_controller.cham')


def run_i2c(ack_bits, stretch=False):
    sent = [0xa0, 0x5a]
    word = (~((sent[0] << 8) | sent[1])) & 0xffff
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=0x100, out_base=1, in_base=1,
                   out_right=0, in_right=1, pull_bits=16, autopush=1,
                   push_bits=32)
    pending, received, samples = [word], [], []
    state = {'scl': 1, 'sda': 1, 'active': False, 'count': 0,
             'byte': 0, 'target_low': False, 'starts': 0, 'stops': 0,
             'drive_scl': False, 'stretch_left': 0, 'stretches': 0}

    def target(mm):
        out, oe = mm.pad_out(0)
        assert not (out & oe & 3), 'open-drain outputs must never drive high'
        drive_scl = bool(oe & 1)
        if (stretch and state['active'] and state['drive_scl'] and not drive_scl
                and not state['stretches']):
            state['stretch_left'] = 64
            state['stretches'] += 1
        scl = int(not (drive_scl or state['stretch_left']))
        if state['stretch_left']:
            state['stretch_left'] -= 1
        state['drive_scl'] = drive_scl
        sda = int(not ((oe & 2) or state['target_low']))
        if state['sda'] and not sda and scl:
            state['active'] = True
            state['starts'] += 1
        if not state['sda'] and sda and scl:
            state['active'] = False
            state['stops'] += 1
        if state['active'] and not state['scl'] and scl:
            state['count'] += 1
        if state['active'] and state['scl'] and not scl:
            if state['count'] == 8:
                state['target_low'] = not ack_bits[state['byte']]
            elif state['count'] == 9:
                state['target_low'] = False
                state['count'] = 0
                state['byte'] += 1
        mm.pad_in[0] = scl | (sda << 1)
        samples.append(scl | (sda << 1))
        state['scl'], state['sda'] = scl, sda
        if pending and mm.host_push(0, pending[0]):
            pending.pop(0)
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, 3000, on_clock=target)
    assert received == [ack_bits[0] | (ack_bits[1] << 1)]
    assert state['starts'] == state['stops'] == 1
    assert state['stretches'] == int(stretch)
    assert m.engines[0].status == model.RUNNING
    return samples, sent


@pytest.mark.parametrize('acks', [(0, 0), (0, 1), (1, 1)])
def test_i2c_write_and_ack(acks):
    run_i2c(acks)


def test_i2c_target_stretches_clock():
    run_i2c((0, 0), stretch=True)


def test_sigrok_decodes_i2c_write():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    samples, sent = run_i2c((0, 0))
    packets = oracle.decode('i2c', samples, 60_000_000, {'scl': 0, 'sda': 1})
    data = [packet for _, _, packet in packets]
    assert ['ADDRESS WRITE', sent[0] >> 1] in data
    assert ['DATA WRITE', sent[1]] in data
    assert sum(packet[0] == 'ACK' for packet in data) == 2
