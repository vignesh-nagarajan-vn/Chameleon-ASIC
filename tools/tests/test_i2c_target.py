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
                   in_right=0, autopush=0, out_base=1, out_right=0,
                   pull_bits=8)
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
    assert received == [0x15a]   # bit 8: first byte of the write
    assert acks == [0, 0]


@pytest.mark.parametrize('address', [0xa2, 0x20])
def test_target_ignores_other_addresses(address):
    _, received, acks = run_i2c_target(address, 0x5a)
    assert received == []
    assert acks == [1, 1]


@pytest.mark.parametrize('first', [0xa0, 0xa2])
def test_target_rearms_after_stop(first):
    _, received, acks = run_i2c_target(first, 0x5a, followup=(0xa0, 0xc3))
    assert received == ([0x15a, 0x1c3] if first == 0xa0 else [0x1c3])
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


# Full transfers against a bus-model controller (test/i2c_bus.py) ------------

import sys  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, 'test'))
from i2c_bus import Controller  # noqa: E402


def run_transfers(ops, reads=(), half=80, clocks=None, host_delay=0):
    """Run the target against `Controller(ops)`. The host queues `reads`
    after it sees the read marker 0x200, `host_delay` clocks later."""
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=0x100, in_base=1,
                   in_right=0, autopush=0, out_base=1, out_right=0,
                   pull_bits=8)
    ctrl = Controller(ops, half)
    queue, received, samples = [], [], []
    state = {'drive': (False, False), 'held': 0, 'feed_at': None}
    reads = list(reads)

    def step(mm):
        out, oe = mm.pad_out(0)
        assert not (out & oe & 3), 'open-drain lines must never drive high'
        scl_low, sda_low = state['drive']
        scl = int(not (scl_low or oe & 1))
        sda = int(not (sda_low or oe & 2))
        state['held'] += bool(oe & 1)
        mm.pad_in[0] = scl | (sda << 1)
        samples.append(scl | (sda << 1))
        state['drive'] = ctrl.step((scl, sda))
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)
            if value == 0x200:
                state['feed_at'] = mm.cycle + host_delay
        if state['feed_at'] is not None and mm.cycle >= state['feed_at']:
            queue.extend(reads)
            reads.clear()
            state['feed_at'] = None
        if queue and mm.host_push(0, queue[0]):
            queue.pop(0)

    total = clocks or 40 * half * (len(ops) + 2)
    sim.run(m, total, on_clock=step)
    assert ctrl.done, 'controller did not finish'
    assert m.engines[0].status == model.RUNNING
    return samples, received, ctrl.log, state['held']


def test_multi_byte_write():
    ops = [('start',), ('write', 0xa0), ('write', 0x10), ('write', 0x5a),
           ('write', 0xc3), ('stop',)]
    _, received, log, held = run_transfers(ops)
    assert received == [0x110, 0x5a, 0xc3]
    assert all(acked for _, _, acked in log)
    assert held == 0, 'no stretching while the RX FIFO has room'


@pytest.mark.parametrize('delay', [0, 3000])
def test_register_read_with_repeated_start(delay):
    ops = [('start',), ('write', 0xa0), ('write', 0x20),
           ('start',), ('write', 0xa1), ('read', True), ('read', True),
           ('read', False), ('stop',)]
    _, received, log, held = run_transfers(ops, [0x12, 0x34, 0x56],
                                           host_delay=delay)
    assert received == [0x120, 0x200]
    assert log == [('write', 0xa0, True), ('write', 0x20, True),
                   ('write', 0xa1, True), ('read', 0x12), ('read', 0x34),
                   ('read', 0x56)]
    if delay:
        # SCL is held from the end of the address ACK clock until the byte.
        assert held > delay - 4 * 80, 'SCL held low until the host queued a byte'


def test_nack_ends_read_and_target_rearms():
    ops = [('start',), ('write', 0xa1), ('read', False), ('stop',),
           ('start',), ('write', 0xa0), ('write', 0x77), ('stop',)]
    _, received, log, _ = run_transfers(ops, [0xa5, 0xee])
    assert received == [0x200, 0x177]
    assert log[1] == ('read', 0xa5)
    assert log[-1] == ('write', 0x77, True)


def test_other_address_is_not_acknowledged():
    ops = [('start',), ('write', 0x42), ('stop',),
           ('start',), ('write', 0x43), ('stop',)]
    _, received, log, held = run_transfers(ops)
    assert received == []
    assert [acked for _, _, acked in log] == [False, False]
    assert held == 0


def test_write_stretches_while_rx_fifo_full():
    # The host does not pop until the end: the RX FIFO holds 2 words, so the
    # third byte must wait with SCL held low; nothing is lost.
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=0x100, in_base=1,
                   in_right=0, autopush=0, out_base=1, out_right=0,
                   pull_bits=8)
    data = [0x01, 0x02, 0x03, 0x04]
    ctrl = Controller([('start',), ('write', 0xa0)]
                      + [('write', b) for b in data] + [('stop',)])
    drive, received, held = (False, False), [], 0
    for cycle in range(40000):
        out, oe = m.pad_out(0)
        held += bool(oe & 1)
        scl = int(not (drive[0] or oe & 1))
        sda = int(not (drive[1] or oe & 2))
        m.pad_in[0] = scl | (sda << 1)
        drive = ctrl.step((scl, sda))
        if cycle > 20000:
            value = m.host_pop(0)
            if value is not None:
                received.append(value)
        m.step()
    assert ctrl.done
    assert received == [0x101, 0x02, 0x03, 0x04]
    assert held > 10000


def test_sigrok_decodes_register_read():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    ops = [('start',), ('write', 0xa0), ('write', 0x20),
           ('start',), ('write', 0xa1), ('read', True), ('read', False),
           ('stop',)]
    samples, _, _, _ = run_transfers(ops, [0x9c, 0x3e])
    packets = oracle.decode('i2c', samples, 60_000_000, {'scl': 0, 'sda': 1})
    kinds = [p[0] for _, _, p in packets
             if p[0] not in ('BITS', 'BIT')]
    assert kinds == ['START', 'ADDRESS WRITE', 'ACK', 'DATA WRITE', 'ACK',
                     'START REPEAT', 'ADDRESS READ', 'ACK', 'DATA READ', 'ACK',
                     'DATA READ', 'NACK', 'STOP']
    values = [p[1] for _, _, p in packets
              if p[0] in ('ADDRESS WRITE', 'ADDRESS READ', 'DATA WRITE',
                          'DATA READ')]
    assert values == [0x50, 0x20, 0x50, 0x9c, 0x3e]
