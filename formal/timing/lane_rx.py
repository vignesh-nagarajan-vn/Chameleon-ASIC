"""USB low speed and CAN through a lane: every bit, for any data and any length.

    python3 formal/timing/lane_rx.py            half a minute
    python3 formal/timing/lane_rx.py --long     more offsets and bit rates

For each clock offset the bound worked out by hand (README.md) gives the largest
edge movement. A search over every state (search.py) proves that no bit is lost
there, and that one step more, 1.7 ps, can lose one. The way to that bit is then
replayed in a direct simulation, clock by clock.

The receiver is the golden model's lane (tools/chameleon/lane.py). The lane
settings come from the host helpers and the READMEs of the programs.
"""
from math import gcd
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from chameleon import host  # noqa: E402
from chameleon.lane import Lane  # noqa: E402
from search import ANY, GRID, Cell, Receiver, largest, lengths, run_all, search  # noqa: E402

CLOCK_NS = 1000 / 60


class LaneReceiver(Receiver):
    """The lane from its pin to the bits that leave the line decoder."""

    def __init__(self, regs, mode):
        super().__init__()
        self.lane = lane = Lane(1)
        for addr, word in regs:
            lane.write_cfg(addr, word)
        lane.mode = mode
        self.bits = []
        lane._rx_bit = self.bits.append

    def starts(self):
        """Any phase of the bit timer after a long idle line at level 1. The timer
        starts at 0 and moves by 256 or LDIV, so it is a multiple of their gcd."""
        r = self.lane
        return [(acc, 1, 1, r.idle_bits) for acc in range(0, r.ldiv, gcd(r.ldiv, 256))]

    def look(self, regs, line):
        r = self.lane
        r.dp_acc, r.prev_d, r.prev_sample, r.idle_cnt = regs
        r.man_have = False                      # not read by NRZ and NRZI
        self.bits.clear()
        r._rx_line(line)
        # Only "at least IDLE_BITS" is read, so a larger count is the same.
        return ((r.dp_acc, r.prev_d, r.prev_sample, min(r.idle_cnt, r.idle_bits)),
                tuple(self.bits))


class Usb:
    """NRZI with a stuff bit after six ones: at most 7 bits between two edges.

    The sender's state is the number of bits since the last edge. The stream is
    everything from the first edge of SYNC to the last bit before the end of the
    packet. SYNC is itself a legal stream, so it needs no states of its own."""
    name, longest = 'USB low speed', 7
    units = 40, 1

    def __init__(self, regs=None):
        regs = regs or [(host.L_DIV, 40 * 256), (host.L_CTRL, host.lane_ctrl(16, False, 6, 0, 0))]
        self.receiver = LaneReceiver(regs, 1 << 1 | 1 << 5 | 1 << 7)    # rx_en, NRZI, diff

    def starts(self):
        return [('idle', 1, regs, (ANY,)) for regs in self.receiver.starts()]

    def cells(self, short, long):
        def cells(sender, level):
            if sender != 'idle' and sender < self.longest:
                yield Cell(sender + 1, level, (1,), short, long)
            yield Cell(1, 1 - level, (0,), short, long)
        return cells

    def bound(self, short, long):
        """By hand. Every edge restarts the bit timer. The samples then fall at
        known clocks after it, and m bits need the m-th sample before the next
        edge and the one after it not before it."""
        ldiv = self.receiver.lane.ldiv
        at = [sample_clock(ldiv, m) * GRID for m in range(self.longest + 2)]
        return min(min(m * short - at[m] - GRID, at[m + 1] - m * long)
                   for m in range(1, self.longest + 1)) // 2


class Can:
    """NRZ with a stuff bit after five equal bits, then the frame's tail: CRC
    delimiter 1, ACK 0, and 11 ones (ACK delimiter, end of frame, intermission).
    After that the bus is idle for any time, and the next frame starts at any
    phase. Of the 11 ones at least 10 have to be seen: can_rx looks for ten
    ones and the start bit (its SYNC word)."""
    name, longest = 'CAN', 5

    def __init__(self, clocks=60):
        self.units = clocks, 1
        self.receiver = LaneReceiver(host.can_rx_lane_regs(clocks), 1 << 1)     # rx_en, NRZ

    def starts(self):
        return [('idle', 1, regs, (ANY,)) for regs in self.receiver.starts()]

    def cells(self, short, long):
        def cells(sender, level):
            if sender == 'idle':
                yield Cell('idle', 1, (ANY,), 0, GRID)      # and again: any pause
                yield Cell(1, 0, (0,), short, long)
            elif sender == 'ack':
                yield Cell(('tail', 1), 1, (1,), short, long)
            elif isinstance(sender, tuple):
                n = sender[1]
                if n < 10:
                    yield Cell(('tail', n + 1), 1, (1,), short, long)
                else:
                    yield Cell('idle', 1, (ANY,), short, long)
            elif sender == 'delimiter':
                yield Cell('ack', 0, (0,), short, long)
            else:
                if sender < self.longest:
                    yield Cell(sender + 1, level, (level,), short, long)
                yield Cell(1, 1 - level, (1 - level,), short, long)
                if level == 0 or sender < self.longest:
                    yield Cell('delimiter', 1, (1,), short, long)
        return cells

    def bound(self, short, long):
        """By hand. An edge within a quarter bit of its place restarts the bit
        timer. As long as every edge does, the samples are right. If one can be
        missed, all later ones can be missed too, and any drift adds up until a
        bit is lost. Without drift nothing adds up, and half a bit is the limit."""
        ldiv = self.receiver.lane.ldiv
        n, q = ldiv >> 8, ldiv >> 10
        gaps = range(1, self.longest + 1)
        if short == long:
            return min(min(m * short - (sample_clock(ldiv, m) + 1) * GRID,
                           sample_clock(ldiv, m + 1) * GRID - m * long) for m in gaps) // 2
        return min(min(m * short - ((m * ldiv >> 8) - q + 1) * GRID,
                       (((m + 1) * ldiv >> 8) - n + q) * GRID - m * long) for m in gaps) // 2


def sample_clock(ldiv, m):
    """Clocks from a used edge to the m-th sample after it."""
    return (m * ldiv >> 8) - (ldiv >> 9)


def prove(protocol, jitter, slow, fast=None):
    """Is every bit received, once and in order? Offsets in ppm of the bit."""
    short, long = lengths(protocol.units, slow, slow if fast is None else fast)
    return search(protocol.starts(), protocol.cells(short, long), protocol.receiver,
                  jitter, protocol.units[0] // 2)


def by_hand(protocol, slow, fast=None):
    return protocol.bound(*lengths(protocol.units, slow, slow if fast is None else fast))


def replay(protocol, trace):
    """The trace of a failed proof on a fresh lane, clock by clock, with times in
    plain numbers. Returns the bits sent since the start and the bits received."""
    first, (_, level, regs, _), path = trace
    lane = Lane(1)
    source = protocol.receiver.lane
    for field in ('ldiv', 'mode', 'idle_bits', 'stuff_n', 'stuff_kind'):
        setattr(lane, field, getattr(source, field))
    lane.dp_acc, lane.prev_d, lane.prev_sample, lane.idle_cnt = regs
    got = []
    lane._rx_bit = got.append
    lead = protocol.units[0] // 2
    edges, now, old = [], (lead * GRID - first), level
    sent = []
    for cell, length, move in path:
        new = cell.level
        if new != old:
            edges.append((now + move, new))
        sent.append((1 if new == old else 0) if source.codec() == 1 else new)
        old, now = new, now + length
    line, clock = level, 0
    while clock * GRID < now + protocol.units[0] * GRID:        # one bit more, to see it
        while edges and edges[0][0] <= clock * GRID:
            line = edges.pop(0)[1]
        lane._rx_line(line)
        clock += 1
    return sent, got


def limits(protocol, longest=100_000):
    """The largest offsets by hand with every edge in place: (slower, faster)."""
    return (largest(lambda d: by_hand(protocol, d, 0) >= 0, longest),
            largest(lambda d: by_hand(protocol, 0, d) >= 0, longest))


def report(protocol, offsets):
    out = []
    out.append(f'{protocol.name}, {protocol.units[0]} clocks per bit')
    good = True
    for ppm in offsets:
        hand = by_hand(protocol, ppm)
        yes, no = prove(protocol, hand, ppm), prove(protocol, hand + 1, ppm)
        good &= yes.holds and not no.holds
        note = ''
        if no.trace:
            sent, got = replay(protocol, no.trace)
            good &= got[:len(sent)] != sent
            note = f'one step more loses a bit, {len(sent)} bits after the start of the trace'
        out.append(f'  {ppm / 10_000:5.2f}% off: every edge may move by {hand / GRID:6.3f} clocks '
              f'({hand / GRID * CLOCK_NS:5.1f} ns): '
              f'{"proved" if yes.holds else "NOT PROVED"} ({yes.states} states); {note}')
    slow, fast = limits(protocol)
    good &= (prove(protocol, 0, slow, 0).holds and not prove(protocol, 0, slow + 100, 0).holds
             and prove(protocol, 0, 0, fast).holds and not prove(protocol, 0, 0, fast + 100).holds)
    out.append(f'  edges in place: bits up to {slow / 10_000:.2f}% longer or {fast / 10_000:.2f}% shorter '
          f'(a rate {100 - 100 / (1 + slow * 1e-6):.2f}% lower or {100 / (1 - fast * 1e-6) - 100:.2f}% higher)')
    return good, '\n'.join(out)


def against_usb():
    """USB 2.0, tables 7-5 and 7-10, low speed. The budgets are the most that the
    time between two edges can be off, with both clocks and all hubs in it."""
    room = 2 * by_hand(Usb(), 0) / GRID * CLOCK_NS
    text = [f'USB: the time between two edges may be off by {room:.1f} ns, clocks and all']
    for side, budget in (('from a device through hubs', 164), ('from the host through hubs', 141)):
        text.append(f'  {side}, table 7-5 asks for {budget} ns: {room - budget:.1f} ns are left '
                    'for D- to change at another time than the pair does')
    return room > 164, '\n'.join(text)


def against_can(clocks):
    """The widest clock tolerance the protocol allows is 1.58% at each node, for
    bit rates up to 125 kbit/s (Hartwich and Bassemir, section 4)."""
    can, ppm = Can(clocks), 2 * 15_800
    hand = by_hand(can, ppm)
    good = prove(can, hand, ppm).holds
    return good, (f'CAN, {clocks} clocks per bit, both clocks 1.58% off in opposite directions: every '
                  f'edge may move by {hand / GRID * CLOCK_NS:.1f} ns: {"proved" if good else "NOT PROVED"}')


def main():
    long = '--long' in sys.argv
    offsets = (0, 100, 5_000, 15_000) + ((1_000, 2_500, 10_000, 20_000, 30_000) if long else ())
    protocols = [Usb()] + [Can(n) for n in ((60, 120, 240, 480) if long else (60, 120))]
    jobs = [(report, p, offsets) for p in protocols] + [(against_usb,), (against_can, 60)]
    jobs += [(against_can, 480)] if long else []
    if not run_all(jobs):
        sys.exit('the search, the bound by hand and the replay disagree')


if __name__ == '__main__':
    main()
