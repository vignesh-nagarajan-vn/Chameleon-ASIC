"""The search behind the timing proofs: a sender that moves its edges, against
a receiver, until nothing new can be reached.

The sender's bits have nominal boundaries. Each boundary with a change of level
is an edge, and may come up to `jitter` early or late, each edge on its own.
The time between two boundaries may be anything in a range, and may change from
bit to bit, so a constant clock offset and a wandering one are both covered.

Time counts in units of the receiver: a clock, or an engine's slot of 4 clocks.
The receiver looks at the line once per unit. A position u is the time from a
nominal boundary to the receiver's next look, 0 <= u < 1 unit, as a multiple of
1/GRID. A set of positions is an integer, one bit for each. An edge moved by j
is seen ceil(j - u) looks after that next look. Every range is rounded outward
to the grid, so a "yes" stays true.

One step is one bit cell of the sender. It runs the receiver from `lead` looks
before the cell's boundary to `lead` looks before the next one, so an early edge
falls into the right step.
"""
from collections import namedtuple
from concurrent.futures import ProcessPoolExecutor

GRID = 10_000
EVERYWHERE = (1 << GRID) - 1

# One bit cell: the sender's next state, the level, what the receiver has to
# deliver for it (a tuple; ANY is "any number of ones"), and the cell's length.
Cell = namedtuple('Cell', 'sender level expect shortest longest')
ANY = '*'


def span(low, high):
    """The positions low <= u < high."""
    low, high = max(low, 0), min(high, GRID)
    return (1 << high) - (1 << low) if high > low else 0


def widen(where, by):
    """Every position from `where` up to `by` steps later."""
    done = 0
    while done < by:
        more = min(done + 1, by - done)
        where |= where << more
        done += more
    return where


def advance(where, shortest, longest):
    """(looks, positions) at a next boundary that is shortest to longest away."""
    wide = widen(where, longest - shortest)
    for looks in range((shortest - GRID) // GRID, longest // GRID + 2):
        shift = looks * GRID - longest
        moved = (wide << shift if shift >= 0 else wide >> -shift) & EVERYWHERE
        if moved:
            yield looks, moved


def shifts(jitter):
    """(looks late, positions from which an edge can be seen that late)."""
    for s in range(-(jitter // GRID) - 1, -(-jitter // GRID) + 1):
        positions = span(-jitter - s * GRID, jitter - s * GRID + GRID)
        if positions:
            yield s, positions


def receive(expected, got):
    """What is left to deliver, or None if `got` is not what was sent."""
    for value in got:
        if expected[:1] == (ANY,):
            if value == 1:
                continue
            expected = expected[1:]
        if expected[:1] != (value,):
            return None
        expected = expected[1:]
    return expected


class Receiver:
    """A receiver as a function: `look(state, line)` gives the state after one
    look at the line and what that look delivered. Both are kept, so the model
    behind it runs once for each state and level."""

    def __init__(self):
        self.looks, self.known = {}, {}

    def look(self, state, line):
        raise NotImplementedError

    def run(self, state, old, new, change, looks):
        """`looks` looks. The line is `old` before look `change`, then `new`."""
        key = state, old, new, change, looks
        if key not in self.known:
            got = ()
            for n in range(looks):
                here = state, new if n >= change else old
                if here not in self.looks:
                    self.looks[here] = self.look(*here)
                state, more = self.looks[here]
                got += more
            self.known[key] = state, got
        return self.known[key]


class Result(namedtuple('Result', 'holds states trace seen')):
    """holds: every reachable state is right. trace: the way to a wrong one, as
    (first position, start state, [(cell, its length, movement of its first
    edge)]), in grid steps."""


def search(starts, cells, receiver, jitter, lead, limit=3):
    """Explore. `starts` are (sender, level, receiver, expected) states, each
    from every position. cells(sender, level) lists the next Cells.
    `receiver` is a Receiver."""
    seen = {s: EVERYWHERE for s in starts}
    came = {}                   # state -> [(positions, parent, cell, shift, looks)]
    todo = dict(seen)
    moves = list(shifts(jitter))
    assert all(lead + s >= 0 for s, _ in moves)
    while todo:
        state = next(iter(todo))
        where = todo.pop(state)
        sender, level, rx, expected = state
        for cell in cells(sender, level):
            wanted = expected + tuple(e for e in cell.expect
                                      if not (e == ANY and expected[-1:] == (ANY,)))
            for s, positions in moves if cell.level != level else ((0, EVERYWHERE),):
                part = where & positions
                if not part:
                    continue
                for looks, after in advance(part, cell.shortest, cell.longest):
                    rx2, got = receiver.run(rx, level, cell.level, lead + s, looks)
                    left = receive(wanted, got)
                    link = (after, state, cell, s, looks)
                    if left is None or len(left) > limit:
                        return Result(False, len(seen),
                                      _trace(link, came, jitter, set(starts)), seen)
                    new = (cell.sender, cell.level, rx2, left)
                    fresh = after & ~seen.get(new, 0)
                    if fresh:
                        seen[new] = seen.get(new, 0) | fresh
                        todo[new] = todo.get(new, 0) | fresh
                        came.setdefault(new, []).append((fresh,) + link[1:])
    return Result(True, len(seen), None, seen)


def _trace(link, came, jitter, starts):
    """Walk back from the wrong step and choose one position at each boundary."""
    after, state, cell, s, looks = link
    u = _bit(after)
    path = []
    position = {}
    while True:
        # u = before + looks * GRID - length, with `before` in the parent's set
        low = max(0, u - looks * GRID + cell.shortest)
        high = min(GRID - 1, u - looks * GRID + cell.longest)
        allowed = span(low, high + 1)
        if cell.level != state[1]:
            allowed &= dict(shifts(jitter))[s]
        options = [(_bit(link2[0] & allowed), link2) for link2 in came.get(state, ())
                   if link2[0] & allowed]
        first = state in starts and allowed
        before = _bit(allowed) if first else options[0][0]
        length = before + looks * GRID - u
        move = 0
        if cell.level != state[1]:              # s - 1 < (j - before) / GRID <= s
            move = max(-jitter, min(jitter, before + s * GRID))
        path.append((cell, length, move))
        if first:
            return before, state, path[::-1]
        u = before
        _, state, cell, s, looks = options[0][1]


def _bit(mask):
    return mask.bit_length() - 1


def largest(proves, high):
    """The largest j in 0..high for which proves(j) holds, or -1."""
    low = -1
    while low < high:
        middle = (low + high + 1) // 2
        if proves(middle):
            low = middle
        else:
            high = middle - 1
    return low


def lengths(bit, slow, fast):
    """Shortest and longest cell, in grid steps, rounded outward. `bit` is a
    pair (numerator, denominator) in units, slow and fast are in ppm."""
    num, den = bit
    return (num * GRID * (1_000_000 - fast) // (den * 1_000_000),
            -(-num * GRID * (1_000_000 + slow) // (den * 1_000_000)))


def run_all(jobs, workers=None):
    """Run (function, arguments...) on all cores, or on `workers` of them when a search
    needs much memory. Each returns (good, text)."""
    with ProcessPoolExecutor(workers, max_tasks_per_child=None if workers is None else 1) as pool:
        good = True
        for future in [pool.submit(*job) for job in jobs]:
            ok, text = future.result()
            print(text, flush=True)
            good &= ok
    return good
