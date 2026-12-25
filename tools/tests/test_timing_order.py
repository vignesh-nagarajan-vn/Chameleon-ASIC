"""The order of the data instructions of i2c_break (formal/breakpoints/order.py) has to
notice a program whose choice of byte depends on the timing of the bus."""

import os
import shutil
import sys

import pytest

pytest.importorskip('z3')
if not shutil.which('g++'):
    pytest.skip('needs g++', allow_module_level=True)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'formal', 'breakpoints'))

import order  # noqa: E402
import prove  # noqa: E402

FAST = {k: v for k, v in prove.FAST.items() if k != 'halfbit'}
with open(prove.CURRENT, encoding='utf-8') as f:
    SOURCE = f.read()

# Faults that only a quick START shows: the word is spoiled where the program notices
# that SCL fell inside its STOP. The one timing of which_byte.py never gets there.
PLANTED = {
    'index': ('    ret t\n    set pindirs, 1, 1\nhalf:',
              '    ret t\n    set pindirs, 1, 1\n    ld x, [index]\n    add x, 1\n    st x, [index]\nhalf:'),
    'owner': ('    jmp pin 0, risen\n    set pindirs, 1, 1\n',
              '    jmp pin 0, risen\n    set pindirs, 1, 1\n    st x, [owner]\n'),
}


@pytest.fixture(scope='module')
def explore(tmp_path_factory):
    return prove.build(str(tmp_path_factory.mktemp('explore')))


def search(explore, source, states=130000000):
    automaton, note, good = order.learn(source)
    r = order.case_of(automaton, note, source).run(explore, follow=0, states=states, **FAST)
    return automaton, good, r


@pytest.mark.parametrize('name', PLANTED)
def test_a_fault_at_some_timings_only(explore, tmp_path, name):
    old, new = PLANTED[name]
    assert SOURCE.count(old) == 1
    path = tmp_path / 'planted.cham'
    path.write_text(SOURCE.replace(old, new), encoding='utf-8')
    _, good, r = search(explore, str(path), 5000000)
    assert good                        # which_byte.py alone does not see it
    assert (r['result'], r['why']) == ('broken', 'a data instruction runs out of order')


def test_the_version_before_fv49(explore):
    """It misses a START in the ninth clock. At the one timing it passes."""
    _, good, r = search(explore, prove.OLD['89e6339'], 5000000)
    assert good and r['result'] == 'broken'


def test_another_byte_is_noticed(explore):
    """The search compares what goes into `addr` and `ptr` with the byte on the bus."""
    automaton, note, _ = order.learn()
    case = order.case_of(automaton, note)
    labels = case.program.labels
    a = next(a for a in sorted(note) if case.words[a] == case.words[labels['address'] + 9])
    # `st x, [addr]` becomes a store of a constant: the ld before it loads the phase.
    case.text += 'word %x %x\n' % (a - 1, case.words[a - 1] - labels['byte'] + labels['phase'])
    r = case.run(explore, follow=0, states=5000000, **FAST)
    assert (r['result'], r['why']) == ('broken', 'the program keeps another byte than the controller sent')


def test_an_order_without_a_reason_is_refused():
    """Two ways on, and no data word that decides."""
    with pytest.raises(order.NotTheSame):
        order.Automaton('a', [('a', ('S', 6, 7), 'a'), ('a', ('S', 6, 8), 'a')], set(), 98, 99)
    order.Automaton('a', [('a', ('S', 6, 7), 'a'), ('a', ('S', 6, 8), 'a')], {6}, 98, 99)
