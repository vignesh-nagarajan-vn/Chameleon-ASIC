"""Checks of the three ways to a suspicious byte. No board is needed.

    python3 -m pytest demos/suspect/test_suspect.py
"""

import json
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import busrules     # noqa: E402
import exam         # noqa: E402
import goodrun      # noqa: E402
import page         # noqa: E402
import sheet        # noqa: E402
import suspect      # noqa: E402

DEVICE = 0x30


def w(register, *values):
    return [(DEVICE, False, register, k, v) for k, v in enumerate(values)]


def r(register, *values):
    return [(DEVICE, True, register, k, v) for k, v in enumerate(values)]


def good(*runs):
    return lambda run: suspect.look(goodrun.Watch(goodrun.Picture(runs)), run)


# Against good runs ----------------------------------------------------------------
def program(reading, polls, config=0x12):
    return w(1, config) + r(9, 0) * polls + r(9, 1) + r(4, *reading) + w(2, 0x80)


look = good(program((1, 2), 1), program((3, 4), 3))


def test_other_readings_and_other_polls_are_fine():
    for polls in 0, 1, 7, 40:
        assert look(program((9, 200), polls)) == []


def test_a_wrong_value_is_named_with_the_right_one():
    found = look(program((1, 2), 2, 0x13))
    assert [(s.byte, s.kind) for s in found] == [(1, 'value')] and '0x12' in found[0].text


def test_a_message_that_is_left_out():
    run = program((1, 2), 2)
    found = look(run[1:])
    assert found[0].byte == 1 and found[0].kind == 'missing' and (DEVICE, False, 1, 0, 0x12) in found[0].expected
    found = look(run[:-1])
    assert found[0].kind == 'end' and found[0].expected[-1] == (DEVICE, False, 2, 0, 0x80)


def test_a_message_that_nobody_expects_is_named_once():
    found = look(w(7, 1, 2, 3) + program((1, 2), 2))
    assert [(s.byte, s.kind) for s in found] == [(1, 'message')]


def test_a_longer_and_a_shorter_message():
    a = good(w(1, 5, 6) + w(2, 7), w(1, 5, 6) + w(2, 7))
    assert a(w(1, 5, 6, 7) + w(2, 7))[0].byte == 3
    assert a(w(1, 5) + w(2, 7))[0].byte == 2


def test_a_poll_that_never_ends():
    found = look(w(1, 0x12) + r(9, 0) * 500)
    assert [s.kind for s in found] == ['hang', 'end'] and found[0].byte < 150


def test_read_change_and_write_back():
    """Bit 0 is set, and the other bits stay as the device had them."""
    a = good(r(5, 0x40) + w(5, 0x41), r(5, 0x22) + w(5, 0x23))
    assert a(r(5, 0x80) + w(5, 0x81)) == []
    assert a(r(5, 0x80) + w(5, 0x80))[0].byte == 2      # the bit is missing
    assert a(r(5, 0x60) + w(5, 0x21))[0].byte == 2      # another bit got lost
    assert a(r(5, 0x80) + w(5, 0x01)) == []             # so did this one, but no good run shows that bit 7 is kept


def test_the_same_when_the_good_runs_had_one_value_only():
    a = good(r(5, 0x40) + w(5, 0x41), r(5, 0x40) + w(5, 0x41))
    assert a(r(5, 0xC0) + w(5, 0xC1)) == []
    assert a(r(5, 0x40) + w(5, 0xC1))[0].byte == 2


def test_a_byte_that_differs_in_the_good_runs_is_not_checked():
    runs = w(1, 5), w(1, 9)
    assert goodrun.Picture(runs).unchecked() == (1, 1) and good(*runs)(w(1, 77)) == []


def test_a_branch_that_one_good_run_took():
    a = good(w(1, 1) + w(2, 2) + w(3, 3), w(1, 1) + w(3, 3))
    assert a(w(1, 1) + w(3, 3)) == a(w(1, 1) + w(2, 2) + w(3, 3)) == []
    assert a(w(1, 1) + w(2, 9) + w(3, 3))[0].byte == 2


def test_live_sees_each_byte_once(tmp_path):
    file = tmp_path / 'good.json'
    file.write_text(json.dumps({'kind': 'good runs', 'runs': [program((1, 2), 1), program((3, 4), 3)]}))
    live, run = suspect.Live(str(file)), program((1, 2), 2, 0x13)
    assert 'the good runs had 0x12' in live.byte(run[:1]) and live.byte(run[:1]) and live.byte(run[:2]) is None
    assert 'register 0x09' in live.state(run[:2])
    assert live.byte(None)                              # a gap in the history is no reason to let a byte go
    with pytest.raises(ValueError):
        (tmp_path / 'x.json').write_text('{}')
        suspect.Live(str(tmp_path / 'x.json'))


# Against the data sheet -----------------------------------------------------------
def by(name, *events):
    return [s.byte for s in suspect.look(sheet.Watch(sheet.Sheet((HERE / 'sheets' / (name + '.txt')).read_text())), sum(events, []))]


def at(device, register, *values, read=False):
    return [(device, read, register, k, v) for k, v in enumerate(values)]


def test_the_sheets_can_be_read():
    assert len(list((HERE / 'sheets').glob('*.txt'))) == 5


def test_lp5562():
    assert by('lp5562', at(0x30, 0, 0x40), at(0x30, 1, 0x3F), at(0x30, 8, 1), at(0x30, 4, 0xFF)) == []      # full brightness is legal
    assert by('lp5562', at(0x30, 1, 0x40), at(0x30, 8, 0x80), at(0x30, 0x0C, 1), at(0x30, 0x80, 1), at(0x30, 0x0D, 1)) == [1, 2, 3, 4, 5]
    assert by('lp5562', at(0x30, 0x10, 3)) == [1]                                   # no engine is in load mode
    assert by('lp5562', at(0x30, 1, 0x10), at(0x30, 0x10, 3)) == []
    assert by('lp5562', at(0x30, 0, 0x60), at(0x30, 9, 0), at(0x30, 0x0D, 0xFF), at(0x30, 9, 0)) == [2]     # held again after the reset


def test_tmag5273():
    assert by('tmag5273', at(0x35, 0, 0x14, 2, 0x70, 2)) == []                      # also the other magnetic range
    assert by('tmag5273', at(0x35, 0, 0x40), at(0x35, 0, 0x18), at(0x35, 7, 0x10), at(0x35, 3, 0x80), at(0x35, 0x12, 0)) == [1, 2, 3, 4, 5]
    assert by('tmag5273', at(0x35, 0x80, 0x40)) == [1]                              # bit 7 is no part of the register


def test_bq27441():
    def control(value):
        return at(0x55, 0, value & 255, value >> 8)
    config, opened = control(0x13), at(0x55, 6, 0x10, 0, read=True)
    block = [7] * 32
    block[10:14] = [7, 8, 0x1A, 0xB8]
    total = 255 - sum(block) & 255
    begin = [config, opened, at(0x55, 0x61, 0), at(0x55, 0x3E, 82), at(0x55, 0x3F, 0), at(0x55, 0x40, *[7] * 32, read=True), at(0x55, 0x4A, 7, 8, 0x1A, 0xB8)]
    bytes_ = sum(map(len, begin))
    assert by('bq27441', *begin, at(0x55, 0x60, total), control(0x42)) == []
    assert by('bq27441', *begin, at(0x55, 0x60, total ^ 1)) == [bytes_ + 1]
    assert by('bq27441', at(0x55, 6, 0, 0, read=True), at(0x55, 0x61, 0), at(0x55, 0x3E, 82)) == [4]        # not open
    assert by('bq27441', control(0x10)) == [1, 2] and by('bq27441', control(0x0113)) == [2]
    assert by('bq27441', at(0x55, 0x1C, 1)) == [1]


def test_lp5024():
    assert by('lp5024', at(0x28, 0, 0x40, 0x3C, 0, 5, 5, 5)) == []
    assert by('lp5024', at(0x28, 0, 0x41), at(0x28, 1, 0x7C), at(0x28, 0x28, 1), at(0x28, 0x27, 0)) == [1, 2, 3, 4]


def test_tla2024():
    assert by('tla2024', at(0x48, 1, 0xC3, 0x83), at(0x48, 0, 1, 2, read=True)) == []
    assert by('tla2024', at(0x48, 1, 0xC3, 0x80), at(0x48, 0, 1)) == [2, 3]


def test_a_mistake_in_a_sheet_has_its_line():
    with pytest.raises(ValueError, match='line 2'):
        sheet.Sheet('device 0x30\n0x00 NAME, 1.1, something\n')


# Against the rules of the bus -----------------------------------------------------
class Wires:
    """Draws the two wires, in microseconds."""

    def __init__(self, low=1.5, high=1.0):
        self.now, self.rows, self.low, self.high = 10.0, [], low, high

    def set(self, scl, sda, wait):
        self.rows.append('%d %d' % (self.now * 60, 5 * scl | 10 * sda))
        self.now += wait

    def start(self):
        self.set(1, 1, 2)
        self.set(1, 0, 1)
        self.set(0, 0, 0.5)

    def bit(self, one, setup=None):
        self.set(0, one, self.low - 0.5 if setup is None else setup)
        self.set(1, one, self.high)
        self.set(0, one, 0.5)

    def byte(self, value, refused=False, **how):
        for k in range(7, -1, -1):
            self.bit(value >> k & 1, **how)
        self.bit(int(refused))

    def stop(self):
        self.set(0, 0, 1)
        self.set(1, 0, 1)
        self.set(1, 1, 2)

    def found(self, folder):
        (folder / 'lines.txt').write_text('\n'.join(self.rows) + '\n')
        return [(f.kind, f.after) for f in busrules.look(folder / 'lines.txt')]


def message(wires, **how):
    wires.start()
    wires.byte(0x60)
    wires.byte(1)
    wires.byte(0xA5, **how)
    return wires


def test_a_clean_message_is_fine(tmp_path):
    wires = message(Wires())
    wires.stop()
    message(wires).stop()
    assert wires.found(tmp_path) == []


def test_the_broken_rules(tmp_path):
    assert message(Wires()).found(tmp_path)[-1] == ('bus busy', 1)
    wires = message(Wires(), refused=True)
    wires.stop()
    assert wires.found(tmp_path) == [('acknowledge', 1)]
    wires = Wires()
    wires.start()
    wires.byte(0x60, refused=True)
    wires.stop()
    assert wires.found(tmp_path) == [('acknowledge', 0)]
    wires = message(Wires(low=1.0))
    wires.stop()
    assert {kind for kind, _ in wires.found(tmp_path)} == {'low', 'clock'}
    wires = message(Wires(high=0.3, low=2.5))
    wires.stop()
    assert {kind for kind, _ in wires.found(tmp_path)} == {'high'}
    wires = message(Wires(), setup=0.01)
    wires.stop()
    assert 'setup' in {kind for kind, _ in wires.found(tmp_path)}


def test_data_that_changes_while_the_clock_is_high(tmp_path):
    wires = Wires()
    wires.start()
    wires.bit(0)
    wires.set(0, 0, 1)
    wires.set(1, 0, 0.5)
    wires.set(1, 1, 0.5)
    assert wires.found(tmp_path)[0][0] == 'data'


def test_a_pause_that_a_data_sheet_wants(tmp_path):
    wires = message(Wires())
    wires.stop()
    message(wires).stop()
    wires.found(tmp_path)
    assert len(busrules.free(tmp_path / 'lines.txt', 66, '')) == 1 and not busrules.free(tmp_path / 'lines.txt', 2, '')


# The exam -------------------------------------------------------------------------
def test_where_the_first_stop_is():
    bug = {'at': [DEVICE, 1, 0], 'wrong': 0x13}
    run = program((1, 2), 2, 0x13)
    assert exam.target(bug, run) == 1 and exam.verdict(look(run), bug, 1) == 'at the byte'
    assert exam.target(dict(bug, nth=2), run) is None
    assert exam.verdict(look(run[1:]), bug, None) == 'missing byte named' and exam.verdict([], bug, 1) == 'never'
    assert exam.verdict(look(run), bug, 5) == 'earlier' and exam.verdict(look(run), bug, 0) == 'later'


def test_an_earlier_byte_with_the_same_value_is_not_the_wrong_one():
    """As in lp5562: the light goes on with 0xFF, and then off with 0xFF. Only the second one is wrong."""
    bug = {'name': 'light', 'at': [DEVICE, 4, 0], 'wrong': 0xFF}
    run = w(4, 0xFF) + w(4, 0xFF)
    assert exam.target(bug, run, 2) == 2 and exam.target(bug, run, None) is None and exam.target(bug, run) == 1


def test_the_page_has_the_results():
    assert page.main(check=True) == 0
