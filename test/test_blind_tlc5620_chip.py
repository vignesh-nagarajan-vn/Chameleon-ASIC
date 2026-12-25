"""Test of the DAC side of programs/tlc5620 against a reference model of the
chip it stands in for, with random legal traffic at the shortest times.

Written from programs/tlc5620/README.md, docs/isa.md, docs/host-interface.md
and test/blind_bench.py, before the program, its history, its other tests and
the texts on FV-14 and FV-54 were opened in this task. The author is not blind,
though: the same session had read an older version of the program and of its
second test, and had reported the fault CF-3 in it. The data sheet was not
opened. Its limits below are from general knowledge of the TLC5620C.

Limits kept by all traffic, in ns:

    CLK period 1000, high and low 500 (1 MHz, the maximum)
    DATA valid from 50 before to 67 after a fall of CLK (README: 67)
    last fall of CLK to the fall of LOAD 50
    LOAD low 250, its rise to the next rise of CLK 50
    LDAC low 250, high 250
    LDAC moves at any time. If it falls while CLK is high, or less than 17 (a
    clock of the chip) before or after that, it stays low until 270 after the
    fall of CLK. No pulse starts and ends while LOAD is low (README, Limits)

The README also says what is free when LDAC moves less than 270 ns after LOAD
fell: the order of the two words, and bit 2 if LDAC rises.

`legal` checks each sequence against this list before it is played.
"""

from collections import Counter

import cocotb

from test import reset
from blind_bench import Bench, rng, ui

from chameleon import host

CLK, DATA, LOAD, LDAC = range(4)
NAMES = 'CLK', 'DATA', 'LOAD', 'LDAC'
PINS = [ui(k) for k in range(4)]
CLOCK = 16.666                          # ns
UPDATE = 0xFFFFF2FB
FREE = 270                              # ns, README, Limits
BEFORE_CLK = 17
ONE_CLOCK = 17                          # after the fall of CLK, found with seed 101
DATA_SETUP, DATA_HOLD, CLK_LOAD, LOAD_LOW, LOAD_CLK, PULSE = 50, 67, 50, 250, 50, 250


class Tlc5620:
    """The registers of the DAC. `play` takes [(ns, pin, level)] in order and
    returns the reports a correct program gives: ('frame', ns, clocks, command,
    LDAC) and ('update', ns)."""

    def __init__(self, ldac=1):
        self.level = [0, 0, 1, ldac]
        self.shift, self.clocks = 0, 0
        self.stored, self.outputs = [0] * 4, [0] * 4

    def play(self, events):
        reports = []
        for t, pin, level in events:
            if self.level[pin] == level:
                continue
            self.level[pin] = level
            if level:
                continue
            if pin == CLK:
                self.shift = (self.shift << 1 | self.level[DATA]) & 0x7FF
                self.clocks += 1
            elif pin == LOAD:
                reports.append(('frame', t, self.clocks, self.shift, self.level[LDAC]))
                self.stored[self.shift >> 9] = self.shift & 0x1FF
                self.clocks = 0
                if not self.level[LDAC]:
                    self.outputs = list(self.stored)
            elif pin == LDAC:
                reports.append(('update', t))
                self.outputs = list(self.stored)
        return reports


def decode(words):
    """The words of the RX FIFO in the terms of the README."""
    got = []
    for w in words:
        if w == UPDATE:
            got.append(('update',))
        else:
            got.append(('frame', w.bit_length() - 4, w >> 3 & 0x7FF, w >> 2 & 1))
    return got


def host_view(words, stored, outputs):
    """The registers and outputs a host works out from the words."""
    stored, outputs = list(stored), list(outputs)
    for g in decode(words):
        if g[0] == 'frame':
            stored[g[2] >> 9] = g[2] & 0x1FF
        if g[0] == 'update' or not g[3]:
            outputs = list(stored)
    return stored, outputs


def compare(events, reports, words, before, after):
    """(wrong, note) of the words of one episode, '' for none. `before` and
    `after` are the registers and outputs of the model. Wrong is a lost or
    changed report, a wrong LDAC level or a host with wrong outputs. The last
    two are only a note if LDAC moved from 17 ns before to 270 ns after the fall
    of LOAD. Another order with the same outputs is a note too. It says if the
    README allows it: an update less than 270 ns after LOAD."""
    if any(w != UPDATE and w & 3 for w in words):
        return 'bits 1:0 are not 0', ''
    got = decode(words)
    want_frames = [r for r in reports if r[0] == 'frame']
    got_frames = [g for g in got if g[0] == 'frame']
    if len(got_frames) != len(want_frames):
        return '%d of %d frames' % (len(got_frames), len(want_frames)), ''
    for n, (r, g) in enumerate(zip(want_frames, got_frames)):
        if g[1] != r[2]:
            return 'frame %d: %d clocks, not %d' % (n, g[1], r[2]), ''
        if g[2] != r[3]:
            return 'frame %d: command %03x, not %03x' % (n, g[2], r[3]), ''
    updates = sum(r[0] == 'update' for r in reports)
    if len(got) - len(got_frames) != updates:
        return '%d of %d updates' % (len(got) - len(got_frames), updates), ''
    moves, tight, late = [t for t, pin, _ in events if pin == LDAC], False, ''
    for n, (r, g) in enumerate(zip(want_frames, got_frames)):
        if any(-BEFORE_CLK <= t - r[1] < FREE for t in moves):
            tight = True
        elif g[3] != r[4]:
            late = 'frame %d: LDAC %d, not %d' % (n, g[3], r[4])
    outputs = '' if host_view(words, *before)[1] == after[1] else 'outputs'
    if late or outputs and not tight:
        return late or outputs, ''
    if outputs:
        return '', 'outputs differ, LDAC moved with LOAD'
    same = [r[0] for r in reports] == [g[0] for g in got]
    allowed = any(0 <= u[1] - f[1] < FREE for f in want_frames for u in reports if u[0] == 'update')
    return '', '' if same else 'other order, same outputs, %s by the README' % (
        'allowed' if allowed else 'not mentioned')


def seen(events, fall, rise):
    """True if the README promises a report of this LDAC pulse."""
    clk, high = 0, []
    load = list(zip([t for t, p, v in events if p == LOAD and not v],
                    [t for t, p, v in events if p == LOAD and v]))
    for t, p, v in events:
        if p == CLK and v:
            clk = t
        elif p == CLK:
            high.append((clk, t))
    return not any(r - BEFORE_CLK < fall < f + ONE_CLOCK and rise < f + FREE for r, f in high) and not any(
        a <= fall and rise <= b for a, b in load)


def legal(events, setup):
    """Assert the limits of the list at the top."""
    at = {p: [(t, v) for t, q, v in events if q == p] for p in range(4)}
    def falls(p): return [t for t, v in at[p] if not v]
    def rises(p): return [t for t, v in at[p] if v]
    for a, b in zip(rises(CLK), rises(CLK)[1:]):
        assert b - a >= 1000, 'CLK period'
    for a, b in zip(rises(CLK), falls(CLK)):
        assert b - a >= 500, 'CLK high'
    for a in falls(CLK):
        assert not any(a - setup < t < a + DATA_HOLD for t, _ in at[DATA]), 'DATA'
    for a, b in zip(falls(LOAD), rises(LOAD)):
        assert b - a >= LOAD_LOW, 'LOAD low'
        assert not any(a - CLK_LOAD < t < b for t in falls(CLK)), 'CLK to LOAD'
        assert not any(a - 500 < t < b + LOAD_CLK for t in rises(CLK)), 'LOAD to CLK'
    for (a, v), (b, _) in zip(at[LDAC], at[LDAC][1:]):
        assert b - a >= PULSE, 'LDAC'
        if not v:
            assert seen(events, a, b), 'LDAC in CLK'


def frame(r, start, clocks=11, load=CLK_LOAD, command=None, setup=DATA_SETUP):
    """One frame with its first rise of CLK at `start`. Returns the events, the
    time of its last fall of CLK and the earliest start of the next frame."""
    bits = r.getrandbits(clocks) if command is None else command
    ev = []
    for k in range(clocks):
        fall, v = start + 1000 * k + 500, bits >> (clocks - 1 - k) & 1
        ev += [(fall - 500, CLK, 1), (fall - setup, DATA, v), (fall, CLK, 0),
               (fall + DATA_HOLD, DATA, r.choice((v, 1 - v, 1 - v)))]
    ev += [(fall + load, LOAD, 0), (fall + load + LOAD_LOW, LOAD, 1)]
    return ev, fall, fall + max(500, load + LOAD_LOW + LOAD_CLK)


def ordered(events):
    """In time order. Events of one instant keep the order of the list."""
    return sorted(events, key=lambda e: e[0])


def shown(events, around):
    """The edges near a time, for the log."""
    return ' '.join('%s%s%+d' % (NAMES[p], '+' if v else '-', t - around)
                    for t, p, v in events if p != DATA and abs(t - around) <= 1500)


class Dac:
    """The program on the chip, and the player."""

    async def open(self, dut, ldac=1):
        self.b = b = Bench(dut, await reset(dut))
        for p, v in zip(PINS, (0, 0, 1, ldac)):
            b.drive(p, v)
        # The glitch filter of the README: 4 clocks (code 3) on DATA.
        await b.spi.write(host.X_FILTER_UI, [3 << 3 * DATA])
        await b.load(0, 'tlc5620/tlc5620_dac.cham', 4 * CLOCK / 1000, ins=PINS,
                     in_right=False, in_base=1)
        self.model, self.failures, self.episodes, self.frames = Tlc5620(ldac), [], 0, 0
        self.notes = Counter()
        # The time of one word in a long read, for `_read` and `fits`.
        times = []
        for n in (2, 6):
            t = b.us()
            await b.spi.read(host.engine_addr(0, host.RX_FIFO), n)
            times.append(b.us() - t)
        self.word_us = (times[1] - times[0]) / 4
        await b.start(0)
        await b.wait(3)
        if not ldac:
            assert await b.get(0, 1, 50) == [UPDATE], 'LDAC low at the start'
        return self

    async def _read(self, us):
        """All words of the next `us` microseconds. One long burst: an empty
        FIFO reads 0, and no report is 0."""
        words = await self.b.spi.read(host.engine_addr(0, host.RX_FIFO), int(us / self.word_us) + 4)
        return [w for w in words if w]

    async def episode(self, events, phase, around, note='', setup=DATA_SETUP):
        """Play one sequence. `phase` in clocks of the chip, 0 to 3, sets where
        in the slot of the engine it lies."""
        b, events = self.b, ordered(events)
        legal(events, setup)
        before = self.model.stored, self.model.outputs
        before = [list(x) for x in before]
        reports = self.model.play(events)
        after = self.model.stored, self.model.outputs
        reader = cocotb.start_soon(self._read(events[-1][0] / 1000 + 14))
        now = cocotb.utils.get_sim_time('ps')
        slot = 4 * 16_666
        zero = (now // slot + 4) * slot + phase * 16_666 + 5_000
        for t, pin, level in events:
            due = zero + round(t * 1000)
            if due > (now := cocotb.utils.get_sim_time('ps')):
                await cocotb.triggers.Timer(due - now, unit='ps')
            if b.pin(PINS[pin]) != level:
                b.drive(PINS[pin], level)
        words = await reader
        self.episodes += 1
        self.frames += sum(r[0] == 'frame' for r in reports)
        flags = (await b.spi.read(host.global_addr(5), 1))[0]
        wrong, note_ = compare(events, reports, words, before, after)
        if flags >> 8 & 1:
            wrong = 'RX_OVERFLOW, the reader is too slow'
        if note_:
            self.notes[note_] += 1
            b.dut._log.info('phase %d %s: note, %s | %s', phase, note, note_, shown(events, around))
        if wrong:
            self.failures.append((wrong, phase, note, shown(events, around)))
            b.dut._log.warning('phase %d %s: %s | %s | %s', phase, note, wrong,
                               shown(events, around), [hex(w) for w in words])
            # Stop, clear the FIFOs and the sticky bits, start again.
            control = host.engine_addr(0, host.CONTROL)
            await b.spi.write(control, [0b11010])
            await b.spi.write(control, [host.CTRL_START])
            await b.wait(3)
            if not self.model.level[LDAC]:
                await self._read(1)
        return wrong

    def done(self):
        n = len(self.failures)
        self.b.dut._log.info('%d sequences, %d frames, %d wrong, notes %s',
                             self.episodes, self.frames, n, dict(self.notes))
        assert not n, '%d of %d sequences wrong, first: %s' % (n, self.episodes, self.failures[0])

    def fits(self, events):
        """True if a host that reads all the time keeps the FIFO of 2 words
        from filling. A word waits for the end of the one on the wire."""
        done, word = [], self.word_us * 1000
        for t, p, v in ordered(events):
            if v or p not in (LOAD, LDAC):
                continue
            if sum(d > t for d in done) >= 2:
                return False
            # At worst a read of an empty FIFO has just begun. 1 us more: the
            # program reports an edge up to a few ticks late.
            done.append(max(t + 1.25 * word + 1000, done[-1] + word if done else 0))
        return True


def with_pulse(dac, events, fall, width):
    """The events with an LDAC pulse more, or None if that is not allowed."""
    moves = [t for t, p, _ in events if p == LDAC]
    if any(fall - PULSE < t < fall + width + PULSE for t in moves) or fall < 100:
        return None
    more = ordered(events + [(fall, LDAC, 0), (fall + width, LDAC, 1)])
    return more if seen(more, fall, fall + width) and dac.fits(more) else None


def near(r, last, load):
    """The fall of an LDAC pulse close to something."""
    return round(r.choice((
        last - 500 - r.choice((17, 34, 51, 67, 100, 134, 200, 300)),    # before the last rise
        last - r.randrange(500),                                        # last CLK high
        last + r.randrange(500),                                        # after the last fall
        load + r.randrange(-300, 300),                                  # around the fall of LOAD
        load + LOAD_LOW + r.choice((0, 0, 17, 50, r.randrange(300))),   # after its rise
        last - 1000 * r.randrange(1, 10) - 500 - r.randrange(17, 480))))  # inside the frame


@cocotb.test()
async def blind_tlc5620_random(dut):
    """Three frames in a row, most without a gap, 11 clocks or more, with LDAC
    pulses close to the edges of CLK and LOAD."""
    r, d = rng('blind random'), await Dac().open(dut)
    for n in range(56):
        events, start, spots = [], 500, []
        for _ in range(3):
            ev, last, nxt = frame(r, start, r.choice((11, 11, 11, 11, 12, 16)),
                                  r.choice((50, 50, 67, 100, 150, 200, 400, 1000)))
            events += ev
            spots.append((last, ev[-2][0]))
            start = nxt + r.choice((0, 0, 0, 17, 50, 3000))
        for last, load in spots:
            width = r.choice((250, 250, 300, 500, 1300))
            events = with_pulse(d, events, near(r, last, load), width) or events
        await d.episode(events, n % 4, spots[0][0])
    d.done()


@cocotb.test()
async def blind_tlc5620_ldac_near_last_clk(dut):
    """One frame at the shortest times and an LDAC pulse that starts 850 ns
    before to 500 ns after its last fall of CLK."""
    r, d = rng('blind clk'), await Dac().open(dut)
    for n in range(112):
        ev, last, _ = frame(r, 500)
        more = None
        while more is None:
            fall = r.choice((-500 - r.randrange(17, 350), -r.randrange(500), r.randrange(500)))
            width = r.choice((250, 250, 250, 400, 800, 1500))
            more = with_pulse(d, ev, last + fall, width)
        await d.episode(more, n % 4, last, 'LDAC %+d for %d' % (fall, width))
    d.done()


@cocotb.test()
async def blind_tlc5620_ldac_low_into_load(dut):
    """LDAC is low through the frame and rises near the last clock or LOAD, or
    stays low until the next frame. Direct writes and stored writes."""
    r, d = rng('blind low'), await Dac().open(dut)
    for n in range(80):
        ev, last, _ = frame(r, 500, load=r.choice((50, 50, 100, 200)))
        if d.model.level[LDAC]:
            ev += [(last - r.choice((10400, 9700, 5700, 1200, 900, 700, 517)), LDAC, 0)]
        if r.random() < .8:
            fall = max([t for t, p, _ in ev if p == LDAC] or [0])
            rise = max(fall + PULSE, last + r.randrange(-500, 700))
            ev += [(rise, LDAC, 1)]
        await d.episode(ev, n % 4, last)
    d.done()


@cocotb.test()
async def blind_tlc5620_back_to_back(dut):
    """Eight frames on a CLK that never stops, LDAC high or low all the time."""
    r = rng('blind row')
    for ldac in (1, 0):
        d = await Dac().open(dut, ldac)
        for n in range(12):
            events, start = [], 500
            for _ in range(8):
                ev, last, start = frame(r, start, load=r.choice((50, 67, 100, 150, 200)))
                events += ev
            await d.episode(events, n % 4, last)
        d.done()


@cocotb.test()
async def blind_tlc5620_no_setup(dut):
    """README, Limits: "It needs no setup time". DATA changes together with the
    fall of CLK and holds for 67 ns. The data sheet asks for 50 ns before."""
    r, d = rng('blind setup'), await Dac().open(dut)
    for n in range(48):
        ev, last, _ = frame(r, 500, setup=0)
        await d.episode(ev, n % 4, last, setup=0)
    d.done()


@cocotb.test()
async def blind_tlc5620_negative(dut):
    """The model is told something else than the pins do: a changed bit, a
    frame without its LOAD, an LDAC pulse that did not come, a pulse on the
    other side of a frame. Each must be noticed."""
    r, d = rng('blind negative'), await Dac().open(dut)
    for n in range(32):
        reg = r.randrange(4)            # a value that is not there yet
        ev, last, _ = frame(r, 500, command=reg << 9 | d.model.stored[reg] ^ r.randrange(1, 512))
        pulse = [(last + 1500, LDAC, 0), (last + 1750, LDAC, 1)]
        early = [(last - 5700, LDAC, 0), (last - 5300, LDAC, 1)]
        bit = last - 1000 * r.randrange(11)
        flipped = [(t, p, 1 - v if p == DATA and bit - 60 < t < bit + 60 else v) for t, p, v in ev]
        no_load = [e for e in ev if e[1] != LOAD]
        played, told = ((flipped, ev), (no_load, ev), (ev, ev + pulse),
                        (ev + pulse, ev + early))[n // 4 % 4]
        d.model.play = lambda _, t=ordered(told): Tlc5620.play(d.model, t)
        assert await d.episode(played, n % 4, last, 'negative'), 'not noticed'
        del d.model.play
        if n % 4 == 3:
            assert not await d.episode(frame(r, 500)[0], n % 3, last), 'the next good frame'
    assert d.episodes == 40
