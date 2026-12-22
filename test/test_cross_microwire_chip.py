"""Second reading of Microwire (sealed list #7), written from the README and
the 93C46 instruction set, without opening the programs or their first test.

Source: general knowledge of the 93C46 (start bit = first 1 on DI after CS
rises, EWEN/EWDS lock, DO shows 0 then D15 to D0) and search extracts of the
Atmel AT93C46 and ST M93C46 datasheets (CS low 250 ns, then DO shows ready or
busy)."""

import cocotb

from test import reset
from blind_bench import Bench, CLOCK_PS, bidir, rng, ui

TICK = 4 * CLOCK_PS / 1e6
SK, SI, CS = ui(0), ui(1), ui(2)
SO = bidir(0)


def bits(value, n):
    return [value >> i & 1 for i in range(n - 1, -1, -1)]


def cmd(op, addr, data=None):
    return [1] + bits(op, 2) + bits(addr, 6) + ([] if data is None else bits(data, 16))


READ, WRITE, ERASE = 2, 1, 3
EWEN, EWDS, ERAL = cmd(0, 0b110000), cmd(0, 0b000000), cmd(0, 0b100000)


class Eeprom:
    async def start(self, dut, cells):
        self.b = b = Bench(dut, await reset(dut))
        for p in (SK, SI, CS):
            b.drive(p, 0)
        prog = await b.load(0, 'microwire/microwire_eeprom.cham', TICK,
                            outs=[None, None, SO], ins=[SK, SI, None, CS],
                            out_right=False, in_right=False, out_base=2, in_base=1)
        self.mem = prog.labels['mem']
        for k in range(0, 64, 16):
            await b.spi.write(self.mem + k, cells[k:k + 16])
        await b.start(0)
        await b.wait(2)
        return self

    async def select(self, sent, clocks=0, low=0.27):
        """One selection at 1 MHz. Returns SO before each rise of SK after
        the first, and after the last one."""
        b, got = self.b, []
        b.drive(CS, 1)
        for bit in list(sent) + [0] * clocks:
            b.drive(SI, bit)
            await b.wait(0.5)
            got.append(b.pin(SO))
            b.drive(SK, 1)
            await b.wait(0.5)
            b.drive(SK, 0)
        await b.wait(0.4)
        got.append(b.pin(SO))
        b.drive(SI, 0)
        b.drive(CS, 0)
        await b.wait(low)
        return got[1:]

    async def read(self, addr, lead=0):
        c = [0] * lead + cmd(READ, addr)
        got = (await self.select(c, 16))[len(c) - 1:]
        assert got[0] == 0, 'no 0 before D15'
        await self.b.wait(1)
        return int(''.join(map(str, got[1:])), 2)

    async def ready(self):
        """CS up again: wait for DO = 1, then down."""
        self.b.drive(CS, 1)
        assert await self.b.until(SO, 1, 200) is not None, 'never ready'
        await self.b.wait(0.5)
        self.b.drive(CS, 0)
        await self.b.wait(1)


@cocotb.test()
async def cross_eeprom_start_and_lock(dut):
    """Zeros before the start bit are ignored. Writes and erases do nothing
    before EWEN and after EWDS. EWEN has don't-care address bits."""
    r = rng('mw1')
    cells = [r.getrandbits(16) for _ in range(64)]
    e = await Eeprom().start(dut, cells)
    assert await e.read(0) == cells[0]
    assert await e.read(63, lead=1) == cells[63]
    assert await e.read(21, lead=5) == cells[21]
    await e.select(cmd(WRITE, 7, 0x1234), low=1)
    await e.select(ERAL, low=1)
    await e.b.wait(40)
    assert await e.read(7) == cells[7]
    await e.select(cmd(0, 0b110101), low=1)
    await e.select(cmd(WRITE, 7, 0x1234))
    await e.ready()
    assert await e.read(7) == 0x1234
    await e.select(EWDS, low=1)
    await e.select(cmd(ERASE, 7), low=1)
    await e.b.wait(5)
    assert await e.read(7) == 0x1234
    assert e.b.fights == 0


@cocotb.test()
async def cross_eeprom_broken_off(dut):
    """CS falls in the opcode, the address, the data in and the data out. The
    next command works and no cell changed. A write in one cell leaves its
    neighbours, and an erase gives 0xFFFF."""
    r = rng('mw2')
    cells = [r.getrandbits(16) for _ in range(64)]
    e = await Eeprom().start(dut, cells)
    await e.select(EWEN, low=1)
    for part in (cmd(WRITE, 9, 0)[:1], cmd(WRITE, 9, 0)[:2], cmd(READ, 9)[:6],
                 cmd(WRITE, 9, 0)[:9], cmd(WRITE, 9, 0)[:24], cmd(ERASE, 9)[:8]):
        await e.select(part, low=1)
        assert await e.read(9) == cells[9], part
    await e.select(cmd(READ, 33), 5, low=1)
    assert await e.read(34) == cells[34]
    await e.select(cmd(WRITE, 33, 0x8001))
    await e.ready()
    await e.select(cmd(ERASE, 34))
    await e.ready()
    cells[33], cells[34] = 0x8001, 0xFFFF
    for a in (32, 33, 34, 35):
        assert await e.read(a) == cells[a], a


@cocotb.test()
async def cross_controller_x8(dut):
    """The controller with a x8 device, whose commands are 10 bits: a write
    and a read queued together, extreme data, DO stuck at 0 on a status check,
    and the next command after that. CS low for 250 ns or more each time."""
    b = Bench(dut, await reset(dut))
    sk, si, cs, so = bidir(0), bidir(1), bidir(3), ui(0)
    b.drive(so, 1)
    await b.load(0, 'microwire/microwire_controller.cham', TICK,
                 outs=[sk, si, None, cs], ins=[None, None, so], out_right=False,
                 in_right=False, out_base=1, in_base=2, side_base=0)
    seen, stuck = [], [False]

    async def device():
        cells, last = {}, 0
        while True:
            await b.until(cs, 1)
            if last:
                assert b.us() - last >= 0.249, 'CS low %.3f us' % (b.us() - last)
            got, out = [], []
            b.drive(so, 0 if stuck[0] else 1)
            old = b.pin(sk)
            while b.pin(cs):
                await b.changed.wait()
                if b.pin(sk) and not old and b.pin(cs):
                    if len(got) < 10 or got[1:3] != [1, 0]:
                        got.append(b.pin(si))
                        if len(got) == 10 and got[1:3] == [1, 0]:
                            v = cells.get(tuple(got[3:]), 0xFF)
                            out = [0] + bits(v, 8)
                    if out:
                        level = out.pop(0)
                        await b.wait(0.4)
                        b.drive(so, level)
                old = b.pin(sk)
            last = b.us()
            seen.append(got)
            if len(got) == 18 and got[1:3] == [0, 1]:
                cells[tuple(got[3:10])] = int(''.join(map(str, got[10:])), 2)
    cocotb.start_soon(device())
    await b.start(0)

    def write(a, d, limit):
        c = [1, 0, 1] + bits(a, 7) + bits(d, 8)
        return [len(c) - 1 << 27 | limit << 16 | 0x80 | 7,
                int(''.join(map(str, c)), 2) << 32 - len(c)]

    def read(a):
        c = [1, 1, 0] + bits(a, 7)
        return [len(c) - 1 << 27 | 1 << 8 | 7, int(''.join(map(str, c)), 2) << 32 - len(c)]
    for a, d in ((0x7F, 0x80), (0, 0x01)):
        got = cocotb.start_soon(b.get(0, 2, 500))
        await b.put(0, write(a, d, 2) + read(a))
        status, value = await got
        assert status & 4 == 0 and value & 0xFF == d and value >> 8 == 0, (status, value)
    stuck[0] = True
    got = cocotb.start_soon(b.get(0, 1, 500))
    await b.put(0, write(3, 0x55, 1))
    assert (await got)[0] & 4
    stuck[0] = False
    got = cocotb.start_soon(b.get(0, 1, 500))
    await b.put(0, read(3))
    assert (await got)[0] == 0x55
