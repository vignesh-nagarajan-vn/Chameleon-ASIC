"""CAN 2.0B receive with acknowledge through the chip pins, in firmware on
lane 1 (programs/can/can_rx.cham).

The other node on the bus is Node below. It shares no code with the chip or
its host helpers: it builds the frames, sends them with its own bit clock and
samples the ACK slot itself. The bus is the AND of its line and the chip's
ACK pin, as two transceivers make it. sigrok's can decoder reads the bus."""

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

RXD, TXD = 0, 0          # ui_in[0], uo_out[0]
ENGINE = 0


def crc15(bits):
    crc = 0
    for b in bits:
        top = crc >> 14 & 1
        crc = crc << 1 & 0x7FFF
        if top != b:
            crc ^= 0x4599
    return crc


def msb(value, n):
    return [value >> i & 1 for i in reversed(range(n))]


def frame_bits(ident, extended=False, remote=False, data=b'', dlc=None, crc_error=0):
    """(stuffed bits from SOF to the end of the CRC, stuff bit positions)."""
    dlc = len(data) if dlc is None else dlc
    if extended:
        bits = [0] + msb(ident >> 18, 11) + [1, 1] + msb(ident & 0x3FFFF, 18) + \
            [int(remote), 0, 0]
    else:
        bits = [0] + msb(ident, 11) + [int(remote), 0, 0]
    bits += msb(dlc, 4)
    for byte in data:
        bits += msb(byte, 8)
    bits += msb(crc15(bits) ^ crc_error, 15)
    out, stuffed, run = [], [], 0
    for b in bits:
        run = run + 1 if out and b == out[-1] else 1
        out.append(b)
        if run == 5:
            stuffed.append(len(out))
            out.append(1 - b)
            run = 1
    return out, stuffed


class Node:
    """The rest of the bus, one clock at a time. A bit is `bit` clocks long,
    also a fractional number. `samples` is the bus, `acks` one entry per
    frame: whether the ACK slot was dominant at 75% of the bit."""

    def __init__(self, dut, spi, bit, delay=0):
        self.dut, self.spi, self.bit, self.delay = dut, spi, bit, delay
        self.queue, self.samples, self.acks = [], [], []
        self.starts = []         # index into samples where each frame starts
        self.busy = False
        spi._pin(RXD, 1)
        self.task = cocotb.start_soon(self.run())

    def send(self, bits, tail=None, idle=3):
        """Queue the bits up to the CRC, then `tail` (CRC delimiter, ACK
        slot, ACK delimiter, 7 bits EOF), then the space after the frame."""
        self.queue.append((bits + (tail or [1] * 10) + [1] * idle, len(bits) + 1))

    async def run(self):
        line, start, ack_at, t = [], 0, None, 0
        chip = [1] * (self.delay + 1)
        while True:
            await FallingEdge(self.dut.clk)
            k = int((t - start) / self.bit)
            if k >= len(line):
                self.busy = bool(self.queue)
                if self.queue:
                    # The next frame continues the same bit clock.
                    start += len(line) * self.bit if line else 0
                    if not line:
                        start = t
                    line, slot = self.queue.pop(0)
                    self.starts.append(len(self.samples))
                    ack_at = start + (slot + 0.75) * self.bit
                    k = int((t - start) / self.bit)
                else:
                    line = []
            mine = line[k] if line else 1
            chip = chip[1:] + [int(self.dut.uo_out.value[TXD])]
            bus = mine & chip[0]
            self.spi._pin(RXD, bus)
            self.samples.append(bus)
            if ack_at is not None and t >= ack_at:
                self.acks.append(bus == 0)
                ack_at = None
            t += 1

    async def done(self, extra=2):
        await ClockCycles(self.dut.clk, 2)
        while self.busy or self.queue:
            await ClockCycles(self.dut.clk, 50)
        await ClockCycles(self.dut.clk, round(extra * self.bit))


class Receiver:
    """The host side. `frames` fills up while `poll` runs."""

    def __init__(self, spi):
        self.spi, self.frames = spi, []

    async def start(self, bit, engine=ENGINE):
        spi = self.spi
        prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'can', 'can_rx.cham'))[0]
        self.symbols = prog.labels
        await spi.write(prog.base, prog.words)
        for reg, value in host.can_rx_lane_regs(bit):
            await spi.write(host.lane_addr(1, reg), [value])
        await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(RXD))])
        await spi.write(host.engine_addr(engine, host.CFG0),
                        host.cfg_words(prog.config(), host.can_rx_div(bit)))
        await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])

    async def read(self):
        """Take every frame that is ready."""
        base = host.engine_addr(ENGINE, 0)
        while True:
            status = (await self.spi.read(base + host.FIFO_STATUS, 1))[0]
            if status >> 5 & 1:
                return
            slot = (await self.spi.read(base + host.RX_FIFO, 1))[0]
            assert 0x3F0 <= slot < 0x400 and slot % 4 == 0, hex(slot)
            words = await self.spi.read(slot, 1)
            while len(words) < host.can_rx_words(words):
                n = len(words)
                words += await self.spi.read(slot + n, host.can_rx_words(words) - n)
            self.frames.append(host.can_rx_frame(words))

    async def poll(self):
        while True:
            await self.read()


def sigrok_frames(samples, bitrate):
    """(id, extended, remote, dlc, data) and the ACK bit of each frame.
    sigrok's decoder looks for data bytes in a remote frame, and takes a DLC
    above 8 as a byte count, so the caller leaves those frames out."""
    rate = round(CLOCK_HZ / 4)
    out = oracle.decode('can', samples[::4], rate, {'can_rx': 0},
                        {'nominal_bitrate': bitrate})
    acks = [t[0] for _, _, (_, t) in oracle.decode(
        'can', samples[::4], rate, {'can_rx': 0}, {'nominal_bitrate': bitrate},
        annotations=True) if t[0].startswith('ACK slot')]
    frames = [(d[1], d[0] == 'extended', d[2] == 'remote', d[3], bytes(d[4]))
              for _, _, d in out]
    return frames, acks


def random_frame(rng):
    extended, remote = rng.random() < 0.5, rng.random() < 0.15
    data = b'' if remote else bytes(rng.choice([0, 255, rng.randrange(256)])
                                    for _ in range(rng.randrange(9)))
    return dict(ident=rng.randrange(1 << (29 if extended else 11)), extended=extended,
                remote=remote, data=data,
                dlc=rng.randrange(9) if remote else len(data) if len(data) < 8
                else rng.randrange(8, 16))


def expected(f):
    return f['ident'], f['extended'], f['remote'], f['dlc'], f['data']


# Corner cases: every stuffing pattern a field boundary can make.
CORNERS = [dict(ident=0, data=bytes(8)), dict(ident=0x7FF, data=b'\xff' * 8),
           dict(ident=0x555, data=b''), dict(ident=0x1FFFFFFF, extended=True, data=b'\x00\xff'),
           dict(ident=0, extended=True, data=b''),
           dict(ident=0x123, remote=True, dlc=8), dict(ident=0x18DAF110, extended=True,
                                                      remote=True, dlc=3)]


def full(f):
    f = {'extended': False, 'remote': False, 'data': b'', **f}
    f.setdefault('dlc', len(f['data']))
    return f


async def receive(dut, bit, frames, delay=0, nominal=None):
    spi = await reset(dut)
    node, rx = Node(dut, spi, bit, delay), Receiver(spi)
    await rx.start(nominal or bit)
    await ClockCycles(dut.clk, round(12 * bit))
    # Until the program runs, TXD is 0 and holds the bus dominant.
    node.samples.clear()
    node.starts.clear()
    polling = cocotb.start_soon(rx.poll())
    for f in frames:
        node.send(frame_bits(**f)[0])
    await node.done()
    await ClockCycles(dut.clk, 8000)
    polling.cancel()
    assert node.acks == [True] * len(frames), f'ACK slots {node.acks}'
    assert rx.frames == [expected(f) for f in frames]
    return node


@cocotb.test()
async def chip_can_rx_frames(dut):
    """Standard, extended and remote frames, back to back at 500 kbit/s."""
    rng = random.Random(1)
    frames = [full(f) for f in CORNERS] + [random_frame(rng) for _ in range(12)]
    # The CRC may also end in 5 equal bits: then a stuff bit follows it.
    for ident in range(0x800):
        bits, stuffed = frame_bits(ident)
        if stuffed and stuffed[-1] == len(bits) - 1:
            frames.append(full(dict(ident=ident)))
            break
    else:
        assert False, 'no frame with a stuff bit after the CRC'
    node = await receive(dut, 120, frames)
    if oracle is not None:
        ends = node.starts[1:] + [len(node.samples)]
        for f, a, b in zip(frames, node.starts, ends):
            if f['dlc'] == len(f['data']):
                got, acks = sigrok_frames([1] * 1200 + node.samples[a:b], 500_000)
                assert (got, acks) == ([expected(f)], ['ACK slot: ACK']), (got, acks, f)


@cocotb.test()
async def chip_can_rx_fastest(dut):
    """1 Mbit/s with 100 ns from the chip's TXD back to its RXD, as a
    transceiver adds."""
    rng = random.Random(2)
    frames = [full(dict(ident=0x2AA, data=bytes(range(8)))),
              full(dict(ident=0x1ABCDEF0, extended=True, data=b'\x80\x7f' * 4))]
    frames += [f for f in (random_frame(rng) for _ in range(60)) if len(f['data']) >= 6][:6]
    await receive(dut, 60, frames, delay=6)


@cocotb.test()
async def chip_can_rx_clock_error(dut, bits=(118.8, 121.2)):
    """The other node's clock is 1% fast, then 1% slow. ISO 11898-1 frames can
    go 10 bits without an edge (5 equal bits, a stuff bit, 4 more)."""
    frames = [full(dict(ident=0x7FF, data=b'\xff\x00' * 4)),
              full(dict(ident=0x07C1F07C, extended=True, data=b'\xf0\x0f' * 2))]
    for bit in bits:
        await receive(dut, bit, frames, nominal=120)


@cocotb.test()
async def chip_can_rx_negative(dut):
    """Broken frames get no ACK and are not delivered. The frame after each
    one is received: the program finds the bus again by itself."""
    bit = 120
    spi = await reset(dut)
    node, rx = Node(dut, spi, bit), Receiver(spi)
    good = [full(dict(ident=0x100 + i, data=bytes([i] * i))) for i in range(7)]
    bits, stuffed = frame_bits(0x0F0, data=b'\x00\xff\x00')
    # The program starts again in the middle of a frame, which it must not
    # take for one of its own. (The first start sets TXD to 1.)
    await rx.start(bit)
    await ClockCycles(dut.clk, 12 * bit)
    control = host.engine_addr(ENGINE, host.CONTROL)
    await spi.write(control, [host.CTRL_STOP])
    node.send(bits)
    await ClockCycles(dut.clk, 20 * bit)
    await spi.write(control, [host.CTRL_START])
    polling = cocotb.start_soon(rx.poll())
    ok = [1] * 10
    node.send(frame_bits(**good[0])[0])
    want = [False, True]
    for wrong in (1, 0x4000):                      # last and first CRC bit
        node.send(frame_bits(0x0F0, data=b'\x55', crc_error=wrong)[0])
        want.append(False)
    node.send(frame_bits(**good[1])[0])
    want.append(True)
    broken = list(bits)
    broken[stuffed[2]] ^= 1                        # six equal bits
    node.send(broken)
    node.send(frame_bits(**good[2])[0])
    want += [False, True]
    node.send(bits, tail=[0] + ok[1:])             # CRC delimiter dominant
    node.send(frame_bits(**good[3])[0])
    want += [False, True]
    # Another node objects after the ACK: an error flag at the first and at
    # the sixth bit of EOF. Acknowledged, but not a valid frame.
    for at in (0, 5):
        node.send(bits, tail=ok[:3 + at] + [0] * 6 + [1] * 8)
        node.send(frame_bits(**good[4 + at // 5])[0])
        want += [True, True]
    # An error flag cuts a frame short. Only 8 bits of error delimiter and 3
    # bits of intermission come before the next frame.
    node.send(bits[:30] + [0] * 6, tail=[1] * 8)
    node.send(frame_bits(**good[6])[0])
    want += [False, True]
    await node.done()
    await ClockCycles(dut.clk, 8000)
    polling.cancel()
    assert node.acks == want, f'{node.acks} {want}'
    assert rx.frames == [expected(f) for f in good]


@cocotb.test()
async def chip_can_rx_overflow(dut):
    """A host that does not read loses the newest frames, keeps the oldest
    two whole and can read how many were lost. All are still acknowledged."""
    bit = 60
    spi = await reset(dut)
    node, rx = Node(dut, spi, bit), Receiver(spi)
    await rx.start(bit)
    await ClockCycles(dut.clk, 12 * bit)
    frames = [full(dict(ident=0x200 + i, data=bytes([0x11 * i] * 5))) for i in range(9)]
    for f in frames[:6]:
        node.send(frame_bits(**f)[0])
    await node.done(20)
    assert (await spi.read(rx.symbols['dropped'], 1))[0] == 4
    await rx.read()
    assert rx.frames == [expected(f) for f in frames[:2]]
    for f in frames[6:8]:
        node.send(frame_bits(**f)[0])
    await node.done(20)
    await rx.read()
    assert rx.frames == [expected(f) for f in frames[:2] + frames[6:8]]
    assert node.acks == [True] * 8
