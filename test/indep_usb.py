# SPDX-License-Identifier: Apache-2.0
"""USB low-speed on the wire for the independent tests of programs/usb_ls,
from USB 2.0 sections 7.1 and 8.3 to 8.4. Shares nothing with the first
tests, which this session has not read.

A line state is 'J', 'K' or '0' (SE0). Low speed: J is D+ low, D- high."""

from cocotb.triggers import Timer, ValueChange

from indep import now_ps

BIT = 2_000_000 / 3                       # ps at 1.5 Mbit/s
OUT, IN, SOF, SETUP = 0x1, 0x9, 0x5, 0xD
DATA0, DATA1, ACK, NAK, STALL = 0x3, 0xB, 0x2, 0xA, 0xE
NAMES = {OUT: 'token', IN: 'token', SOF: 'token', SETUP: 'token', DATA0: 'data', DATA1: 'data',
         ACK: 'handshake', NAK: 'handshake', STALL: 'handshake'}


def lsb(v, n):
    return [v >> k & 1 for k in range(n)]


def crc(bits, width, poly):
    """8.3.5: all ones at the start, the remainder is inverted and goes out
    highest bit first. Returns the bits in line order."""
    top, reg = 1 << (width - 1), (1 << width) - 1
    for b in bits:
        carry = (reg & top != 0) != b
        reg = (reg << 1 & ((1 << width) - 1)) ^ (poly if carry else 0)
    return [(~reg >> (width - 1 - k)) & 1 for k in range(width)]


def crc5(bits):
    return crc(bits, 5, 0b00101)


def crc16(bits):
    return crc(bits, 16, 0x8005)


def pid_bits(pid):
    return lsb(pid | (~pid & 0xF) << 4, 8)


def token(pid, addr, endp):
    f = lsb(addr, 7) + lsb(endp, 4)
    return pid_bits(pid) + f + crc5(f)


def data(pid, payload):
    f = [b for x in payload for b in lsb(x, 8)]
    return pid_bits(pid) + f + crc16(f)


def states(bits):
    """SYNC, stuffed bits and EOP as line states, one a bit, then J."""
    level, out, ones = 1, [], 0
    for b in [0] * 7 + [1] + list(bits):
        if b == 0:
            level ^= 1
        out.append('J' if level else 'K')
        ones = ones + 1 if b else 0
        if ones == 6:
            level ^= 1
            out.append('J' if level else 'K')
            ones = 0
    return out + ['0', '0', 'J']


def parse(line):
    """Line states from the first K to the J after SE0 -> the packet:
    (pid, payload or token fields). Raises AssertionError on any error."""
    end = line.index('0')
    assert line[end:] == ['0', '0', 'J'], 'EOP is %s' % ''.join(line[end:])
    last, bits, ones = 'J', [], 0
    for s in line[:end]:
        b = int(s == last)
        last = s
        if ones == 6:
            assert b == 0, 'seven ones'
            ones = 0
            continue
        ones = ones + 1 if b else 0
        bits.append(b)
    assert ones < 6, 'no stuff bit before EOP'
    assert bits[:8] == [0] * 7 + [1], 'SYNC is %s' % bits[:8]
    p, body = bits[8:16], bits[16:]
    pid = sum(b << k for k, b in enumerate(p[:4]))
    assert p == pid_bits(pid), 'PID check bits'
    kind = NAMES[pid]
    if kind == 'handshake':
        assert not body
        return pid, None
    if kind == 'token':
        assert len(body) == 16 and crc5(body[:11]) == body[11:], 'CRC5'
        value = sum(b << k for k, b in enumerate(body[:11]))
        return pid, (value & 0x7F, value >> 7)
    assert len(body) >= 16 and len(body) % 8 == 0, '%d bits after the PID' % len(body)
    assert crc16(body[:-16]) == body[-16:], 'CRC16'
    return pid, bytes(sum(b << k for k, b in enumerate(body[i:i + 8]))
                      for i in range(0, len(body) - 16, 8))


class Bus:
    """Watches D+ and D- on two uo_out bits."""

    def __init__(self, dut, dp, dm, bit=BIT):
        self.dut, self.dp, self.dm, self.bit = dut, dp, dm, bit
        self.log = [(now_ps(), self.state())]

    def state(self):
        v = int(self.dut.uo_out.value)
        return {(0, 1): 'J', (1, 0): 'K', (0, 0): '0', (1, 1): '1'}[
            v >> self.dp & 1, v >> self.dm & 1]

    async def run(self):
        while True:
            await ValueChange(self.dut.uo_out)
            s = self.state()
            if s != self.log[-1][1]:
                assert s != '1', 'SE1'
                self.log.append((now_ps(), s))

    def packets(self):
        """[(start, end of EOP, line states)]. Checks that every edge is
        within 25 ns of its place (7.1.13.1: low speed +-25 ns)."""
        out, i = [], 1
        while i < len(self.log):
            t, s = self.log[i]
            assert s == 'K', 'a packet starts with %s' % s
            j = i
            while self.log[j][1] != '0':
                j += 1
            assert self.log[j + 1][1] == 'J', 'SE0 does not end in J'
            line = []
            for k in range(i, j + 1):
                n = (self.log[k + 1][0] - self.log[k][0]) / self.bit
                line += [self.log[k][1]] * round(n)
                off = (self.log[k][0] - t) / self.bit
                assert abs(off - round(off)) * self.bit < 25_000, 'edge %.3f bits' % off
            out.append((t, self.log[j + 1][0], line + ['J']))
            i = j + 2
        return out


# The two lines of a real cable do not change together. Which one is first can
# depend on the direction, so there are four ways.
CROSSINGS = {'D- first': {'K': '0', 'J': '1'}, 'D+ first': {'K': '1', 'J': '0'},
             'SE0 at each': {'K': '0', 'J': '0'}, 'SE1 at each': {'K': '1', 'J': '1'}}


def crossing(last, s, kind):
    """The line state in the middle of a change from J to K or back, else None.
    7.1.4 and TLST in table 7-10: SE0 of up to 210 ns there is no end of packet."""
    return CROSSINGS[kind][s] if last + s in ('JK', 'KJ') else None


def ends_stuffed(bits):
    """True if a stuff bit is the last bit before the EOP."""
    line = states(bits)[:-3]
    return line[-8:-1] == line[-8:-7] * 7 and line[-1] != line[-2]


async def drive(put, line, bit, skew=0, kind='D- first'):
    """Play line states: put(D+, D-). `skew` ps lie between the two lines of a
    change, in the way `kind` says."""
    t, last = now_ps(), 'J'
    for i, s in enumerate(line):
        between = crossing(last, s, kind) if skew else None
        if between:
            put(*(int(between),) * 2)
            await Timer(skew, 'ps')
        put(*{'J': (0, 1), 'K': (1, 0), '0': (0, 0)}[s])
        await Timer(max(1, round(t + (i + 1) * bit) - now_ps()), 'ps')
        last = s
