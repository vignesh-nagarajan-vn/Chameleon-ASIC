"""MCS-48 program memory cycles through the chip pins (public draw #7). The
chip is the program memory of a bench CPU, and the CPU that reads out a bench
memory. Bus times are the limits of the AC table in the MCS-48 user's manual
(Intel 9800270D, page 6-5): a 6 MHz 8048 for the CPU role, and the 8035-8 with a
3.6 MHz crystal for the memory role, which is too slow for the 950 ns of the
faster part."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import DrawBench, bidir, out, ui, rng, stack, texts, refused

SIGROK_ID = 'mcs48'
RATE = 20e6
DATA = tuple(bidir(k) for k in range(8))
CHANNELS = dict([('ale', 0), ('psen', 1)] + [('d%d' % k, 2 + k) for k in range(8)]
                + [('a%d' % k, 2 + k) for k in range(8, 12)])


def check(samples, fetches):
    got = texts(stack([(SIGROK_ID, {})], samples, RATE, CHANNELS))
    want = ['%04X:%02X' % f for f in fetches]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_mcs48_rom_and_negative(dut):
    """1 KB of the chip's memory as program memory."""
    b, r = DrawBench(dut, await reset(dut)), rng('rom')
    ale, psen, high = ui(0), ui(1), (ui(2), ui(3), ui(4))
    for pin, level in ((ale, 0), (psen, 1), *((p, 0) for p in high)):
        b.drive(pin, level)
    data = await b.load(1, 'mcs48/mcs48_rom_data.cham', 1 / 15, base=0x20, ins=DATA)
    await b.load(2, 'mcs48/mcs48_rom_control.cham', 1 / 15, ins=high + (ale, psen))
    for k in range(8):
        await b.spi.write(host.xbar_bidir_addr(k),
                          [host.route(host.src_engine(1, k), host.src_engine(2, 7))])
    await b.spi.write(host.X_FILTER_UIO, [host.filter_words({5 + k: 8 for k in range(8)})[1]])
    rom = [r.randrange(256) for _ in range(1024)]
    await b.spi.write(data.labels['rom'], [rom[k] | rom[k + 1] << 8 for k in range(0, 1024, 2)])
    await b.start(1, 2)
    fetches = []

    async def cycle(address, fetch=True):
        b.drive(ale, 1)
        for pin in DATA:
            b.drive(pin, r.randrange(2))
        await b.wait(0.45)                        # with the setup time tLL = 0.6
        for k in range(3):
            b.drive(high[k], address >> 8 + k & 1)
        for k in range(8):
            b.drive(DATA[k], address >> k & 1)
        await b.wait(0.15)                        # address setup
        b.drive(ale, 0)
        await b.wait(0.08)                        # address hold
        for pin in DATA:
            b.drive(pin, None)
        await b.wait(0.47)                        # tAD - tRD - tAL - tLA = 0.47
        if fetch:
            b.drive(psen, 0)
            await b.wait(0.75)                    # tRD, and 1.45 after the address: tAD
            fetches.append((address, sum(b.pin(p) << k for k, p in enumerate(DATA))))
            await b.wait(0.75)
            b.drive(psen, 1)                      # tCC = 1.5
            await b.wait(0.2)                     # tDR
            assert not b.value >> 8 & 0xFF, 'the bus is not free after PSEN_N'
        await b.wait(0.4)
    start = r.randrange(900)
    plan = [start, start + 1, start + 2, 0, 1023] + [r.randrange(1024) for _ in range(12)]
    for k, address in enumerate(plan):
        await cycle(address, k != 6)              # one cycle without a fetch
    plan.pop(6)
    assert fetches == [(a, rom[a]) for a in plan], (fetches, [(a, rom[a]) for a in plan])
    assert b.fights == 0
    samples = b.samples((ale, psen) + DATA + high, RATE)
    check(samples, fetches)
    rise = [t for t, v in b.edges(psen) if v][4]
    dut._log.info(refused(check, b.samples((ale, psen) + DATA + high, RATE,
                                           flip=[(DATA[3], rise - 0.2, rise + 0.2)]), fetches))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_mcs48_cpu_and_negative(dut):
    """The chip reads bytes of a bench memory with 500 ns of access time."""
    b, r = DrawBench(dut, await reset(dut)), rng('cpu')
    ale, psen, high = out(0), out(1), tuple(out(k) for k in range(2, 6))
    rom = {}
    await b.load(2, 'mcs48/mcs48_cpu_control.cham', 1 / 15, outs=(ale, psen) + high, out_base=2)
    await b.load(1, 'mcs48/mcs48_cpu_data.cham', 1 / 15, base=0x40, outs=DATA, ins=DATA)

    async def memory():
        await b.until(psen, 1)
        while True:
            await b.until(ale, 1)
            await b.until(ale, 0)
            address = sum(b.pin(p) << k for k, p in enumerate(DATA + high))
            while b.pin(psen):
                await b.changed.wait()
            await b.wait(0.5)
            value = rom.setdefault(address, r.randrange(256))
            for k in range(8):
                b.drive(DATA[k], value >> k & 1)
            await b.until(psen, 1)
            await b.wait(0.05)
            for pin in DATA:
                b.drive(pin, None)
    cocotb.start_soon(memory())
    await b.start(2, 1)
    plan = [r.randrange(4096) for _ in range(8)] + [0, 4095]
    cocotb.start_soon(b.put(1, plan))
    got = await b.get(1, len(plan))
    want = [(a, rom.get(a)) for a in plan]
    assert list(zip(plan, got)) == want, (got, want)
    assert b.fights == 0
    await b.wait(1)
    pins = (ale, psen) + DATA + high
    check(b.samples(pins, RATE), want)
    dut._log.info(refused(check, b.samples(pins, RATE), [(want[0][0] ^ 0x400, want[0][1])]
                          + want[1:]))
