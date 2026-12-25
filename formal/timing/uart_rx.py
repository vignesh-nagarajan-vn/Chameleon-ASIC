"""The two UART receivers: every byte of every stream of 8N1 frames.

    python3 formal/timing/uart_rx.py            under a minute
    python3 formal/timing/uart_rx.py --long     more offsets and bit rates

`uart_rx` runs on an engine alone. `lane_uart_rx` uses a lane, its sync matcher
and an engine that takes the bytes. Both are run here as assembled programs on
the golden model. The sender may send any bytes, back to back or with pauses of
any length. Every frame ends in the idle state it started from, so the search
covers streams of any length. The method and the bounds by hand are in README.md.
"""
from math import gcd
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from chameleon import host, isa  # noqa: E402
from chameleon.asm import assemble  # noqa: E402
from chameleon.lane import Lane  # noqa: E402
from chameleon.model import RUNNING, Engine, Model  # noqa: E402
from lane_rx import CLOCK_NS, sample_clock  # noqa: E402
from search import GRID, Cell, Receiver, largest, lengths, run_all, search  # noqa: E402


class Chip:
    """What Engine needs around it: one engine, its memory and the lanes. The
    engine's word is always the one at its PC, because no program here writes
    memory (checked in `load`)."""

    def __init__(self, source, div, lanes=()):
        self.lanes, self.flags, self.cycle, self.irqs = list(lanes), 0, 0, []
        self.trace, self.fetched = {}, [0]
        self.engine = Engine(self, 0)
        self.program = program = assemble(source)[0]
        self.words = program.words
        self.names = [isa.decode(w)['name'] for w in self.words]
        assert not {'ld', 'st', 'evt'} & set(self.names)
        self.engine.cfg.apply_program(program)
        self.engine.cfg.update(div=div)
        self.engine._load_reset_state()
        self.engine.status = RUNNING

    def slot(self, sample):
        """One slot. The name of the instruction that completed, or None."""
        e, self.trace = self.engine, {}
        name = self.names[e.pc]
        self.fetched[0] = self.words[e.pc]
        e.slot(sample, 0)
        assert e.status == RUNNING
        return name if self.trace.get('retire') else None

    def regs(self):
        e = self.engine
        return e.pc, e.x, e.acc, e.delay_left, e.stalled, e.isr_bits

    def set_regs(self, regs):
        e = self.engine
        e.pc, e.x, e.acc, e.delay_left, e.stalled, e.isr_bits = regs


class EngineUart(Receiver):
    """programs/uart_rx. The unit of time is a slot, 4 clocks: the engine looks
    at its pin once a slot at most. The state leaves out ISR, which holds the
    data: no instruction of the program branches on it. `words` checks what the
    host reads."""
    name, unit_clocks = 'uart_rx, on an engine alone', 4
    delivers_stop = True

    def __init__(self, div, source=None):
        super().__init__()
        self.div, self.units = div, (4 * div, 256)
        source = source or (ROOT / 'programs/uart_rx/uart_rx.cham').read_text()
        self.chip = Chip(source, div)
        self.chip.engine.cfg.update(autopush=1, push_bits=32)
        # The program waits for a start bit: run it there on an idle line.
        for _ in range(4 * div // 256 + 4):
            self.chip.slot(1)
        self.waiting = self.chip.regs()

    def receivers(self):
        pc, x, _, delay, stalled, isr_bits = self.waiting
        return [(pc, x, acc, delay, stalled, isr_bits)
                for acc in range(0, self.div, gcd(self.div, 256))]

    def look(self, regs, line):
        chip, got = self.chip, ()
        chip.set_regs(regs)
        if chip.slot(line) == 'in':
            source = isa.decode(chip.fetched[0])['src']
            if source == 0:                     # in pins
                got += line,
            elif source == 1:                   # in x: only on the way of a bad stop bit
                got += 'framing error',
        if chip.engine.rx:
            chip.engine.rx.clear()
            got += 'byte',
        chip.engine.isr = 0
        return chip.regs(), got

    def bound(self, short, long):
        """By hand, in ticks of DIV slots. The start bit is seen at a tick t,
        less than one tick after its edge. Data bit k is read at t + 6 + 4k and
        the stop bit at t + 37. Each has to fall into its bit. From t + 39 the
        program waits again, so with a fast sender the delay of one frame goes
        on into the next, and the rest of a frame has to win it back."""
        def ticks(n):                       # slots that n ticks take: least, most
            return n * self.div // 256 * GRID, -(-n * self.div // 256) * GRID
        if 10 * short * 256 < 39 * self.div * GRID:     # it never wins it back
            return -1
        reads = [(k + 1, 6 + 4 * k) for k in range(8)] + [(9, 37)]
        least = min(ticks(n)[0] - bit * long for bit, n in reads)
        for frames in range(200):
            least = min([least] + [(10 * frames + bit + 1) * short - ticks(39 * frames + n + 1)[1]
                                   for bit, n in reads])
        return least // 2


class LaneUart(Receiver):
    """programs/lane_uart, receiver. The unit is a clock. The state is the lane,
    the engine and whose slot it is. Bits count from the last `rx arm`: the
    program takes the first 8, and the next arm throws away what follows."""
    name, unit_clocks = 'lane_uart_rx, on a lane', 1
    delivers_stop = False

    def __init__(self, ldiv, div=0x100, source=None):
        super().__init__()
        self.ldiv, self.units = ldiv, (ldiv, 256)
        source = source or (ROOT / 'programs/lane_uart/lane_uart_rx.cham').read_text()
        self.lane = lane = Lane(1)
        lane.write_cfg(host.L_DIV, ldiv)
        lane.write_cfg(host.L_SYNC, host.lane_sync(0b10, 2))
        self.chip = Chip(source, div, (Lane(0), lane))
        self.chip.engine.cfg.update(in_right=0, autopush=1, push_bits=8)
        self.got, self.count = [], 0
        lane._rx_bit = self._rx_bit
        for _ in range(16 * div // 256 + (4 * ldiv >> 8)):    # start on an idle line
            self._clock(_ & 3, 1)
        self.waiting = self.chip.regs()
        self.idle = self.lane_regs()

    def _rx_bit(self, bit):
        before = len(self.lane.rxbuf)
        Lane._rx_bit(self.lane, bit)
        if len(self.lane.rxbuf) > before:
            if self.count < 8:
                self.got.append(bit)
            self.count = min(self.count + 1, 9)

    def _clock(self, phase, line):
        if phase == 0:
            self.chip.slot(0)
            self.chip.engine.rx.clear()
        arm = any(c[0] == 'arm' for c in self.lane._cmds)
        self.lane.step(line, 0)
        if arm:
            self.count = 0

    def lane_regs(self):
        r = self.lane
        assert r.armed and not r.stuff_err
        # SYNC looks at the last two bits, and at nothing once it has matched.
        match = (True, 0, 0) if r.synced else (False, r.sync_sr & 3, min(r.sync_count, 2))
        return (r.dp_acc, r.prev_d, len(r.rxbuf), self.count) + match

    def receivers(self):
        chip = self.waiting
        step = gcd(self.chip.engine.cfg.div, 256)
        return [((acc,) + self.idle[1:], chip[:2] + (eacc,) + chip[3:], slot)
                for acc in range(0, self.ldiv, gcd(self.ldiv, 256))
                for eacc in range(0, self.chip.engine.cfg.div, step) for slot in range(4)]

    def look(self, regs, line):
        (acc, prev, held, count, synced, sr, seen), chip, slot = regs
        r = self.lane
        r.dp_acc, r.prev_d, r.rxbuf, self.count = acc, prev, [0] * held, count
        r.synced, r.sync_sr, r.sync_count = synced, sr, seen
        r.man_have, r.prev_sample, r.rx_run_cnt = False, 1, 0       # not read here
        self.chip.set_regs(chip)
        self.got = []
        self._clock(slot, line)
        return (self.lane_regs(), self.chip.regs(), (slot + 1) & 3), tuple(self.got)

    def bound(self, short, long):
        """By hand. Every edge restarts the lane's timer (lane_rx.Usb.bound). A
        run of up to 9 bits, 8 ones and the stop bit, must not come out short.
        A run of up to 8 bits, the start bit and 7 zeros, must not come out long:
        the bit after it is data. After the eighth data bit one more is harmless."""
        at = [sample_clock(self.ldiv, m) * GRID for m in range(11)]
        return min([m * short - at[m] - GRID for m in range(1, 10)]
                   + [at[m + 1] - m * long for m in range(1, 9)]) // 2


def words(uart):
    """Do all 256 bytes, and all 256 with a bad stop bit, arrive as the README
    of the program says? The search has the order of the bits; this is the word."""
    num, den = uart.units
    bit = uart.unit_clocks * num / den
    good = True
    for stop in (1, 0) if uart.delivers_stop else (1,):
        line = [level for b in range(256)
                for level in [0] + [b >> i & 1 for i in range(8)] + [stop, 1, 1]]

        def wave(t):
            k = int(t // bit)
            return line[k] if 0 <= k < len(line) else 1
        wave.end = len(line) * bit
        good &= simulate(uart, wave, int(8 * bit)) == [b | (1 - stop) << 8 for b in range(256)]
    return good


def cells(uart, short, long):
    """The sender: idle for any time, a start bit, 8 bits of data, a stop bit
    of at least one bit time."""
    def cells(sender, level):
        if sender in ('idle', 'stop'):
            yield Cell('idle', 1, (), 0, GRID)      # and again: any pause
            yield Cell(0, 0, (), short, long)
        elif sender < 8:
            for bit in (0, 1):
                yield Cell(sender + 1, bit, (bit,), short, long)
        else:
            yield Cell('stop', 1, ('byte',) if uart.delivers_stop else (), short, long)
    return cells


def prove(uart, jitter, slow, fast=None):
    short, long = lengths(uart.units, slow, slow if fast is None else fast)
    starts = [('idle', 1, regs, ()) for regs in uart.receivers()]
    num, den = uart.units
    return search(starts, cells(uart, short, long), uart, jitter, num // den // 2)


def by_hand(uart, slow, fast=None):
    return uart.bound(*lengths(uart.units, slow, slow if fast is None else fast))


def limits(uart, longest=100_000):
    return (largest(lambda d: by_hand(uart, d, 0) >= 0, longest),
            largest(lambda d: by_hand(uart, 0, d) >= 0, longest))


def simulate(uart, wave, offset, phase=None):
    """The whole golden model with the program on engine 1, `offset` clocks after
    its start. wave(t) is the line at t clocks. Returns the bytes received.
    `phase` sets the engine's divider and the bit timer at clock `offset`."""
    model = Model()
    on_lane = isinstance(uart, LaneUart)
    model.load_program(1, uart.chip.program, start=True)
    cfg = uart.chip.engine.cfg
    model.engines[1].cfg.update(div=cfg.div, in_right=cfg.in_right, autopush=1,
                                push_bits=cfg.push_bits)
    if on_lane:
        model.lanes[1].write_cfg(host.L_DIV, uart.ldiv)
        model.lanes[1].write_cfg(host.L_SYNC, host.lane_sync(0b10, 2))
    out = []
    end = wave.end + offset + 4 * uart.unit_clocks * uart.units[0] // uart.units[1]
    while model.cycle < end:
        if phase and model.cycle == offset:
            model.engines[1].acc, model.lanes[1].dp_acc = phase
        line = wave(model.cycle - offset)
        model.pad_in[1], model.lane_in[1] = line, (line, 0)
        model.step()
        word = model.host_pop(1)
        if word is not None:
            out.append(word)
    return out


class Wave:
    """The line of a trace, the last frame filled up with ones."""

    def __init__(self, uart, trace):
        first, _, path = trace
        num, den = uart.units
        scale = uart.unit_clocks / GRID
        self.edges, now, old, bits = [], (num // den // 2 * GRID - first), 1, []
        for cell, length, move in path:
            if cell.level != old:
                self.edges.append(((now + move) * scale, cell.level))
            old, now = cell.level, now + length
            bits += [e for e in cell.expect if e in (0, 1)]
        started = path[-1][0].sender != 'idle'
        self.bytes = [sum(b << i for i, b in enumerate((bits[k:k + 8] + [1] * 8)[:8]))
                      for k in range(0, len(bits), 8)]
        if old == 0:
            self.edges.append((now * scale, 1))
        self.end = (now + (10 * num * GRID // den if started else 0)) * scale

    def __call__(self, t):
        level = 1
        for at, new in self.edges:
            if at > t:
                break
            level = new
        return level


def replay(uart, trace):
    """Run the trace of a failed proof on the whole model, from the phase it
    starts with. (True if a byte comes out wrong, bytes sent, bytes received)."""
    wave, start = Wave(uart, trace), trace[1][2]
    warm = 8 * uart.unit_clocks * uart.units[0] // uart.units[1] & ~3
    if isinstance(uart, LaneUart):      # look n is clock warm + slot + 1 + n
        (acc, *_), (_, _, divider, *_), slot = start
        offset, phase = warm + slot + 1, (divider, acc)
    else:                               # a pin is read 3 clocks before the slot
        offset, phase = warm + 1 - 3 + 4, (start[2], 0)
    got = simulate(uart, wave, offset, phase)
    return got[:len(wave.bytes)] != wave.bytes, wave.bytes, got


def report(uart, offsets):
    out = []
    bit = uart.unit_clocks * uart.units[0] / uart.units[1]
    out.append(f'{uart.name}, {bit:g} clocks per bit ({60e6 / bit / 1e3:g} kbaud)')
    good = words(uart)
    unit = uart.unit_clocks / GRID
    for ppm in offsets:
        hand = by_hand(uart, ppm)
        if hand < 0:
            no = prove(uart, 0, ppm)
            out.append(f'  {ppm / 10_000:5.2f}% off: a byte can be lost with every edge in place')
            good &= not no.holds
            continue
        yes, no = prove(uart, hand, ppm), prove(uart, hand + 1, ppm)
        wrong = not no.holds and replay(uart, no.trace)
        good &= yes.holds and bool(wrong) and wrong[0]
        out.append(f'  {ppm / 10_000:5.2f}% off: every edge may move by {hand * unit:6.3f} clocks '
              f'({hand * unit * CLOCK_NS:6.1f} ns): {"proved" if yes.holds else "NOT PROVED"} '
              f'({yes.states} states); one step more can spoil byte {len(wrong[1]) if wrong else "?"}')
    slow, fast = limits(uart)
    good &= (prove(uart, 0, slow, 0).holds and not prove(uart, 0, slow + 100, 0).holds
             and prove(uart, 0, 0, fast).holds and not prove(uart, 0, 0, fast + 100).holds)
    out.append(f'  edges in place: bits up to {slow / 10_000:.2f}% longer or {fast / 10_000:.2f}% shorter')
    return good, '\n'.join(out)


def weakest(low, high):
    """The divider in low..high that takes the smallest clock offset, by hand:
    (ppm, DIV)."""
    def limit(div):
        uart = EngineUart.__new__(EngineUart)       # only the bound, no chip
        uart.div, uart.units = div, (4 * div, 256)
        return min(limits(uart)), div
    return min(limit(div) for div in range(low, high))


def scan(low, high):
    ppm, div = weakest(low, high)
    return True, (f'uart_rx, dividers {low / 256:g} to {high / 256:g}: the weakest is {div / 256:.3f}, '
                  f'{60e6 / 16 / div * 256 / 1e3:.0f} kbaud, which takes {ppm / 10_000:.2f}% (by hand)')


def main():
    long = '--long' in sys.argv
    offsets = (0, 5_000, 20_000) + ((100, 10_000, 15_000, 25_000) if long else ())
    jobs = [(report, EngineUart(div), offsets)
            for div in (0x100, 0x116, 0x3C0, 0x780) + ((0x1000, 0x208D) if long else ())]
    jobs += [(report, LaneUart(ldiv), offsets)
             for ldiv in (0x3C00,) + ((0x1A0B, 0x8200) if long else ())]
    jobs += [(scan, low, high) for low, high in ((0x100, 0x200), (0x200, 0x400))
             + (((0x400, 0x800), (0x800, 0x1000)) if long else ())]
    if not run_all(jobs):
        sys.exit('the search, the bound by hand and the replay disagree')


if __name__ == '__main__':
    main()
