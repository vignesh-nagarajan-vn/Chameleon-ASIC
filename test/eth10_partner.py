"""10BASE-T link partner for the receive tests, written from IEEE 802.3
clauses 3, 7 and 14, not from the chip: a transmitter with its own clock.

A frame is 7 octets 0x55, the SFD 0xD5, the MAC frame and its FCS, each octet
least significant bit first. Manchester: a 1 is low then high, a 0 is high
then low, 50 ns each. The frame ends with TP_IDL, a high level of 300 ns,
then the line is quiet (0). A link pulse is 100 ns high.

Levels are those of a receive pair behind a comparator with squelch: 1 for
positive, 0 for negative or quiet. No simulator is needed here, so
scripts/eth10_margin.py uses the same model.
"""

import zlib

HALF_NS = 50.0
TP_IDL_NS = 300.0
PREAMBLE = b'\x55' * 7
SFD = b'\xd5'


def with_fcs(frame):
    """The MAC frame padded to 60 octets, then its FCS by zlib."""
    frame = bytes(frame).ljust(60, b'\x00')
    return frame + zlib.crc32(frame).to_bytes(4, 'little')


def fcs_ok(data):
    return zlib.crc32(data[:-4]) == int.from_bytes(data[-4:], 'little')


def bits_of(octets):
    return [b >> k & 1 for b in octets for k in range(8)]


def edges(octets, ppm=0.0, jitter_ns=0.0, rng=None, shape='extreme'):
    """(time in ns, new level) for the octets, sent by a clock `ppm` fast,
    from the start of the first bit. Every edge of the data moves by up to
    jitter_ns either way: to one of the two extremes ('extreme', the worst
    case) or anywhere between them ('uniform')."""
    half = HALF_NS / (1 + ppm * 1e-6)
    out, level, t = [], 0, 0.0

    def move():
        if not jitter_ns:
            return 0.0
        if shape == 'extreme':
            return rng.choice((-jitter_ns, jitter_ns))
        return rng.uniform(-jitter_ns, jitter_ns)

    for n, bit in enumerate(bits_of(octets)):
        for k, v in enumerate((0, 1) if bit else (1, 0)):
            if v != level:
                out.append(((2 * n + k) * half + move(), v))
                level = v
    t = 2 * 8 * len(octets) * half
    if level == 0:
        out.append((t + move(), 1))
    out.append((t + TP_IDL_NS, 0))
    return out


def frame_edges(frame, **kw):
    """Edges of a whole frame: preamble, SFD, frame with FCS, TP_IDL."""
    return edges(PREAMBLE + SFD + bytes(frame), **kw)


LINK_PULSE = [(0.0, 1), (100.0, 0)]
