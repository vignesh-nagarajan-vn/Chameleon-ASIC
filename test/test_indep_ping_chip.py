# SPDX-License-Identifier: Apache-2.0
"""Independent tests of programs/ping, written from the RFCs, IEEE 802.3 and
the README without seeing the firmware or its first tests. The partner is
indep_eth.py. docs/firmware-verification.md has the results."""

import os
import struct
import sys

import cocotb
from cocotb.triggers import Timer

from indep import (GATES, ROOT, SCALE, SHORT, cases, now_ps, reset, seeded, spawn)
from indep_eth import MAC, Line, answer, arp, bits, csum, fcs, ping

try:
    from scapy.layers.inet import ICMP, IP
    from scapy.layers.l2 import ARP, Ether
except ImportError:
    Ether = None

GAP = 9_600_000                       # ps, the shortest gap between frames


class Host:
    """The chip as it answers alone; the host only reads the counters."""

    def __init__(self, dut, spi, line, labels):
        self.dut, self.spi, self.line, self.labels = dut, spi, line, labels

    async def counters(self):
        return [(await self.spi.read(self.labels[n]))[0]
                for n in ('answers', 'bad_fcs', 'dropped')]

    async def exchange(self, send, wait=60_000_000):
        """Run send(), then return the frames that leave within `wait` ps
        after it, once the line is quiet."""
        n = len(self.line.frames)
        await send
        t = now_ps()
        while now_ps() - t < wait and len(self.line.frames) == n and \
                self.line.level() == 0:
            await Timer(1_000_000, 'ps')
        while len(self.line.frames) == n and self.line.level():
            await Timer(1_000_000, 'ps')
        await Timer(GAP, 'ps')
        assert not self.line.faults, self.line.faults
        return [f for _, _, f in self.line.frames[n:]]


async def setup(dut, blank=False):
    spi = await reset(dut)
    if blank:
        # The SRAM model gives X for a word never written. A burst read also
        # fetches the word after its end.
        await spi.write(0, [0] * 0x104)
    line = Line(dut, lambda v: spi._pin(0, v))
    # Not at the top: scripts/lane_matrix.py imports every test module, also in
    # a copy of the repository without demos/.
    sys.path.insert(0, os.path.join(ROOT, 'demos', 'ping'))
    import mkload
    todo, labels = mkload.writes()
    for addr, words in todo:
        await spi.write(addr, words)
    spawn(line.run())
    await Timer(5_000_000, 'ps')
    return Host(dut, spi, line, labels)


def who(rng):
    return bytes([rng.randrange(256) & 0xFE]) + rng.randbytes(5), \
        bytes([10, rng.randrange(256), rng.randrange(256), rng.randrange(1, 255)])


def request(rng, most=120):
    mac, ip = who(rng)
    if rng.random() < 0.3:
        return arp(mac, ip, dst=rng.choice([b'\xff' * 6, MAC]), tmac=rng.choice(
            [bytes(6), b'\xff' * 6, rng.randbytes(6)]))
    size = rng.choice([0, 1, 17, 18, 19, 20, 21, 22, 56, rng.randrange(most)])
    return ping(mac, ip, rng.randbytes(size), rng.getrandbits(16), rng.getrandbits(16),
                ttl=rng.randrange(1, 256), tos=rng.randrange(256), ipid=rng.getrandbits(16),
                flags=rng.choice([0, 0x4000]))


def valid(reply):
    """The checksums of an answer, computed again, here and by scapy."""
    if Ether:
        p = Ether(reply)
        if ARP in p:
            assert p[ARP].op == 2, p
        else:
            assert (p[ICMP].type, p[ICMP].code) == (0, 0), p
            fresh = Ether(reply)
            del fresh[IP].chksum, fresh[ICMP].chksum
            # Ones' complement has two zeros. The chip adds 8 to the sum and can
            # give 0xFFFF where a new sum gives 0 (RFC 1624 section 3). Both check.
            if reply[36:38] == b'\xff\xff':
                reply = reply[:36] + b'\0\0' + reply[38:]
                fresh = bytes(fresh)[:36] + b'\0\0' + bytes(fresh)[38:]
            assert bytes(fresh) == reply, 'scapy computes other checksums'
    if reply[12:14] == b'\x08\x00':
        total = struct.unpack('>H', reply[16:18])[0]
        assert csum(reply[14:34]) == 0xFFFF, 'IPv4 checksum'
        assert csum(reply[34:14 + total]) == 0xFFFF, 'ICMP checksum'


async def good(h, rng, note=''):
    """A request that must be answered, whatever came before."""
    f = request(rng, 40)
    got = await h.exchange(h.line.send(f))
    assert got == [answer(f)[0]], '%s: %s gave %s' % (note, f.hex(), [g.hex() for g in got])
    valid(got[0])


@cocotb.test(skip=GATES)
async def chip_indep_ping_random(dut):
    """Random ARP requests and pings of many lengths."""
    rng = seeded(dut, 'ping_random')
    h = await setup(dut)
    n = cases(20)
    for _ in range(n):
        f = request(rng, 1472 if SCALE > 1 and rng.random() < 0.1 else 120)
        want, sure = answer(f)
        assert want and sure == 'must'
        got = await h.exchange(h.line.send(f))
        assert got == [want], '%s\ngave %s\nnot  %s' % (f.hex(), [g.hex() for g in got], want.hex())
        valid(got[0])
        await Timer(rng.randrange(1, 100_000), 'ps')
    assert await h.counters() == [n, 0, 0]
    dut._log.info('%d requests answered', n)


@cocotb.test(skip=GATES)
async def chip_indep_ping_checksum(dut):
    """ICMP checksums at the edges of ones' complement addition."""
    rng = seeded(dut, 'ping_checksum')
    h = await setup(dut)
    edges = [0x0000, 0xFFFF, 0xF7FF, 0xF800, 0xF7FE, 0xF801, 0x07FF, 0xFF00, 0x00FF, 0xF8FF, 0xFFFE]
    if SCALE > 1:
        edges += [rng.getrandbits(16) for _ in range(cases(10))]
    for c in rng.sample(edges, 4) if SHORT else edges:
        mac, ip = who(rng)
        ident, seq, data = rng.getrandbits(16), rng.getrandbits(16), rng.randbytes(20)
        # The last word makes the sum what gives checksum c.
        s = csum(struct.pack('>HHHH', 0x0800, 0, ident, seq) + data)
        last = ((~c & 0xFFFF) - s) % 0xFFFF
        f = ping(mac, ip, data + struct.pack('>H', last), ident, seq, icmp_sum=c)
        assert csum(f[34:64]) == 0xFFFF
        got = await h.exchange(h.line.send(f))
        assert got == [answer(f)[0]], (hex(c), [g.hex() for g in got])
        valid(got[0])
    # Everything zero but the type: the answer's checksum is 0xFFFF.
    f = ping(*who(rng), bytes(18), 0, 0)
    assert f[36:38] == b'\xf7\xff'
    got = await h.exchange(h.line.send(f))
    assert got[0][36:38] == b'\xff\xff'


@cocotb.test(skip=GATES)
async def chip_indep_ping_fields(dut):
    """One header bit wrong and a right FCS, in ARP requests and pings. The
    judge says which are still requests for us."""
    rng = seeded(dut, 'ping_fields')
    h = await setup(dut)
    todo = [(k, bit) for k in (0, 1) for bit in range(42 * 8 if k == 0 else 38 * 8)]
    if len(todo) > cases(25):
        # Mostly the fields that decide, not the addresses that are copied.
        hot = [(k, b) for k, b in todo if b // 8 in (12, 13) or (
            b // 8 in range(14, 22) or b // 8 >= 38 if k == 0 else
            b // 8 in (14, 20, 21, 23, 30, 31, 32, 33, 34))]
        todo = rng.sample(hot, cases(25)) if len(hot) >= cases(25) else todo
    bad, loose, silent = [], [], 0
    for k, bit in todo:
        f = bytearray(arp(*who(rng)) if k == 0 else ping(*who(rng), rng.randbytes(20)))
        f[bit // 8] ^= 0x80 >> bit % 8
        want, sure = answer(bytes(f))
        got = await h.exchange(h.line.send(bytes(f)), wait=25_000_000)
        silent += not got
        note = '%s byte %d bit %d: %s' % (('ARP', 'ping')[k], bit // 8, 7 - bit % 8,
                                          'answered' if got else 'silent')
        if k == 0 and bit // 8 in (*range(6, 12), *range(22, 28)):
            # FV-05: only that there is an answer; chip_indep_ping_arp_sender.
            if len(got) != 1:
                bad.append(note)
        elif sure == 'may' and got in ([], [want]):
            loose.append(note)
        elif got != ([want] if want else []):
            bad.append(note)
    await good(h, rng, 'after the fields')
    dut._log.info('%d headers, %d not answered; open cases: %s', len(todo), silent, loose)
    assert not bad, '%d of %d: %s' % (len(bad), len(todo), bad[:40])


@cocotb.test(skip=GATES, expect_fail=True)     # FV-05
async def chip_indep_ping_arp_sender(dut):
    """An ARP request whose sender hardware address is not the Ethernet
    source, as a proxy or a virtual router sends it. RFC 826 answers the
    address in the ARP packet."""
    rng = seeded(dut, 'ping_arp_sender')
    h = await setup(dut)
    mac, ip = who(rng)
    f = arp(mac, ip)
    f = f[:6] + who(rng)[0] + f[12:]
    got = await h.exchange(h.line.send(f))
    assert len(got) == 1, 'no answer at all'
    assert got == [answer(f)[0]], '%s\ngave %s\nnot  %s' % (
        f.hex(), got[0].hex(), answer(f)[0].hex())


@cocotb.test(skip=GATES)
async def chip_indep_ping_damaged(dut):
    """Damaged frames of every kind get no answer, and the good request
    after each one, 9.6 us later, does."""
    rng = seeded(dut, 'ping_damaged')
    h = await setup(dut)
    kinds = ['flip', 'cut', 'cut quiet', 'dribble', 'no SFD', 'half bit', 'burst', 'pulse']
    n = cases(20)
    for i in range(n):
        kind = kinds[i % len(kinds)]
        f = request(rng, 60)
        b = bits(b'\x55' * 7 + b'\xd5' + f + fcs(f))
        at = rng.randrange(65, len(b) - 1)
        if kind == 'flip':
            b[at] ^= 1
        elif kind.startswith('cut'):
            b = b[:rng.randrange(1, len(b) - 8)]
        elif kind == 'dribble':
            b += [rng.randrange(2) for _ in range(rng.randrange(1, 8))]
        elif kind == 'no SFD':
            b = bits(b'\x55' * rng.randrange(1, 80))
        elif kind == 'burst':
            for k in range(at, min(len(b), at + 30)):
                b[k] = rng.randrange(2)
            b[at] = 1 - bits(f)[at - 64] if at - 64 < 8 * len(f) else b[at]
        note = '%d %s at %d of %s' % (i, kind, at, f.hex())

        async def send():
            if kind == 'pulse':
                h.line.put(1)
                await Timer(rng.randrange(60_000, 200_000), 'ps')
                h.line.put(0)
            elif kind == 'half bit':
                levels = [x for v in b[:at] for x in (1 - v, v)]
                await h.line.halves(levels[:-1])
                h.line.put(0)
            else:
                await h.line.send_bits(b, idle=kind != 'cut quiet')
            await Timer(GAP, 'ps')
        want = [answer(f)[0]] if kind == 'dribble' else None
        got = await h.exchange(send(), wait=0)
        if want:
            # IEEE 802.3 4.2.4.2.1 drops the extra bits; the 10base_t README
            # says the FCS fails instead.
            assert got in ([], want), note
        else:
            assert not got, '%s gave %s' % (note, [g.hex() for g in got])
        await good(h, rng, 'after ' + note)
    dut._log.info('%d damaged frames; answers, bad FCS, dropped: %s', n, await h.counters())


@cocotb.test(skip=GATES or SHORT)
async def chip_indep_ping_sizes(dut):
    """Requests shorter than 64 octets and longer than 1518 with a right
    FCS. IEEE 802.3 has a receiver drop the short ones. The long ones must
    not harm the program: the next request is answered."""
    rng = seeded(dut, 'ping_sizes')
    h = await setup(dut, blank=True)
    before = await h.spi.read(0, 0x100)
    sizes = [1519, 1532, 1536, 1537, 2000] if SCALE > 1 else [1519, 1537]
    for size in sizes:
        mac, ip = who(rng)
        f = ping(mac, ip, rng.randbytes(1472)) + rng.randbytes(size - 1518)
        got = await h.exchange(h.line.send(f))
        dut._log.info('%d octets: %s', size, 'answered' if got else 'silent')
        assert got in ([], [answer(f)[0]]), size
        await good(h, rng, 'after %d octets' % size)
    answered = []
    for size in ([24, 45, 46, 52, 59, 60, 62, 63] if SCALE > 1 else [24, 46, 60, 63]):
        f = ping(*who(rng), b'')[:size - 4]
        if rng.random() < 0.5 or size < 46:
            f = arp(*who(rng))[:size - 4]
        n = len(h.line.frames)
        await h.line.send(f)
        await Timer(80_000_000, 'ps')
        if len(h.line.frames) > n:
            answered.append((size, len(h.line.frames[-1][2]) + 4))
            h.line.faults.clear()
        await good(h, rng, 'after %d octets' % size)
    after = await h.spi.read(0, 0x100)
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    dut._log.info('words that changed: %s', changed)
    assert not answered, 'short frames answered (octets in, octets out): %s' % answered


@cocotb.test(skip=GATES)
async def chip_indep_ping_flood(dut):
    """Requests at the shortest gap, longer and shorter ones mixed. Every
    answer is right and in order, and answers and drops add up."""
    rng = seeded(dut, 'ping_flood')
    h = await setup(dut)
    total = 0
    for _ in range(cases(3)):
        burst = [request(rng, rng.choice([20, 200])) for _ in range(6)]
        n = len(h.line.frames)
        for f in burst:
            await h.line.send(f)
            await Timer(rng.choice([GAP, GAP, GAP + rng.randrange(40_000_000)]), 'ps')
        await Timer(400_000_000, 'ps')
        got = [f for _, _, f in h.line.frames[n:]]
        want = [answer(f)[0] for f in burst]
        total += len(burst)
        k = 0
        for g in got:
            while k < len(want) and want[k] != g:
                k += 1
            assert k < len(want), 'an answer to no request, or out of order: %s' % g.hex()
            k += 1
        assert got and got[0] == want[0], 'the first request of a burst got no answer'
        assert not h.line.faults, h.line.faults
    answers, bad, dropped = await h.counters()
    dut._log.info('%d requests, %d answers, %d dropped', total, answers, dropped)
    assert (answers, bad, answers + dropped) == (len(h.line.frames), 0, total)
