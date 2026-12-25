"""The 10BASE-T receiver's timing, for every frame instead of a sample of them.

    python3 formal/timing/eth10_rx.py

The sender may send any data. Its clock may be off by a given amount and may
wander inside that limit. It may move every edge on its own by up to J. This
program finds every state that the receiver can reach against such a sender, so
the result holds for frames of any length. README.md has the argument, and the
same bound worked out by hand.

The receiver is the golden model's own code (tools/chameleon/lane.py), not a
copy. A state is the receiver's registers, the sender's place in the bit, and
the set of positions that the sender's edge can have within a chip clock.
Positions are multiples of 1/10,000 clock (1.7 ps). The sender's drift is
rounded up to that grid, so a "yes" stays true.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from chameleon.lane import Lane  # noqa: E402

GRID = 10_000                       # steps in one clock of the chip
CLOCK_NS = 1000 / 60
HALF_BIT = 3 * GRID                 # 50 ns
LDIV = 0x2FF                        # as eth10_rx sets it, with IDLE_BITS 0
PREAMBLE = 60                       # half bits before every bit has to be right


def drift(ppm):
    """The most that one half bit can be off, in grid steps, rounded up."""
    return -(-HALF_BIT * ppm // 1_000_000)


def bound(ppm):
    """The limit found by hand (README.md): J <= 1/2 clock - drift of a bit."""
    return (GRID - 2 * drift(ppm)) // 2


def span(low, high):
    return (1 << high) - (1 << low) if high > low else 0


class Receiver:
    """The lane's receive path as a function from state and line to state."""

    def __init__(self, ldiv):
        self.lane = Lane(0)
        self.lane.ldiv, self.lane.idle_bits = ldiv, 0
        self.lane.mode = 1 << 1 | 2 << 5                # rx_en, Manchester
        self.bits, self.known = [], {}
        self.lane._rx_bit = self.bits.append

    def run(self, regs, old, new, change, clocks):
        """The line is `old` before clock `change` and `new` from it on."""
        key = regs, old, new, change, clocks
        if key not in self.known:
            r = self.lane
            r.dp_acc, r.prev_d, r.prev_sample, r.man_have, r.man_first = regs
            self.bits.clear()
            for clock in range(clocks):
                r.idle_cnt = 0      # with IDLE_BITS 0 nothing reads it
                r._rx_line(new if clock >= change else old)
            self.known[key] = ((r.dp_acc, r.prev_d, r.prev_sample, r.man_have,
                                r.man_first if r.man_have else 0), tuple(self.bits))
        return self.known[key]


def prove(jitter, ppm, ldiv=LDIV, skew=0):
    """(holds, states). Is every bit received, once and in order?

    With a skew, a pin passes rising edges that much later than falling ones."""
    assert 0 <= jitter + skew / 2 < GRID and skew % 2 == 0
    receiver, d = Receiver(ldiv), drift(ppm)
    periods = range(HALF_BIT - d, HALF_BIT + d + 1)
    everywhere = span(0, GRID)
    moved = {new: [(0, span(max(0, by - jitter), GRID + min(0, by + jitter))),
                   (1, span(0, max(0, by + jitter))),
                   (-1, span(GRID + min(0, by - jitter), GRID))]
             for new, by in ((1, skew // 2), (0, -skew // 2))}

    def after(state, where, strict, next_bits):
        """Every (state, positions) after the next half bit, None for a wrong bit.

        The position u is the time from the sender's nominal edge to the next
        clock, so 0 <= u < 1 clock. An edge moved by j is seen ceil(j - u)
        clocks after that one: one later if j > u, one earlier if j <= u - 1.
        """
        second, bit, regs, waiting = state
        level = bit if second else 1 - bit              # a 1 is low, then high
        for value in next_bits(bit) if second else (bit,):
            new = 1 - value if second else value
            sent = waiting + (value,) if second else waiting
            moves = moved[new] if new != level else [(0, everywhere)]
            for move, possible in moves:
                positions = where & possible
                for clocks in range(HALF_BIT // GRID - 1, HALF_BIT // GRID + 2):
                    reached = 0
                    for p in periods:
                        shift = clocks * GRID - p
                        part = positions & span(max(0, -shift), min(GRID, GRID - shift))
                        reached |= part << shift if shift >= 0 else part >> -shift
                    if not reached:
                        continue
                    regs2, got = receiver.run(regs, level, new, 1 + move, clocks)
                    left = sent
                    for v in got:
                        if strict and left[:1] != (v,):
                            yield None, 0
                            return
                        while left and left[0] != v:
                            left = left[1:]
                        left = left[1:]
                    if len(left) > 2:
                        if strict:
                            yield None, 0
                            return
                        left = left[-2:]
                    yield (not second, value, regs2, left), reached

    # The preamble, 1010..., from any phase of the receiver's bit timer.
    now = {(True, b, (acc, 1, 1, False, 0), ()): everywhere
           for b in (0, 1) for acc in range(ldiv + 1)}
    for _ in range(PREAMBLE):
        then = {}
        for state, where in now.items():
            for s, w in after(state, where, False, lambda b: (1 - b,)):
                then[s] = then.get(s, 0) | w
        now = then
    # Then any data, until nothing new can be reached.
    seen, todo = dict(now), dict(now)
    while todo:
        state, where = todo.popitem()
        for s, w in after(state, where, True, lambda b: (0, 1)):
            if s is None:
                return False, len(seen)
            fresh = w & ~seen.get(s, 0)
            if fresh:
                seen[s] = seen.get(s, 0) | fresh
                todo[s] = todo.get(s, 0) | fresh
    return True, len(seen)


def skews():
    """What is left for the sender when the pin is slower one way."""
    print('\npin skew   at 100 ppm every edge may still move by')
    for ns in (0, 1, 3, 5, 10, 16):
        skew = round(ns / CLOCK_NS * GRID / 2) * 2
        j = bound(100) - skew // 2
        if not prove(j, 100, skew=skew)[0] or prove(j + 1, 100, skew=skew)[0]:
            sys.exit('the search and the bound found by hand disagree')
        print(f'{ns:5} ns   +/-{j / GRID * CLOCK_NS:.1f} ns: proved, and one step more fails')


def main():
    print('ppm   every edge may move by   one step more')
    for ppm in (0, 50, 100, 200):
        j = bound(ppm)
        (yes, states), (more, _) = prove(j, ppm), prove(j + 1, ppm)
        print(f'{ppm:3}   +/-{j / GRID * CLOCK_NS:.3f} ns: '
              f'{"proved" if yes else "NOT PROVED"} ({states} states)   {"also holds" if more else "a bit can be lost"}')
        if not yes or more:
            sys.exit('the search and the bound found by hand disagree')
    skews()


if __name__ == '__main__':
    main()
