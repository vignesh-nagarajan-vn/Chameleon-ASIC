"""Second test of programs/mcs48. The programs and their first test were not
opened, only the README and the comment blocks at their top
(docs/draw/second-tests.md).

Source: Intel MCS-48 user's manual 9800270D, page 6-5, A.C. characteristics: the
columns 8048 and 8035-8, and the timing of an instruction fetch."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, in_code, out, rng, ui
from chameleon import host

BUS = [bidir(k) for k in range(8)]
TLL, TAL, TLA, TCC = .400, .150, .080, .700         # 8048, least times
TDR, TRD, TAD = .200, .500, .950                    # most times


@cocotb.test()
async def cross_mcs48_memory(dut):
    """The chip is the memory of an 8035-8: random addresses with the least setup and
    hold times, two fetches of one address, ALE without PSEN_N, which is a fetch from
    the memory inside the CPU."""
    b, r = Bench(dut, await reset(dut)), rng('memory')
    high, ale, psen = [ui(0), ui(1), ui(2)], ui(3), ui(4)
    page = r.randrange(4)                       # 1 KB is 512 words. The test fills one of four pages
    b.drive(ale, 0)
    for k, pin in enumerate(high):              # the memory model has no values in the others
        b.drive(pin, page >> k & 1)
    b.drive(psen, 1)
    for pin in BUS:
        b.drive(pin, None)
    prog = await b.load(0, 'mcs48/mcs48_rom_data.cham', 1 / 15, base=0x20, outs=BUS, ins=BUS)
    await b.load(1, 'mcs48/mcs48_rom_control.cham', 1 / 15, base=0, ins=high + [ale, psen])
    for k in range(8):                          # the README: one output enable for the bus
        await b.spi.write(host.xbar_bidir_addr(k), [host.route(host.src_engine(0, k), host.src_engine(1, 7))])
    await b.spi.write(host.X_FILTER_UI, list(host.filter_words({in_code(p): 8 for p in BUS})))
    memory = r.randbytes(256)
    words = [memory[k] | memory[k + 1] << 8 for k in range(0, 256, 2)]
    await b.spi.write(prog.labels['rom'] + 128 * page, words + ([0] if page < 3 else []))
    await b.start(0, 1)
    await b.wait(3)
    addresses = [0, 255, 254, 1, 1] + [r.randrange(256) for _ in range(30)]
    drivers = []

    async def owner():                          # the chip drives only while PSEN_N is low, and TDR after
        while True:
            await b.changed.wait()
            if int(dut.uio_oe.value):
                drivers.append(b.us())
    cocotb.start_soon(owner())
    allowed = []
    for n, address in enumerate(addresses):
        b.drive(ale, 1)
        await b.wait(.6 - TAL)
        for k, pin in enumerate(BUS):
            b.drive(pin, address >> k & 1)
        await b.wait(TAL)
        b.drive(ale, 0)
        await b.wait(TLA)
        for pin in BUS:
            b.drive(pin, None)
        if n % 6 == 5:
            await b.wait(3)
            continue
        await b.wait(1.450 - .750 - TAL - TLA)
        begin = b.us()
        b.drive(psen, 0)
        await b.wait(.750)                      # tRD of the 8035-8, and tAD
        got = sum(b.pin(p) << k for k, p in enumerate(BUS))
        assert int(dut.uio_oe.value) == 255, 'the memory does not drive the bus'
        assert got == memory[address], (n, address, hex(got), hex(memory[address]))
        await b.wait(1.5 - .750)
        assert sum(b.pin(p) << k for k, p in enumerate(BUS)) == got
        b.drive(psen, 1)
        allowed.append((begin, b.us() + TDR + .02))
        await b.wait(.4)
    bad = [t for t in drivers if not any(x <= t <= y for x, y in allowed)]
    assert not bad, 'the chip drives the bus at %.3f us' % bad[0]


@cocotb.test()
async def cross_mcs48_read_out(dut):
    """The chip is the CPU: a memory that is as slow as the 8048 allows, with 12 bits
    of address and the longest release time."""
    b, r = Bench(dut, await reset(dut)), rng('read')
    ale, psen, high = out(0), out(1), [out(k) for k in range(2, 6)]
    for pin in BUS:
        b.drive(pin, None)
    await b.load(0, 'mcs48/mcs48_cpu_data.cham', 1 / 15, outs=BUS, ins=BUS)
    await b.load(1, 'mcs48/mcs48_cpu_control.cham', 1 / 15, base=0x100, outs=[ale, psen] + high, out_base=2)
    await b.start(0, 1)
    await b.wait(3)
    content = {}

    async def memory():
        while True:
            await b.until(ale, 1)
            await b.until(ale, 0)
            address = sum(b.pin(p) << k for k, p in enumerate(BUS + high))
            fell = b.us()
            await b.until(psen, 0)
            await b.wait(max(TRD, fell - TAL + TAD - b.us()))
            for k, pin in enumerate(BUS):
                b.drive(pin, content[address] >> k & 1)
            await b.until(psen, 1)
            await b.wait(TDR)
            for pin in BUS:
                b.drive(pin, None)
    cocotb.start_soon(memory())
    start = b.us()
    addresses = [0, 0xFFF, 0x0FF, 0xF00] + [r.getrandbits(12) for _ in range(20)]
    got = []
    for address in addresses:
        content.setdefault(address, r.randrange(256))
        await b.put(0, [address])
        got += await b.get(0, 1, 200)
    assert got == [content[a] for a in addresses], (got, [content[a] for a in addresses])
    assert not b.fights, 'two drivers on the bus, %d times' % b.fights
    rows = [(t / 1e6, v) for t, v in b.trace if t / 1e6 >= start]
    seen, rose, fell, moved = [], None, None, 0
    for (_, x), (t, y) in zip(rows, rows[1:]):
        up, down = ~x & y, x & ~y
        if any((x ^ y) >> p & 1 for p in high):
            assert y >> psen & 1, 'A8 to A11 move during a fetch'
        if any((x ^ y) >> p & 1 for p in BUS + high):
            assert fell is None or t - fell > TLA - .001, 'tLA is %.3f us' % (t - fell)
            moved = t
        if up >> ale & 1:
            rose = t
        if down >> ale & 1:
            assert t - rose > TLL - .01 and t - moved > TAL - .001, (t - rose, t - moved)
            fell = t
            seen.append(sum((y >> p & 1) << k for k, p in enumerate(BUS + high)))
        if down >> psen & 1:
            low = t
            assert t - fell > TLA
        if up >> psen & 1:
            assert t - low > TCC - .01, 'PSEN_N is low for %.3f us' % (t - low)
    assert seen == addresses
