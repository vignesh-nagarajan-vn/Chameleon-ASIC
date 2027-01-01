"""PCD8544 display through the chip pins: commands and data mixed in one
transfer. CLK on uio[0], DIN on uio[1], D/C on uio[2], CE on uio[3].

Two judges: a display written from experiments/strangers/pool.md, and sigrok's
st7735 decoder, whose bus has the same four wires and the same byte format.
With PCD8544_EDGES=1 the first test also writes edges.txt and values.txt."""
import os
import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ, CLOCK_PS
from chameleon import asm, host

FOLDER = os.path.join(ROOT, 'programs', 'pcd8544')
ENGINE = 1                          # engine 1 drives uio[7:0] after reset
DIV = 0x100                         # one tick is 1/15 us
US = CLOCK_HZ / 1e6                 # clocks per us
CLK, DIN, DC, CE = 1, 2, 4, 8


async def start(dut, fault=None):
    """Load the program and start it. fault is (old, new) in its source."""
    spi = await reset(dut)
    with open(os.path.join(FOLDER, 'pcd8544.cham')) as f:
        source = f.read()
    if fault:
        assert source.count(fault[0]) == 1, fault
        source = source.replace(*fault)
    prog = asm.assemble(source)[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(ENGINE, host.CFG0),
                    host.cfg_words(prog.config(), DIV, out_base=1, out_right=False,
                                   pull_bits=16))
    return spi


async def record(dut, samples):
    """The four wires, once per clock. CE has a pull-up, for the time before
    the program drives it."""
    while True:
        await FallingEdge(dut.clk)
        oe = int(dut.uio_oe.value) & 15
        samples.append(int(dut.uio_out.value) & oe | CE & ~oe)


def display(samples):
    """What the display takes: a list of (D/C, byte) for each time CE is low."""
    transfers, bits, edge, changed = [], [], None, 0
    assert samples[0] & CE and samples[-1] & CE, 'CE is low at the start or the end'
    for k in range(1, len(samples)):
        old, new = samples[k - 1], samples[k]
        diff = old ^ new
        if diff & CE:
            assert not (old | new) & CLK, 'CLK is not low as CE changes'
            assert not bits, f'CE rises after {len(bits)} bits of a byte'
            if not new & CE:
                transfers.append([])
        if diff & CLK and new & CLK:
            assert not new & CE, 'CLK pulse with CE high'
            assert not diff & (DIN | DC) and k > changed + 1, 'DIN or D/C changes with CLK'
            assert edge is None or (k - edge) / US >= 0.25 * 0.999, \
                f'CLK has {US / (k - edge):.2f} MHz'
            edge = k
            bits.append(new & DIN)
            if len(bits) == 8:
                byte = sum(bool(b) << (7 - n) for n, b in enumerate(bits))
                transfers[-1].append((int(bool(new & DC)), byte))
                bits = []
        elif diff & (DIN | DC):
            assert not new & CLK, 'DIN or D/C changes while CLK is high'
            changed = k
    return transfers


def check(samples, transfers):
    got = display(samples)
    assert got == transfers, f'the display took {got}, the host sent {transfers}'
    out = oracle.decode('st7735', samples, CLOCK_HZ,
                        {'clk': 0, 'mosi': 1, 'dc': 2, 'cs': 3}, annotations=True)
    read = [(data[0] - 1, int(data[1][0], 16)) for _, _, data in out if data[0] in (1, 2)]
    assert read == [item for t in transfers for item in t], f'sigrok reads {read}'


def words(transfer):
    return [(k == len(transfer) - 1) << 9 | dc << 8 | byte
            for k, (dc, byte) in enumerate(transfer)]


async def run(dut, transfers, wait=0, fault=None):
    """Send the transfers and check the wires. Two words are in the TX FIFO
    before the program starts, and the rest follows as it has room, each time
    wait us late."""
    samples, spi = [], await start(dut, fault)
    cocotb.start_soon(record(dut, samples))
    todo = [w for t in transfers for w in words(t)]
    fifo = host.engine_addr(ENGINE, host.TX_FIFO)
    await spi.write(fifo, todo[:2])
    await spi.write(host.engine_addr(ENGINE, host.CONTROL), [host.CTRL_START])
    todo = todo[2:]
    while todo:
        room = 2 - ((await spi.read(host.engine_addr(ENGINE, host.FIFO_STATUS)))[0] & 3)
        if room:
            await ClockCycles(dut.clk, round(wait * US) + 1)
            await spi.write(fifo, todo[:room])
            todo = todo[room:]
    await ClockCycles(dut.clk, round(20 * US))
    check(samples, transfers)
    return samples


def some(n):
    """n random bytes with a random D/C."""
    return [(random.getrandbits(1), random.getrandbits(8)) for _ in range(n)]


def save(samples, transfers):
    """edges.txt and values.txt."""
    with open(os.path.join(FOLDER, 'edges.txt'), 'w') as f:
        f.write('# pcd8544: ce dc din clk\n')
        last = None
        for k, s in enumerate(samples):
            if s != last:
                f.write(f'{round(k * CLOCK_PS / 1000)} '
                        + ''.join('01'[bool(s & w)] for w in (CE, DC, DIN, CLK)) + '\n')
            last = s
    with open(os.path.join(FOLDER, 'values.txt'), 'w') as f:
        for n, transfer in enumerate(transfers):
            f.write(f'# transfer {n + 1}, CE low from its first bit to its last\n')
            for dc, byte in transfer:
                f.write(f'{("command", "data")[dc]} 0x{byte:02X}\n')


@cocotb.test(skip=oracle is None, timeout_time=5, timeout_unit='ms')
async def chip_pcd8544(dut):
    """A set-up, pixels, a new position and more pixels, in one transfer."""
    transfers = [[(0, 0x21), (0, 0xBF), (0, 0x20), (0, 0x0C), (1, 0x00), (1, 0xFF),
                  (1, 0x81), (0, 0x80 | 42), (0, 0x40 | 3), (1, 0x7E), (1, 0x01), (0, 0x0D)]]
    samples = await run(dut, transfers)
    if os.environ.get('PCD8544_EDGES'):
        save(samples, transfers)


@cocotb.test(skip=oracle is None, timeout_time=5, timeout_unit='ms')
async def chip_pcd8544_transfers(dut):
    """Two transfers of one byte that wait together, then random ones."""
    await run(dut, [[(1, 0x80)], [(0, 0x01)], some(5), some(1), some(4)])


@cocotb.test(skip=oracle is None, timeout_time=5, timeout_unit='ms')
async def chip_pcd8544_slow_host(dut):
    """A host that is 50 us late: CE stays low and no clock comes."""
    await run(dut, [some(5), some(2)], wait=50)


@cocotb.test(skip=oracle is None, timeout_time=5, timeout_unit='ms')
async def chip_pcd8544_negative(dut):
    """The check must notice a clock that is too fast, a D/C that stays 0, and
    a CE that rises after every byte."""
    for old, new in (('nop                 side 1 [1]', 'nop                 side 1'),
                     ('set pindirs, 15, 15', 'set pindirs, 15, 11'),
                     ('jmp !y, byte        side 1 [1]', 'nop                 side 1 [1]')):
        try:
            await run(dut, [[(0, 0x21), (1, 0xA5), (1, 0x3C)]], fault=(old, new))
        except AssertionError as error:
            dut._log.info('the check failed, as it should: %s', error)
        else:
            raise RuntimeError(f'the check passed with {new!r}')
