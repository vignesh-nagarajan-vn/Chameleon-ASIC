"""Every row of the small tables in the specs, through the Tiny Tapeout pins.

The protocol tests use a few rows of each table. These tests walk the rows
that line coverage showed no chip test had reached (docs/coverage/): the
jump conditions and their indexes, the pin bases, the MOV sources, the
PULL_BITS and PUSH_BITS codes, the lane input selects, the unused filter
codes, the forced line states, the stuffing kinds, both CRC presets and a
full 32-bit CRC.

Expected values come from docs/isa.md, docs/architecture.md and
docs/host-interface.md, and for the CRC from Python's zlib."""

import random
import zlib

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset
from chameleon import asm, host

RESULTS = 0x3C0               # result words, read back over SPI
HALTED = 2
# Lane status after reset (architecture.md 4.3): TX_IDLE, TX_READY, RX_IDLE
# (IDLE_BITS is 0) and CRC_OK (the CRC and the residue are both 0).
LANE_RESET_STATUS = 0xA3


async def read1(spi, addr):
    return (await spi.read(addr))[0]


async def start(spi, engine, prog, **kw):
    await spi.write(host.engine_addr(engine, host.CFG0),
                    host.cfg_words(prog.config(), 0x100, **kw))
    await spi.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])


async def halted(spi, engine):
    state = await read1(spi, host.engine_addr(engine, host.DEBUG0 + 5)) & 7
    assert state == HALTED, f'engine {engine} state {state}, not HALTED'


# ------------------------------------------------------- jump conditions

def condition_source(checks):
    """One result bit per (setup lines, condition, expected): 1 if the jump
    was taken. 32 results per word. '@' in a setup line is the next line."""
    src, n = ['.program conds'], 0
    for k, (setup, cond, _) in enumerate(checks):
        for line in setup:
            src.append('    ' + line.replace('@', f'n{n}'))
            if '@' in line:
                src.append(f'n{n}:')
                n += 1
        src += [f'    jmp {cond}, t{k}', '    in null, 1', f'    jmp d{k}',
                f't{k}: set x, 1', '    in x, 1', f'd{k}:']
        if k % 32 == 31:
            src.append(f'    st isr, [{RESULTS + k // 32}]')
    left = -len(checks) % 32
    if left:
        src += [f'    in null, {left}', f'    st isr, [{RESULTS + len(checks) // 32}]']
    return '\n'.join(src + ['    halt', ''])


def both(name, setup, value, idx=''):
    """The condition and its negation after the same setup."""
    return [(setup, f'{name}{idx}', value), (setup, f'!{name}{idx}', 1 - value)]


def register_checks():
    out = [([], 'always', 1)]
    for r, other in (('x', 'y'), ('y', 'x')):
        for v in (0, 1, 0x8000):
            out.append(([f'set {r}, {v}'], f'!{r}', int(v == 0)))
            out.append(([f'set {r}, {v}'], f'{r}--', int(v != 0)))
        # The decrement happens whether or not the jump is taken: 0 goes to
        # 0xFFFF, 1 to 0.
        out.append(([f'set {r}, 0', f'jmp {r}--, @', f'set {other}, 0xFFFF'], 'x!=y', 0))
        out.append(([f'set {r}, 1', f'jmp {r}--, @'], f'!{r}', 1))
    for a, b in ((3, 3), (3, 4), (0x100, 0), (0, 0x8000)):
        out.append(([f'set x, {a}', f'set y, {b}'], 'x!=y', int(a != b)))
    out += both('osre', ['mov osr, null'], 0)                   # 32 bits left
    out += both('osre', ['mov osr, null', 'out null, 32'], 1)
    out += both('z', ['set x, 1', 'sub x, 1'], 1)
    out += both('z', ['set x, 1', 'add x, 1'], 0)
    out += both('c', ['set x, 0xFFFF', 'add x, 1'], 1)
    out += both('c', ['set x, 0xFFFE', 'add x, 1'], 0)
    clear = ['evt clr 0xFF', 'mov tmo, null']
    out += both('t', clear + ['wait 1 flag 0 timeout'], 1)
    out += both('t', clear + ['wait 0 flag 0 timeout'], 0)
    out.append(([], 'txe', 0))                    # the host queued one word
    out.append((['pull block'], 'txe', 1))
    return out


def index_checks(pads):
    out = []
    for i in range(8):
        out += both('pin ', [], pads >> i & 1, i)
    for flags in (0x2D, 0xD2):
        setup = ['evt clr 0xFF', f'evt sig {flags}']
        for i in range(8):
            out += both('flag ', setup if i == 0 else [], flags >> i & 1, i)
    return out


def lane_checks():
    """Lane 0 as reset leaves it; lane 1 set up so that every status bit is
    the opposite of a bit seen elsewhere."""
    out = []
    for i in range(8):
        out += both('lane ', ['lane sel 0'] if i == 0 else [], LANE_RESET_STATUS >> i & 1, i)
    # Lane 1: 32 bits queued and TX off (not idle, not ready), diff with both
    # lines low (SE0), sync off so SYNC is set at once, a constant line that
    # breaks the stuffing rule and fills the buffer. RX_IDLE needs 255 bit
    # periods and CRC_OK a CRC of 0x80000000: both stay 0.
    setup = ['lane sel 1', 'lane mode 0x92', 'mov osr, null', 'out lane, 32',
             'lane rx arm', 'nop [31]', 'nop [31]']
    for i in range(8):
        pair = both('lane ', [], 0x5C >> i & 1, i)
        # Once: a second `out lane, 32` would wait for room.
        out += [(setup, *pair[0][1:]), pair[1]] if i == 0 else pair
    return out


@cocotb.test()
async def chip_every_condition(dut):
    """Every jump condition of isa.md 4.1 both taken and not taken, with
    every pin, flag and lane status index."""
    spi = await reset(dut)
    for off, value in ((host.L_DIV, 4 * 256), (host.L_CRC_RESIDUE, 0x8000_0000),
                       (host.L_CTRL, host.lane_ctrl(16, stuff_n=3, stuff_kind=2, idle_bits=255))):
        await spi.write(host.lane_addr(1, off), [value])
    # Reset map: engine inputs 4 to 0 are ui_in[4:0], 7 to 5 are uio[2:0].
    # The status bits depend on the lane, so those checks run once.
    runs = [(0xA6, register_checks()), (0x59, index_checks(0x59)),
            (0xA6, index_checks(0xA6) + lane_checks())]
    for pads, checks in runs:
        for k in range(5):
            spi._pin(k, pads >> k & 1)
        dut.uio_in.value = pads >> 5
        prog = asm.assemble_one(condition_source(checks))
        assert len(prog.words) < RESULTS
        await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_STOP | host.CTRL_FIFO_CLEAR])
        await spi.write(0, prog.words)
        await spi.write(host.engine_addr(0, host.TX_FIFO), [0])
        await start(spi, 0, prog)
        await ClockCycles(dut.clk, 8 * len(prog.words) + 400)
        await halted(spi, 0)
        got = await spi.read(RESULTS, (len(checks) + 31) // 32)
        for k, (setup, cond, want) in enumerate(checks):
            assert got[k // 32] >> (k % 32) & 1 == want, \
                f'jmp {cond} after {setup}: expected {want}'


@cocotb.test()
async def chip_rx_full_condition(dut):
    """`jmp rxf` is taken only with two words in the RX FIFO."""
    spi = await reset(dut)
    prog = asm.assemble_one("""
.program rxf
    set y, 0
again:
    jmp rxf, full
    push noblock
    add y, 1
    jmp again
full:
    st y, [0x3C0]
    halt
""")
    await spi.write(0, prog.words)
    await start(spi, 0, prog)
    await ClockCycles(dut.clk, 100)
    await halted(spi, 0)
    assert await read1(spi, RESULTS) == 2
    assert await read1(spi, host.global_addr(host.G_IRQ_STATUS)) == 0, 'no overflow'


# ---------------------------------------------- pin bases and side-set

@cocotb.test()
async def chip_every_pin_base(dut):
    """All 8 values of OUT_BASE, SIDE_BASE and IN_BASE with side-set counts
    0 to 3. Pin numbers wrap modulo 8 (isa.md 1), side-set wins over OUT on
    the same pin (R3) and side bits above SIDE_COUNT are ignored."""
    spi = await reset(dut)
    prog = asm.assemble_one("""
.program bases
.side_set 3
    pull block
    mov pins, osr             ; bits 7:0: all 8 pin values
    out null, 8
    mov pindirs, osr          ; bits 15:8: all 8 output enables
    out null, 8
    out pins, 5 side 5        ; bits 20:16
    out pindirs, 6            ; bits 26:21
    in pins, 32
    push block
    halt
""")
    await spi.write(0, prog.words)
    # Engine 0 pin n on uio[n], with its own output enable.
    await spi.write(host.xbar_bidir_addr(0),
                    [host.route(host.src_engine(0, n), oe_src=n) for n in range(8)])
    rng = random.Random(21)
    for base in range(8):
        side_base, in_base, count = (3 * base + 1) % 8, (5 * base + 2) % 8, base % 4
        pads = rng.getrandbits(8)
        for k in range(5):
            spi._pin(k, pads >> k & 1)
        dut.uio_in.value = pads >> 5
        for flip in (0, 0x07FF_FFFF):
            word = (0x02C5_3A96 * (base + 3) & 0x07FF_FFFF) ^ flip
            cfg = host.cfg_words({**prog.config(), 'side_count': count}, 0x100, in_right=False,
                                 side_base=side_base, out_base=base, in_base=in_base)
            await spi.write(host.engine_addr(0, host.CFG0), cfg)
            await spi.write(host.engine_addr(0, host.TX_FIFO), [word])
            await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
            await ClockCycles(dut.clk, 80)
            pins, oe = word & 0xFF, word >> 8 & 0xFF

            def put(old, k, v):
                return old & ~(1 << k % 8) | v << k % 8
            for i in range(5):
                pins = put(pins, base + i, word >> 16 + i & 1)
            for i in range(count):
                pins = put(pins, side_base + i, 5 >> i & 1)
            for i in range(6):
                oe = put(oe, base + i, word >> 21 + i & 1)
            want_in = (pads >> in_base | pads << 8 - in_base) & 0xFF
            at = f'OUT_BASE {base} SIDE_BASE {side_base} count {count} IN_BASE {in_base}'
            assert int(dut.uio_oe.value) == oe, at
            assert int(dut.uio_out.value) & oe == pins & oe, at
            # The value of a pin that is not driven: read it back undriven.
            await spi.write(host.xbar_bidir_addr(0),
                            [host.route(n, oe_src=host.SRC_CONST1) for n in range(8)])
            assert int(dut.uio_out.value) == pins, at
            await spi.write(host.xbar_bidir_addr(0),
                            [host.route(n, oe_src=n) for n in range(8)])
            assert await read1(spi, host.engine_addr(0, host.RX_FIFO)) == want_in, at


# ------------------------------------------------------------ MOV sources

def reverse(v, w):
    return sum((v >> k & 1) << (w - 1 - k) for k in range(w))


@cocotb.test()
async def chip_every_mov_source(dut):
    """Every MOV source with every operation into a 32-bit register (ISR)
    and a 16-bit one (X). The operation acts after the source is fitted to
    the destination width (R13). DIV is 1, so CYCLES advances by a known
    count between two reads (R8)."""
    spi = await reset(dut)
    x, y, isr, osr = 0x8421, 0x1EE7, 0xC3A5_9601, 0x0F1E_2D3C
    pads, flags = 0x53, 0x5A
    for k in range(5):
        spi._pin(k, pads >> k & 1)
    dut.uio_in.value = pads >> 5
    await spi.write(host.global_addr(host.G_FLAGS_SET), [flags])
    sources = ['pins', 'x', 'y', 'null', 'isr', 'osr', 'status', 'lane', 'cycles']
    # STATUS: Z and C from the CMP below, TX FIFO empty, the event flags.
    status = 1 << 0 | 1 << 1 | 1 << 4 | flags << 8
    values = dict(pins=pads, x=x, y=y, null=0, isr=isr, osr=osr, status=status,
                  lane=LANE_RESET_STATUS)
    src = ['.program movs', '    set x, 1', '    cmp x, 1']
    cases = [(s, op, w) for s in sources for w in (32, 16) for op in ('', '~', '::')]
    table, results = 0x3B0, 0x340
    for k, (s, op, w) in enumerate(cases):
        dst = 'isr' if w == 32 else 'x'
        src += [f'    ld xy, [{table}]', f'    ld isr, [{table + 1}]',
                f'    ld osr, [{table + 2}]', f'    mov {dst}, {op}{s}',
                f'    st {dst}, [{results + k}]']
    prog = asm.assemble_one('\n'.join(src + ['    halt', '']))
    assert len(prog.words) < results
    await spi.write(0, prog.words)
    await spi.write(table, [y << 16 | x, isr, osr])
    await start(spi, 0, prog)
    await ClockCycles(dut.clk, 9 * 4 * len(cases) + 200)
    await halted(spi, 0)
    got = await spi.read(results, len(cases))
    # Four 2-tick memory instructions and one MOV between two MOVs: 9 ticks.
    first = got[sources.index('cycles') * 6]
    for k, (s, op, w) in enumerate(cases):
        if s == 'cycles':
            v = first + 9 * 4 * (k - sources.index('cycles') * 6)
        else:
            v = values[s]
        v &= (1 << w) - 1
        want = {'': v, '~': v ^ (1 << w) - 1, '::': reverse(v, w)}[op]
        assert got[k] == want, f'mov {op}{s} to {w} bits: {got[k]:#x}, expected {want:#x}'
    assert first != 0


# ----------------------------------------------- PULL_BITS and PUSH_BITS

@cocotb.test()
async def chip_every_pull_and_push_width(dut):
    """The four codes of PULL_BITS and PUSH_BITS (architecture.md 3.1: 0 is
    32, 1 is 8, 2 is 16, 3 is 32): what PULL loads, how many bits OUT can
    take, and when AUTOPUSH fires."""
    spi = await reset(dut)
    pull = asm.assemble_one(f"""
.program pulls
    pull block
    st osr, [{RESULTS}]
    set y, 0
count:
    jmp osre, done
    out null, 1
    add y, 1
    jmp count
done:
    st y, [{RESULTS + 1}]
    halt
""")
    await spi.write(0, pull.words)
    word = 0x9ABC_DE5F
    for code, bits in enumerate((32, 8, 16, 32)):
        for right in (True, False):
            cfg = host.cfg_words(pull.config(), 0x100, out_right=right)
            cfg[3] |= code << 4
            await spi.write(host.engine_addr(0, host.CFG0), cfg)
            await spi.write(host.engine_addr(0, host.TX_FIFO), [word])
            await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
            await ClockCycles(dut.clk, 4 * 4 * 36)
            await halted(spi, 0)
            osr, count = await spi.read(RESULTS, 2)
            want = word if right else word << (32 - bits) & 0xFFFF_FFFF
            assert (osr, count) == (want, bits), f'PULL_BITS {code} OUT_RIGHT {right}'

    chunks = [0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88]
    push = asm.assemble_one('.program pushes\n'
                            + ''.join(f'    set x, {c}\n    in x, 8\n' for c in chunks)
                            + '    halt\n', base=0x100)
    await spi.write(push.base, push.words)
    for code, bits in enumerate((32, 8, 16, 32)):
        cfg = host.cfg_words(push.config(), 0x100, in_right=False, autopush=True)
        cfg[3] |= code << 6
        await spi.write(host.engine_addr(1, host.CFG0), cfg)
        await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
        got = []
        for _ in range(64 // bits):
            await ClockCycles(dut.clk, 100)
            got.append(await read1(spi, host.engine_addr(1, host.RX_FIFO)))
        await halted(spi, 1)
        n = bits // 8
        want = [int.from_bytes(bytes(chunks[k:k + n]), 'big') for k in range(0, 8, n)]
        assert got == want, f'PUSH_BITS {code}: {[hex(v) for v in got]}'
        assert await read1(spi, host.engine_addr(1, host.FIFO_STATUS)) == 0x20


# ------------------------------------------------------ lane input selects

@cocotb.test()
async def chip_every_lane_input(dut):
    """XL: each of the 16 codes on each of the four lane inputs. In diff mode
    the SE0 status bit is 1 when both lines are low (architecture.md 4.5), so
    with the other line tied to 0 it is the inverse of the line under test.
    An engine per lane copies its lane's status to its pins."""
    spi = await reset(dut)
    for l in range(2):
        prog = asm.assemble_one(f"""
.program se0
    lane sel {l}
    lane mode 0x80
loop:
    mov pins, lane
    jmp loop
""", base=0x20 * l)
        await spi.write(prog.base, prog.words)
        await start(spi, l, prog)
        await spi.write(host.xbar_out_addr(l), [host.route(host.src_engine(l, 4))])

    def drive(pads):
        for k in range(5):
            spi._pin(k, pads >> k & 1)
        dut.uio_in.value = pads >> 5

    for code in range(16):
        for shift in (0, 4):            # line_p, then line_n
            nibble = 0xF0 >> shift | code << shift
            await spi.write(host.X_LANE_IN, [nibble << 8 | nibble])
            one = 1 << code if code < 13 else 0
            for pads in (one, 0x1FFF ^ one):
                drive(pads)
                await ClockCycles(dut.clk, 24)
                want = 1 - (pads >> code & 1)
                got = int(dut.uo_out.value) & 3
                assert got == 3 * want, f'XL code {code} at bit {shift}, pads {pads:#x}: {got}'


# ---------------------------------------------------- engine input selects

@cocotb.test()
async def chip_unused_input_selects(dut):
    """XI0 to XI3: codes 13 to 15 read 0 on every input of every engine
    (host-interface.md 3.4), also with every pad high. Codes 10 and 12 are
    the control: they follow uio[5] and uio[7]. Each engine copies its inputs
    to its pins, seen on uio one engine at a time."""
    spi = await reset(dut)
    prog = asm.assemble_one('.program copy\nloop:\n    mov pins, pins\n    jmp loop\n')
    await spi.write(0, prog.words)
    for k in range(5):
        spi._pin(k, 1)
    for e in range(4):
        await start(spi, e, prog)
        await spi.write(host.xbar_bidir_addr(0),
                        [host.route(host.src_engine(e, n), oe_src=host.SRC_CONST1)
                         for n in range(8)])
        for code in (10, 13, 14, 12, 15):
            await spi.write(host.xbar_in_addr(e), [code * 0x1111_1111])
            for uio in (0xFF, 0x00 if code > 12 else 0xFF ^ 1 << code - 5):
                dut.uio_in.value = uio
                await ClockCycles(dut.clk, 24)
                want = 0xFF if code < 13 and uio >> code - 5 & 1 else 0
                got = int(dut.uio_out.value)
                assert got == want, f'engine {e} code {code} uio {uio:#x}: {got:#x}'


# ----------------------------------------------------- unused filter codes

@cocotb.test()
async def chip_unused_filter_codes(dut):
    """Filter codes 5 to 7 act as off (host-interface.md 3.4): a pulse of one
    clock passes, 3 clocks after the pad (architecture.md 5.1)."""
    spi = await reset(dut)
    await spi.write(host.xbar_bidir_addr(0), [host.route(0, oe_src=host.SRC_CONST0)] * 8)
    for code in (5, 6, 7):
        await spi.write(host.X_FILTER_UI, [sum(code << 3 * p for p in range(5)),
                                           sum(code << 3 * p for p in range(8))])
        for batch in (range(0, 6), range(6, 12), range(12, 13)):
            await spi.write(host.xbar_out_addr(0),
                            [host.route(host.src_pass(batch[k]) if k < len(batch)
                                        else host.SRC_CONST0) for k in range(6)])
            mask = sum(1 << p for p in batch)
            seen = []
            for t in range(16):
                await FallingEdge(dut.clk)
                seen.append(int(dut.uo_out.value) & 0x3F)
                pads = mask if t == 0 else 0
                for k in range(5):
                    spi._pin(k, pads >> k & 1)
                dut.uio_in.value = pads >> 5
            want = [(1 << len(batch)) - 1 if t == 3 else 0 for t in range(16)]
            assert seen == want, f'filter code {code}, pins {list(batch)}: {seen}'


# ------------------------------------------------------ forced line states

@cocotb.parametrize(lane=[0, 1])
async def chip_line_states(dut, lane):
    """`lane line`: each state on queued bits, whose values are then ignored,
    and on an empty queue (architecture.md 4.5). Checks line_p, line_n and
    oe: idle is 1/0, active 0/1, SE0 0/0, and oe is 0 only when the queue is
    empty and the state is normal."""
    spi = await reset(dut)
    ldiv = 64
    # (state, bits); a queued bit in state normal shows its value.
    queued = [('normal', [0, 0]), ('active', [1, 1]), ('se0', [1, 1]),
              ('idle', [0, 0, 0]), ('normal', [1])]
    values = [b for _, bits in queued for b in bits]
    level = {'active': (0, 1, 1), 'se0': (0, 0, 1), 'idle': (1, 0, 1)}
    prog = asm.assemble_one(f"""
.program states
    lane sel {lane}
    lane mode 0x81            ; tx, diff
    set x, {sum(b << k for k, b in enumerate(values)):#x}
    mov osr, x
""" + ''.join(f'    lane line {state}\n    out lane, {len(bits)}\n' for state, bits in queued) + """
    lane line se0             ; shows when the queue is empty
    pull block
    lane line active
    pull block
    lane line idle
    pull block
    lane line normal
    halt
""")
    await spi.write(host.lane_addr(lane, host.L_DIV), [ldiv * 256])
    await spi.write(prog.base, prog.words)
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(lane)),
                                            host.route(host.src_lane(lane, n=True))])
    await spi.write(host.xbar_bidir_addr(0),
                    [host.route(host.src_lane(lane), oe_src=host.src_lane(lane))])

    def pins():
        uo = int(dut.uo_out.value)
        return uo & 1, uo >> 1 & 1, int(dut.uio_oe.value) & 1

    seen = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            seen.append(pins())

    await ClockCycles(dut.clk, 8)
    assert pins() == (1, 0, 0), 'the line before the first bit'
    recorder = cocotb.start_soon(record())
    await start(spi, 0, prog)
    await ClockCycles(dut.clk, (len(values) + 4) * ldiv)
    recorder.cancel()
    first = next(k for k, v in enumerate(seen) if v[2])
    want = [level.get(state, (b, 1 - b, 1)) for state, bits in queued for b in bits]
    want += [level['se0']] * 2
    got = [seen[first + ldiv // 2 + k * ldiv] for k in range(len(want))]
    assert got == want, 'the queued bits'
    for state in (level['active'], level['idle'], (1, 0, 0)):
        await spi.write(host.engine_addr(0, host.TX_FIFO), [0])
        await ClockCycles(dut.clk, 2 * ldiv)
        assert pins() == state, 'the line with an empty queue'
    await halted(spi, 0)


# ------------------------------------------- stuffing kinds and a 32-bit CRC

LDIV = 16
# Line order. It ends in 1, 0, so on both sides the stuff run is one 0 when
# the data starts, and its last 8 bits appear nowhere earlier.
PREAMBLE = [1, 0, 1, 0, 1, 0, 1, 0, 0, 1, 1, 0]


def stuff(bits, n, kind):
    """Reference stuffer (architecture.md 4.5): after n equal bits of the
    counted kind, the opposite bit, which starts a new run of 1."""
    out, last, run = [], None, 0
    for b in bits:
        out.append(b)
        run = run + 1 if b == last else 1
        last = b
        if run == n and (kind >= 2 or b == 1 - kind):
            last, run = 1 - b, 1
            out.append(last)
    return out


@cocotb.parametrize(lane=[0, 1], kind=[0, 1, 2, 3])
async def chip_stuff_kind_and_crc32(dut, lane, kind):
    """One lane sends to itself (loop mode): preamble, 8 data bytes and the
    Ethernet CRC-32, stuffed after 5 bits of each kind. Checked: every bit
    on the pin, the data and CRC received, IN crc after the data and CRC_OK
    after the CRC (residue 0xC704DD7B). Kinds 0 and 2 use CRC preset A, kinds
    1 and 3 preset B; the other preset holds a different CRC."""
    spi = await reset(dut)
    preset, other = ('a', 'b') if kind % 2 == 0 else ('b', 'a')
    sync = int(''.join(map(str, PREAMBLE[-8:])), 2)     # newest bit in bit 0
    regs = [(host.L_DIV, LDIV * 256), (host.L_SYNC, host.lane_sync(sync, 8)),
            (host.L_CTRL, host.lane_ctrl(32 if preset == 'a' else 16, refout=preset == 'a',
                                         stuff_n=5, stuff_kind=kind))]
    regs += host.lane_crc_preset(preset, 32, 0x04C1_1DB7, 0xFFFF_FFFF, 0xFFFF_FFFF,
                                 0xC704_DD7B, refout=True)
    regs += host.lane_crc_preset(other, 16, 0x1021, 0x1D0F, 0x5A5A, 0x1D0F)
    for off, value in regs:
        await spi.write(host.lane_addr(lane, off), [value])
    # tx, rx, crc tx, crc rx, stuff, sync, loop
    mode = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x100 | 0x200
    rx = asm.assemble_one(f"""
.program rx
    lane sel {lane}
    lane mode {mode:#x}
    lane rx arm
    lane crc reset rx preset {preset}
    evt sig 1
    in lane, 32
    st isr, [{RESULTS}]
    in lane, 32
    in crc, 32                ; before the next bit arrives
    st isr, [{RESULTS + 1}]
    in lane, 32
    mov x, lane               ; CRC_OK is bit 7
    st isr, [{RESULTS + 2}]
    st x, [{RESULTS + 3}]
    halt
""")
    tx = asm.assemble_one(f"""
.program tx
    lane sel {lane}
    wait 1 flag 0 consume
    set x, {sum(b << k for k, b in enumerate(PREAMBLE)):#x}
    mov osr, x
    out lane, {len(PREAMBLE)}
    lane crc reset tx preset {preset}
    pull block
    out lane, 32
    pull block
    out lane, 32
    lane crc emit
    halt
""", base=0x40)
    data = bytes([0xFF, 0x7F, 0x00, 0x00, 0xE0, 0x07, 0x5A ^ kind, 0x1F ^ lane])
    await spi.write(rx.base, rx.words)
    await spi.write(tx.base, tx.words)
    await spi.write(host.xbar_out_addr(lane), [host.route(host.src_lane(lane))])
    await spi.write(host.engine_addr(1, host.TX_FIFO),
                    [int.from_bytes(data[k:k + 4], 'little') for k in (0, 4)])
    await spi.write(host.engine_addr(1, host.CFG0), host.cfg_words(tx.config(), 0x100))
    await start(spi, 0, rx, in_right=False)
    line = []

    async def record():
        while True:
            await FallingEdge(dut.clk)
            line.append(int(dut.uo_out.value) >> lane & 1)

    recorder = cocotb.start_soon(record())
    await spi.write(host.engine_addr(1, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 160 * LDIV)
    recorder.cancel()
    await halted(spi, 0)
    await halted(spi, 1)
    crc = zlib.crc32(data)
    bits = [b >> k & 1 for b in data + crc.to_bytes(4, 'little') for k in range(8)]
    sent = stuff(PREAMBLE + bits, 5, kind)
    assert len(sent) > len(PREAMBLE + bits), 'the data must need stuffing'
    # The preamble starts with a 1, the idle level: the first 0 is bit 1.
    first = line.index(0) - LDIV
    seen = [line[first + LDIV // 2 + k * LDIV] for k in range(len(sent) + 4)]
    assert seen == sent + [1] * 4, 'the line differs from the reference stuffer'
    got = await spi.read(RESULTS, 4)
    assert got[0] == int.from_bytes(data[:4], 'little'), hex(got[0])
    assert got[1] == crc, f'IN crc {got[1]:#010x}, zlib {crc:#010x}'
    assert got[2] == crc, f'CRC received {got[2]:#010x}, zlib {crc:#010x}'
    assert got[3] >> 7 & 1 == 1, 'CRC_OK'
    assert got[3] >> 6 & 1 == 0, 'STUFF_ERR'
