"""Full-speed packets into usb_fs_rx.cham. See README.md."""
import os
import random
from concurrent.futures import ProcessPoolExecutor

from bench import *

PIDS = {'token': (0xE1, 0x69, 0xA5, 0x2D), 'data': (0xC3, 0x4B), 'handshake': (0xD2, 0x5A, 0x1E)}


def lane_words(lane, pid, ldiv, idle_bits):
    return [(host.L_DIV, ldiv), (host.L_SYNC, host.lane_sync(1, 4)), (host.L_CRC_POLY, 0x8005 << 16),
            (host.L_CRC_INIT, crc_before(pid) << 16), (host.L_CRC_RESIDUE, 0x800D << 16),
            (host.L_CTRL, host.lane_ctrl(16, stuff_n=6, idle_bits=idle_bits))]


class Receiver(Chip):
    def __init__(self, ldiv=0x4FF, idle_bits=0):
        super().__init__()
        prog = assemble('usb_fs_rx.cham')[0]
        self.write(0, prog.words)
        for lane, pid in ((0, 0xC3), (1, 0x4B)):
            for reg, value in lane_words(lane, pid, ldiv, idle_bits):
                self.write(host.lane_addr(lane, reg), [value])
        dp, dm = host.in_pin_uio(0), host.in_pin_uio(1)
        self.write(host.X_LANE_IN, [host.lane_input_selects(dp, dm, dp, dm)])
        self.write(host.xbar_in_addr(0), [host.input_selects([host.in_pin_uio(k) for k in range(4)])])
        self.write(host.X_FILTER_UI, host.filter_words({host.in_pin_uio(2): 2, host.in_pin_uio(3): 2}))
        self.write(host.engine_addr(0, host.CFG0), host.cfg_words(dict(prog.config(), entry=prog.labels['start']), 0x100, in_right=False))
        self.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
        self.idle(100)
        assert [w & 0xFFFF for w in self.words()] == [0x200]
        self.at = 0x200

    def words(self):
        level = self.read(host.engine_addr(0, host.FIFO_STATUS))[0] >> 2 & 3
        return self.read(host.engine_addr(0, host.RX_FIFO), level) if level else []

    def packets(self):
        """[(bytes, CRC16 good)] since the last call."""
        out = []
        for w in self.words():
            end = w & 0xFFFF
            data = self.read(self.at, end - self.at) if end > self.at else []
            out.append(([b & 255 for b in data], w >> 16))
            self.at = 0x200 if end >= 0x3A0 else end
        return out


def some_packet(rng, only=None):
    if only:
        return link.data_packet(rng.choice(PIDS['data']), [rng.choice(only) for _ in range(rng.randrange(65))]), 1
    kind = rng.choice(('token', 'data', 'data', 'handshake'))
    if kind == 'token':
        return link.token(rng.choice(PIDS[kind]), rng.randrange(128), rng.randrange(16)), 0
    if kind == 'handshake':
        return [rng.choice(PIDS[kind])], 0
    ones = rng.random() < .3                    # many stuff bits
    data = [rng.choice((255, 255, 0xFE, 0x7F, 0xFC, 0x3F)) if ones else rng.randrange(256) for _ in range(rng.randrange(65))]
    return link.data_packet(rng.choice(PIDS[kind]), data), 1


def run(count, seed, ldiv=0x4FF, idle_bits=0, only=None, **wire):
    """How many of `count` packets do not come out as they went in."""
    rng, bad = random.Random(seed), 0
    with Receiver(ldiv, idle_bits) as chip:
        for _ in range(count):
            packet, good = some_packet(rng, only)
            chip.play(Wire(rng, **wire).clocks(symbols(packet), after=20))
            bad += chip.packets() != [(packet, good)]
    return bad


def many(jobs):
    """run() for each dict of arguments, on all cores."""
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        return list(pool.map(_run, jobs))


def _run(job):
    return run(**job)


def broken(count, seed, **wire):
    """One data bit is wrong in each packet, and a good packet follows. (bad ones called good, good ones lost)"""
    rng, believed, lost = random.Random(seed), 0, 0
    with Receiver() as chip:
        for _ in range(count):
            packet = link.data_packet(rng.choice(PIDS['data']), [rng.randrange(256) for _ in range(rng.randrange(65))])
            bits = link.to_bits(packet)
            bits[rng.randrange(16, len(bits))] ^= 1
            chip.play(Wire(rng, **wire).clocks(symbols(packet, bits), after=20))
            believed += any(good for _, good in chip.packets())
            packet, good = some_packet(rng)
            chip.play(Wire(rng, **wire).clocks(symbols(packet), after=20))
            lost += chip.packets()[-1:] != [(packet, good)]
    return believed, lost


def stuffed(rng):
    """A data packet whose CRC ends in six ones, so that a stuff bit comes last."""
    while True:
        packet = link.data_packet(rng.choice(PIDS['data']), [rng.randrange(256) for _ in range(rng.randrange(12))])
        if packet[-1] >> 2 == 63:
            return packet, 1


def early(rng):
    """A data packet whose CRC is right after some byte in the middle, with many edges after it."""
    front = [rng.choice((255, 0, rng.randrange(256))) for _ in range(rng.randrange(2, 7))]
    front = link.data_packet(link.DATA0, front)[1:]
    return link.data_packet(rng.choice(PIDS['data']), front + [rng.choice((0, 0, 1, 2, 0x55)) for _ in range(rng.randrange(1, 5))]), 1


def pairs(count, seed, gap, first=None, **wire):
    """Two packets with `gap` bits of J between them. How many pairs lose something."""
    rng, bad = random.Random(seed), 0
    with Receiver() as chip:
        for _ in range(count):
            two = [first(rng) if first else some_packet(rng), some_packet(rng)]
            for (packet, _), after in zip(two, (gap, 20)):
                chip.play(Wire(rng, **wire).clocks(symbols(packet), after=after))
            bad += chip.packets() != two
    return bad
