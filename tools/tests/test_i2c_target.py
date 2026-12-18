"""I2C target program driven by an open-drain controller waveform."""

import os

import pytest

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAM = os.path.join(ROOT, 'programs', 'i2c_target', 'i2c_target.cham')


def run_i2c_target(address, data, half=80, followup=None):
    transactions = [(address, data)] + ([followup] if followup else [])
    phases = [(1, 0, 120)]
    for addr, value in transactions:
        phases.append((1, 1, half))  # START (pull SDA low)
        for byte in (addr, value):
            for bit in range(7, -1, -1):
                low = 1 - ((byte >> bit) & 1)
                phases.extend([(0, low, half), (1, low, half)])
            phases.extend([(0, 0, half), (1, 0, half)])  # release SDA for ACK
        phases.extend([(0, 1, half), (1, 1, half), (1, 0, half), (1, 0, 120)])
    waveform = [(scl, low) for scl, low, duration in phases
                for _ in range(duration)]
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=0x100, in_base=1,
                   in_right=0, autopush=0)
    received, samples, rising = [], [], []
    prev_scl = 1

    def controller(mm):
        nonlocal prev_scl
        scl, controller_low = waveform[mm.cycle]
        out, oe = mm.pad_out(0)
        assert not (out & oe & 2), 'SDA must never be driven high'
        assert not (oe & 1), 'target must not drive SCL'
        sda = int(not (controller_low or (oe & 2)))
        mm.pad_in[0] = scl | (sda << 1)
        samples.append(scl | (sda << 1))
        if not prev_scl and scl:
            rising.append(sda)
        prev_scl = scl
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, len(waveform), on_clock=controller)
    assert len(rising) == 19 * len(transactions)  # 18 data/ACK clocks plus STOP
    assert m.engines[0].status == model.RUNNING
    assert not (m.pad_out(0)[1] & 2)
    acks = [rising[19 * i + bit] for i in range(len(transactions)) for bit in (8, 17)]
    return samples, received, acks


@pytest.mark.parametrize('half', [80, 100, 128])
def test_target_accepts_matching_write(half):
    _, received, acks = run_i2c_target(0xa0, 0x5a, half)
    assert received == [0x5a]
    assert acks == [0, 0]


@pytest.mark.parametrize('address', [0xa2, 0xa1])
def test_target_ignores_other_addresses_and_reads(address):
    _, received, acks = run_i2c_target(address, 0x5a)
    assert received == []
    assert acks == [1, 1]


@pytest.mark.parametrize('first', [0xa0, 0xa2])
def test_target_rearms_after_stop(first):
    _, received, acks = run_i2c_target(first, 0x5a, followup=(0xa0, 0xc3))
    assert received == ([0x5a, 0xc3] if first == 0xa0 else [0xc3])
    assert acks == ([0, 0, 0, 0] if first == 0xa0 else [1, 1, 0, 0])


def test_sigrok_decodes_target_acknowledgements():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    samples, _, _ = run_i2c_target(0xa0, 0x5a)
    packets = oracle.decode('i2c', samples, 60_000_000, {'scl': 0, 'sda': 1})
    data = [packet for _, _, packet in packets]
    assert ['ADDRESS WRITE', 0x50] in data
    assert ['DATA WRITE', 0x5a] in data
    assert sum(packet[0] == 'ACK' for packet in data) == 2
