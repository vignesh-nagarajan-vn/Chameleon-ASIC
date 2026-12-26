"""scripts/blind_score.py: only a protocol that meets every criterion of
docs/prereg.md section 4 is scored as passed. The list here is made up."""

import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'scripts'))
import blind_score as score  # noqa: E402
import chip_modules  # noqa: E402

TESTS = {'chip_aaa': 'pass', 'chip_aaa_negative': 'pass'}
GOOD = dict(program=True, readme=True, registered=True, decoder=True, frozen=True,
            rtl=TESTS, gates=TESTS, failed='')


def test_everything_met_passes():
    assert score.judge('aaa', GOOD) == ('passed', [])


@pytest.mark.parametrize('change, missing', [
    (dict(program=False), 'program'),
    (dict(readme=False), 'README'),
    (dict(registered=False), 'chip test'),
    (dict(decoder=False), 'listed decoder'),
    (dict(frozen=False), 'frozen hardware'),
    (dict(rtl={}), 'RTL'),
    (dict(gates={}), 'gate level'),
    (dict(gates={**TESTS, 'chip_aaa': 'fail'}), 'gate level'),
    (dict(gates={**TESTS, 'chip_aaa_negative': 'skip'}), 'gate level'),
    (dict(rtl={'chip_aaa': 'pass'}), 'negative control at RTL'),
    (dict(rtl={**TESTS, 'chip_aaa_more': 'pass'}), 'same tests at both levels'),
])
def test_each_criterion_blocks_a_pass(change, missing):
    facts = {**copy.deepcopy(GOOD), **change}
    state, why = score.judge('aaa', facts)
    assert state == 'unfinished' and missing in why
    assert score.judge('aaa', {**facts, 'failed': 'reason'}) == ('failed', why)


def test_a_failure_note_does_not_hide_a_pass():
    assert score.judge('aaa', {**GOOD, 'failed': 'reason'})[0] == 'passed'


def test_table_lists_every_protocol():
    none = dict(program=False, readme=False, registered=False, decoder=False, frozen=True,
                rtl={}, gates={}, failed='')
    rows = [['1', 'aaa', 'Alpha', '1', 'r', 'k'], ['2', 'b-b', 'Beta', '1', 'r', 'k'],
            ['3', 'ccc', 'Gamma', '1', 'r', 'k']]
    run = {score.module('aaa'): dict(tests=TESTS, url='u', sha='s')}
    text = score.table(rows, {'rtl': run, 'gates': run}, {'aaa': {'roles': 'both'}},
                       {'aaa': GOOD, 'b-b': {**none, 'failed': 'needs 12 pins'}, 'ccc': none})
    assert text.startswith('**1 of 3 passed**, 1 failed, 0 unfinished, 1 not started.')
    assert '| 1 | Alpha | [aaa](../programs/aaa) | both | [2 of 2](u) | [2 of 2](u) | **passed** |' in text
    assert '| 2 | Beta | b-b |  |  |  | failed: needs 12 pins |' in text
    assert score.module('b-b') == 'test_b_b_chip'


def test_results_are_read_from_junit():
    xml = b"""<testsuites><testsuite>
      <testcase classname="m" name="a"/>
      <testcase classname="m" name="b"><failure/></testcase>
      <testcase classname="m" name="c"><skipped/></testcase></testsuite></testsuites>"""
    assert score.cases(xml) == {'m': {'a': 'pass', 'b': 'fail', 'c': 'skip'}}


def test_module_lists():
    text = 'COCOTB_TEST_MODULES = a,b\nBLIND_TEST_MODULES = c,d\n'
    assert (chip_modules.base(text), chip_modules.blind(text)) == (['a', 'b'], ['c', 'd'])
    text = 'COCOTB_TEST_MODULES = a\nBLIND_TEST_MODULES =\ncomma := ,\n'
    assert chip_modules.blind(text) == []


def test_page_is_current():
    with open(score.PAGE, encoding='utf-8') as f:
        page = f.read()
    assert score.render(page) == page


def test_a_branch_comes_before_main(monkeypatch, tmp_path):
    """fetch('b') takes a module from the runs of b if they hold it, also when
    it failed there, and the rest from main."""
    runs = {'b': [1], 'main': [2]}
    held = {1: {'test_x_chip': 'fail'}, 2: {'test_x_chip': 'pass', 'test_y_chip': 'pass'}}

    class Zip:
        def __init__(self, run):
            self.run = run

        def namelist(self):
            return ['r.xml']

        def read(self, _):
            return '<a>' + ''.join(
                f'<testcase classname="{m}" name="t">{"<failure/>" if v == "fail" else ""}</testcase>'
                for m, v in held[self.run].items()) + '</a>'

    monkeypatch.setattr(score, 'CI', str(tmp_path / 'ci.json'))
    monkeypatch.setattr(chip_modules, 'blind', lambda _: ['test_x_chip', 'test_y_chip'])
    monkeypatch.setattr(score.evidence, 'gh', lambda path: score.json.dumps(
        {'workflow_runs': [{'id': n} for n in runs[path.split('branch=')[1]]]}))
    monkeypatch.setattr(score.evidence, 'artifact', lambda run, _: Zip(run))
    monkeypatch.setattr(score.evidence, 'head', lambda run: {'sha': str(run['id'])})
    for branch, want in (('b', {'x': '1', 'y': '2'}), ('main', {'x': '2', 'y': '2'})):
        score.fetch(branch)
        got = score.load(score.CI)['rtl']
        assert {k[5]: v['sha'] for k, v in got.items()} == want
