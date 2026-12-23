"""EM4205/EM4305 reader-to-tag commands through the Tiny Tapeout pins
(sealed list #6), at 60 times the nominal 125 kHz field rate.

Engine 0 is the reader (field on or off, on uio[1]), engine 2 makes the
carrier, and the crossbar gates it with uio[1] onto uio[0], the coil driver.
sigrok's decoder reads the coil pin: it finds a gap where the carrier edges
stop. Engine 1 is the tag, with the field envelope on ui_in[0]. The bit order, parities and timings the checks use come from the
EM4205/EM4305 data sheet: least significant bit first, even parity after each
row and over the columns, 32 field periods to a 1 and 18 on, 23 off for a 0."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, Lock

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'em4305'
FOLDER = os.path.join(ROOT, 'programs', 'em4305')
SPEEDUP = 60
DIV = 0x200                 # one field period is 2 slots, 8 clocks
CARRIER_DIV = 0x100
PERIOD = 8                  # clocks
STEP = 2                    # clocks per sample
P = PERIOD // STEP              # samples per field period
ON, OFF = 18, 23            # field periods of a 0 (data sheet 4205-4305-DS-01, page 9)
# Command bits, first sent first (data sheet: 3 bits and even parity).
LOGIN, WRITE, READ, DISABLE, PROTECT = '001', '010', '100', '101', '110'
NAMES = {LOGIN: 'Login', WRITE: 'Write word', READ: 'Read word',
         DISABLE: 'Disable', PROTECT: 'Protect'}


def host_words(cmd, addr=None, data=None):
    word = sum(int(b) << i for i, b in enumerate(cmd))
    if addr is not None:
        word |= 8 | addr << 4
    return [word] if data is None else [word | 0x400, data]


def lsb(value, n):
    return [(value >> i) & 1 for i in range(n)]


def expected_bits(cmd, addr=None, data=None):
    """The whole command as the data sheet draws it."""
    def even(bits):
        return bits + [sum(bits) % 2]
    out = [0] + even([int(b) for b in cmd])
    if addr is not None:
        out += even(lsb(addr, 4) + [0, 0])
    if data is not None:
        rows = [lsb(data >> 8 * k, 8) for k in range(4)]
        for r in rows:
            out += even(r)
        out += [sum(c) % 2 for c in zip(*rows)] + [0]
    return out


class Bench:
    """Records the reader pin and drives the tag's field input."""

    async def start(self, dut, loop=True):
        self.dut, self.loop, self.field = dut, loop, 1
        self.samples, self.coil = [], []
        self.spi = spi = await reset(dut)
        lock, xfer = Lock(), spi.xfer

        async def one_at_a_time(out):   # two tasks share the SPI host
            async with lock:
                return await xfer(out)
        spi.xfer = one_at_a_time
        spi._pin(0, 1)
        base = 0
        for e, name in enumerate(['reader', 'tag', 'carrier']):
            prog = asm.assemble_file(os.path.join(FOLDER, 'em4305_%s.cham' % name),
                                     base=base)[0]
            base += len(prog.words)
            await spi.write(prog.base, prog.words)
            await spi.write(host.engine_addr(e, host.CFG0),
                            host.cfg_words(prog.config(), CARRIER_DIV if e == 2 else DIV,
                                           in_right=False))
        env = host.src_engine(0, 0)
        await spi.write(host.xbar_bidir_addr(0), [
            host.route(host.src_engine(2, 0), host.src_pass(host.in_pin_uio(1))),
            host.route(env, env)])
        for e in (1, 2, 0):
            await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
        await ClockCycles(dut.clk, 100)
        self.task = cocotb.start_soon(self._run())
        return self

    async def _run(self):
        while True:
            await ClockCycles(self.dut.clk, STEP, rising=False)
            out, oe = int(self.dut.uio_out.value), int(self.dut.uio_oe.value)
            v = out >> 1 & 1
            self.dut.uio_in.value = v << 1      # the pad reads back
            self.samples.append(v)
            self.coil.append(out & oe & 1)      # pulled down when released
            self.spi._pin(0, v if self.loop else self.field)

    async def send(self, *cmd):
        """Queue one command; waits for room for both of its words."""
        while (await self.spi.read(host.engine_addr(0, host.FIFO_STATUS)))[0] & 3:
            pass
        await self.spi.write(host.engine_addr(0, host.TX_FIFO), host_words(*cmd))

    async def received(self, n):
        """The tag's next command as a list of n bits."""
        words = []
        for _ in range(80):
            level = (await self.spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
            if level:
                words += await self.spi.read(host.engine_addr(1, host.RX_FIFO))
                if len(words) == 2:
                    break
        assert len(words) == 2, 'the tag reported nothing'
        first = min(n, 32)
        return ([(words[0] >> (first - 1 - i)) & 1 for i in range(first)]
                + [(words[1] >> (n - 33 - i)) & 1 for i in range(n - 32)])

    async def quiet(self, periods=330):
        await ClockCycles(self.dut.clk, PERIOD * periods)


def runs(samples):
    """[(level, field periods)] of a recording."""
    out, start = [], 0
    for k in range(1, len(samples) + 1):
        if k == len(samples) or samples[k] != samples[start]:
            out.append((samples[start], (k - start) / P))
            start = k
    return out


def check_timing(samples, commands):
    """Every edge of the recording against the data sheet's bit timing."""
    want = []
    for c in commands:
        want.append([0, 55])
        for b in expected_bits(*c):
            for level, n in ([(1, 32)] if b else [(1, ON), (0, OFF)]):
                if want[-1][0] == level:
                    want[-1][1] += n
                else:
                    want.append([level, n])
        want.append([1, None])          # the pause, checked below
        if want[-2][0] == 1:            # the last bit was a 1
            want.pop(-2)
    got = runs(samples)[1:]
    assert len(got) == len(want), (len(got), len(want))
    for (level, n), (wl, wn) in zip(got, want):
        assert level == wl, (level, n, wl, wn)
        if wn is None:
            assert n >= 300, 'only %.1f periods between commands' % n
        else:
            assert abs(n - wn) <= 0.7, 'level %d for %.1f, not %d' % (level, n, wn)


def check_carrier(samples, coil):
    """One carrier period per field period while the field is on, no edge
    while it is off."""
    k, late = 0, 4                          # at most: crossbar and pad delay
    for level, n in runs(samples)[:-1]:
        end = k + round(n * P)
        part = coil[k:end + late] if level else coil[k + late:end]
        rises = sum(b > a for a, b in zip(part, part[1:]))
        if level:
            assert abs(rises - n) <= 1, (rises, n)
        else:
            assert not any(part), 'carrier during a field stop'
        k = end


def sigrok(samples):
    """The decoder's annotations, one dict per command. The decoder
    leaves a command after 300 field periods without a gap, so a pause and
    one more stop follow the recording."""
    on = [1] * (P // 2) + [0] * (P // 2)
    tail = on * 330 + [0] * (55 * P) + on * 20
    out = oracle.decode(SIGROK_ID, samples + tail, CLOCK_HZ / STEP / SPEEDUP,
                        {'data': 0}, {'em4100_decode': 'off'}, annotations=True)
    frames = []
    for _, _, (ann, texts) in out:
        if ann == 1:
            frames.append({'bits': [], 'opcode': [], 'data': [], 'decode': []})
        elif ann == 0:
            frames[-1]['bits'].append(int(texts[0]))
        elif ann == 5:
            frames[-1]['opcode'].append(texts[0])
        elif ann == 9:
            frames[-1]['data'].append(texts[0])
        elif ann == 10:
            frames[-1]['decode'].append(texts[0])
    return frames[:-1]


def rev8(v):
    return int('{:08b}'.format(v)[::-1], 2)


def check_decoded(frame, cmd, addr=None, data=None):
    """One command's fields. The decoder prints a data byte with the first
    bit sent as its highest bit."""
    assert frame['bits'] == expected_bits(cmd, addr, data)
    if data is None:
        return                          # the decoder names only full commands
    assert frame['opcode'][0] == NAMES[cmd], frame
    assert not [t for t in frame['opcode'] if 'fail' in t or 'error' in t], frame
    rows = 5 + (addr is not None)
    assert frame['opcode'].count('Row parity OK') == rows, frame
    assert 'Column parity OK' in frame['opcode'] and 'Stop bit' in frame['opcode']
    want = [] if addr is None else ['Addr: %d' % addr]
    want += ['Data: %X' % rev8(data >> 8 * k & 0xFF) for k in range(4)]
    assert frame['data'] == want, (frame['data'], want)


async def exchange(dut, commands):
    b = await Bench().start(dut)
    sender = cocotb.start_soon(send_all(b, commands))
    for c in commands:
        want = expected_bits(*c)
        got = await b.received(len(want))
        assert got == want, (c, got)
    await sender
    await b.quiet()
    b.task.cancel()
    check_timing(b.samples, commands)
    check_carrier(b.samples, b.coil)
    frames = sigrok(b.coil)
    assert len(frames) == len(commands), len(frames)
    for f, c in zip(frames, commands):
        check_decoded(f, *c)
    return b, frames


async def send_all(b, commands):
    for c in commands:
        await b.send(*c)


@cocotb.test(skip=oracle is None)
async def chip_em4305_write_config(dut):
    """Read, then a configuration word (address 4) queued behind it: RF/64,
    Manchester, last default read word 6."""
    # Data sheet: co4:0 = 31 for RF/64, co9:6 = 1 for Manchester,
    # co17:14 = 6 for the last word that is read by default.
    word = 31 | 1 << 6 | 6 << 14
    cmds = [(READ, 5), (WRITE, 4, word)]
    _, frames = await exchange(dut, cmds)
    assert 'Encoder: Manchester' in frames[1]['decode'], frames[1]
    assert 'Data rate: RF/64' in frames[1]['decode'], frames[1]
    assert 'Last default read word: 6' in frames[1]['decode'], frames[1]


@cocotb.test(skip=oracle is None)
async def chip_em4305_random(dut):
    """Login, disable and protect queued together, seeded random data. The
    decoder ends a command after more than 8 ones in a row and a 0 (300
    periods), so the data stays below that."""
    rng = random.Random(4305)
    cmds = [(LOGIN, None, rng.getrandbits(32)), (DISABLE, None, 0xFFFF_FFFF),
            (PROTECT, rng.randrange(16), rng.getrandbits(32))]
    for c in cmds:
        assert '1' * 9 not in ''.join(map(str, expected_bits(*c)))
    _, frames = await exchange(dut, cmds)
    login = cmds[0][2]
    want = sum(rev8(login >> 8 * k & 0xFF) << 8 * k for k in range(4))
    assert 'Login password: %X' % want in frames[0]['decode'], frames[0]


@cocotb.test()
async def chip_em4305_tag_tolerance(dut):
    """The tag alone: a slow reader with short gaps, then a command that
    breaks off, and the next field stop starts a good one."""
    rng = random.Random(6)
    b = await Bench().start(dut, loop=False)

    async def field(level, periods):
        b.field = level
        await ClockCycles(dut.clk, round(PERIOD * periods))

    async def send(bits, stop, on, off, one):
        await field(0, stop)
        for bit in bits:
            if bit:
                await field(1, one)
            else:
                await field(1, on)
                await field(0, off)
        b.field = 1

    a = expected_bits(WRITE, 9, rng.getrandbits(32))
    c = expected_bits(READ, 14)
    cocotb.start_soon(send(a, 40, 18, 14, 32.5))
    assert await b.received(57) == a
    await field(1, 40)
    await send(expected_bits(LOGIN, None, 0x1234_5678)[:20], 55, 16, 16, 32)
    cocotb.start_soon(send(c, 55, 15, 17, 31.5))
    assert await b.received(12) == c
    # An ordinary gap is not a field stop.
    await field(1, 60)
    await field(0, 20)
    await field(1, 40)
    level = (await b.spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] >> 2 & 3
    assert level == 0


@cocotb.test(skip=oracle is None)
async def chip_em4305_negative(dut):
    """A field gap put into one data bit of the recording turns a 1 into a 0.
    The decoder must report that row and the column parity as failed, and the
    timing check must see it. The clean recording passes both."""
    cmds = [(WRITE, 3, 0x00FF_A55A)]
    b, _ = await exchange(dut, cmds)
    bits = expected_bits(*cmds[0])
    n = 12 + 9 * 2 + 2              # third bit of the third row, a 1
    assert bits[n] == 1
    start = b.samples.index(0) + (55 + sum(32 if v else ON + OFF for v in bits[:n])) * P
    bad, coil = list(b.samples), list(b.coil)
    for wave, at in ((bad, start), (coil, start + 4)):
        wave[at + 16 * P:at + 32 * P] = [0] * (16 * P)
    frame = sigrok(coil)[0]
    assert frame['bits'][n] == 0
    assert frame['opcode'].count('Row parity failed') == 1, frame
    assert frame['opcode'].count('Column parity failed') == 1, frame
    try:
        check_timing(bad, cmds)
    except AssertionError:
        pass
    else:
        raise AssertionError('the timing check missed the gap')
