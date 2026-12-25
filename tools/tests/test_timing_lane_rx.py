"""formal/timing/lane_rx.py: the USB and CAN proofs hold, are tight, reach the
interesting states, and reject broken receivers and senders."""
from math import ceil
from pathlib import Path
import random
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'formal' / 'timing'))
import lane_rx as proof  # noqa: E402
from chameleon import host  # noqa: E402


@pytest.mark.parametrize('protocol', (proof.Usb, proof.Can))
@pytest.mark.parametrize('ppm', (0, 100, 15_000))
def test_bound_is_proved_and_tight(protocol, ppm):
    protocol = protocol()
    hand = proof.by_hand(protocol, ppm)
    assert proof.prove(protocol, hand, ppm).holds
    broken = proof.prove(protocol, hand + 1, ppm)
    assert not broken.holds
    sent, got = proof.replay(protocol, broken.trace)
    assert got[:len(sent)] != sent


@pytest.mark.parametrize('protocol', (proof.Usb, proof.Can))
def test_edges_in_place(protocol):
    protocol = protocol()
    slow, fast = proof.limits(protocol)
    for offsets, holds in (((slow, 0), True), ((slow + 100, 0), False),
                           ((0, fast), True), ((0, fast + 100), False)):
        assert proof.prove(protocol, 0, *offsets).holds == holds


def test_the_search_is_not_empty():
    """It reaches the longest runs, the whole tail of a CAN frame, a second
    frame after it, and every place of the bit timer that a drift can bring."""
    can = proof.Can()
    seen = proof.prove(can, proof.by_hand(can, 5_000), 5_000).seen
    senders = {state[0] for state in seen}
    assert senders == {'idle', 'delimiter', 'ack', 1, 2, 3, 4, 5} | {('tail', n) for n in range(1, 11)}
    assert {state[2][0] >> 8 for state in seen if state[0] == 1} >= set(range(23, 38))
    usb = proof.Usb()
    seen = proof.prove(usb, proof.by_hand(usb, 5_000), 5_000).seen
    assert {state[0] for state in seen} == {'idle', 1, 2, 3, 4, 5, 6, 7}


def test_wrong_lane_settings_are_rejected():
    ctrl = host.lane_ctrl(16, False, 6, 0, 0)
    for ldiv in (37, 43):
        usb = proof.Usb([(host.L_DIV, ldiv * 256), (host.L_CTRL, ctrl)])
        assert not proof.prove(usb, proof.by_hand(proof.Usb(), 15_000), 15_000).holds
    can = proof.Can()
    can.receiver.lane.idle_bits = 12        # no hard sync after 11 ones
    assert not proof.prove(can, proof.by_hand(can, 5_000), 5_000).holds


def test_a_sender_without_stuffing_is_rejected():
    for protocol, longest in ((proof.Usb(), 9), (proof.Can(), 7)):
        hand = proof.by_hand(protocol, 15_000)
        protocol.longest = longest
        assert not proof.prove(protocol, hand, 15_000).holds


def frames_lost(rate, count, seed=1, clocks=120, length=100):
    """Random stuffed CAN bits from a steady clock without any jitter, on a
    fresh lane, clock by clock. How many of `count` runs lose a bit?"""
    rng, lost = random.Random(seed), 0
    for _ in range(count):
        bits, run = [0], 1
        while len(bits) < length:
            bit = 1 - bits[-1] if run == 5 else rng.getrandbits(1)
            run = run + 1 if bit == bits[-1] else 1
            bits.append(bit)
        lane = proof.Lane(1)
        for addr, word in host.can_rx_lane_regs(clocks):
            lane.write_cfg(addr, word)
        lane.mode, got, phase, clock = 2, [], rng.random(), 0
        lane._rx_bit = got.append
        lane.dp_acc = 256 * rng.randrange(clocks)
        for k, bit in enumerate(bits + [1 - bits[-1]]):
            while clock < ceil((k + 1) * clocks / (1 + rate) - phase):
                lane._rx_line(bit)
                clock += 1
        got = got[got.index(0):] if 0 in got else []
        lost += got[:length] != bits
    return lost


def test_the_rate_table_passes_where_frames_are_lost():
    """docs/rates.md: can_rx passes its test at a sender rate of -4.8%. The proof
    puts the limit at -4.76%, and random frames agree with the proof."""
    slow, fast = proof.limits(proof.Can(120))
    assert (slow, fast) == (50_000, 48_333)
    assert frames_lost(1 / (1 + slow * 1e-6) - 1 + 1e-9, 20) == 0
    assert frames_lost(-0.048, 20) > 5
