#!/usr/bin/env python3
"""The receiving engine of uart_break: every byte of every stream of 8N1 frames
gets into the ring, once and in order.

    python3 formal/serial/receiver.py            under a minute
    python3 formal/serial/receiver.py --long     the 115,200 baud of the demo too

The method is that of formal/timing/uart_rx.py. The assembled program runs on the
golden model's engine. The sender may send any bytes, back to back or with pauses of
any length, with a clock that is off and edges that move. The search ends when nothing
new can be reached, so it covers streams of any length.

Left out of the state is the place in the ring: the program only counts it up, modulo
64. `in_order` checks that on 256 bytes in a row.
"""
import sys
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'formal' / 'timing'))
from chameleon import isa, serialbreak  # noqa: E402
from chameleon.asm import assemble  # noqa: E402
from chameleon.model import RUNNING, Engine, Model  # noqa: E402
from lane_rx import CLOCK_NS  # noqa: E402
from search import GRID, Cell, Receiver, largest, lengths, run_all, search  # noqa: E402
from uart_rx import Wave  # noqa: E402

PROGRAM = ROOT / 'programs/uart_break/uart_break.cham'
RATES = (468_750, 460_800, 230_400, 115_200, 57_600, 38_400, 19_200, 9_600)
TICKS = 8                               # of the receiving engine, one bit
STORED = 73                             # ticks from seeing the start bit to writing `head`


def divider(program, baud, engine=0):
    words = serialbreak.configs(program, baud)[engine]
    model = Model()
    for a, w in enumerate(words):
        model.write_cfg_word(0, a, w)
    return model.engines[0].cfg.div


class Chip:
    """What Engine needs around it: a memory. A load or a store that a slot asks for
    is done before the next slot, as in Model.step."""

    def __init__(self, program, div):
        self.lanes, self.flags, self.cycle, self.irqs = [], 0, 0, []
        self.trace, self.fetched, self.program = {}, [0], program
        self.mem = dict(enumerate(program.words, program.base))
        self.engine = Engine(self, 0)
        self.engine.cfg.apply_program(program)
        self.engine.cfg.update(entry=program.labels['rx'], div=div, in_base=0, in_right=1)
        self.engine._load_reset_state()
        self.engine.status = RUNNING

    def slot(self, sample):
        """One slot. (address of the instruction that completed or None, memory access)"""
        e, self.trace = self.engine, {}
        pc = e.pc
        self.fetched[0] = self.mem.get(pc, 0)
        e.slot(sample, 0)
        assert e.status == RUNNING
        access, e.mem_req = e.mem_req, None
        if access and access[0] == 'ld':
            e.mem_word = self.mem.get(access[1], 0)
        elif access:
            self.mem[access[1]] = access[2]
        return pc if self.trace.get('retire') else None, access

    NAMES = 'pc', 'x', 'y', 'acc', 'delay_left', 'stalled', 'isr_bits', 'mem_busy', 'mem_addr'

    def regs(self):
        return tuple(getattr(self.engine, n) for n in self.NAMES)

    def set_regs(self, regs):
        for n, v in zip(self.NAMES, regs):
            setattr(self.engine, n, v)
        self.engine.cur = isa.decode(self.mem[self.engine.pc])      # of a stalled instruction


class SerialRx(Receiver):
    """The unit of time is a slot of 4 clocks. ISR is left out: no branch reads it."""
    name, unit_clocks = 'uart_break, receiving engine', 4

    def __init__(self, baud=None, div=None, source=None):
        super().__init__()
        self.program = p = assemble(source or PROGRAM.read_text())[0]
        self.div = div or divider(p, baud)
        # The sender's bit: exactly 60 MHz / baud, or 8 ticks if only DIV is given.
        self.units = (15_000_000, baud) if baud else (TICKS * self.div, 256)
        self.chip = Chip(p, self.div)
        self.ring, self.head = p.labels['ring'], p.labels['head']
        for _ in range(8 * self.div // 256 + 8):        # start on an idle line
            self.chip.slot(1)
        self.waiting = self.chip.regs()

    def receivers(self):
        pc, x, y, _, *rest = self.waiting
        return [(pc, x, y, acc, *rest)
                for acc in range(0, self.div, gcd(self.div, 256))]

    def look(self, regs, line):
        """What a slot delivers: the level of each `in pins`, 'ring' when the byte goes
        to its place, 'byte' when `head` counts it."""
        chip, got = self.chip, ()
        chip.set_regs(regs)
        shift = chip.engine.isr_bits
        done, access = chip.slot(line)
        e = chip.engine
        if done is not None and e.isr_bits == shift + 1:
            got += line,
        if access:
            kind, address, value = access
            assert kind == 'st'
            if address == self.head:
                got += 'byte' if value == 1 else 'wrong place',
                e.y = 0                 # the next place is place 0 again
            else:
                got += 'ring' if address == self.ring else 'wrong place',
        if e.isr_bits > 8:              # only the count up to a byte matters
            e.isr_bits = 0
        e.isr = 0
        return chip.regs(), got

    def bound(self, short, long):
        """By hand, in ticks of DIV slots. The start bit is seen at a tick t, less than
        one tick after its edge. It is looked at again at t + 4. Data bit k is read at
        t + 12 + 8k. From t + 75 the program waits for a high line, so it has to look
        before the stop bit ends, and from t + 77 for the next start bit. If that one has
        begun already, the delay goes on into the next frame, and the rest of a frame has
        to win it back. A look at t + 75 before the stop bit does no harm."""
        def ticks(n):                   # slots that n ticks take: least, most
            return n * self.div // 256 * GRID, -(-n * self.div // 256) * GRID
        if 10 * short * 256 < 77 * self.div * GRID:
            return -1
        reads = [(0, 4)] + [(k + 1, 12 + 8 * k) for k in range(8)] + [(9, 75)]
        least = min(ticks(n)[0] - bit * long for bit, n in reads[:-1])
        for frames in range(200):
            least = min([least] + [(10 * frames + bit + 1) * short - ticks(77 * frames + n + 1)[1]
                                   for bit, n in reads])
        return least // 2


def cells(short, long):
    """The sender: idle for any time, a start bit, 8 bits, a stop bit or more."""
    def cells(sender, level):
        if sender in ('idle', 'stop'):
            yield Cell('idle', 1, (), 0, GRID)
            yield Cell(0, 0, (), short, long)
        elif sender < 8:
            for bit in (0, 1):
                yield Cell(sender + 1, bit, (bit,) + ('ring', 'byte') * (sender == 7), short, long)
        else:
            yield Cell('stop', 1, (), short, long)
    return cells


def prove(rx, jitter, slow, fast=None):
    short, long = lengths(rx.units, slow, slow if fast is None else fast)
    starts = [('idle', 1, regs, ()) for regs in rx.receivers()]
    num, den = rx.units
    return search(starts, cells(short, long), rx, jitter, num // den // 2, limit=5)


def by_hand(rx, slow, fast=None):
    return rx.bound(*lengths(rx.units, slow, slow if fast is None else fast))


def limits(rx, longest=100_000):
    return (largest(lambda d: by_hand(rx, d, 0) >= 0, longest),
            largest(lambda d: by_hand(rx, 0, d) >= 0, longest))


def simulate(rx, wave, offset, acc=None):
    """The whole golden model with the program on engine 1. The bytes that `head`
    counts, each with its place."""
    m = Model()
    m.load_program(1, rx.program, start=True, div=rx.div, entry=rx.program.labels['rx'],
                   in_base=0, in_right=1)
    m.pad_in[1], m._in_hist[1] = 1, [1] * m.IN_LATENCY
    out, head = [], 0
    end = wave.end + offset + 4 * rx.unit_clocks * rx.units[0] // rx.units[1]
    while m.cycle < end:
        if acc is not None and m.cycle == offset:
            m.engines[1].acc = acc
        m.pad_in[1] = wave(m.cycle - offset)
        m.step()
        if m.mem[rx.head] != head:
            out.append((head, m.mem[rx.ring + head]))
            head = m.mem[rx.head]
    return out


def in_order(rx, slow, noise=False):
    """All 256 bytes back to back, from a sender with this clock error in ppm: each
    one is in the next place. With `noise` there is a pause after each byte, and in it a
    low pulse of a quarter bit."""
    num, den = rx.units
    bit = rx.unit_clocks * num / den * (1 + slow / 1e6)
    line = [level for b in range(256)
            for level in [0] + [b >> i & 1 for i in range(8)] + [1] + [None, 1] * noise]

    def wave(t):
        k = int(t // bit)
        level = line[k] if 0 <= k < len(line) else 1
        return int(t / bit - k >= 0.25) if level is None else level
    wave.end = len(line) * bit
    return simulate(rx, wave, int(8 * bit)) == [(b % 64, b) for b in range(256)]


def replay(rx, trace):
    """The trace of a failed proof on the whole model, from the phase that it starts
    with: (True if a byte comes out wrong, bytes sent, bytes received)."""
    wave, start = Wave(rx, trace), trace[1][2]
    warm = 8 * rx.unit_clocks * rx.units[0] // rx.units[1] & ~3
    got = [b for _, b in simulate(rx, wave, warm + 2, start[3])]
    return got[:len(wave.bytes)] != wave.bytes, wave.bytes, got


def stored_after(rx):
    """Ticks from the one that sees the start bit to the store in `head`."""
    chip = rx.chip
    chip.set_regs(rx.waiting)
    chip.engine.cfg.div, chip.engine.acc = 0x100, 0
    count, line = 0, 0
    while True:
        _, access = chip.slot(line)
        if access and access[1] == rx.head:
            chip.engine.cfg.div = rx.div
            return count
        count += 1
        line = int(count >= 72)


def noise_cells(rx, pulse, gap):
    """As `cells`, exact, with low pulses on the idle line: 2 slots (the glitch filter
    takes shorter ones) up to `pulse`, and then no falling edge until `gap` after the
    pulse began. In grid steps."""
    bit = lengths(rx.units, 0, 0)
    legal = cells(*bit)
    least = 2 * GRID

    def ways(sender, level):
        if sender in ('idle', 'stop'):
            for part in range(least, pulse + 1, GRID):      # in parts, so that the pause fits
                yield Cell(('low', part), 0, (), part, min(part + GRID, pulse))
        if isinstance(sender, tuple):
            yield Cell('idle', 1, (), max(gap - sender[1], 2 * GRID), max(gap - sender[1], 2 * GRID) + GRID)
            return
        yield from legal(sender, level)
    return ways


def noise(source=None):
    """The longest low pulse that is ignored, and how soon after its start the next
    falling edge may come. At 468,750 baud, with exact clocks."""
    rx = SerialRx(468_750, source=source)
    bit = lengths(rx.units, 0, 0)[0]

    def holds(pulse, gap):
        starts = [('idle', 1, regs, ()) for regs in rx.receivers()]
        return search(starts, noise_cells(rx, pulse, gap), rx, 0, 1, limit=5).holds
    pulse = largest(lambda p: holds(p, bit), bit) if holds(2 * GRID, bit) else 0
    gap = bit - largest(lambda g: holds(pulse, bit - g), bit) if pulse else 0
    return pulse > 0, ('%s 468750 baud: a low pulse of up to %.3f bit is ignored, if the next falling edge comes %.3f bit '
                       'or more after it began' % ('proved    ' if pulse else 'NOT PROVED', pulse / bit, gap / bit))


def name_of(rx, baud):
    return '%d baud, DIV %.4f, %.2f clocks a bit' % (baud, rx.div / 256, rx.unit_clocks * rx.units[0] / rx.units[1])


def jitter(baud, ppm):
    """The most that every edge may move, with this clock error."""
    rx = SerialRx(baud)
    hand, unit = by_hand(rx, ppm), rx.unit_clocks / GRID
    yes, no = prove(rx, hand, ppm), prove(rx, hand + 1, ppm)
    wrong = not no.holds and replay(rx, no.trace)
    good = hand >= 0 and yes.holds and bool(wrong) and wrong[0]
    return good, ('%s %s, %.2f%% off: every edge may move by %.3f clocks (%.1f ns), %d states. One step more: %s'
                  % ('proved    ' if yes.holds else 'NOT PROVED', name_of(rx, baud), ppm / 1e4, hand * unit,
                     hand * unit * CLOCK_NS, yes.states,
                     'sent %s, got %s' % tuple(' '.join('%02x' % b for b in v) for v in wrong[1:]) if wrong else 'holds too'))


def clock(baud, slow):
    """The most that the clock may be off, with every edge in place."""
    rx = SerialRx(baud)
    most = limits(rx)[not slow]

    def run(d):
        return prove(rx, 0, d if slow else 0, 0 if slow else d)
    yes, no = run(most), run(most + 100)
    wrong = not no.holds and replay(rx, no.trace)
    good = yes.holds and bool(wrong) and wrong[0]
    return good, ('%s %s: bits up to %.2f%% %s, %d states. 0.01%% more: %s'
                  % ('proved    ' if yes.holds else 'NOT PROVED', name_of(rx, baud), most // 100 / 100,
                     'longer' if slow else 'shorter', yes.states,
                     'sent %s, got %s' % tuple(' '.join('%02x' % b for b in v) for v in wrong[1:]) if wrong else 'holds too'))


def places(baud):
    rx = SerialRx(baud)
    good = stored_after(rx) == STORED and all(in_order(rx, d) for d in (0, 20_000, -20_000)) and in_order(rx, 0, True)
    return good, ('%s %s: 256 bytes go to the ring in order, back to back and with noise between them, `head` counts each %d ticks after its start bit'
                  % ('checked   ' if good else 'WRONG     ', name_of(rx, baud), STORED))


def main():
    def at(baud, *more):
        return [(clock, baud, True), (clock, baud, False), (places, baud), *more]
    good = run_all([job for baud in (468_750, 460_800)
                    for job in at(baud, (jitter, baud, 0), (jitter, baud, 20_000))] + [(noise,)])
    if '--long' in sys.argv:
        # Gigabytes each, so one at a time. Moving edges at this rate do not fit into 15 GB.
        good &= run_all(at(115_200), 1)
    print('by hand, the same formula at other rates (bits longer, bits shorter): '
          + ', '.join('%d baud %.2f%%, %.2f%%' % ((b,) + tuple(d // 100 / 100 for d in limits(SerialRx(b)))) for b in RATES))
    if not good:
        sys.exit('the search, the bound by hand and the replay disagree')


if __name__ == '__main__':
    main()
