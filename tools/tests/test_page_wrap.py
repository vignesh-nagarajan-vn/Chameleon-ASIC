"""The host's half of demos/wire-to-code: which register a byte belongs to."""

import importlib.util
import os
import sys

import pytest

DEMOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'demos')
sys.path.insert(0, os.path.join(DEMOS, 'breakpoints'))
sys.path.insert(0, os.path.join(DEMOS, 'wire-to-code'))
spec = importlib.util.spec_from_file_location(
    'w2c_bench', os.path.join(DEMOS, 'wire-to-code', 'bench.py'))


@pytest.fixture(scope='module')
def Byte():
    saved = sys.modules.pop('bench', None)      # scripts/bench.py has this name too
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module.Byte
    sys.modules.pop('bench', None)
    if saved:
        sys.modules['bench'] = saved


def eeprom(start, count):
    """Where a 24C02 puts the bytes of one write: eight latches, and only the low
    three bits of the address count up (page write in its data sheet)."""
    address = start
    for _ in range(count):
        yield address
        address = address & 0xF8 | (address + 1) & 7


@pytest.mark.parametrize('count', [1, 4, 8, 11])
def test_a_write_stays_in_its_page(Byte, count):
    for start in range(256):
        # The chip counts all 8 bits up
        got = [Byte(0x50, False, (start + k) & 0xFF, k, 0, 0).address for k in range(count)]
        assert got == [0x500000 | a for a in eeprom(start, count)]


def test_a_read_goes_on_to_the_next_page(Byte):
    assert [Byte(0x50, True, 0x1D + k, k, 0, 0).address & 0xFF for k in range(4)] == [0x1D, 0x1E, 0x1F, 0x20]


def test_other_devices_keep_their_registers(Byte):
    assert Byte(0x48, False, 3, 1, 0, 0).address == 0x480301


def test_no_pointer_no_guess(Byte):
    assert Byte(0x50, False, None, 0, 0, 0).address >= 1 << 24
