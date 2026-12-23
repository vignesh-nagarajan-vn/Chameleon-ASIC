"""The host side of the serial breakpoints: slots, the ring, and what the
bench of demos/serial-break tells GDB."""

import importlib.util
import os
import sys

import pytest

from chameleon import asm, serialbreak

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
PROGRAM = asm.assemble_file(os.path.join(ROOT, 'programs', 'uart_break', 'uart_break.cham'))[0]
sys.path.insert(0, os.path.join(ROOT, 'demos', 'breakpoints'))
spec = importlib.util.spec_from_file_location(
    'serial_bench', os.path.join(ROOT, 'demos', 'serial-break', 'bench.py'))
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


@pytest.mark.parametrize('slot', range(serialbreak.SLOTS))
def test_empty_slot_is_what_the_program_ships_with(slot):
    base, words = serialbreak.empty(PROGRAM, slot)
    at = base - PROGRAM.base
    assert PROGRAM.words[at:at + 4] == words


@pytest.mark.parametrize('words', [serialbreak.value(PROGRAM, 1, 114),
                                   serialbreak.pair(PROGRAM, 1, 10, 114),
                                   serialbreak.every_byte(PROGRAM, 1)])
def test_a_breakpoint_fits_its_slot(words):
    assert words[0] == PROGRAM.labels['slot1'] and len(words[1]) == 4


def test_waiting_goes_around_the_ring():
    ring = PROGRAM.labels['ring']
    assert serialbreak.waiting(PROGRAM, 1, 62) == [ring + 62, ring + 63, ring]
    assert serialbreak.waiting(PROGRAM, 5, 5) == []


def test_the_ring_is_the_end_of_the_program():
    """64 words from `ring` belong to it; the program declares only the first."""
    assert PROGRAM.labels['ring'] == PROGRAM.base + len(PROGRAM.words) - 1


def line(text, tail):
    """A bench without a chip: `text` has arrived, `tail` is where it stopped."""
    b = bench.Line.__new__(bench.Line)
    b.program, b.stream, b.changed, b.written = PROGRAM, bytearray(text), {}, {}
    b.tail = tail % serialbreak.RING
    b.pending = bench.Stop(bench.STREAM + tail, 10 << 8 | text[tail], 0)
    b.write = lambda address, words: b.written.update({address: words[0]})
    return b


def test_gdb_reads_the_line_as_text():
    b = line(b'ls\nrm x\n', 3)
    seen = [b.look(b.pending.address + k) for k in range(7)]
    assert seen == list(b'rm x\n') + [0, None]
    assert b.look(bench.STREAM) == ord('l') and b.look(0x0a72) == ord('r')


def test_only_what_still_waits_can_change():
    b = line(bytes(100) + b'abc', 100)
    assert b.change(b.pending.address, b'xy') and b.stream[100:] == b'xyc'
    ring = PROGRAM.labels['ring']
    assert b.written == {ring + 36: ord('x'), ring + 37: ord('y')}
    assert not b.change(b.pending.address - 1, b'x')
    assert not b.change(b.pending.address + 2, b'xy')


def test_a_stop_matches_a_value_or_a_pair():
    stop = bench.Stop(0, 0x0a72, 0)
    assert stop.matches(0x72, ()) and stop.matches(0x0a72, ())
    assert not stop.matches(0x0a, ()) and not stop.matches(0x2072, ())
