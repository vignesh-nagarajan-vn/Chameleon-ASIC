"""The proofs of formal/breakpoints have to fail on the faults that i2c_break had.

Seven faults were found by tests (docs/firmware-verification.md): FV-32, 33, 34, 36
and 47 stop at the wrong byte, FV-48 and 49 lose the bus. formal/breakpoints/old has
the program as it was before each fix. Every counterexample runs again on the golden
model.
"""

import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'formal', 'breakpoints'))

pytest.importorskip('z3')
if not shutil.which('g++'):
    pytest.skip('needs g++', allow_module_level=True)

import golden  # noqa: E402
import prove  # noqa: E402
import which_byte  # noqa: E402


@pytest.fixture(scope='module')
def explore(tmp_path_factory):
    return prove.build(str(tmp_path_factory.mktemp('explore')))


# ------------------------------------------------------------ the search itself
@pytest.mark.parametrize('slots, seed', [('every', 1), ('every', 2), ('empty', 3)])
def test_the_search_engine_is_the_golden_model(explore, slots, seed):
    case = prove.Case(slots=slots)
    r = case.run(explore, walk=40000, seed=seed)
    assert 'why' not in r and len(r['trace']) == 40000
    assert golden.compare(case.program, case.words, r['trace']) is None


def test_a_wrong_register_in_a_trace_is_noticed(explore):
    case = prove.Case(slots='empty')
    trace = case.run(explore, walk=3000, seed=4)['trace']
    f = trace[2000].split()
    f[5] = '%x' % (int(f[5], 16) ^ 1)
    trace[2000] = ' '.join(f)
    assert 'x is' in golden.compare(case.program, case.words, trace)


def test_a_search_that_tries_nothing_is_no_proof(explore):
    """A controller that never gets to its first clock breaks no rule."""
    case = prove.Case()
    r = case.run(explore, high=10**6, setup_start=10**6, setup_stop=10**6)
    assert r['result'] == 'proved' and case.empty(r)


# ------------------------------------------------------------ the bus is not damaged
def test_no_breakpoint_damages_the_bus(explore):
    case = prove.Case()
    r = case.run(explore)
    assert r['result'] == 'proved' and case.empty(r) == []


def test_a_pointer_for_each_device_does_not_damage_the_bus(explore):
    case = prove.Case(positions=True)
    r = case.run(explore)
    assert r['result'] == 'proved' and case.empty(r) == []


@pytest.mark.parametrize('slots, seed', [('every', 5), ('empty', 6)])
def test_the_search_engine_is_the_golden_model_with_the_table(explore, slots, seed):
    case = prove.Case(slots=slots, positions=True)
    r = case.run(explore, walk=40000, seed=seed)
    assert 'why' not in r and len(r['trace']) == 40000
    assert golden.compare(case.program, case.words, r['trace']) is None


def test_a_store_outside_the_table_is_noticed(explore, monkeypatch):
    """The address byte itself as the place in the table: it has 8 bits, and the table 128 words."""
    real = prove.wirebreak.positions

    def wrong(program, base):
        table, (at, words), call = real(program, base)
        words = list(words)
        words[16] = prove.asm.assemble_one('.program p\n    nop\n').words[0]        # shr y, 1
        return [table, (at, words), call]
    monkeypatch.setattr(prove.wirebreak, 'positions', wrong)
    r = prove.Case(positions=True).run(explore)
    assert (r['result'], r['why']) == ('broken', 'the program leaves its table')


@pytest.mark.parametrize('commit', list(prove.OLD))
def test_fv49_a_break_in_the_ninth_clock(explore, commit):
    why, seen, differs = prove.example(explore, prove.OLD[commit])
    assert why == 'a clock too many for the device' and differs is None
    # Address, NACK, and a START in the ninth clock that the program misses.
    assert seen == 'S s 0 0 1 0 1 0 1 0 0 1 S'


@pytest.mark.parametrize('commit', ['75a9e49', '5479b8b', '30d0827'])
def test_fv48_a_read_that_ends_before_its_first_byte(explore, commit):
    """FV-49 comes first in these versions, so its trigger is left out."""
    why, seen, differs = prove.example(explore, prove.OLD[commit], break_ninth=0)
    assert why == 'the chip holds SDA low and stops a STOP' and differs is None
    assert seen == 'S s 0 0 1 0 1 0 1 0 1 0 0 1 0 1 0 1 0 1 S'


# ------------------------------------------------------------ the right byte stops
@pytest.mark.parametrize('linear', [True, False])
def test_a_breakpoint_stops_its_byte_and_no_other(linear):
    proof = which_byte.Proof(kinds=(linear,))
    assert proof.prove() and sum(stops for _, stops in proof.cases) > 0


def old_faults(commit, linear):
    old = os.path.join(which_byte.HERE, 'old')
    host = which_byte.load_host(os.path.join(old, 'wirebreak_before_%s.py' % commit))
    return which_byte.faults(prove.OLD[commit], host, linear)


MISSED, WRONG = 'misses its byte', 'stops at the wrong byte'


def test_fv32_fv34_fv36_a_device_that_counts_up():
    found = old_faults('75a9e49', True)
    # FV-32: a read that goes on without a pointer. FV-34: from 0xFF on to 0.
    assert (MISSED, 'pointer of its own', 'not past 0xFF', 'right address') in found
    assert (MISSED, 'pointer of its own', 'past 0xFF', 'right address') in found
    # FV-36: the count goes into the address, so a read stops at a write breakpoint
    # of the next device.
    trace, stop, _ = found[WRONG, 'pointer of its own', 'past 0xFF', 'not right address']
    device = int(trace.split()[1], 16) >> 1
    assert stop['device'] == (device + 1) % 128 and not stop['read'] and trace.endswith('* P')


def test_fv33_the_pointer_of_another_device():
    found = old_faults('75a9e49', False)
    assert (WRONG, 'not pointer of its own', 'not past 0xFF', 'right address') in found
    assert not [k for k in found if k[1] == 'pointer of its own']


def test_fv47_a_pointer_that_looks_like_an_address():
    found = old_faults('5479b8b', True)
    # The other device's pointer is taken for an address byte, and its register for 0.
    for pointer in ('not past 0xFF', 'past 0xFF'):
        trace, stop, _ = found[WRONG, 'not pointer of its own', pointer, 'not right address']
        assert stop['device'] << 1 | stop['read'] == int(trace.split()[2], 16) and stop['register'] == 0
    assert not [k for k in found if k[1] == 'pointer of its own' or k[0] == MISSED]


# ------------------------------------------------------------ address byte 1
def test_a_breakpoint_on_address_byte_1_stops_other_devices():
    """The one exception to the theorem, on the program as it is. Address byte 1 means
    "no device" inside the program, so a breakpoint on it matches any device that has
    no pointer of its own. I2C has no device there (UM10204 3.1.15)."""
    proof = which_byte.Proof(kinds=(False,), assume=False)
    assert not proof.prove(once=True)
    for p in proof.problems:
        stop = p['stops'][0]
        assert (stop['device'], stop['read'], stop['register']) == (0, 1, 0)
    example = which_byte.Example(proof, [dict(device=0, read=1, register=0, index=0, linear=False)])
    shortest = [(0x91, [0x55])]
    assert which_byte.text(shortest, example.model(shortest)) == 'S 91 55* P'
    assert example.expected(shortest) == []
