"""BiSS-C position read-out through the chip pins: MA on uio[0], SLO on uio[1].

The encoder and the checks are written from the description of the protocol
and share no code with the program. With BISS_C_OUT=1, chip_biss_c also writes
programs/biss_c/edges.txt and values.txt."""
import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, CLOCK_HZ, CLOCK_PS
from chameleon import asm, host

FOLDER = os.path.join(ROOT, 'programs', 'biss_c')
PROGRAM = os.path.join(FOLDER, 'biss_c.cham')
ENGINE = 1                          # engine 1 drives uio[7:0] after reset
DIV = round(0.5e-6 * 15e6 * 256)    # one tick is 0.5 us: 0x780
US = CLOCK_HZ / 1e6                 # clocks per us
NO_ANSWER = 0xFFFFFFFF


async def start(dut, fault=None):
    """Reset the chip, load the program, configure engine 1 and start it.
    fault = (old, new) changes the program's text first."""
    spi = await reset(dut)
    dut.uio_in.value = 0b11         # both lines rest high
    with open(PROGRAM) as f:
        text = f.read()
    if fault:
        assert text.count(fault[0]) == 1, fault
        text = text.replace(*fault)
    prog = asm.assemble(text)[0]
    await spi.write(prog.base, prog.words)
    # After reset engine 1 reads ui_in. Its input 1 must read uio[1].
    await spi.write(host.xbar_in_addr(ENGINE),
                    [host.input_selects([None, host.in_pin_uio(1)])])
    await spi.write(host.engine_addr(ENGINE, host.CFG0),
                    host.cfg_words(prog.config(), DIV, in_base=1, in_right=False))
    await spi.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_START])
    return spi


class Encoder:
    """The encoder. frames: (low clocks, 26 bits), one per read. It counts
    rising edges of MA and changes SLO [delay] us after them. A frame ends when
    MA has been high for 10 us. SLO then goes back to high, or already at the
    end of the last bit if late_rest is False. Records MA (bit 0) and SLO (bit 1)
    at every clock."""

    def __init__(self, dut, frames, delay=0.05, late_rest=False, stuck=None):
        self.dut, self.frames, self.stuck = dut, list(frames), stuck
        self.delay, self.late_rest = max(1, round(delay * US)), late_rest
        self.samples = []

    async def run(self):
        dut, slo, ma_last, high = self.dut, 1, 1, 0
        bits, edges, pending = None, 0, []
        while True:
            level = slo if self.stuck is None else self.stuck
            await FallingEdge(dut.clk)
            # MA has a pull-up: it is high until the chip drives it
            ma = 1 if not int(dut.uio_oe.value) & 1 else int(dut.uio_out.value) & 1
            self.samples.append(ma | (int(dut.uio_in.value) >> 1 & 1) << 1)
            if ma and not ma_last:
                edges += 1
                if edges == 1:
                    low, value = self.frames.pop(0) if self.frames else (1, 0)
                    # high up to the second edge, then the frame, then the rest
                    bits = [1] + [0] * low + [1, 0]
                    bits += [value >> (25 - k) & 1 for k in range(26)]
                    bits += [0 if self.late_rest else 1]
                out = bits[edges - 1] if edges <= len(bits) else bits[-1]
                pending.append((len(self.samples) + self.delay - 1, out))
            high = high + 1 if ma else 0
            if edges and high > 10 * US:
                edges, slo = 0, 1
            while pending and pending[0][0] <= len(self.samples):
                slo = pending.pop(0)[1]
            level = slo if self.stuck is None else self.stuck
            dut.uio_in.value = 1 | level << 1
            ma_last = ma


def frames_on_wire(samples, delay=0.05):
    """Reads the wires with no knowledge of the program: checks every time of
    MA, and takes SLO in the middle of each clock as the encoder sends it, which
    is [delay] us after the falling edges at the chip.
    Returns (low clocks, zero bit, 26 bits) for each frame."""
    ma = [s & 1 for s in samples]
    assert ma[0] == 1, 'MA does not rest high'
    edges = [k for k in range(1, len(ma)) if ma[k] != ma[k - 1]]
    assert edges and len(edges) % 2 == 0, f'{len(edges)} edges of MA'
    falls, rises = edges[::2], edges[1::2]
    assert all(0.4 <= (r - f) / US <= 0.6 for f, r in zip(falls, rises)), 'MA low time'
    groups = [[0]]
    for n in range(1, len(falls)):
        high = (falls[n] - rises[n - 1]) / US
        if high > 2:
            assert high >= 20, f'MA rests high for only {high:.2f} us'
            groups.append([])
        else:
            period = (falls[n] - falls[n - 1]) / US
            assert abs(period - 1) < 0.01, f'a clock of {period:.3f} us'
        groups[-1].append(n)
    assert (len(ma) - rises[-1]) / US >= 20, 'the recording ends too early'
    found = []
    for group in groups:
        # after rising edge n of the frame, the level at falling edge n + 1
        levels = [samples[falls[n] + round(delay * US)] >> 1 & 1 for n in group[1:]]
        assert levels[0] == 1, 'SLO low after the first rising edge'
        low = levels[1:].index(1)
        frame = levels[1 + low + 1:]
        assert low >= 1
        assert len(frame) == 27, f'{len(frame)} clocks after the start bit, not 27'
        found.append((low, frame[0], int(''.join(map(str, frame[1:])), 2)))
    return found


async def level(spi):
    """Words in the RX FIFO, and in the TX FIFO."""
    status = (await spi.read(host.engine_addr(ENGINE, host.FIFO_STATUS)))[0]
    return status >> 2 & 3, status & 3


async def reads(dut, spi, count, slow=0):
    """Ask for [count] positions as fast as the FIFO takes them, and read
    them. slow: us before the host reads its first word."""
    asked, got = 0, []
    for _ in range(round(slow / 20)):
        while asked < count and (await level(spi))[1] < 2:
            await spi.write(host.engine_addr(ENGINE, host.TX_FIFO), [asked])
            asked += 1
        await ClockCycles(dut.clk, round(20 * US))
    while len(got) < count:
        rx, tx = await level(spi)
        if asked < count and tx < 2:
            await spi.write(host.engine_addr(ENGINE, host.TX_FIFO), [asked])
            asked += 1
        if rx:
            got += await spi.read(host.engine_addr(ENGINE, host.RX_FIFO))
    await ClockCycles(dut.clk, round(25 * US))
    return got


async def run(dut, frames, fault=None, slow=0, **encoder):
    spi = await start(dut, fault)
    partner = Encoder(dut, frames, **encoder)
    cocotb.start_soon(partner.run())
    await ClockCycles(dut.clk, round(5 * US))
    got = await reads(dut, spi, len(frames), slow)
    values = [value for _, value in frames]
    assert got == values, f'host got {[hex(g) for g in got]}, sent {[hex(v) for v in values]}'
    wire = frames_on_wire(partner.samples, encoder.get('delay', 0.05))
    assert wire == [(low, 0, value) for low, value in frames], f'on the wire: {wire}'
    return partner.samples


def position(pos, error=1, warning=1, crc=None):
    crc = random.getrandbits(6) if crc is None else crc
    return pos << 8 | error << 7 | warning << 6 | crc


def write_files(samples, frames):
    with open(os.path.join(FOLDER, 'edges.txt'), 'w') as f:
        f.write('# biss_c: MA SLO\n')
        last = None
        for k, s in enumerate(samples):
            if s != last:
                f.write(f'{round(k * CLOCK_PS / 1000)} {s & 1}{s >> 1}\n')
                last = s
    with open(os.path.join(FOLDER, 'values.txt'), 'w') as f:
        f.write('# one line for each read: the 26 bits, and the same in hex\n')
        for _, value in frames:
            f.write(f'{value:026b} 0x{value:07x}\n')


@cocotb.test(timeout_time=3, timeout_unit='ms')
async def chip_biss_c(dut):
    """Five reads asked for without a pause: 1, 2, 50 and random low clocks."""
    frames = [(1, position(0x2A5C3)), (50, position(0x15A3C, error=0)),
              (2, position(0x3FFFF, crc=0x3F)), (3, position(0, 0, 0, 0)),
              (random.randint(4, 49), random.getrandbits(26))]
    samples = await run(dut, frames)
    if os.environ.get('BISS_C_OUT'):
        write_files(samples, frames)


@cocotb.test(timeout_time=3, timeout_unit='ms')
async def chip_biss_c_slow(dut):
    """A cable that delays SLO by 0.85 us, an encoder that lets SLO rest only
    10 us after the frame, and a host that reads late: the RX FIFO holds 2
    words, and MA must rest high until there is room."""
    frames = [(n, random.getrandbits(26)) for n in (1, 50, 7, 1)]
    await run(dut, frames, slow=400, delay=0.85, late_rest=True)


@cocotb.test(timeout_time=3, timeout_unit='ms')
async def chip_biss_c_no_encoder(dut):
    """SLO stuck high, then stuck low: the host gets 0xFFFFFFFF, and the next
    read with an encoder is right."""
    spi = await start(dut)
    partner = Encoder(dut, [], stuck=1)
    cocotb.start_soon(partner.run())
    assert await reads(dut, spi, 1) == [NO_ANSWER]
    partner.stuck = 0
    assert await reads(dut, spi, 1) == [NO_ANSWER]
    partner.stuck = None
    value = random.getrandbits(26)
    partner.frames = [(5, value)]
    partner.samples.clear()
    await ClockCycles(dut.clk, round(5 * US))
    assert await reads(dut, spi, 1) == [value]
    assert frames_on_wire(partner.samples) == [(5, 0, value)]


@cocotb.test(timeout_time=3, timeout_unit='ms')
async def chip_biss_c_negative(dut):
    """The checks must notice three faults in the program: a bit too few, a
    search that gives up before 50 clocks, and a rest that is too short."""
    for fault, words in ((('set x, 25', 'set x, 24'), 'host got'),
                         (('set x, 63', 'set x, 51'), 'host got'),
                         (('set x, 40', 'set x, 30'), 'MA rests high for only')):
        try:
            await run(dut, [(50, 0x2A5C3D5), (1, 0x15A3C2A)], fault)
        except AssertionError as error:
            assert words in str(error), f'{fault}: another check failed: {error}'
            dut._log.info('%s: the check failed, as it should: %s', fault, error)
        else:
            raise RuntimeError(f'the checks passed {fault}')
