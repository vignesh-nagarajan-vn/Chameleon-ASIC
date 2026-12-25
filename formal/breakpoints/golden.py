"""The same slots on the golden model (tools/chameleon/model.py).

`explore.cpp` prints who pulls which line in every slot. This file puts those pulls
on two real pairs of wires around the golden model, with the pin latency and the
glitch filter of docs/architecture.md section 5, clock by clock. The chip's own pulls
come from the model. So a trace that only the C++ engine shows does not pass.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon.model import Model  # noqa: E402

BOOT = 60      # slots on an idle bus, as in explore.cpp


class Bench:
    """One engine, four lines with pull-ups, one filter for each input."""

    def __init__(self, program, words, filter_clocks=8):
        self.model = m = Model()
        m.load_program(0, program, start=True, div=0x100, in_base=1, in_right=False,
                       out_base=3, out_right=False)
        for a, w in words.items():
            m.mem[a] = w
        self.engine = m.engines[0]
        self.filter = filter_clocks
        self.lines = self.seen = 15
        self.differs = [0] * 4
        m._in_hist[0] = [15] * m.IN_LATENCY
        # Slot n of the search is the engine's slot in clock 4 n + 4. The pull of
        # slot n - 2 reaches the pad two clocks later: 6 clocks before that slot.
        while m.cycle < 4 * BOOT - 2:
            self.clock((0, 0, 0, 0))

    def clock(self, pulls):
        m = self.model
        _, oe = m.pad_out(0)
        self.lines = sum((not (oe >> k & 1 or pulls[k])) << k for k in range(4))
        m.pad_in[0] = self.seen if self.filter else self.lines
        m.step()
        # The filter's output follows a line once it has differed for N clocks.
        for k in range(4):
            differs = (self.lines ^ self.seen) >> k & 1
            self.differs[k] = self.differs[k] + 1 if differs else 0
            if self.differs[k] == self.filter:
                self.seen ^= 1 << k
                self.differs[k] = 0

    def slot(self, pulls):
        """The four clocks in which the lines of one slot are on the wires."""
        for _ in range(4):
            self.clock(pulls)


def compare(program, words, slots):
    """Runs the slots that `explore.cpp` printed (see `print_slot` there) on the golden
    model. None if every line and every register is the same, else the difference."""
    bench = Bench(program, words)
    m, e, late = bench.model, bench.engine, None
    for n, line in enumerate(slots):
        f = line.split()
        numbers = [int(x, 16) for x in f[2:9]]
        now = dict(zip(('pc', 'oe', 'x', 'y', 'isr', 'osr'), numbers[1:]))
        now.update(zip('zct', map(int, f[9])))
        bench.slot([int(c) for c in f[1]])
        if bench.lines != numbers[0]:
            return 'slot %d: the lines are %x and not %x' % (n, bench.lines, numbers[0])
        # The engine evaluates a slot after its lines have been there: one slot later.
        for name, value in (late or {}).items():
            if getattr(e, name) != value:
                return 'slot %d: %s is %x and not %x' % (n - 1, name, getattr(e, name), value)
        late = now
        if f[10] != '-':               # the host writes the byte and lets the bus go on
            m.mem[program.labels['byte']] = int(f[10], 16)
            m.flags |= 1
    return None
