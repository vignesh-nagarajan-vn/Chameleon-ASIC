"""I2C controller (i2c_transfer) against a bus-model EEPROM target."""

import os
import sys

import pytest

from chameleon import asm, model, sim

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROGRAM = os.path.join(ROOT, 'programs', 'i2c_controller', 'i2c_transfer.cham')
sys.path.insert(0, os.path.join(ROOT, 'test'))
from i2c_bus import Target  # noqa: E402


def write(byte, start=False, stop=False):
    """TX word for a written byte: SDA output enables are the inverted data,
    then 0 to release SDA for the target's ACK."""
    oe = ((~byte & 0xFF) << 1)
    return (start << 15) | (oe << 6) | (stop << 5)


def read(ack, start=False, stop=False):
    """TX word for a read byte: SDA released for 8 bits, pulled low for ACK."""
    return (start << 15) | (int(ack) << 6) | (stop << 5)


def run_controller(words, target, clocks=20000, div=0x100):
    m = model.Model()
    (program,) = asm.assemble_file(PROGRAM)
    m.load_program(0, program, start=True, div=div, out_base=1, in_base=1,
                   out_right=0, in_right=0, pull_bits=16, autopush=0)
    pending, received, samples = list(words), [], []
    drive = [(False, False)]

    def step(mm):
        out, oe = mm.pad_out(0)
        assert not (out & oe & 3), 'open-drain lines must never drive high'
        scl = int(not (drive[0][0] or oe & 1))
        sda = int(not (drive[0][1] or oe & 2))
        mm.pad_in[0] = scl | (sda << 1)
        samples.append(scl | (sda << 1))
        drive[0] = target.step((scl, sda))
        if pending and mm.host_push(0, pending[0]):
            pending.pop(0)
        value = mm.host_pop(0)
        if value is not None:
            received.append(value)

    sim.run(m, clocks, on_clock=step)
    assert not pending
    assert m.engines[0].status == model.RUNNING
    return samples, received


REGS = [(7 * i + 3) & 0xFF for i in range(256)]


def test_write_sets_registers():
    target = Target(0x50)
    words = [write(0xa0, start=True), write(0x10), write(0x5a),
             write(0xc3, stop=True)]
    _, received = run_controller(words, target)
    # Each RX word is the nine SDA bits seen: the byte, then ACK (0).
    assert received == [0xa0 << 1, 0x10 << 1, 0x5a << 1, 0xc3 << 1]
    assert target.regs[0x10:0x12] == [0x5a, 0xc3]
    assert target.starts == target.stops == 1


@pytest.mark.parametrize('stretch', [0, 300])
def test_register_read_with_repeated_start(stretch):
    target = Target(0x50, REGS, stretch=stretch)
    words = [write(0xa0, start=True), write(0x40),
             write(0xa1, start=True), read(True), read(True),
             read(False, stop=True)]
    _, received = run_controller(words, target)
    assert received[:3] == [0xa0 << 1, 0x40 << 1, 0xa1 << 1]
    # Reads: the target's byte, then the controller's own ACK (0) or NACK (1).
    assert received[3:] == [REGS[0x40] << 1, REGS[0x41] << 1,
                            (REGS[0x42] << 1) | 1]
    assert target.starts == 2 and target.stops == 1
    assert target.stretches == (3 if stretch else 0)


def test_address_nack_is_reported():
    target = Target(0x50)
    _, received = run_controller([write(0x42, start=True, stop=True)], target)
    assert received == [(0x42 << 1) | 1]
    assert target.starts == target.stops == 1


def test_scl_rate_follows_divider():
    target = Target(0x50)
    samples, _ = run_controller([write(0xa0, start=True, stop=True)],
                                target, clocks=8000, div=0x1000)
    scl = [s & 1 for s in samples]
    rises = [i for i in range(1, len(scl)) if scl[i] and not scl[i - 1]]
    periods = [b - a for a, b in zip(rises[1:], rises[2:])]
    # Nine clocks per byte; the bit loop takes 8 ticks of 64 clocks.
    assert periods and all(abs(p - 8 * 64) <= 64 for p in periods[:7])


def test_sigrok_decodes_register_read():
    pytest.importorskip('sigrokdecode')
    from chameleon import oracle

    target = Target(0x50, REGS)
    words = [write(0xa0, start=True), write(0x40),
             write(0xa1, start=True), read(True), read(False, stop=True)]
    samples, _ = run_controller(words, target)
    packets = oracle.decode('i2c', samples, 60_000_000, {'scl': 0, 'sda': 1})
    kinds = [p[0] for _, _, p in packets if p[0] not in ('BITS', 'BIT')]
    assert kinds == ['START', 'ADDRESS WRITE', 'ACK', 'DATA WRITE', 'ACK',
                     'START REPEAT', 'ADDRESS READ', 'ACK', 'DATA READ', 'ACK',
                     'DATA READ', 'NACK', 'STOP']
    values = [p[1] for _, _, p in packets
              if p[0] in ('ADDRESS WRITE', 'ADDRESS READ', 'DATA WRITE',
                          'DATA READ')]
    assert values == [0x50, 0x40, 0x50, REGS[0x40], REGS[0x41]]
