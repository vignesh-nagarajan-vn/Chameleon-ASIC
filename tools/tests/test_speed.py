"""chameleon/speed: the speed limit of a program, read from its code."""
import random

import pytest

from chameleon.speed import __main__ as cli, compare, trial
from chameleon.speed.check import HERE, Sheet

RULES = HERE / 'rules'


def test_the_predictions_are_what_the_tool_says_today():
    assert cli.main(['--check']) == 0


def test_every_prediction_is_what_the_sweep_measured():
    rows = list(compare.rows())
    assert len(rows) >= 20
    assert [r for r in rows if r[3] != r[4]] == []


def test_one_tick_more_after_the_start_condition_of_i2c():
    """By hand: tHD;STA is one tick, 1.3 us at most 600 ns. A second tick halves the DIV it needs."""
    path = RULES / 'i2c_controller.toml'
    sheet = Sheet(path, 'Fast-mode')
    first = sheet.explore().limits()
    assert first['first'][0]['rule'].startswith('tHD;STA')
    line = first['first'][0]['start']
    text = '\n'.join(sheet.text)
    rows = text.split('\n')
    body = rows[line - 1].split(';')[0].rstrip()
    assert '[' not in body
    rows[line - 1] = body + ' [1]'
    second = Sheet(path, 'Fast-mode', source='\n'.join(rows)).explore().limits()
    assert second['fastest'] < first['fastest']
    assert not any(s['rule'].startswith('tHD;STA') and s['ticks'] == 1 for s in second['first'])


def test_a_rule_that_cannot_hold_is_named_with_its_line():
    sheet = Sheet(RULES / 'ws2812_framebuffer.toml', 'all four times').explore()
    limits = sheet.limits()
    assert limits['fastest'] is None
    assert limits['nominal'][0]['line'].startswith('jmp !y, zero')


@pytest.mark.parametrize('name', ['uart_tx', 'spi_controller', 'ws2812'])
def test_the_golden_model_agrees_at_both_sides_of_the_limit(name):
    klass = Sheet(RULES / (name + '.toml')).classes[0]
    rows = [trial.one((name, klass, k)) for k in range(3)]
    count = trial.summary(rows)
    assert count['read'] == 3 and count['good_good'] and count['times'] > 1000
    assert count['good_bad'] == count['bad_good'] == 0
    if name != 'uart_tx':                       # the divider is its limit: nothing is faster
        assert count['bad_bad'] >= 2


@pytest.mark.parametrize('name', ['i2c_transfer', 'ps2_device'])
def test_a_long_wait_in_one_step_changes_nothing(name):
    logs = []
    for skip in (False, True):
        sheet = Sheet(RULES / (name + '.toml'))
        rise = {s.name: 7 for s in sheet.signals}
        logs.append(trial.Wave(sheet, sheet.nominal, rise, random.Random(3), 300, True, 900, skip).log)
    assert len(logs[0]) > 40 and logs[0] == logs[1]


def test_what_the_second_round_calls_400_khz_breaks_the_low_time_of_i2c():
    """test/draw_bench.py, I2cLink: 1000 / khz / 8 us for a tick. DIV 6 is legal."""
    div = round(1000 / 400 / 8 * 60 / 4 * 256)
    path = RULES / 'i2c_transfer.toml'
    sheet = Sheet(path, 'Fast-mode').explore()
    assert 'tLOW, clock low' in [r.name for r, _ in sheet.all_broken(div)]
    assert sheet.holds(6 * 256)
    rule = next(r for r in sheet.data['rules'] if r['name'] == 'tLOW, clock low')
    for at, good in (div, False), (6 * 256, True):
        wave = trial.Wave(Sheet(path, 'Fast-mode'), at, {}, random.Random(1), 3000, False)
        assert (min(trial.measure(wave, rule)) * trial.NS >= 1300) == good
