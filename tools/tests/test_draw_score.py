"""The scoring script of the public draw (docs/draw), on made-up results."""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import draw_score as score  # noqa: E402

GOOD = dict(readme=True, program=True, registered=True, decoder=True, ran=True, green=True,
            negative=True, frozen=True)


def test_every_rule_is_needed():
    assert score.judge(GOOD, {}) == ('passed', [])
    for key in GOOD:
        state, missing = score.judge(dict(GOOD, **{key: False}), {})
        assert state == 'unfinished' and len(missing) == 1, key


def test_notes_cannot_make_a_pass():
    assert score.judge(GOOD, {'failed': 'x'})[0] == 'passed'
    assert score.judge(GOOD, {'reduced': 'x'})[0] == 'reduced rate'
    assert score.judge(dict(GOOD, green=False), {'failed': 'x'})[0] == 'failed'
    assert score.judge(dict.fromkeys(GOOD, False), {})[0] == 'not started'


def test_green_needs_all_tests_at_both_levels():
    assert score.green({'rtl': {'a': 'pass'}, 'gates': {'a': 'pass'}})
    assert not score.green({'rtl': {'a': 'pass'}, 'gates': {'a': 'fail'}})
    assert not score.green({'rtl': {'a': 'pass', 'b': 'skip'}, 'gates': {'a': 'pass', 'b': 'skip'}})
    assert not score.green({'rtl': {'a': 'pass', 'b': 'pass'}, 'gates': {'a': 'pass'}})
    assert not score.green({'rtl': {}, 'gates': {}})


def test_page_is_current():
    page = score.read('docs', 'draw', 'README.md')
    assert score.render(page) == page
