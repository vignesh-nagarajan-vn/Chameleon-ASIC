"""The proofs of uart_break (formal/serial) have to fail on the faults that it had, and
on faults planted here."""

import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'formal', 'serial'))

import receiver  # noqa: E402
import ring  # noqa: E402

with open(ring.CURRENT, encoding='utf-8') as f:
    SOURCE = f.read()
GXX = pytest.mark.skipif(not shutil.which('g++'), reason='needs g++')


def changed(old, new):
    assert SOURCE.count(old) == 1
    return SOURCE.replace(old, new)


@pytest.fixture(scope='module')
def search(tmp_path_factory):
    return ring.build(str(tmp_path_factory.mktemp('ring')))


# ------------------------------------------------------------ the receiving engine
def test_receiver_at_the_top_rate():
    rx = receiver.SerialRx(468_750)
    slow, fast = receiver.limits(rx)
    assert (slow, fast) == (62_500, 37_500)
    assert receiver.prove(rx, 0, 0, fast).holds
    no = receiver.prove(rx, 0, 0, fast + 100)
    assert not no.holds and receiver.replay(rx, no.trace)[0]


def test_a_low_pulse_is_ignored():
    good, text = receiver.noise()
    assert good and '0.500 bit is ignored' in text and '0.625 bit' in text


def test_noise_keeps_the_place():
    old, new = '    jmp pin 0, rxbyte ', '    jmp pin 0, rx '
    assert receiver.places(468_750)[0]
    rx = receiver.SerialRx(468_750, source=changed(old, new))
    assert receiver.in_order(rx, 0) and not receiver.in_order(rx, 0, True)


def test_the_version_before_fv35():
    with open(ring.OLD['135dcd7'], encoding='utf-8') as f:
        assert not receiver.noise(f.read())[0]


@pytest.mark.parametrize('old, new', [
    # `head` counts a byte that is not in the ring yet.
    ('    st isr, [y++ + ring]\n    and y, 63\n    st y, [head]              ; the byte counts from here on\n',
     '    mov x, y\n    add x, 1\n    st x, [head]\n    st isr, [y++ + ring]\n    and y, 63\n'),
    # One bit read a tick too late: at the clock limit it is the next one.
    ('    set x, 6 [6]\n', '    set x, 6 [7]\n'),
])
def test_planted_in_the_receiver(old, new):
    rx = receiver.SerialRx(468_750, source=changed(old, new))
    assert not all(receiver.prove(rx, 0, *d).holds for d in ((62_400, 0), (0, 37_400)))


# ------------------------------------------------------------ the sending engine
@GXX
def test_sending_engine(search):
    case = ring.Case()
    r = case.run(search)
    assert r['result'] == 'proved' and not case.empty(r)
    assert r['waiting'] == 63 and r['apart'] < ring.NEVER_CLOSER
    assert case.run(search, after_stop=17)['why'] == 'the ring overflows'


@GXX
def test_the_version_before_fv50(search):
    r = ring.Case(ring.OLD['d65613f']).run(search)
    assert r['why'] == 'a byte leaves long after the last look at the breakpoints'


PLANTED = {
    'the ring overflows': ('    cmp x, 20\n', '    cmp x, 19\n'),
    'a bit does not come 32 ticks after the one before': ('    set pins, 2, 0 [1]\nflowed:', '    set pins, 2, 0\nflowed:'),
    'a start bit before the end of the stop bit': ('    set pins, 1, 1 [3] ', '    set pins, 1, 1 [2] '),
    'a byte stops twice': ('    jmp !x, resumed\n', '    jmp !x, next\n'),
    'the engine reads the byte again after its start bit':
        ('    st y, [tail] [25]\n', '    nop\n    nop [25]\n'),
    'a byte starts though the receiver is not ready': ('    jmp pin 0, busy\n', '    nop\n'),
    'the engine does not look at `head` for too long': ('    call flow\n    ld x, [hold]\n', '    nop [31]\n    ld x, [hold]\n'),
    'a byte starts though the chip does not drive its pins': ('    set pindirs, 3, 3\n', '    nop\n'),
    'the line changes in the middle of a bit':
        ('    set pins, 3, 1            ; line idle, sender may go\n', '    nop\n'),
    '"go" does not come though there is room': ('    set pins, 2, 0 [1]\n', '    nop [1]\n'),
    'a byte starts while the host holds the line': ('    jmp held\n', '    jmp go\n'),
}


@GXX
@pytest.mark.parametrize('why', PLANTED)
def test_planted_in_the_sending_engine(search, tmp_path, why):
    path = tmp_path / 'planted.cham'
    path.write_text(changed(*PLANTED[why]), encoding='utf-8')
    assert ring.Case(str(path)).run(search)['why'] == why


def test_all_places_of_the_ring_are_alike(tmp_path):
    assert ring.rotation() is None
    path = tmp_path / 'planted.cham'
    old = '    ld y, [tail]\n    add y, 1\n    and y, 63\n'
    path.write_text(changed(old, old.replace('63', '31')), encoding='utf-8')
    assert ring.rotation(str(path))


def test_one_stop_at_all_places(tmp_path):
    # `y` is `head` here, and 0 at one place of 64.
    path = tmp_path / 'planted.cham'
    path.write_text(changed('    jmp pin 0, busy\n    jmp go\n', '    jmp pin 0, busy\n    jmp y--, go\n'), encoding='utf-8')
    assert 'stops at one byte' in ring.rotation(str(path))
    path.write_text(changed('    st x, [key]\n', '    st y, [key]\n'), encoding='utf-8')
    assert '`key`' in ring.rotation(str(path))


@pytest.mark.parametrize('old, new', [
    # Two random bit flips that the proof once let through.
    ('    ld x, [y + ring]\n    shl x, 8\n', '    ld x, [y + hold]\n    shl x, 8\n'),
    ('    st x, [prev]\n', '    st y, [prev]\n'),
])
def test_the_byte_before_is_kept(tmp_path, old, new):
    path = tmp_path / 'planted.cham'
    path.write_text(changed(old, new), encoding='utf-8')
    assert 'the byte before' in ring.rotation(str(path))


@GXX
def test_the_golden_model_is_in_the_search(search):
    wrong, ticks, stops, _ = ring.follow(search, 1, 40)
    assert wrong is None and ticks > 20_000 and stops


def test_18_bytes_after_stop():
    assert ring.after_stop(18) and not ring.after_stop(19)
