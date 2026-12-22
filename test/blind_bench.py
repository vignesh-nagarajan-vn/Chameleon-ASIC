"""Bench for the sealed-list chip tests (docs/prereg.md). It drives the chip
through the Tiny Tapeout pins only and records what happens on them.

Pin numbers here: 0 to 7 are uo_out[0] to uo_out[7], 8 to 15 the pads of
uio[0] to uio[7], 16 to 20 ui_in[0] to ui_in[4].

The pads of uio have a second driver, the partner device a test plays. In
`od` pins the line is a wired AND with a pull-up. On other pins two drivers
at different levels are a fight, and `fights` counts them. `ties` lists
groups of `od` pins that one wire joins, for two engines on one bus.

Time scale. A simulated millisecond costs seconds, so slow protocols run
faster than life: with `scale` n the engine divider is n times smaller, a
partner waits 1/n of the time, and the recording is stretched n times before
a decoder or a check sees it. Every time a test writes is protocol time. The
README of each program gives the divider for the real rate and says what was
scaled.
"""

import os
import random

import cocotb
from cocotb.triggers import Event, First, Lock, Timer, ValueChange

from chameleon import asm, host

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
CLOCK_PS = 16_666
SEED = int(os.environ.get('BLIND_SEED', '1'))


def rng(name):
    """Random values of one test: from its name and BLIND_SEED."""
    return random.Random('%s/%d' % (name, SEED))


def out(n):
    return n


def bidir(n):
    return 8 + n


def ui(n):
    return 16 + n


def in_code(pin):
    """Crossbar input number of a bench pin."""
    if pin is None:
        return None
    return host.in_pin_ui(pin - 16) if pin >= 16 else host.in_pin_uio(pin - 8)


class Bench:
    def __init__(self, dut, spi, scale=1, od=(), ties=()):
        self.dut, self.spi, self.scale = dut, spi, scale
        self.ties = [sum(1 << p - 8 for p in group) for group in ties]
        self.od = {p: 1 for p in od}
        self.ext = {}
        self.fights = 0
        self.changed = Event()
        self.value = 0
        self.trace = []
        self.programs = {}
        self._lock = Lock()
        self._update()
        for sig in (dut.uo_out, dut.uio_out, dut.uio_oe):
            cocotb.start_soon(self._watch(sig))

    # Pins.

    async def _watch(self, sig):
        while True:
            await ValueChange(sig)
            self._update()

    def _ps(self):
        return cocotb.utils.get_sim_time('ps')

    def _update(self):
        dut = self.dut
        uo, drive, oe = int(dut.uo_out.value), int(dut.uio_out.value), int(dut.uio_oe.value)
        pads = 0
        for k in range(8):
            pin, chip = 8 + k, (drive >> k & 1) if oe >> k & 1 else None
            ext = self.ext.get(pin)
            if pin in self.od:
                level = int(chip != 0 and ext != 0)
            else:
                if chip is not None and ext is not None and chip != ext:
                    self.fights += 1
                level = chip if chip is not None else ext if ext is not None else 0
            pads |= level << k
        for group in self.ties:
            if pads & group != group:
                pads &= ~group
        dut.uio_in.value = pads
        value = uo | pads << 8
        for k in range(5):
            value |= (self.ext.get(16 + k) or 0) << (16 + k)
        if value != self.value or not self.trace:
            now = self._ps()
            if self.trace and self.trace[-1][0] == now:
                self.trace[-1] = (now, value)
            else:
                self.trace.append((now, value))
            self.value = value
            self.changed.set()
            self.changed.clear()

    def drive(self, pin, level):
        """The partner's side of a pin: 0, 1 or None (released)."""
        self.ext[pin] = level
        if pin >= 16:
            self.spi._pin(pin - 16, level or 0)
        self._update()

    def pin(self, pin):
        return self.value >> pin & 1

    # Time, in protocol microseconds.

    def us(self):
        return self._ps() * self.scale / 1e6

    async def wait(self, us):
        await Timer(max(1, round(us * 1e6 / self.scale)), unit='ps')

    async def until(self, pin, level, timeout=None):
        """Wait for a level. Returns the protocol time waited, or None after
        `timeout` us."""
        start = self.us()
        timer = None if timeout is None else Timer(
            max(1, round(timeout * 1e6 / self.scale)), unit='ps')
        while self.pin(pin) != level:
            if timer is None:
                await self.changed.wait()
            else:
                first = await First(self.changed.wait(), timer)
                if first is timer:
                    return None
        return self.us() - start

    # Host side.

    def div(self, tick_us):
        """Divider word for a tick of `tick_us` protocol microseconds."""
        word = round(tick_us / self.scale * 1e6 / CLOCK_PS / 4 * 256)
        real = tick_us * 1e6 / CLOCK_PS / 4 * 256
        assert 0x100 <= word < 1 << 24 and real < 1 << 24, 'tick out of range'
        return word

    async def load(self, engine, path, tick_us, base=0, outs=(), ins=(), od=(), **cfg):
        """Assemble programs/<path>, write it at `base`, route the pins and
        configure the engine. outs and ins list the bench pin of each engine
        pin (None: not used). Pins in `od` are routed open drain."""
        spi = self.spi
        prog = asm.assemble_file(os.path.join(ROOT, 'programs', path), base)[0]
        await spi.write(prog.base, prog.words)
        for k, pin in enumerate(outs):
            if pin is None:
                continue
            src = host.src_engine(engine, k)
            if pin < 8:
                await spi.write(host.xbar_out_addr(pin), [host.route(src)])
            else:
                await spi.write(host.xbar_bidir_addr(pin - 8),
                                [host.route(src, src, open_drain=pin in od)])
        await spi.write(host.xbar_in_addr(engine),
                        [host.input_selects([in_code(p) for p in ins])])
        await spi.write(host.engine_addr(engine, host.CFG0),
                        host.cfg_words(prog.config(), self.div(tick_us), **cfg))
        self.programs[engine] = prog
        return prog

    async def start(self, *engines):
        for e in engines:
            await self.spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
        for e in engines:
            await self.spi.read(host.engine_addr(e, host.FIFO_STATUS))
        self.begin = self.us()

    async def _host(self, call, *args):
        async with self._lock:
            return await call(*args)

    async def put(self, engine, words):
        """Queue words, as fast as the 2-word TX FIFO takes them."""
        words = list(words)
        while words:
            status = (await self._host(self.spi.read,
                                       host.engine_addr(engine, host.FIFO_STATUS)))[0]
            room = 2 - (status & 3)
            if room:
                await self._host(self.spi.write, host.engine_addr(engine, host.TX_FIFO),
                                 words[:room])
                words = words[room:]

    async def get(self, engine, count, timeout=2e5):
        """`count` words of the RX FIFO."""
        got, end = [], self.us() + timeout
        while len(got) < count:
            assert self.us() < end, 'RX: %d of %d words: %s' % (
                len(got), count, [hex(w) for w in got])
            status = (await self._host(self.spi.read,
                                       host.engine_addr(engine, host.FIFO_STATUS)))[0]
            level = min(status >> 2 & 3, count - len(got))
            if level:
                got += await self._host(self.spi.read,
                                        host.engine_addr(engine, host.RX_FIFO), level)
        return got

    async def rx_level(self, engine):
        return (await self._host(self.spi.read,
                                 host.engine_addr(engine, host.FIFO_STATUS)))[0] >> 2 & 3

    # What the pins did.

    def samples(self, pins, rate, start=None, end=None, flip=()):
        """The recording as one sample per 1/rate s of protocol time, bit k
        for pins[k]. `flip` lists (pin, from us, to us) spans to invert, for
        negative controls."""
        start = self.begin if start is None else start
        end = self.us() if end is None else end
        cuts = sorted({t * self.scale / 1e6 for t, _ in self.trace}
                      | {t for _, a, b in flip for t in (a, b)})
        cuts = [start] + [t for t in cuts if start < t < end] + [end]
        out_, k, step = [], 0, 1e6 / rate
        for a, b in zip(cuts, cuts[1:]):
            while (k + 1 < len(self.trace)
                   and self.trace[k + 1][0] * self.scale / 1e6 <= a + 1e-9):
                k += 1
            word = self.trace[k][1]
            for pin, x, y in flip:
                if x <= a < y:
                    word ^= 1 << pin
            v = sum((word >> p & 1) << n for n, p in enumerate(pins))
            out_ += [v] * (round((b - start) / step) - len(out_))
        return out_

    def edges(self, pin, start=None):
        """[(protocol us, level)] of every change of a pin, the level at the
        start first."""
        start = self.begin if start is None else start
        out_ = []
        for t, value in self.trace:
            t, level = t * self.scale / 1e6, value >> pin & 1
            if t <= start:
                out_ = [(start, level)]
            elif not out_ or level != out_[-1][1]:
                out_.append((t, level))
        return out_

    def pulses(self, pin, start=None):
        """[(level, width in us)] between the edges of a pin."""
        e = self.edges(pin, start)
        return [(lv, b - a) for (a, lv), (b, _) in zip(e, e[1:])]


def annotations(result, *kinds):
    """The longest text of each annotation of the given classes."""
    return [d[1][0] for _, _, d in result if d[0] in kinds]
