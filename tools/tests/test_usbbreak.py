"""The host side of the USB breakpoints: slots, and what the bench of
demos/usb-break tells GDB."""

import importlib.util
import os
import sys

import pytest

from chameleon import asm, usbbreak

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
PROGRAMS = asm.assemble_file(os.path.join(ROOT, 'programs', 'usb_break', 'usb_break.cham'))
DOWN = next(p for p in PROGRAMS if p.name == 'usb_break_down')
HERE = os.path.join(ROOT, 'demos', 'usb-break')
sys.path[:0] = [os.path.join(ROOT, 'demos', 'breakpoints'), HERE]
spec = importlib.util.spec_from_file_location('usb_break_bench', os.path.join(HERE, 'bench.py'))
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


@pytest.mark.parametrize('slot', range(usbbreak.SLOTS))
def test_empty_slot_is_what_the_program_ships_with(slot):
    base, words = usbbreak.empty(DOWN, slot)
    at = base - DOWN.base
    assert DOWN.words[at:at + 4] == words


@pytest.mark.parametrize('words', [usbbreak.breakpoint(DOWN, 1, 2, 0x28),
                                   usbbreak.breakpoint(DOWN, 1, 7, 0, 0x80),
                                   usbbreak.every_report(DOWN, 1)])
def test_a_breakpoint_fits_its_slot(words):
    assert words[0] == DOWN.labels['slot1'] and len(words[1]) == 4


def test_a_slot_is_armed_last():
    base, words = usbbreak.breakpoint(DOWN, 2, 2, 0x28)
    memory = dict(enumerate(DOWN.words, DOWN.base))
    skip = memory[base]
    for address, part in usbbreak.writes(base, words):
        assert memory[base] == skip
        memory.update(enumerate(part, address))
    assert [memory[base + k] for k in range(4)] == words


def test_the_code_stays_below_the_state():
    assert sum(len(p.words) for p in PROGRAMS) <= usbbreak.CODE_END
    assert usbbreak.setup(PROGRAMS)
    PROGRAMS[0].words.extend([0] * usbbreak.CODE_END)
    try:
        with pytest.raises(ValueError):
            usbbreak.setup(PROGRAMS)
    finally:
        del PROGRAMS[0].words[-usbbreak.CODE_END:]


class Cable:
    """Memory instead of the chip. The keyboard has sent `text`."""

    clock = 0

    def __init__(self, text):
        self.memory, self.irq = {}, False
        self.device = bench.Keyboard()
        self.device.sent = bench.device.key_reports(text)

    def poke(self, address, words):
        self.memory.update(enumerate(words, address))

    def peek(self, address, count=1):
        return [self.memory.get(address + k, 0) for k in range(count)]

    def stopped(self):
        return self.irq

    def longest_quiet(self):
        return 0


@pytest.fixture
def bus():
    b = bench.Bus(Cable('a2'))
    b.device_words = b.cable.device.sent[2]                 # 2 goes down
    b.cable.device.sent = b.cable.device.sent[:3]
    b.stub.attached, b.stub.send = True, lambda text: b.said.append(text)
    b.said = []
    b.cable.poke(usbbreak.BYTES, list(b.device_words))
    b.cable.irq = True
    b.polled()
    return b


AT = bench.REPORTS + 16


def test_gdb_reads_the_report_and_changes_only_that_one(bus):
    assert bus.pending.address == AT and bus.pending.key == 0x1F
    assert bytes(bus.look(AT + k) for k in range(8)) == bus.device_words
    assert bus.look(bench.REPORTS + 2) == 4                 # the a, long gone
    assert bus.look(AT + 8) is None and bus.look(bench.REPORTS - 1) is None
    assert bus.change(AT + 2, b'\x26') and bus.look(AT + 2) == 0x26
    assert bus.cable.peek(usbbreak.BYTES + 2) == [0x26]
    assert not bus.change(AT - 1, b'\1')                    # it has passed
    assert not bus.change(AT + 7, b'\1\2')                  # past its end
    bus.release()
    assert bus.pending is None and not bus.change(AT, b'\1')


def test_a_watchpoint_is_a_key(bus):
    assert bus.pending.matches(0x1F, None) and not bus.pending.matches(4, None)
    assert bus.set_watches([(0x28, True), (0x1F, True)])
    first = DOWN.labels['slot0']
    armed = [bus.cable.peek(first + 4 * k, 4) for k in range(2)]
    wanted = [usbbreak.breakpoint(DOWN, k, 2, key)[1] for k in range(2) for key in (0x28, 0x1F)]
    assert all(words in wanted for words in armed)
    assert not bus.set_watches([(key, True) for key in range(4, 8)])    # one slot steps
    assert not bus.set_watches([(3, True)]) and not bus.set_watches([(AT, True)])
    assert bus.set_watches([])
    assert bus.cable.peek(first, 4) == usbbreak.empty(DOWN, 0)[1]
