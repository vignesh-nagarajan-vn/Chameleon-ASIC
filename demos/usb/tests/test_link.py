"""The link layer against worked values from the USB 2.0 specification and
the USB-IF CRC white paper, so it does not judge itself."""

import random

import pytest

from usbsim import link


def test_pid_bytes_carry_their_complement():
    for pid in link.PID_NAMES:
        assert link.pid_ok(pid)
    assert not link.pid_ok(0x2E)


def residue(bits, width, poly, init):
    """The CRC register after data and its CRC, LSB first, before any final
    inversion. USB 2.0 8.3.5 gives the values a correct packet leaves."""
    crc = init
    for bit in bits:
        crc = (crc >> 1) ^ (poly if (crc ^ bit) & 1 else 0)
    return crc


@pytest.mark.parametrize('seed', range(50))
def test_crc5_residue(seed):
    # Residual 01100 (USB 2.0 8.3.5.1), here in shift-right form.
    field = random.Random(seed).randrange(1 << 11)
    word = field | link.crc5(field) << 11
    assert residue([(word >> i) & 1 for i in range(16)], 5, 0x14, 0x1F) == 0b00110


@pytest.mark.parametrize('seed', range(50))
def test_crc16_residue(seed):
    # Residual 1000000000001101 (USB 2.0 8.3.5.2), in shift-right form.
    rng = random.Random(seed)
    packet = link.data_packet(link.DATA0, [rng.randrange(256) for _ in range(rng.randrange(9))])
    bits = [(b >> i) & 1 for b in packet[1:] for i in range(8)]
    assert residue(bits, 16, 0xA001, 0xFFFF) == 0xB001


def test_setup_token_bytes():
    assert link.token(link.SETUP, 0, 0) == [0x2D, 0x00, 0x10]


def test_crc16_of_nothing():
    assert link.crc16([]) == 0x0000   # a zero-length packet sends CRC 00 00


def test_stuffing_after_six_ones():
    assert link.stuff([1] * 6) == [1] * 6 + [0]
    assert link.stuff([1] * 12) == [1] * 6 + [0] + [1] * 6 + [0]
    assert link.stuff([1, 1, 1, 1, 1, 0, 1]) == [1, 1, 1, 1, 1, 0, 1]


def test_sync_is_kjkjkjkk():
    symbols = link.encode(link.handshake(link.ACK))
    K, J = link.K, link.J
    assert symbols[:8] == [K, J, K, J, K, J, K, K]
    assert symbols[-3:] == [link.SE0, link.SE0, J]


@pytest.mark.parametrize('seed', range(20))
def test_round_trip(seed):
    rng = random.Random(seed)
    data = [rng.choice([0xFF, rng.randrange(256)]) for _ in range(rng.randrange(9))]
    for packet in (link.data_packet(link.DATA1, data), link.token(link.IN, rng.randrange(128), 1),
                   link.handshake(link.NAK)):
        assert link.decode(link.encode(packet)) == (packet, None)


def test_decode_finds_errors():
    packet = link.data_packet(link.DATA0, [1, 2, 3])
    sym = link.encode(packet)
    flipped = sym[:20] + [link.J if sym[20] == link.K else link.K] + sym[21:]
    got, error = link.decode(flipped)
    assert error is not None
    # Seven 1s in a row with no stuff bit.
    raw = link.to_bits([link.DATA0]) + [1] * 7 + [0]
    assert link.decode(link.nrzi(raw) + [link.SE0, link.SE0, link.J])[1] == 'bit stuffing error'
