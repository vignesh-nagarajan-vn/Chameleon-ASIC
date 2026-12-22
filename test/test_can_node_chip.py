"""A whole CAN node on the chip: can_node_tx.cham on engine 1 and lane 0,
can_rx.cham on engine 0 and lane 1, on a bus with other nodes.

The other nodes are Peer below: a small CAN controller written from ISO
11898-1 that sends, arbitrates, receives, acknowledges and retries. It shares
no code with the chip or its host helpers. The bus is the AND of every TXD.
sigrok's can decoder reads the bus as well."""

import os

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host
from test_can_rx_chip import crc15, expected, frame_bits, full, Receiver, sigrok_frames

RX, TX = 0, 1             # engines
RXD = 0                   # ui_in[0]
TXD, ACK = 0, 1           # uio pins, open drain, tied together


class Peer:
    """One CAN node. step(bus) runs once per clock and returns its TXD."""

    def __init__(self, bit, deaf=False):
        self.bit, self.deaf = bit, deaf    # deaf: never acknowledges
        self.queue, self.sent, self.received = [], [], []
        self.lost, self.out, self.t, self.sampled = 0, 1, 0.0, False
        self.last, self.ones, self.frame, self.tx, self.acking = 1, 0, None, None, False

    def step(self, bus):
        edge = self.last and not bus
        self.last = bus
        if edge and self.frame is None:
            self.t, self.sampled = 0.0, False         # hard sync
            if self.ones >= 10:
                self.begin()
        elif edge and self.tx is None:                # resync, at most 20%
            off = self.t if self.t < self.bit / 2 else self.t - self.bit
            self.t -= max(-0.2 * self.bit, min(0.2 * self.bit, off))
        self.t += 1
        if self.t >= self.bit:
            self.t -= self.bit
            self.sampled = False
            self.drive()
        if self.t >= 0.75 * self.bit and not self.sampled:
            self.sampled = True
            self.sample(bus)
        return self.out

    def begin(self):
        """SOF, ours or another node's: a waiting frame starts with it."""
        self.frame, self.raw, self.run = [], [], 0
        self.phase, self.slot = 'frame', 0
        if self.queue:
            f = self.queue[0]
            self.tx, self.pos = frame_bits(**f)[0], 0
            self.out = 0

    def drive(self):
        """Start of a bit."""
        self.out = 1
        if self.frame is None:
            if self.queue and self.ones >= 11:
                self.begin()
        elif self.tx is not None:
            self.pos += 1
            self.out = self.tx[self.pos] if self.pos < len(self.tx) else 1
        elif self.acking:
            self.out = 0
        self.acking = False

    def drop(self):
        self.frame, self.tx, self.out = None, None, 1

    def sample(self, bus):
        self.ones = self.ones + 1 if bus else 0
        if self.frame is None:
            return
        if self.phase == 'frame':
            if self.tx is not None and self.out != bus:
                self.lost += 1
                self.tx, self.out = None, 1
            if self.run == 5:                          # a stuff bit
                if bus == self.raw[-1]:
                    return self.drop()
                self.run, self.stuff = 1, bus
            else:
                same = self.frame and bus == (self.stuff if self.run == 1 and
                                              self.stuff is not None else self.raw[-1])
                self.run = self.run + 1 if same else 1
                self.stuff = None
                self.raw.append(bus)
                self.frame.append(bus)
            if self.stuff is not None:
                self.raw.append(bus)
            if len(self.frame) == self.length() and self.run < 5:
                self.phase = 'delimiter'
        elif self.phase == 'delimiter':
            good = bus and crc15(self.frame[:-15]) == self.number(-15, None)
            if not good:
                return self.drop()
            self.acking = self.tx is None and not self.deaf
            self.phase = 'ack'
        elif self.phase == 'ack':
            if self.tx is not None and bus:
                return self.drop()                     # try again
            self.phase = 'end'
        elif not bus:
            self.drop()
        else:
            self.slot += 1
            if self.slot == 7 + (self.tx is not None):
                f = self.parsed()
                if self.tx is not None:
                    self.queue.pop(0)
                    self.sent.append(f)
                else:
                    self.received.append(f)
                self.drop()

    def number(self, a, b):
        return int(''.join(map(str, self.frame[a:b])), 2)

    def layout(self):
        """(first data bit, remote, dlc), or None while it is not known."""
        if len(self.frame) < 14:
            return None
        first = 39 if self.frame[13] else 19
        if len(self.frame) < first:
            return None
        return first, self.frame[32 if self.frame[13] else 12], self.number(first - 4, first)

    def length(self):
        lay = self.layout()
        return lay and lay[0] + (0 if lay[1] else 8 * min(lay[2], 8)) + 15

    def parsed(self):
        first, remote, dlc = self.layout()
        extended = bool(self.frame[13])
        ident = self.number(1, 12)
        if extended:
            ident = ident << 18 | self.number(14, 32)
        count = 0 if remote else min(dlc, 8)
        return (ident, extended, bool(remote), dlc,
                bytes(self.number(first + 8 * i, first + 8 * i + 8) for i in range(count)))


class Bus:
    """The wire, one clock at a time."""

    def __init__(self, dut, spi, peers):
        self.dut, self.spi, self.peers = dut, spi, peers
        self.samples, self.outs = [], [1] * len(peers)
        self.force = 1
        dut.uio_in.value = 0xFF
        spi._pin(RXD, 1)
        cocotb.start_soon(self.run())

    async def run(self):
        while True:
            await FallingEdge(self.dut.clk)
            low = [self.dut.uio_oe.value[p] == 1 and self.dut.uio_out.value[p] == 0
                   for p in (TXD, ACK)]
            txd = int(not any(low))
            bus = txd & min(self.outs) & self.force
            self.dut.uio_in.value = 0xFC | txd * 3
            self.spi._pin(RXD, bus)
            self.outs = [p.step(bus) for p in self.peers]
            self.samples.append(bus)


class ChipNode(Receiver):
    async def start(self, bit):
        spi = self.spi
        for n, pin in ((TXD, host.src_lane(0)), (ACK, host.src_engine(RX, 0))):
            enable = host.src_engine(TX, 0) if n == TXD else host.SRC_CONST1
            await spi.write(host.xbar_bidir_addr(n),
                            [host.route(pin, enable, open_drain=True)])
        await super().start(bit)
        prog = asm.assemble_file(os.path.join(ROOT, 'programs', 'can', 'can_node_tx.cham'),
                                 base=0x100)[0]
        self.tx_symbols = prog.labels
        await spi.write(prog.base, prog.words + [])
        for reg, value in host.can_node_tx_lane_regs(bit):
            await spi.write(host.lane_addr(0, reg), [value])
        await spi.write(host.xbar_in_addr(TX),
                        [host.input_selects([host.in_pin_ui(RXD), host.in_pin_uio(TXD)])])
        await spi.write(host.engine_addr(TX, host.CFG0),
                        host.cfg_words(prog.config(), host.can_rx_div(bit)))
        await spi.write(host.engine_addr(TX, host.CONTROL), [host.CTRL_START])

    async def send(self, f):
        addr, words, desc = host.can_node_tx_words(**f)
        await self.spi.write(addr, words)
        await self.spi.write(host.engine_addr(TX, host.TX_FIFO), [desc])
        return desc

    async def sent(self, desc):
        """Wait for the frame to go out, and read frames meanwhile."""
        for _ in range(80):
            await self.read()
            status = (await self.spi.read(host.engine_addr(TX, host.FIFO_STATUS), 1))[0]
            if not status >> 5 & 1:
                assert (await self.spi.read(host.engine_addr(TX, host.RX_FIFO), 1)) == [desc]
                return
        assert False, 'the frame was not sent'

    async def retries(self):
        return (await self.spi.read(self.tx_symbols['retries'], 1))[0]


async def setup(dut, bit, peers):
    spi = await reset(dut)
    bus = Bus(dut, spi, peers)
    chip = ChipNode(spi)
    await chip.start(bit)
    await ClockCycles(dut.clk, 15 * bit)
    bus.samples.clear()
    return bus, chip


def check_sigrok(samples, bitrate, frames):
    if oracle is None:
        return
    got, acks = sigrok_frames([1] * 1000 + samples, bitrate)
    assert got == [expected(f) for f in frames], got
    assert acks == ['ACK slot: ACK'] * len(frames), acks


@cocotb.test()
async def chip_can_node_talks(dut):
    """The chip sends to a peer and the peer to the chip, at 500 kbit/s."""
    bit = 120
    peer = Peer(bit)
    bus, chip = await setup(dut, bit, [peer])
    ours = [full(dict(ident=0x123, data=b'\x00\x0f\xf0\xa5\x80')),
            full(dict(ident=0x18DAF110, extended=True, data=bytes(8))),
            full(dict(ident=0x7FF)), full(dict(ident=0, extended=True, data=b'\xff'))]
    theirs = [full(dict(ident=0x321, data=b'hello'))]
    for f in ours:
        await chip.sent(await chip.send(f))
    peer.queue += theirs
    await ClockCycles(dut.clk, 150 * bit)
    await chip.read()
    assert peer.received == [expected(f) for f in ours]
    assert peer.sent == chip.frames == [expected(f) for f in theirs]
    assert await chip.retries() == 0
    check_sigrok(bus.samples, 500_000, ours + theirs)


# The chip's frame, the peer's frame, and whether the chip wins.
CONTESTS = [
    (dict(ident=0x400), dict(ident=0x3FF, data=b'a'), False),           # first ID bit
    (dict(ident=0x3FF, data=b'\xff'), dict(ident=0x400), True),
    (dict(ident=0x555, data=b'\xff' * 3), dict(ident=0x554), False),    # last ID bit
    (dict(ident=0x554), dict(ident=0x555, data=b'z'), True),
    (dict(ident=0x0F0, remote=True, dlc=2), dict(ident=0x0F0, data=b'hi'), False),   # RTR
    (dict(ident=0x0F0, data=b'hi'), dict(ident=0x0F0, remote=True, dlc=2), True),
    # The same first 11 bits: the standard frame wins (SRR, IDE).
    (dict(ident=0x0F0 << 18, extended=True), dict(ident=0x0F0, data=b'q'), False),
    (dict(ident=0x1ABCDEF1, extended=True, data=b'12345678'),           # last of 29
     dict(ident=0x1ABCDEF0, extended=True), False),
    (dict(ident=0x1ABCDEF0, extended=True), dict(ident=0x1ABCDEF1, extended=True), True),
]


async def contests(dut, bit, cases, peer_bit=None):
    peer, blocker = Peer(peer_bit or bit), Peer(bit)
    bus, chip = await setup(dut, bit, [peer, blocker])
    on_bus, sent, received, lost = [], [], [], 0
    # Long enough for the host to load the chip's frame meanwhile.
    first = full(dict(ident=0x010, data=bytes(8)))
    for ours, theirs, chip_wins in cases:
        ours, theirs = full(ours), full(theirs)
        # Both wait for the end of the same frame, so they start together.
        blocker.queue.append(first)
        await ClockCycles(dut.clk, 14 * bit)
        peer.queue.append(theirs)
        await chip.sent(await chip.send(ours))
        for _ in range(600):
            if not peer.queue:
                break
            await ClockCycles(dut.clk, bit)
        assert not peer.queue, 'the peer never got its frame out'
        await ClockCycles(dut.clk, 14 * bit)
        on_bus += [first] + ([ours, theirs] if chip_wins else [theirs, ours])
        sent += [first, ours]
        received += [first, theirs]
        lost += not chip_wins
        assert await chip.retries() == lost, (ours, theirs)
        assert peer.lost == len(on_bus) // 3 - lost, (ours, theirs)
    await chip.read()
    assert peer.received == [expected(f) for f in sent]
    assert chip.frames == [expected(f) for f in received]
    return bus, on_bus


@cocotb.test()
async def chip_can_node_arbitration(dut):
    """The chip and a peer start in the same bit. The lower ID goes first
    without damage, the loser acknowledges it and sends its own next."""
    await contests(dut, 120, CONTESTS)


@cocotb.test()
async def chip_can_node_clocks(dut, errors=(-0.005, 0.005)):
    """Arbitration down to the last of 29 ID bits, 1 Mbit/s, with a peer clock
    0.5% fast or slow. Two 100 ppm crystals add up to 0.02%."""
    for e in errors:
        await contests(dut, 60, [CONTESTS[7], CONTESTS[8]], 60 * (1 + e))


@cocotb.test()
async def chip_can_node_fastest(dut, bit=60):
    """The same at 1 Mbit/s, for the closest calls."""
    bus, on_bus = await contests(dut, bit, [CONTESTS[2], CONTESTS[3], CONTESTS[7]])
    check_sigrok(bus.samples, round(CLOCK_HZ / bit), on_bus)


@cocotb.test()
async def chip_can_node_negative(dut):
    """A frame that nobody acknowledges, or that is damaged on the bus, is
    not reported as sent. The chip sends it again until it gets through."""
    bit = 60
    peer = Peer(bit, deaf=True)
    bus, chip = await setup(dut, bit, [peer])
    f = full(dict(ident=0x2AA, data=b'\xff\xff'))
    desc = await chip.send(f)
    await ClockCycles(dut.clk, 3 * 100 * bit)
    status = (await chip.spi.read(host.engine_addr(TX, host.FIFO_STATUS), 1))[0]
    assert status >> 5 & 1, 'sent without an ACK'
    tries = await chip.retries()
    assert tries >= 3, tries
    peer.deaf = False
    await chip.sent(desc)
    seen = len(peer.received)
    # Now pull the bus low for one bit where the chip sends a 1.
    before = await chip.retries()
    desc = await chip.send(f)
    while min(bus.samples[-20:]) == 1:
        await ClockCycles(dut.clk, 1)
    await ClockCycles(dut.clk, 24 * bit)
    while min(bus.samples[-20:]) == 0:
        await ClockCycles(dut.clk, 1)
    bus.force = 0
    await ClockCycles(dut.clk, bit)
    bus.force = 1
    await chip.sent(desc)
    assert await chip.retries() == before + 1
    await ClockCycles(dut.clk, 4 * bit)
    assert peer.received[seen:] == [expected(f)]
    assert chip.frames == [], 'the chip received its own frame'
