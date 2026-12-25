"""formal/timing/uart_rx.py: the UART proofs hold, are tight, reach the
interesting states, and reject damaged programs."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'formal' / 'timing'))
import uart_rx as proof  # noqa: E402

UARTS = (lambda: proof.EngineUart(0x100), lambda: proof.EngineUart(0x3C0),
         lambda: proof.LaneUart(0x3C00))
SOURCE = (ROOT / 'programs/uart_rx/uart_rx.cham').read_text()


@pytest.mark.parametrize('uart', UARTS)
@pytest.mark.parametrize('ppm', (0, 20_000))
def test_bound_is_proved_and_tight(uart, ppm):
    uart = uart()
    hand = proof.by_hand(uart, ppm)
    assert proof.prove(uart, hand, ppm).holds
    broken = proof.prove(uart, hand + 1, ppm)
    assert not broken.holds
    assert proof.replay(uart, broken.trace)[0]


@pytest.mark.parametrize('uart', UARTS[:2])
def test_edges_in_place(uart):
    uart = uart()
    slow, fast = proof.limits(uart)
    for offsets, holds in (((slow, 0), True), ((slow + 100, 0), False),
                           ((0, fast), True), ((0, fast + 100), False)):
        assert proof.prove(uart, 0, *offsets).holds == holds


@pytest.mark.parametrize('uart', UARTS[1:])
def test_every_byte_reads_as_the_readme_says(uart):
    assert proof.words(uart())


def test_the_search_is_not_empty():
    """Every bit of a frame is reached, and so is a second frame that starts
    before the program is back at its wait: a fast sender, back to back."""
    uart = proof.EngineUart(0x100)
    seen = proof.prove(uart, proof.by_hand(uart, 0, 20_000), 0, 20_000).seen
    assert {state[0] for state in seen} == {'idle', 'stop', *range(9)}
    waiting = uart.waiting[0]
    assert any(state[0] == 0 and state[2][0] not in (waiting, waiting + 1) for state in seen)


@pytest.mark.parametrize('old, new', (
    ('set x, 6 [4]', 'set x, 6 [3]'), ('set x, 6 [4]', 'set x, 6 [5]'),
    ('set x, 6 [4]', 'set x, 5 [4]'), ('in pins, 1 [2]          ; data bits', 'in pins, 1 [1] ;')))
def test_damaged_programs_are_rejected(old, new):
    assert old in SOURCE
    good, bad = proof.EngineUart(0x3C0), proof.EngineUart(0x3C0, SOURCE.replace(old, new))
    hand = proof.by_hand(good, 10_000)
    assert proof.prove(good, hand, 10_000).holds
    assert not proof.prove(bad, hand, 10_000).holds


def test_an_engine_that_arms_too_late_is_rejected():
    """README of lane_uart: DIV has to be fast enough to arm within half a bit."""
    assert not proof.prove(proof.LaneUart(0x1000, div=0x400), 0, 0).holds
    assert proof.prove(proof.LaneUart(0x1000, div=0x100), 0, 0).holds


def test_a_divider_just_above_one_takes_far_less():
    """The README of uart_rx names dividers from 1 to 4.9 and senders 1% off. At
    1.059 the proof allows a sender 0.28% fast. A steady one, 0.5% fast and
    without jitter, spoils bytes there on the whole model. 0.2% fast does not."""
    uart = proof.EngineUart(0x10F)
    slow, fast = proof.limits(uart)
    assert fast == 2_851
    assert proof.prove(uart, 0, 0, fast).holds and not proof.prove(uart, 0, 0, 5_000).holds

    def received(offset):
        bit = 16 * 0x10F / 256 * (1 + offset)

        def wave(t):                    # zero bytes, back to back
            return int(not 0 <= t < 3_000 * bit or t // bit % 10 == 9)
        wave.end = 3_000 * bit
        return proof.simulate(uart, wave, 100)
    assert received(-0.002) == [0] * 300 != received(-0.005)
