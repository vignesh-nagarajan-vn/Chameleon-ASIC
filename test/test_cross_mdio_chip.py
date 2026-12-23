"""Cross test of programs/mdio (sealed list #12) by a session that has not
read the programs or their first test. Source: general knowledge of IEEE 802.3
clause 22.2.4.5 and 22.3.4 (frame format, 160 ns high and low, 400 ns period,
10 ns setup and hold, PHY output 0 to 300 ns after MDC rises) and clause 45.
The standard was not opened. Host words from the program's README."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui

from chameleon import host

MDC, MDIO = out(0), bidir(0)
WRITE, READ = 1, 2


def word(st, op, phy, reg, data=0):
    return st << 30 | op << 28 | phy << 23 | reg << 18 | 2 << 16 | data


class Phys:
    """PHYs on the wire: {address: {register: value}}, clause 22 and 45.
    Clause 45 registers are keyed (device, address)."""

    def __init__(self, b, phys, delay):
        self.b, self.phys, self.delay = b, phys, delay
        self.frames, self.driven, self.pointer = [], [], {}
        cocotb.start_soon(self.run())

    async def rise(self):
        await self.b.until(MDC, 0)
        await self.b.until(MDC, 1)
        chip = int(self.b.dut.uio_oe.value) & 1
        return self.b.pin(MDIO), chip

    async def out(self, level):
        await self.b.wait(self.delay)
        self.b.drive(MDIO, level)

    async def run(self):
        while True:
            ones = 0
            while True:
                bit, _ = await self.rise()
                if not bit:
                    break
                ones += 1
            head = 0
            for _ in range(13):
                head = head << 1 | (await self.rise())[0]
            st, op, phy, reg = head >> 12, head >> 10 & 3, head >> 5 & 31, head & 31
            read = op == READ if st else op >= 2
            here = self.phys.get(phy)
            key = reg if st else (reg, self.pointer.get((phy, reg), 0))
            value = here.get(key, 0) if here is not None else None
            got, oe = 0, []
            for k in range(18):
                bit, chip = await self.rise()
                oe.append(chip)
                got = got << 1 | bit
                if read and here is not None:
                    await self.out(None if k == 17 or k and value >> (16 - k) & 1 else 0)
            if read:
                assert not any(oe), 'the station drives MDIO while a PHY answers'
            else:
                assert got >> 16 == 2, 'turnaround of a write'
            data = got & 0xFFFF
            if here is not None:
                if st:
                    if not read:
                        here[reg] = data
                elif op == 0:
                    self.pointer[phy, reg] = data
                elif op == 1:
                    here[key] = data
                elif op == 2:                       # post-read increment
                    self.pointer[phy, reg] = data_next(key[1])
            self.frames.append((ones, st, op, phy, reg, None if read else data))


def data_next(address):
    return address if address == 0xFFFF else address + 1


async def station(dut, phys, delay):
    b = Bench(dut, await reset(dut), od=[MDIO])
    await b.load(0, 'mdio/mdio_sta.cham', 1 / 15, outs=[MDC, MDIO], ins=[None, MDIO],
                 out_right=False, in_right=False, out_base=1, in_base=1, side_base=0)
    model = Phys(b, phys, delay)
    await b.start(0)
    return b, model


@cocotb.test()
async def cross_mdio_station(dut):
    """Random frames of both clauses to three PHYs and to empty addresses, all
    queued, against PHYs that answer at once and after 300 ns."""
    r = rng('mdio station')
    for delay in (0.001, 0.3):
        phys = {0: {}, 31: {}, r.randrange(1, 31): {}}
        for regs in phys.values():
            regs.update({k: r.choice((0, 0xFFFF, 0x8001, r.randrange(1 << 16))) for k in range(32)})
        want22 = {p: dict(v) for p, v in phys.items()}
        want45, pointer = {}, {}
        b, model = await station(dut, phys, delay)
        words, answers, frames = [], [], []
        for _ in range(26):
            phy = r.choice([*phys, r.randrange(32)])
            reg, data, here = r.choice((0, 31, r.randrange(32))), r.randrange(1 << 16), phy in phys
            st, op = r.randrange(2), r.randrange(4)
            if st:
                op = r.choice((READ, WRITE))
                value = want22[phy][reg] if here else None
                if here and op == WRITE:
                    want22[phy][reg] = data
            else:
                at = pointer.get((phy, reg), 0)
                value = want45.get((phy, reg, at), 0) if here else None
                if here and op == 0:
                    pointer[phy, reg] = data
                elif here and op == 1:
                    want45[phy, reg, at] = data
                elif here and op == 2:
                    pointer[phy, reg] = data_next(at)
            read = op == READ if st else op >= 2
            words.append(word(st, op, phy, reg, data))
            frames.append((st, op, phy, reg, None if read else data))
            if read:
                answers.append(value)
        got = []

        async def collect():
            got.extend(await b.get(0, len(answers)))
        task = cocotb.start_soon(collect())
        await b.put(0, words)
        await task
        while len(model.frames) < len(frames) and b.us() < 1600 * len(frames):
            await b.wait(30)
        assert [f[1:] for f in model.frames] == frames
        assert all(f[0] >= 32 for f in model.frames), 'preamble'
        for g, v in zip(got, answers):
            assert g == (0x1FFFF if v is None else v), (hex(g), v)


@cocotb.test()
async def cross_mdio_station_timing(dut):
    """Clause 22.2.2.13 and 22.3.4: MDC at least 160 ns high, 160 ns low and
    400 ns long, MDIO still for 10 ns around each rising edge."""
    r = rng('mdio timing')
    b, _ = await station(dut, {}, 0)
    await b.put(0, [word(1, WRITE, r.randrange(32), r.randrange(32), d)
                    for d in (0x5555, 0xAAAA, 0, 0xFFFF)])
    await b.wait(120)
    clock = b.edges(MDC)
    rises = [t for t, v in clock[1:] if v]
    assert len(rises) >= 256
    assert min(y - x for x, y in zip(rises, rises[1:])) > 0.3995
    widths = [w for _, w in b.pulses(MDC)[1:]]
    assert min(widths) > 0.1599, min(widths)
    for t, _ in b.edges(MDIO)[1:]:
        assert min(abs(t - x) for x in rises) >= 0.010, t


class Station:
    """A station with an MDC that may stop at any time (22.2.2.13 sets no
    maximum)."""

    def __init__(self, b, r, pause=0.0):
        self.b, self.r, self.pause = b, r, pause

    async def bit(self, level):
        b, r = self.b, self.r
        b.drive(ui(0), 0)
        b.drive(MDIO, 0 if level == 0 else None)
        await b.wait(0.2 + r.random() * .1)
        chip = int(b.dut.uio_oe.value) & 1
        value = b.pin(MDIO)
        b.drive(ui(0), 1)
        await b.wait(0.2)
        if r.random() < self.pause:
            await b.wait(r.uniform(5, 60))
        return value, chip

    async def frame(self, op, phy, reg, data=0, preamble=32, st=1):
        for _ in range(preamble):
            await self.bit(1)
        head = st << 12 | op << 10 | phy << 5 | reg
        for k in range(13, -1, -1):
            await self.bit(head >> k & 1)
        tail = 2 << 16 | data
        got = [await self.bit(1 if op >= 2 else tail >> k & 1) for k in range(17, -1, -1)]
        value = 0
        for v, _ in got:
            value = value << 1 | v
        return value, [c for _, c in got]


async def phy(dut, address, regs, pause=0.0):
    b = Bench(dut, await reset(dut), od=[MDIO])
    b.drive(ui(0), 1)
    prog = await b.load(1, 'mdio/mdio_phy.cham', 1 / 15, outs=[None, MDIO], ins=[ui(0), MDIO],
                        out_right=False, in_right=False, out_base=1, in_base=1)
    await b.spi.write(host.X_FILTER_UI, list(host.filter_words({host.in_pin_uio(0): 8})))
    await b.spi.write(prog.labels['want'], [0x40 | address])
    await b.spi.write(prog.labels['regs'], [v << 16 for v in regs])
    await b.start(1)
    return b, Station(b, rng('mdio phy'), pause)


@cocotb.test()
async def cross_mdio_phy_registers(dut):
    """Reads and writes of all registers at random, with an MDC that stops in
    the middle of frames, mixed with frames for neighbour addresses and with
    opcodes and start codes that clause 22 does not have."""
    r = rng('mdio phy registers')
    address = r.randrange(32)
    regs = [r.randrange(1 << 16) for _ in range(32)]
    b, s = await phy(dut, address, regs, pause=0.03)
    for n in range(24):
        reg, data = r.choice((0, 31, r.randrange(32))), r.randrange(1 << 16)
        kind = n % 6
        if kind == 0:
            await s.frame(WRITE, address, reg, data)
            assert await b.get(1, 1) == [reg << 16 | data]
            regs[reg] = data
        elif kind in (1, 2):
            value, oe = await s.frame(READ, address, reg)
            assert value & 0xFFFF == regs[reg], (reg, hex(value), hex(regs[reg]))
            assert not value >> 16 & 1, 'the second turnaround bit is a 0'
            assert not oe[0], 'the first turnaround bit belongs to nobody'
        elif kind == 3:
            value, oe = await s.frame(READ, address ^ 1 << r.randrange(5), reg)
            assert not any(oe), 'answered for another PHY'
        elif kind == 4:
            await s.frame(WRITE, address ^ 1 << r.randrange(5), reg, data)
        else:
            st, op = r.choice(((0, 0), (0, 1), (0, 2), (0, 3), (1, 0), (1, 3)))
            value, oe = await s.frame(op, address, reg, data, st=st)
            assert not any(oe), ('answered', st, op)
    assert await b.rx_level(1) == 0, 'a word for a frame that was not a write to this PHY'
    # Nothing but the writes above changed the registers.
    for reg in range(32):
        value, _ = await s.frame(READ, address, reg)
        assert value & 0xFFFF == regs[reg], reg


@cocotb.test()
async def cross_mdio_phy_output(dut):
    """22.3.4: the PHY moves MDIO 0 to 300 ns after MDC rises, and lets go
    after the last bit."""
    b, s = await phy(dut, 5, [0xA5A5] * 32)
    start = b.us()
    value, _ = await s.frame(READ, 5, 9)
    assert value == 0xA5A5 | 1 << 17
    await b.wait(0.5)
    assert not int(b.dut.uio_oe.value) & 1, 'still drives after the frame'
    rises = [t for t, v in b.edges(ui(0), start)[1:] if v]
    moves = [t for t, _ in b.edges(MDIO, start)[1:] if t > rises[46] + 0.001]
    assert len(moves) >= 12
    for t in moves:
        last = max(x for x in rises if x <= t + 1e-6)
        assert t - last <= 0.300, (t - last)
