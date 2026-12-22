"""The host register map through the chip pins (docs/host-interface.md
section 3, docs/architecture.md 3.1, isa.md R8, R14, R15, R18, R22).

Each test drives one group of registers on all four engines: config
readback, FIFO levels and drops, program memory writes while all engines
run, IRQ and RX overflow with the mask and the HOST_IRQ pin, CYCLES, and
stop and resume."""

import random

import cocotb
from cocotb.triggers import ClockCycles

from test import reset
from chameleon import asm, host

IRQ_PIN = 6
SPIN = '.program spin\nloop:\n    jmp loop\n'


async def load(spi, source, base):
    prog = asm.assemble_one(source, base=base)
    await spi.write(prog.base, prog.words)
    return prog


async def read1(spi, addr):
    return (await spi.read(addr))[0]


def irq_pin(dut):
    return int(dut.uo_out.value) >> IRQ_PIN & 1


@cocotb.test()
async def chip_host_config_readback(dut):
    """CFG0 to CFG3 of every engine read back as written; DEBUG0 of a
    stopped engine reads its ENTRY after start and stop."""
    spi = await reset(dut)
    rng = random.Random(3)
    words = {}
    for e in range(4):
        cfg = {'entry': rng.randrange(1024), 'wrap_bottom': rng.randrange(1024),
               'wrap_top': rng.randrange(1024), 'side_count': rng.randrange(4)}
        words[e] = host.cfg_words(
            cfg, rng.randrange(0x100, 1 << 24), out_right=rng.random() < 0.5,
            in_right=rng.random() < 0.5, autopull=rng.random() < 0.5,
            autopush=rng.random() < 0.5, pull_bits=rng.choice((8, 16, 32)),
            push_bits=rng.choice((8, 16, 32)), side_base=rng.randrange(8),
            out_base=rng.randrange(8), in_base=rng.randrange(8))
        await spi.write(host.engine_addr(e, host.CFG0), words[e])
    for e in range(4):
        assert await spi.read(host.engine_addr(e, host.CFG0), 4) == words[e], f'engine {e}'

    prog = await load(spi, SPIN, 0x300)
    await spi.write(host.engine_addr(1, host.CFG0), host.cfg_words(prog.config(), 0x100))
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START | host.CTRL_STOP])
    await ClockCycles(dut.clk, 8)
    # Start wins over stop in the same pulse (R15): the engine runs.
    assert (await read1(spi, host.engine_addr(1, host.DEBUG0 + 5))) & 7 == 1, 'RUNNING'
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_STOP])
    await ClockCycles(dut.clk, 8)
    status = await read1(spi, host.engine_addr(1, host.DEBUG0 + 5))
    assert status & 7 == 0, f'STOPPED, STATUS {status:#x}'
    assert await read1(spi, host.engine_addr(1, host.DEBUG0)) == prog.base, 'PC on the loop'


@cocotb.test()
async def chip_host_fifos(dut):
    """TX FIFO of a stopped engine: levels, full, a dropped push sets
    TX_DROP; HOST_STATUS clears on any write; FIFO clear empties it. An
    empty RX FIFO reads 0 and reports empty."""
    spi = await reset(dut)
    for e in range(4):
        st = host.engine_addr(e, host.FIFO_STATUS)
        assert await read1(spi, st) == 0x20, f'engine {e}: empty after reset'
        await spi.write(host.engine_addr(e, host.TX_FIFO), [0x11 + e])
        assert await read1(spi, st) == 0x21
        await spi.write(host.engine_addr(e, host.TX_FIFO), [0x22 + e])
        assert await read1(spi, st) == 0x32, 'TX level 2 and full'
        assert await read1(spi, host.global_addr(host.G_HOST_STATUS)) == 0
        await spi.write(host.engine_addr(e, host.TX_FIFO), [0x33])
        assert await read1(spi, st) == 0x32
        assert await read1(spi, host.global_addr(host.G_HOST_STATUS)) == host.HOST_STATUS_TX_DROP
        await spi.write(host.global_addr(host.G_HOST_STATUS), [0])
        assert await read1(spi, host.global_addr(host.G_HOST_STATUS)) == 0
        assert await read1(spi, host.engine_addr(e, host.RX_FIFO)) == 0
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_FIFO_CLEAR])
        assert await read1(spi, st) == 0x20, f'engine {e}: FIFO clear'


@cocotb.test()
async def chip_host_pm_busy(dut):
    """With all four engines running, a program memory write is dropped and
    sets PM_BUSY, and a read returns 0. With one engine stopped, both work."""
    spi = await reset(dut)
    prog = await load(spi, SPIN, 0x300)
    await spi.write(0x3F0, [0xCAFE_F00D])
    for e in range(4):
        await spi.write(host.engine_addr(e, host.CFG0), host.cfg_words(prog.config(), 0x100))
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 8)
    await spi.write(0x3F0, [0x1234_5678])
    assert await read1(spi, host.global_addr(host.G_HOST_STATUS)) == host.HOST_STATUS_PM_BUSY
    assert await read1(spi, 0x3F0) == 0, 'read while all engines run'
    await spi.write(host.global_addr(host.G_HOST_STATUS), [1])
    await spi.write(host.engine_addr(3, host.CONTROL), [host.CTRL_STOP])
    await ClockCycles(dut.clk, 8)
    assert await read1(spi, 0x3F0) == 0xCAFE_F00D, 'the dropped write changed nothing'
    await spi.write(0x3F0, [0x1234_5678])
    assert await read1(spi, 0x3F0) == 0x1234_5678
    assert await read1(spi, host.global_addr(host.G_HOST_STATUS)) == 0


@cocotb.test()
async def chip_host_irq_and_overflow(dut):
    """Every engine raises IRQ with its own code and overflows its RX FIFO.
    HOST_IRQ follows IRQ_STATUS & IRQ_MASK; sticky clear and start clear
    both bits (R22)."""
    spi = await reset(dut)
    for e in range(4):
        src = (f'.program e{e}\n'
               + ''.join(f'    set x, {0x10 * (e + 1) + k}\n    in x, 32\n    push noblock\n'
                         for k in range(3))
               + f'    evt irq {5 + e}\n    halt\n')
        prog = await load(spi, src, 0x100 + 0x20 * e)
        await spi.write(host.engine_addr(e, host.CFG0), host.cfg_words(prog.config(), 0x100))
    for e in range(4):
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 64)
    assert await read1(spi, host.global_addr(host.G_IRQ_STATUS)) == 0xF0F
    assert irq_pin(dut) == 0, 'mask 0'
    for mask in (1, 2, 4, 8, 0xA, 0):
        await spi.write(host.global_addr(host.G_IRQ_MASK), [mask])
        await ClockCycles(dut.clk, 2)
        assert irq_pin(dut) == int(mask != 0), f'mask {mask:#x}'
        assert await read1(spi, host.global_addr(host.G_IRQ_MASK)) == mask
    for e in range(4):
        dbg = await spi.read(host.engine_addr(e, host.DEBUG0 + 5), 3)
        assert dbg[0] >> 26 & 3 == 3, f'engine {e}: RX_OVERFLOW and IRQ in STATUS'
        assert dbg[2] >> 8 & 0xFF == 5 + e, f'engine {e}: IRQ_CODE'
        assert await spi.read(host.engine_addr(e, host.RX_FIFO), 1) == [0x10 * (e + 1)]
        assert await spi.read(host.engine_addr(e, host.RX_FIFO), 1) == [0x10 * (e + 1) + 1]
        assert await read1(spi, host.engine_addr(e, host.FIFO_STATUS)) == 0x20, 'third word dropped'
    await spi.write(host.global_addr(host.G_IRQ_MASK), [0xF])
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_STICKY_CLEAR])
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_STICKY_CLEAR])
    assert await read1(spi, host.global_addr(host.G_IRQ_STATUS)) == 0xA0A
    assert irq_pin(dut) == 1
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_STOP])
    await spi.write(host.engine_addr(3, host.CONTROL), [host.CTRL_STOP])
    halt = await load(spi, '.program h\n    halt\n', 0x200)
    for e in (1, 3):
        await spi.write(host.engine_addr(e, host.CFG0), host.cfg_words(halt.config(), 0x100))
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 8)
    assert await read1(spi, host.global_addr(host.G_IRQ_STATUS)) == 0, 'start clears (R22)'
    assert irq_pin(dut) == 0


@cocotb.test()
async def chip_host_cycles(dut):
    """CYCLES counts clocks (R8): two reads further apart by N clocks differ
    by N more."""
    spi = await reset(dut)
    deltas = []
    for gap in (0, 37, 1000):
        a = await read1(spi, host.global_addr(host.G_CYCLES))
        await ClockCycles(dut.clk, gap)
        b = await read1(spi, host.global_addr(host.G_CYCLES))
        assert b > a
        deltas.append(b - a)
    assert deltas[1] - deltas[0] == 37 and deltas[2] - deltas[0] == 1000, deltas


@cocotb.test()
async def chip_host_stop_resume(dut):
    """Stop keeps all state: X holds while stopped. Resume continues from
    there; start reloads PC = ENTRY."""
    spi = await reset(dut)
    prog = await load(spi, '.program count\n    set x, 0\nloop:\n    jmp x--, loop\n    jmp loop\n',
                      0x300)
    await spi.write(host.engine_addr(2, host.CFG0), host.cfg_words(prog.config(), 0x100))
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 400)
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_STOP])
    x1 = await read1(spi, host.engine_addr(2, host.DEBUG0 + 1))
    await ClockCycles(dut.clk, 400)
    x2 = await read1(spi, host.engine_addr(2, host.DEBUG0 + 1))
    assert x1 == x2 and x1 != 0, (x1, x2)
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_RESUME])
    await ClockCycles(dut.clk, 400)
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_STOP])
    x3 = await read1(spi, host.engine_addr(2, host.DEBUG0 + 1))
    assert x3 != x2 and (x2 - x3) & 0xFFFF < 0x8000, (x2, x3)
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_START])
    await spi.write(host.engine_addr(2, host.CONTROL), [host.CTRL_STOP])
    pc = await read1(spi, host.engine_addr(2, host.DEBUG0))
    assert prog.base <= pc <= prog.base + 3


@cocotb.test()
async def chip_host_frames_that_do_nothing(dut):
    """Section 2: the rest of a frame with an unknown command is ignored, a
    partial word is dropped wherever CS_N rises, and the frame after it
    works. Unmapped addresses read 0 and ignore writes."""
    spi = await reset(dut)
    await spi.write(0x100, [0x1111_1111, 0x2222_2222])
    for cmd in (0x00, 0x03, 0x04, 0x05, 0x09, 0x11, 0x21, 0x41, 0x81, 0x82, 0xFF):
        got = await spi.xfer([cmd, 0x01, 0x00, 0xDE, 0xAD, 0xBE, 0xEF, 0xDE, 0xAD, 0xBE, 0xEF])
        assert not any(got), f'command {cmd:#x} answers {got}'
        assert await spi.read(0x100, 2) == [0x1111_1111, 0x2222_2222], f'command {cmd:#x}'
    for size in range(7):               # bytes of a write frame of 7
        await spi.xfer(host.write_frame(0x100, [0xDEAD_BEEF])[:size])
        assert await spi.read(0x100, 2) == [0x1111_1111, 0x2222_2222], f'{size} bytes'
    await spi.xfer(host.write_frame(0x100, [0x3333_3333, 0xDEAD_BEEF])[:10])
    assert await spi.read(0x100, 2) == [0x3333_3333, 0x2222_2222], 'one word and a part'
    for addr in (0x0400, 0x0500, 0x0FFF, 0x1300, 0x1410, 0x1500, 0x2100, 0x4100,
                 0x8100, 0xFFFF):
        await spi.write(addr, [0xDEAD_BEEF])
        assert await read1(spi, addr) == 0, f'unmapped {addr:#x}'
    assert await spi.read(0x100, 2) == [0x3333_3333, 0x2222_2222]


@cocotb.test()
async def chip_host_registers_keep_their_values(dut):
    """IRQ_MASK and the sticky HOST_STATUS change only on a write to their own
    address: not on a read, and not on a write next to them, to the same
    offset of another block, or to memory."""
    spi = await reset(dut)
    mask, status = host.global_addr(host.G_IRQ_MASK), host.global_addr(host.G_HOST_STATUS)
    await spi.write(mask, [0x5])
    await spi.write(host.engine_addr(0, host.TX_FIFO), [1, 2, 3])
    for _ in range(2):
        assert await read1(spi, status) == host.HOST_STATUS_TX_DROP
    others = [host.global_addr(k) for k in range(8) if host.global_addr(k) not in (mask, status)]
    others += [block | k for k in (4, 7) for block in
               (0x000, 0x3F0, 0x1000, 0x1080, 0x1110, 0x1200, 0x1280, 0x1300, 0x1410, 0x1500,
                0x0400, 0x2400, 0x5400, 0x9400)]
    for addr in others:
        await spi.write(addr, [0xFFFF_FA5A])
        assert await read1(spi, mask) == 0x5, f'IRQ_MASK after a write to {addr:#x}'
        assert await read1(spi, status) == host.HOST_STATUS_TX_DROP, \
            f'HOST_STATUS after a write to {addr:#x}'
        await read1(spi, addr)
    assert await read1(spi, mask) == 0x5
    # The frozen chip answers HOST_STATUS at the reserved offsets 8 to 15 (B-03).
    for k in (8, 15):
        await spi.write(host.global_addr(k), [0])
        assert await read1(spi, host.global_addr(k)) == host.HOST_STATUS_TX_DROP
    await spi.write(status, [0])
    assert await read1(spi, status) == 0 and await read1(spi, mask) == 0x5


# Readable crossbar registers and their fields (host-interface.md 3.4).
XBAR_FIELDS = {**{k: 0x2003F for k in range(6)}, **{8 + k: 0x33F3F for k in range(8)},
               **{0x10 + k: 0xFFFF_FFFF for k in range(4)}, 0x14: 0xFFFF, 0x18: 0x7FFF,
               0x19: 0xFF_FFFF}


@cocotb.test()
async def chip_host_no_register_disturbs_another(dut):
    """Random writes over the whole map, a few at a time. After each round
    every readable register must hold what was last written to it, and every
    unused bit and address of the crossbar window must read 0."""
    spi = await reset(dut)
    rng = random.Random(11)
    shadow = {}
    for k in range(6):
        shadow[host.XBAR + k] = k
    for k in range(8):
        shadow[host.XBAR + 8 + k] = 0x0101 * (8 + k)
    for k in range(4):
        shadow[host.XBAR + 0x10 + k] = 0x7654_3210
    shadow[host.X_LANE_IN] = 0xFFFF
    shadow[host.global_addr(host.G_IRQ_MASK)] = 0
    configs = [host.engine_addr(e, host.CFG0) for e in range(4)]
    for base in configs:
        for k, w in enumerate(await spi.read(base, 4)):
            shadow[base + k] = w

    async def check(why):
        for base, n in [(host.XBAR, 0x20), (host.global_addr(host.G_IRQ_MASK), 1)] + \
                [(c, 4) for c in configs]:
            for k, got in enumerate(await spi.read(base, n)):
                want = shadow.get(base + k, 0)
                assert got == want, f'{base + k:#x} reads {got:#x}, not {want:#x}, {why}'

    await check('after reset')
    for turn in range(12):
        done = []
        for _ in range(6):
            kind = rng.choice(('xbar', 'xbar', 'xbar', 'config', 'mask', 'lane', 'memory'))
            word = rng.getrandbits(32)
            if kind == 'xbar':
                k = rng.choice(list(XBAR_FIELDS))
                addr, words = host.XBAR + k, [word]
                shadow[addr] = word & XBAR_FIELDS[k]
            elif kind == 'config':
                addr = rng.choice(configs)
                words = host.cfg_words(
                    {'entry': word & 1023, 'wrap_bottom': word >> 10 & 1023,
                     'wrap_top': word >> 20 & 1023, 'side_count': word >> 30},
                    rng.randrange(0x100, 1 << 24), side_base=rng.randrange(8),
                    out_base=rng.randrange(8), in_base=rng.randrange(8))
                shadow.update({addr + k: w for k, w in enumerate(words)})
            elif kind == 'mask':
                addr, words = host.global_addr(host.G_IRQ_MASK), [word]
                shadow[addr] = word & 0xF
            elif kind == 'lane':
                addr, words = host.lane_addr(rng.randrange(2), rng.choice((0, 1, 4, 6, 8))), [word]
            else:
                addr, words = rng.randrange(1024), [word]
            await spi.write(addr, words)
            done.append(hex(addr))
        await check(f'after writes to {", ".join(done)}')


@cocotb.test()
async def chip_host_only_control_controls(dut):
    """Data that would start, stop or clear an engine if it were written to
    CONTROL does nothing at any other offset of the engine's block, nor at
    CONTROL's offset in another block, and a read of CONTROL does nothing.
    Each engine has a word in its TX FIFO and a sticky IRQ to lose."""
    spi = await reset(dut)
    prog = await load(spi, '.program raise\n    evt irq 5\nloop:\n    jmp loop\n', 0x300)
    cfg = host.cfg_words(prog.config(), 0x100)

    async def state(e):
        return ((await read1(spi, host.engine_addr(e, host.DEBUG0 + 5))) & 7,
                (await read1(spi, host.engine_addr(e, host.FIFO_STATUS))) & 3,
                (await read1(spi, host.global_addr(host.G_IRQ_STATUS))) >> e & 1)

    for e in range(4):
        rest = [k for k in range(0x40) if k not in (host.CONTROL, host.TX_FIFO)
                and (k % 4 == e or k & 7 == 0 or k < 4)]
        control = host.engine_addr(e, host.CONTROL)
        others = [block + (control & 0xFF) for block in (0x000, 0x1100, 0x1200, 0x1400, 0x3000)]
        await spi.write(host.engine_addr(e, host.CFG0), cfg)
        await spi.write(control, [host.CTRL_START])
        await spi.write(control, [host.CTRL_STOP])
        await spi.write(host.engine_addr(e, host.TX_FIFO),
                        [host.CTRL_START | host.CTRL_STICKY_CLEAR])
        assert await state(e) == (0, 1, 1), f'engine {e}: stopped, one word, IRQ'
        for k in rest:
            await spi.write(host.engine_addr(e, k), [host.CTRL_START | host.CTRL_STICKY_CLEAR])
        for addr in others:
            await spi.write(addr, [host.CTRL_START | host.CTRL_STICKY_CLEAR])
            assert await read1(spi, control) == 0
        assert await state(e) == (0, 1, 1), f'engine {e} was started, or cleared'
        await spi.write(host.engine_addr(e, host.CFG0), cfg)
        await spi.write(control, [host.CTRL_START])
        assert await state(e) == (1, 1, 1), f'engine {e} did not start'
        for k in rest:
            if k > 3:                   # no new configuration while it runs
                await spi.write(host.engine_addr(e, k), [
                    host.CTRL_STOP | host.CTRL_FIFO_CLEAR | host.CTRL_STICKY_CLEAR])
        for addr in others:
            await spi.write(addr, [
                host.CTRL_STOP | host.CTRL_FIFO_CLEAR | host.CTRL_STICKY_CLEAR])
            assert await read1(spi, control) == 0
        assert await state(e) == (1, 1, 1), f'engine {e} was stopped, or cleared'
