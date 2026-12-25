"""The search over the two report endpoints of usb_break (formal/usb) has to find the
faults that the program had, faults planted here, and nothing in the program of today."""

import os
import random
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'formal', 'usb'))

import endpoints  # noqa: E402
import usb_golden as golden  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which('g++'), reason='needs g++')
SOURCE = endpoints.read(endpoints.CURRENT)


@pytest.fixture(scope='module')
def cable(tmp_path_factory):
    return endpoints.build(str(tmp_path_factory.mktemp('cable')))


def changed(old, new, source=SOURCE):
    assert source.count(old) == 1
    return source.replace(old, new)


def test_nothing_is_assumed_about_the_other_endpoint(cable):
    assert endpoints.holds(endpoints.Case().run(cable))


def test_requests_on_endpoint_0_do_not_get_in_the_way(cable):
    r = endpoints.Case().run(cable, endpoints.READS)
    assert endpoints.holds(r)


def test_one_setup_after_the_other(cable):
    for silent in (False, True):
        assert endpoints.Case().follow(cable, golden.hurry(silent).recorded()) is None


def test_a_buffer_is_read_before_it_is_written_again():
    # The search takes this for granted. README.md has the number for 60 runs.
    assert min(golden.reuse(random.Random(seed)) for seed in range(6)) > 60


def test_the_program_before_fv59(cable):
    r = endpoints.Case(endpoints.read(endpoints.SKIPPED)).run(cable)
    assert endpoints.holds(r, ['other_forgotten', 'asked_in_turn'])
    assert r['starved'][1, 'no_errors'] and r['starved'][2, 'no_errors']
    seldom = golden.frames(golden.TWICE_AS_OFTEN * 4, path=endpoints.SKIPPED)
    assert 1 not in seldom.device.asked
    assert {report[0] for report in golden.frames(golden.TWICE_AS_OFTEN * 4).got} >= {1, 2}


def test_the_program_before_fv55_and_fv57(cable):
    r = endpoints.Case(endpoints.read(endpoints.OLD)).run(cable)
    assert r['complete'] and r['lost'] is None
    for endpoint in (1, 2):
        assert r['starved'][endpoint, 'asked_in_turn'] and r['starved'][endpoint, 'other_forgotten']


@pytest.mark.parametrize('old, new, why', [
    ('    jmp x!=y, other\n    set y, 0x320\n', '    set y, 0x320\n', 'wrong endpoint'),
    ('    cmp x, 0xD2\n    jmp !z, retry ', '    cmp x, 0xD2\n    jmp !z, taken_anyway\ntaken_anyway: ', 'is missing'),
    ('    ld x, [0x303]\n    st x, [0x36F]\n', '    ld x, [0x303]\n    nop\n', 'is missing'),
], ids=['no look at the endpoint', 'no ACK is needed', 'a report put aside is forgotten'])
def test_a_program_that_loses_reports(cable, old, new, why):
    r = endpoints.Case(changed(old, new)).run(cable)
    assert r['lost'] and why in r['lost'][-1]


def test_a_program_that_uses_an_old_buffer(cable):
    source = changed('    cmp y, 0x32A\n    jmp !c, park\n', '    cmp y, 0x322\n    jmp !c, park\n')
    with pytest.raises(RuntimeError, match='a buffer that nobody has filled'):
        endpoints.Case(source).run(cable)


def test_a_program_that_never_lets_the_other_one_go(cable):
    r = endpoints.Case(changed('    evt sig 2\n    jmp main\nhit:', '    jmp main\nhit:')).run(cable)
    assert r['starved'][1, 'at_all'] and r['starved'][2, 'at_all']


@pytest.mark.parametrize('seed', range(100, 103))
def test_the_golden_model_does_nothing_that_the_search_leaves_out(cable, seed):
    different, instructions, reports, held = endpoints.compare(cable, seed)
    assert not different and instructions > 50_000 and reports


def test_a_wrong_word_shows_in_the_comparison(cable):
    lines = golden.anything(random.Random(7), 400_000).recorded()
    assert endpoints.Case().follow(cable, lines) is None
    # The question for the other endpoint is not written down.
    forgets = endpoints.Case(changed('    st y, [0x30F]\n    jmp nak\nother:', '    nop\n    jmp nak\nother:'))
    assert 'differs' in forgets.follow(cable, lines)
