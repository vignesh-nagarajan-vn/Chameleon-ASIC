# SPDX-License-Identifier: Apache-2.0
"""A 10BASE-T partner for the independent tests of programs/ping and
programs/10base_t, from IEEE 802.3 clauses 3, 7 and 14, RFC 792, 826, 791 and
1071. Shares nothing with test/eth10_partner.py, which this session has not
read. zlib computes the FCS."""

import struct
import zlib

from cocotb.triggers import Timer, ValueChange

from indep import CLOCK_PS, now_ps

MAC = bytes.fromhex('02000043484d')
IP = bytes([192, 168, 0, 2])
HALF = 50_000                     # ps, half a bit at 10 Mbit/s
CHIP_HALF = 3 * CLOCK_PS          # the same in the chip's clock, 40 ppm short


def fcs(data):
    return struct.pack('<I', zlib.crc32(data))


def csum(data):
    """RFC 1071 sum of 16-bit words, folded, not inverted."""
    data = data + bytes(len(data) % 2)
    s = sum(struct.unpack('>%dH' % (len(data) // 2), data))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return s


def pad(frame):
    return frame + bytes(max(0, 60 - len(frame)))


def arp(smac, sip, tip=IP, dst=b'\xff' * 6, tmac=bytes(6), op=1):
    return pad(dst + smac + b'\x08\x06' + struct.pack('>HHBBH', 1, 0x0800, 6, 4, op)
               + smac + sip + tmac + tip)


def ping(smac, sip, data, ident=1, seq=1, dst=MAC, dip=IP, ttl=64, tos=0, ipid=0,
         flags=0x4000, icmp_sum=None):
    body = struct.pack('>BBHHH', 8, 0, 0, ident, seq) + data
    c = ~csum(body) & 0xFFFF if icmp_sum is None else icmp_sum
    body = body[:2] + struct.pack('>H', c) + body[4:]
    head = struct.pack('>BBHHHBBH', 0x45, tos, 20 + len(body), ipid, flags, ttl, 1, 0) + sip + dip
    head = head[:10] + struct.pack('>H', ~csum(head) & 0xFFFF) + head[12:]
    return pad(dst + smac + b'\x08\x00' + head + body)


def answer(frame):
    """What the README and the RFCs ask for: (reply without FCS or None,
    'must' or 'may'). 'may': the standards or the README leave it open."""
    kind = frame[12:14]
    if kind == b'\x08\x06':
        head = frame[14:22]
        if head[6:8] != b'\x00\x01' or frame[38:42] != IP:
            return None, 'must'
        # RFC 826 sends the reply to the sender hardware address of the packet.
        reply = frame[22:28] + MAC + frame[12:20] + b'\x00\x02' + MAC + IP + \
            frame[22:32] + frame[42:]
        # RFC 826 checks the hardware and protocol types and lengths.
        return (reply, 'must') if head[:6] == b'\x00\x01\x08\x00\x06\x04' else (None, 'must')
    if kind != b'\x08\x00' or frame[14] != 0x45 or frame[23] != 1 or frame[30:34] != IP:
        return None, 'must'
    if (frame[20] << 8 | frame[21]) & 0x3FFF or frame[34] != 8:
        return None, 'must'                     # a fragment, or no echo request
    c = (frame[36] << 8 | frame[37]) + 0x0800
    c = (c & 0xFFFF) + (c >> 16)
    reply = frame[6:12] + MAC + frame[12:26] + IP + frame[26:30] + b'\x00' + frame[35:36] + \
        struct.pack('>H', c) + frame[38:]
    total = frame[16] << 8 | frame[17]
    odd = frame[35] or total < 28 or total + 14 > len(frame) or frame[20] & 0x80
    return reply, 'may' if odd else 'must'


def bits(data):
    return [(b >> k) & 1 for b in data for k in range(8)]


class Line:
    """Drives the receive pin (`put(level)`) and watches a differential pair
    on uo_out bits p and n."""

    def __init__(self, dut, put, p=0, n=1):
        self.dut, self.put, self.p, self.n = dut, put, p, n
        self.frames = []          # (start, end, bytes) seen on the pair
        self.pulses = []          # (start, length) of link pulses
        self.faults = []
        self.leads = 0            # frames with a high bit time before the preamble
        self.end = 0              # end of the last frame sent to the chip

    # To the chip.

    async def halves(self, levels):
        """Send half bits. Only changes cost a simulator event."""
        t, i = now_ps(), 0
        while i < len(levels):
            j = i
            while j < len(levels) and levels[j] == levels[i]:
                j += 1
            self.put(levels[i])
            await Timer(t + j * HALF - now_ps(), 'ps')
            i = j

    async def send_bits(self, stream, idle=True):
        """Manchester: 0 is high then low, 1 is low then high. Then TP_IDL,
        or with idle=False the line just goes quiet."""
        await self.halves([h for b in stream for h in (1 - b, b)] + ([1] * 6 if idle else []))
        self.put(0)
        self.end = now_ps()

    async def send(self, frame, good=True, preamble=7):
        check = fcs(frame)
        if not good:
            check = bytes([check[0] ^ 1]) + check[1:]
        await self.send_bits(bits(b'\x55' * preamble + b'\xd5' + frame + check))

    # From the chip.

    def level(self):
        v = self.dut.uo_out.value       # only the pair: MISO is unknown while the
        return int(v[self.p]) - int(v[self.n])  # host reads memory nobody wrote

    async def run(self):
        last, log = 0, []
        while True:
            await ValueChange(self.dut.uo_out)
            v = self.level()
            if v == last:
                continue
            last = v
            log.append((now_ps(), v))
            if v == 0:
                self.decode(log)
                log = []

    def decode(self, log):
        start, end = log[0][0], log[-1][0]
        if len(log) == 2 and log[0][1] == 1:
            self.pulses.append((start, end - start))
            return
        for t, _ in log[:-1]:
            off = (t - start) % CHIP_HALF
            if min(off, CHIP_HALF - off) > 2000:
                self.faults.append('edge %d ps off the grid' % off)
        # Level of each half bit, then the two halves of each bit.
        levels, k = [], 0
        for i in range((end - start) // CHIP_HALF):
            at = start + i * CHIP_HALF + CHIP_HALF // 2
            while k + 1 < len(log) and log[k + 1][0] <= at:
                k += 1
            levels.append(log[k][1])
        if levels[:3] == [1, 1, -1]:
            self.leads += 1
            levels = levels[2:]
        got = []
        for a, b in zip(levels[::2], levels[1::2]):
            if a == b:
                break
            got.append(int(b == 1))
        tail = levels[2 * len(got):]
        if tail != [1] * len(tail) or not 250_000 <= end - max(
                t for t, v in log[:-1] if v == 1) <= 500_000:
            self.faults.append('bad end of transmission %s' % tail)
        data = bytes(sum(b << i for i, b in enumerate(got[k:k + 8]))
                     for k in range(0, len(got), 8))
        if len(got) % 8 or data[:8] != b'\x55' * 7 + b'\xd5':
            self.faults.append('%d bits, starts %s' % (len(got), data[:8].hex()))
        elif len(data) < 72:
            self.faults.append('a frame of %d octets, under 64' % (len(data) - 8))
        elif fcs(data[8:-4]) != data[-4:]:
            self.faults.append('wrong FCS')
        if self.frames and start - self.frames[-1][1] < 9_300_000:
            self.faults.append('gap of %d ns' % ((start - self.frames[-1][1]) // 1000))
        self.frames.append((start, end, data[8:-4]))
