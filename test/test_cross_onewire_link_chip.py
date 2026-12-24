"""Cross test of programs/onewire_link (sealed list #8), written from the
program's README and general knowledge of the 1-Wire bus, without reading the
program or its first test. No datasheet was opened.

Rules used: a device samples a write slot 15 to 60 us after the fall; it keeps
a read 0 low for at least 15 us; presence starts 15 to 60 us after a reset and
lasts 60 to 240 us; a slot is at least 60 us with 1 us of recovery; a reset is
480 us low and 480 us high. Overdrive: 2 to 6 us, 2 us, 2 to 6 and 8 to 24 us,
6 us, 48 us.

The last test came later, when the DS2431 data sheet was opened. It checks the
recovery times of its table of electrical characteristics."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, rng

DQ = bidir(0)
STANDARD = dict(sample=(15, 60), hold=(15, 45), high=(15, 60), low=(60, 240), rst=480,
                slot=60, one=15)
OVERDRIVE = dict(sample=(2, 6), hold=(2, 3), high=(2, 6), low=(8, 24), rst=48,
                 slot=6, one=2)


def crc8(bits):
    crc = 0
    for b in bits:
        crc = crc >> 1 ^ (0x8C if (crc ^ b) & 1 else 0)
    return crc


def rom(r):
    """64 ROM bits, first bit first, with a good CRC."""
    bits = [r.randrange(2) for _ in range(56)]
    return bits + [crc8(bits) >> k & 1 for k in range(8)]


class Bus:
    def __init__(self, b, times):
        self.b, self.times, self.pulls, self.resets = b, times, set(), 0

    def pull(self, who, low):
        (self.pulls.add if low else self.pulls.discard)(who)
        self.b.drive(DQ, 0 if self.pulls else None)

    async def device(self, name, bits, pick):
        """One ROM-only device: Read ROM (0x33) and Search ROM (0xF0). `pick`
        chooses a time inside a window."""
        b, t = self.b, self.times
        state, got, plan = 'off', [], []
        while True:
            await b.until(DQ, 1)
            await b.until(DQ, 0)
            start = b.us()
            if state == 'send' and plan and plan[0][0] == 'tx' and not plan[0][1]:
                self.pull(name, True)
                await b.wait(pick(t['hold']))
                self.pull(name, False)
            else:
                await b.wait(pick(t['sample']))
            value = b.pin(DQ)
            await b.until(DQ, 1)
            if b.us() - start >= t['rst'] * 0.98:
                self.resets += 1
                await b.wait(pick(t['high']))
                self.pull(name, True)
                await b.wait(pick(t['low']))
                self.pull(name, False)
                state, got, plan = 'command', [], []
            elif state == 'command':
                got.append(value)
                if len(got) == 8:
                    cmd = sum(v << k for k, v in enumerate(got))
                    state = 'send'
                    if cmd == 0x33:
                        plan = [('tx', v) for v in bits]
                    elif cmd == 0xF0:
                        plan = [x for v in bits for x in (('tx', v), ('tx', 1 - v), ('rx', v))]
                    else:
                        state = 'off'
            elif state == 'send' and plan:
                kind, v = plan.pop(0)
                if kind == 'rx' and value != v:
                    state = 'off'


async def start(dut, times, tick):
    b = Bench(dut, await reset(dut), od=[DQ])
    await b.load(0, 'onewire_link/onewire_controller.cham', tick, outs=[DQ], ins=[DQ],
                 od=[DQ], in_right=False)
    await b.start(0)
    return b, Bus(b, times)


async def ask(b, words):
    """Queue words back to back; returns the replies."""
    task = cocotb.start_soon(b.get(0, len(words), timeout=6e3 + 100 * len(words)))
    await b.put(0, words)
    return await task


async def presence(dut, edge):
    """Two resets queued together and a Read ROM straight after them. The
    device takes the first or the last moment of every window."""
    r = rng('onewire presence %d' % edge)
    b, bus = await start(dut, STANDARD, 1)
    bits = rom(r)
    cocotb.start_soon(bus.device('a', bits, lambda w: w[edge]))
    got = await ask(b, [0, 0, 0x3308, 0xFFFFFF18])
    assert got[:2] == [1, 1], got
    assert got[2] == 0b11001100
    assert got[3] == int(''.join(map(str, bits[:24])), 2), hex(got[3])
    assert bus.resets == 2
    # A device holds the line for 240 us at most, so longer lows are resets.
    # Nothing may start in the 480 us after one.
    lows = [(t, w) for (t, level), (_, w) in zip(b.edges(DQ), b.pulses(DQ)) if not level]
    resets = [(t, w) for t, w in lows if w > 300]
    assert len(resets) == 2 and all(w >= 480 for _, w in resets)
    for t, w in resets:
        inside = [x for x, _ in lows if t < x < t + w + 480]
        assert len(inside) == 1, 'only the presence pulse'


@cocotb.test()
async def cross_onewire_presence_early(dut):
    """The earliest and shortest presence pulse."""
    await presence(dut, 0)


@cocotb.test()
async def cross_onewire_presence_late(dut):
    """The latest and longest presence pulse."""
    await presence(dut, 1)


@cocotb.test()
async def cross_onewire_single_slots(dut):
    """The limits of n: 24 slots, then single slots, all in one stream. The
    slots are at least 60 us long with 1 us of recovery at every join."""
    r = rng('onewire slots')
    b, bus = await start(dut, STANDARD, 1)
    bits = rom(r)
    cocotb.start_soon(bus.device('a', bits, lambda w: r.uniform(*w)))
    got = await ask(b, [0, 0x3308, 0xFFFFFF01, 0xFFFFFF01, 0xFFFFFF07, 0xFFFFFF01])
    want = [bits[0], bits[1], int(''.join(map(str, bits[2:9])), 2), bits[9]]
    assert got[0] == 1 and got[2:] == want, got
    falls = [t for t, level in b.edges(DQ) if not level][2:]
    assert all(y - x >= 61 for x, y in zip(falls, falls[1:]))
    assert all(w >= 1 for level, w in b.pulses(DQ) if level)


@cocotb.test()
async def cross_onewire_stuck_and_back(dut):
    """A line held low, then an empty bus, then a device: each reset reports
    what is there, and nothing hangs."""
    r = rng('onewire stuck')
    b, bus = await start(dut, STANDARD, 1)
    bus.pull('short', True)
    assert await ask(b, [0]) == [0]
    bus.pull('short', False)
    await b.wait(20)
    assert await ask(b, [0]) == [3]
    bits = rom(r)
    cocotb.start_soon(bus.device('a', bits, lambda w: r.uniform(*w)))
    got = await ask(b, [0, 0x3308, 0xFFFFFF08])
    assert got[0] == 1 and got[2] == int(''.join(map(str, bits[:8])), 2), got


@cocotb.test()
async def cross_onewire_recovery(dut):
    """The high time between slots and before a reset pulse, against the DS2431
    data sheet: 5 us at standard speed, and in overdrive 2 us, or 5 us directly
    before a reset. A write 0 leaves the least time."""
    short = []
    for tick, rst, between, before in ((0.125, 48, 2, 5), (1, 480, 5, 5)):
        b, _ = await start(dut, STANDARD, tick)
        await ask(b, [0x0008, 0x0004, 0, 0x0001, 0])
        pulses = list(b.pulses(DQ))
        lows = [k for k, (level, w) in enumerate(pulses) if not level]
        assert len(lows) == 15, pulses
        assert sum(pulses[k][1] >= rst for k in lows) == 2
        for a, k in zip(lows, lows[1:]):
            high, need = pulses[k - 1][1], before if pulses[k][1] >= rst else between
            if high < need:
                short.append('tick %g us: %.2f us before a low of %.1f us, limit %g' % (
                    tick, high, pulses[k][1], need))
    assert not short, short


@cocotb.test()
async def cross_onewire_full_search(dut):
    """All 64 steps of a ROM search among three devices in overdrive. The host
    takes direction 1 at every conflict, and the ROM found has a good CRC."""
    r = rng('onewire search')
    b, bus = await start(dut, OVERDRIVE, 0.125)
    first = rom(r)
    roms = [first]
    for at in (9, 40):                      # the others part ways at these bits
        body = first[:at] + [1 - first[at]] + [r.randrange(2) for _ in range(55 - at)]
        roms.append(body + [crc8(body) >> k & 1 for k in range(8)])
    for k, bits in enumerate(roms):
        cocotb.start_soon(bus.device(k, bits, lambda w: r.uniform(*w)))
    got = await ask(b, [0, 0xF008] + [0x780] * 64)
    assert got[0] == 1
    alive, found = list(roms), []
    for k, word in enumerate(got[2:]):
        seen = {x[k] for x in alive}
        take = 1 if len(seen) == 2 else seen.pop() if len(seen) == 1 else None
        want = {0: 0b010, 1: 0b101}[take] if len({x[k] for x in alive}) == 1 else 0b001
        assert word == want, 'step %d: %s' % (k, bin(word))
        alive = [x for x in alive if x[k] == take]
        found.append(take)
    assert found in roms and crc8(found) == 0
