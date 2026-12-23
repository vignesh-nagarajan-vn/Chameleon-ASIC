"""Cross test of programs/aud (sealed list #36) by a session that has not read
the programs or their first test. Source: the Renesas SH7058 hardware manual
Rev. 3.0, opened as text (sections 20.2.1, 20.3.2 and 27.3.12)."""

import cocotb

from test import reset
from blind_bench import Bench, out, rng, ui

CK, SYNC = out(0), out(1)
DATA = [out(k) for k in range(2, 6)]


def size(address, last):
    """Nibbles that have to be sent: 1, 2, 4 or 8."""
    return next(n for n in (1, 2, 4, 8) if address >> 4 * n == last >> 4 * n)


def cycles(b, start=None):
    """(AUDSYNC, AUDATA) at each rising edge of AUDCK."""
    level, got = None, []
    for t, v in b.trace:
        ck = v >> CK & 1
        if level == 0 and ck and t * b.scale / 1e6 >= (b.begin if start is None else start):
            got.append((v >> SYNC & 1, v >> DATA[0] & 15))
        level = ck
    return got


def addresses(seq):
    """What a debugger gets: (address, nibbles) of the complete transfers."""
    last, out_, command, got = 0, [], None, []
    for sync, nibble in seq + [(1, 3)]:
        if sync:
            if command and len(got) == command:
                value = last >> 4 * command << 4 * command
                value |= sum(n << 4 * k for k, n in enumerate(got))
                out_.append((value, command))
                last = value
            assert not got or len(got) <= command
            command, got = {8: 1, 9: 2, 10: 4, 11: 8}.get(nibble), []
            assert command or nibble == 3, ('idle is 0011', nibble)
        else:
            assert command, 'address without a command'
            got.append(nibble)
    return out_


async def target(dut, tick=1 / 15):
    b = Bench(dut, await reset(dut))
    b.drive(ui(0), 1)
    await b.load(0, 'aud/aud_target.cham', tick, outs=[CK, SYNC, *DATA], ins=[ui(0)], out_base=2)
    await b.start(0)
    await b.wait(3)
    return b


@cocotb.test()
async def cross_aud_sizes(dut):
    """Differences in each single nibble, no difference at all, and
    neighbours like 0x0FFFFFFF and 0x10000000, each sent in the shortest
    form."""
    r = rng('aud sizes')
    b = await target(dut)
    todo, last = [], 0
    for k in range(8):
        last ^= r.randrange(1, 16) << 4 * k
        todo.append(last)
    todo += [last, 0x0FFFFFFF, 0x10000000, 0, 0xFFFFFFFF, 0xFFFFFFF0, 0xFFFF0000, 0xFFFF0000]
    want, last = [], 0
    for a in todo:
        want.append((a, size(a, last)))
        last = a
    for a in todo:
        await b.put(0, [a])
        await b.wait(8)
    assert addresses(cycles(b)) == want


@cocotb.test()
async def cross_aud_branch_during_address(dut):
    """The second branch comes at every distance from the first. Each address
    either gets out whole or not at all, the last one always does, and the
    next one is measured against the last whole one."""
    r = rng('aud during')
    b = await target(dut)
    for gap in range(0, 40, 2):
        start = b.us()
        first, second, third = (r.randrange(1 << 32) for _ in range(3))
        base = 0x12345678 if gap % 4 else 0x9ABCDEF0
        await b.put(0, [base])
        await b.wait(8)
        await b.put(0, [first])
        await b.wait(0.01 + gap * 0.067)
        await b.put(0, [second])
        await b.wait(8)
        await b.put(0, [third])
        await b.wait(8)
        # Decoded from the beginning, because each size depends on the past.
        got = addresses(cycles(b))
        tail = [a for a, _ in got]
        k = len(tail) - 1 - tail[::-1].index(base)
        assert tail[k + 1:] in ([first, second, third], [second, third]), (gap, [hex(a) for a in tail[k:]])
        last = tail[k - 1] if k else 0
        for a, n in got[k:]:
            assert n == size(a, last), (gap, hex(a), n)
            last = a
        assert b.us() > start


async def reset_within_address(dut, low):
    """AUDRST low for `low` us at eight places of an address with 8 nibbles,
    then an address that is short only against 0."""
    r = rng('aud reset')
    b = await target(dut)
    late = []
    for k in range(8):
        await b.put(0, [r.randrange(1 << 28, 1 << 31)])
        await b.wait(8)
        await b.put(0, [r.randrange(1 << 31, 1 << 32)])
        await b.wait(1 + k * 0.27)
        b.drive(ui(0), 0)
        fall = b.us()
        await b.wait(low)
        b.drive(ui(0), 1)
        await b.wait(5)
        late += [t - fall for t, v in b.edges(SYNC) if t > fall]
        start = b.us()
        address = r.choice((0x7, 0x12, 0xFEDC, r.randrange(1 << 32)))
        await b.put(0, [address])
        await b.wait(8)
        assert addresses(cycles(b, start)) == [(address, size(address, 0))], (k, hex(address))
    return max(late, default=0)


@cocotb.test()
async def cross_aud_reset(dut):
    """AUDRST low for 10 clock cycles, the shortest the manual allows (table
    27.17), at any place of an address: the next address is compared with 0."""
    await reset_within_address(dut, 2.7)


@cocotb.test(expect_fail=True)
async def cross_aud_reset_stops_output(dut):
    """FV-22. Section 20.2.1: when AUDRST goes low, the AUD enters the reset
    state. The program sends the rest of the address first."""
    late = await reset_within_address(dut, 5.4)
    assert late < 0.54, 'the address went on for %.2f us' % late


class Sender:
    """A target by the manual, with its own clock."""

    def __init__(self, b, period):
        self.b, self.period, self.last = b, period, 0

    async def cycle(self, sync, nibble):
        b = self.b
        b.drive(ui(4), sync)
        for k in range(4):
            b.drive(ui(k), nibble >> k & 1)
        await b.wait(self.period / 2)
        b.drive(CKIN, 0)
        await b.wait(self.period / 2)
        b.drive(CKIN, 1)

    async def idle(self, n=1):
        for _ in range(n):
            await self.cycle(1, 3)

    async def send(self, address, cut=None):
        n = size(address, self.last)
        await self.cycle(1, {1: 8, 2: 9, 4: 10, 8: 11}[n])
        for k in range(n if cut is None else min(cut, n)):
            await self.cycle(0, address >> 4 * k & 15)
        if cut is None or cut >= n:
            self.last = address


CKIN = 8 + 5                                    # uio[5]: a sixth input


@cocotb.test()
async def cross_aud_receiver(dut):
    """Addresses of every size at 2 MHz with one idle cycle or none in
    between, and cut-off ones at every length."""
    r = rng('aud receiver')
    b = Bench(dut, await reset(dut))
    b.drive(CKIN, 1)
    b.drive(ui(4), 1)
    for k in range(4):
        b.drive(ui(k), (3 >> k) & 1)
    await b.load(1, 'aud/aud_receive.cham', 1 / 15, ins=[ui(k) for k in range(5)] + [CKIN])
    await b.start(1)
    s = Sender(b, 0.5)
    await s.idle(4)
    for k in range(40):
        mask = (1 << 4 * r.choice((1, 2, 4, 8))) - 1
        address = s.last & ~mask | r.randrange(1 << 32) & mask
        n = size(address, s.last)
        if k % 3 == 2:
            await s.send(address, cut=r.randrange(n))
            await s.idle(r.randrange(2))
        else:
            await s.send(address)
            await s.idle(1 + r.randrange(2))
            assert await b.get(1, 1) == [address], (k, hex(address), n)
    await s.idle(4)
    assert await b.rx_level(1) == 0, 'a word for an address that was cut off'
