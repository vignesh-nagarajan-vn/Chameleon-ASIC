"""10BASE-T receive through the chip pins (IEEE 802.3 clause 14), in firmware
on engine 1 and lane 1 (programs/10base_t/eth10_rx.cham).

The link partner (eth10_partner.py) is written from the standard and drives
ui_in[0] at its own times, not on the chip clock. zlib makes and checks the
FCS and scapy parses the frame. Offsets are between the partner's clock and
the chip's."""

import os
import random
import struct

import cocotb
from cocotb.triggers import ClockCycles, Timer

from test import reset, ROOT, CLOCK_PS, GATES
from chameleon import asm, host
import eth10_partner as partner

E = 1                         # engine 1, lane 1
RX_PIN = 0                    # ui_in[0]
RX_BASE = 0x40                # after eth10_tx, which starts at 0
BUFFERS = (0x100, 0x280)      # 384 words each: 1536 bytes
WORDS = 0x180
NS = CLOCK_PS / 1000 * 60 / 1000   # one partner ns when both clocks agree
RTL_ONLY = dict(skip=GATES)   # too slow at gate level

US = bytes([0x02, 0x00, 0x00, 0x43, 0x48, 0x4D])
PEER = bytes([0x02, 0x00, 0x00, 0x00, 0x00, 0x01])


def program(name, base):
    path = os.path.join(ROOT, 'programs', '10base_t', name)
    return asm.assemble_file(path, base)[0]


class Receiver:
    """Host side of eth10_rx, through the SPI."""

    def __init__(self, dut, spi):
        self.dut, self.spi = dut, spi
        self.prog = program('eth10_rx.cham', RX_BASE)

    async def start(self, buffers=BUFFERS):
        spi, prog = self.spi, self.prog
        assert prog.base + len(prog.words) <= BUFFERS[0]
        await spi.write(prog.base, prog.words)
        for reg, value in host.eth10_rx_lane_regs():
            await spi.write(host.lane_addr(1, reg), [value])
        await spi.write(host.X_LANE_IN,
                        [host.lane_input_selects(lane1_p=host.in_pin_ui(RX_PIN))])
        await spi.write(host.xbar_in_addr(E), [host.input_selects([host.in_pin_ui(RX_PIN)])])
        await spi.write(host.engine_addr(E, host.CFG0), host.cfg_words(prog.config(), 0x100))
        for base in buffers:
            await self.give(base)
        await spi.write(host.engine_addr(E, host.CONTROL), [host.CTRL_START])
        await ClockCycles(self.dut.clk, 200)     # past the first quiet check

    async def give(self, base, words=WORDS):
        await self.spi.write(host.engine_addr(E, host.TX_FIFO),
                             [host.eth10_rx_buffer(base, words)])

    async def waiting(self):
        """Frames reported and not yet read."""
        return (await self.spi.read(host.engine_addr(E, host.FIFO_STATUS)))[0] >> 2 & 3

    async def frame(self, base):
        """(bytes, fcs_ok, too_long) of the next frame, received at base."""
        assert await self.waiting(), 'no frame reported'
        word = (await self.spi.read(host.engine_addr(E, host.RX_FIFO)))[0]
        length, ok, too_long = host.eth10_rx_frame(word, base)
        words = await self.spi.read(base, (length + 3) // 4) if length else []
        return b''.join(w.to_bytes(4, 'little') for w in words)[:length], ok, too_long

    async def verdict(self, base):
        """(length, fcs_ok) of the next frame, without reading its data."""
        word = (await self.spi.read(host.engine_addr(E, host.RX_FIFO)))[0]
        return host.eth10_rx_frame(word, base)[:2]

    async def counter(self, label):
        return (await self.spi.read(self.prog.labels[label]))[0]


async def send(spi, line_edges):
    """Drive the receive pin at the partner's own times."""
    start = min(0.0, line_edges[0][0])
    now = 0
    for t, level in line_edges:
        at = round((t - start) * NS * 1000)
        if at > now:
            await Timer(at - now, unit='ps')
            now = at
        spi._pin(RX_PIN, level)


async def idle(ns):
    await Timer(round(ns * 1000), unit='ps')


def random_frame(rng, length):
    """A frame of `length` octets with its FCS (64 or more)."""
    return partner.with_fcs(US + PEER + b'\x88\xb5' + rng.randbytes(length - 18))


async def boot(dut, **kw):
    spi = await reset(dut)
    rx = Receiver(dut, spi)
    await rx.start(**kw)
    return spi, rx


ARP_REPLY = partner.with_fcs(
    US + PEER + b'\x08\x06' + struct.pack('>HHBBH', 1, 0x0800, 6, 4, 2)
    + PEER + bytes([192, 168, 0, 1]) + US + bytes([192, 168, 0, 2]))


@cocotb.test()
async def chip_eth10_rx_arp(dut):
    """One ARP reply, sent 100 ppm fast. Also the gate level test."""
    spi, rx = await boot(dut)
    await send(spi, partner.frame_edges(ARP_REPLY, ppm=100))
    await idle(4000)
    data, ok, too_long = await rx.frame(BUFFERS[0])
    assert data == ARP_REPLY, data.hex()
    assert ok and not too_long and partner.fcs_ok(data)
    try:
        from scapy.layers.l2 import Ether, ARP
    except ImportError:
        dut._log.warning('scapy not installed: outside parse skipped')
        return
    pkt = Ether(data[:-4])
    arp = pkt[ARP]
    assert (pkt.dst, pkt.src) == ('02:00:00:43:48:4d', '02:00:00:00:00:01'), pkt.summary()
    assert (arp.op, arp.psrc, arp.pdst) == (2, '192.168.0.1', '192.168.0.2'), pkt.summary()


@cocotb.test(**RTL_ONLY)
async def chip_eth10_rx_lengths(dut):
    """Every length modulo 4 and the longest frame (1518 octets), at +100 and
    -100 ppm, in pairs 9.6 us apart into two buffers. Of the longest frame
    only the ends are read back: the SPI needs 2.4 ms for all of it."""
    rng = random.Random(1)
    spi, rx = await boot(dut, buffers=())
    for ppm, lengths in ((100, (64, 65)), (-100, (1518, 67))):
        frames = [random_frame(rng, n) for n in lengths]
        for base in BUFFERS:
            await rx.give(base)
        await idle(rng.random() * 50)
        for f in frames:
            await send(spi, partner.frame_edges(f, ppm=ppm))
            await idle(9600 - partner.TP_IDL_NS)
        assert await rx.waiting() == 2
        for base, f in zip(BUFFERS, frames):
            assert await rx.verdict(base) == (len(f), True), f'{len(f)} octets at {ppm} ppm'
            for at in {0, (len(f) - 1) // 4 - 15}:
                words = await spi.read(base + at, 16)
                data = b''.join(w.to_bytes(4, 'little') for w in words)
                want = f[4 * at:4 * at + 64]
                assert data[:len(want)] == want, f'{len(f)} octets, word {at}'
    assert [await rx.counter(c) for c in ('pulses', 'no_sfd', 'dropped')] == [0, 0, 0]


@cocotb.test(**RTL_ONLY)
async def chip_eth10_rx_rejects(dut):
    """Negative controls: a flipped bit is an FCS error, a frame without an
    SFD is not delivered, and the next good frame still arrives."""
    rng = random.Random(2)
    spi, rx = await boot(dut)
    good = random_frame(rng, 80)
    bad = bytearray(good)
    bad[40] ^= 0x10
    assert not partner.fcs_ok(bytes(bad))
    await send(spi, partner.frame_edges(bad))
    await idle(9600)
    data, ok, _ = await rx.frame(BUFFERS[0])
    assert data == bytes(bad), 'the damaged frame is stored as sent'
    assert not ok, 'a flipped bit must be an FCS error'

    # The SFD's last bit wrong: 0x55 again, so the preamble never ends.
    await send(spi, partner.edges(partner.PREAMBLE + b'\x55' + good))
    await idle(9600)
    assert await rx.waiting() == 0, 'a frame without SFD must not be delivered'
    assert await rx.counter('no_sfd') == 1

    await send(spi, partner.frame_edges(good))
    await idle(4000)
    data, ok, _ = await rx.frame(BUFFERS[1])
    assert data == good and ok


@cocotb.test(**RTL_ONLY)
async def chip_eth10_rx_buffers(dut):
    """A frame longer than its buffer stops at the end and is marked; a frame
    with no free buffer is dropped and counted; the next one is received."""
    rng = random.Random(3)
    spi, rx = await boot(dut, buffers=())
    small, guard = 20, 0x5AFE_5AFE
    await spi.write(BUFFERS[0] + small, [guard])
    await rx.give(BUFFERS[0], small)
    frames = [random_frame(rng, n) for n in (200, 100, 100)]
    for f in frames[:2]:
        await send(spi, partner.frame_edges(f))
        await idle(9600)
    data, ok, too_long = await rx.frame(BUFFERS[0])
    assert too_long and not ok and data == frames[0][:4 * small]
    assert await spi.read(BUFFERS[0] + small) == [guard], 'wrote past the buffer'
    assert await rx.waiting() == 0 and await rx.counter('dropped') == 1
    await rx.give(BUFFERS[1])
    await send(spi, partner.frame_edges(frames[2]))
    await idle(4000)
    data, ok, _ = await rx.frame(BUFFERS[1])
    assert data == frames[2] and ok


@cocotb.test(**RTL_ONLY)
async def chip_eth10_rx_link_pulses(dut):
    """Link pulses are counted and time stamped, and are not frames. They
    come 200 us apart here, not 16 ms, to keep the run short."""
    spi, rx = await boot(dut)
    times = []
    for n in range(1, 4):
        await send(spi, partner.LINK_PULSE)
        await idle(200_000 - 100)
        assert await rx.counter('pulses') == n
        times.append(await rx.counter('pulse_time'))
    await send(spi, partner.LINK_PULSE)
    await idle(3000)
    assert await rx.waiting() == 0
    assert await rx.counter('no_sfd') == 0
    for a, b in zip(times, times[1:]):       # plus the SPI reads between them
        assert b - a >= 200_000 / (CLOCK_PS / 1000) - 8, times
    # A frame is not a link pulse, and is still received.
    await send(spi, partner.frame_edges(ARP_REPLY))
    await idle(4000)
    data, ok, _ = await rx.frame(BUFFERS[0])
    assert data == ARP_REPLY and ok
    assert await rx.counter('pulses') == 4


@cocotb.test(**RTL_ONLY)
async def chip_eth10_full_duplex(dut):
    """The whole station: eth10_tx on engine 0 and lane 0 sends while
    eth10_rx receives."""
    from test_eth10_chip import start, record, frames, fcs_ok, FRAME
    spi = await start(dut)                    # loads and starts eth10_tx
    rx = Receiver(dut, spi)
    await rx.start()
    line = []
    probing = record(dut, line)
    await spi.write(host.engine_addr(0, host.TX_FIFO), [0])
    for _ in range(8000):                     # wait for our own frame
        await ClockCycles(dut.clk, 1)
        if line and line[-1] == -1:
            break
    else:
        raise AssertionError('eth10_tx did not send')
    f = random_frame(random.Random(4), 120)
    await send(spi, partner.frame_edges(f, ppm=-100))
    await idle(4000)
    probing.cancel()
    sent = frames(line)
    assert [d[:-4] for _, _, d in sent] == [FRAME] and fcs_ok(sent[0][2])
    data, ok, _ = await rx.frame(BUFFERS[0])
    assert data == f and ok


@cocotb.test(**RTL_ONLY)
async def chip_eth10_rx_margin(dut):
    """Sender offset and edge jitter together, every edge at one of the two
    extremes. This is the short regression, on the FCS verdict, the length
    and the first 32 octets. The long sweep on the same Verilog is
    scripts/eth10_margin.py."""
    spi, rx = await boot(dut, buffers=())
    rng = random.Random(5)
    for ppm, jitter, passes in ((-200, 8, True), (200, 8, True), (100, 13.5, False)):
        good = 0
        for _ in range(2):
            f = random_frame(rng, 256)
            await rx.give(BUFFERS[0])
            await idle(rng.random() * 50)
            await send(spi, partner.frame_edges(f, ppm=ppm, jitter_ns=jitter, rng=rng))
            await idle(4000)
            if not await rx.waiting():       # no SFD found: take the buffer back
                await spi.write(host.engine_addr(E, host.CONTROL), [host.CTRL_FIFO_CLEAR])
                continue
            length, ok = await rx.verdict(BUFFERS[0])
            if ok:
                words = await spi.read(BUFFERS[0], 8)
                assert length == len(f), (ppm, jitter)
                assert b''.join(w.to_bytes(4, 'little') for w in words) == f[:32]
            good += ok
        # +/-13.5 ns, the full figure of clause 14, is past the limit.
        assert good == (2 if passes else 0), (ppm, jitter, good)
