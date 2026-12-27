"""Cross test of programs/dmx512 (sealed list #13), written without reading
the program or its first test.

Source: ANSI E1.11-2008 (R2018), opened: table 5 (slot format), table 6
(transmitter times), table 7 (receiver times), clauses 8.8 to 8.10 and 9.1.
Real rate. The host words are those of the README."""

import cocotb

from test import reset
from blind_bench import SEED, Bench, out, rng, ui

RX = ui(0)


def packed(data):
    data = list(data) + [0] * (-len(data) % 4)
    return [sum(data[k + n] << 8 * n for n in range(4)) for k in range(0, len(data), 4)]


def slot_words(data):
    return [v | k << 9 for k, v in enumerate(data)]


async def sender(dut):
    b = Bench(dut, await reset(dut))
    await b.load(0, 'dmx512/dmx512_tx.cham', 1, outs=[out(0)])
    await b.start(0)
    return b


async def receiver(dut):
    b = Bench(dut, await reset(dut))
    b.drive(RX, 1)
    await b.load(0, 'dmx512/dmx512_rx.cham', 1, ins=[RX])
    await b.start(0)
    await b.wait(20)
    return b


def packets(edges, end):
    """[(break start, break, mark, [bytes])]; asserts tables 5 and 6."""
    def level(t):
        return [lv for at, lv in edges if at <= t][-1]

    lows = [(a, z - a) for (a, lv), (z, _) in zip(edges, edges[1:]) if not lv]
    starts, found = [(a, w) for a, w in lows if w > 60], []
    for n, (at, width) in enumerate(starts):
        limit = starts[n + 1][0] if n + 1 < len(starts) else end
        falls = [t for t, lv in edges if not lv and at + width < t < limit]
        t, data, first = at + width, [], None
        while True:
            falls = [f for f in falls if f >= t - 0.5]
            if not falls:
                break
            s = falls[0]
            first = s if first is None else first
            bits = [level(s + 4 * k + 2) for k in range(11)]
            assert bits[0] == 0 and bits[9:] == [1, 1], (at, len(data), bits)
            data.append(sum(v << k for k, v in enumerate(bits[1:9])))
            t = s + 44
        assert limit >= t - 0.5, 'break inside the stop bits'
        found.append((at, width, first - at - width, data))
    return found


@cocotb.test()
async def cross_dmx512_tx_table6(dut):
    """Packets of 1, 24 and 5 slots queued together, then one from a host that
    is late: break, mark after break, break to break, slots."""
    b, r = await sender(dut), rng('cross dmx tx')
    sent = [[0], [0] + [r.randrange(256) for _ in range(23)], [0x17, 0, 255, 0x55, 0xAA]]
    for data in sent:
        await b.put(0, [len(data)] + packed(data))
    late = [0, 1, 2, 3, 4, 5, 0, 255]
    await b.put(0, [len(late)] + packed(late[:4]))
    await b.wait(2500)
    await b.put(0, packed(late[4:]))
    await b.wait(400)
    got = packets(b.edges(out(0)), b.us())
    assert [p[3] for p in got] == sent + [late], got
    for _, brk, mark, _ in got:
        assert brk >= 92 and mark >= 12, (brk, mark)
    for p, q in zip(got, got[1:]):
        assert q[0] - p[0] >= 1204, (p[0], q[0])


async def play(b, data, bit=4.0, brk=88, mark=8, gap=0, bad=None, cut=None, after=4):
    """One packet. bad: slot with its first stop bit at 0. cut: the packet
    ends inside this slot, `after` bits into it, without a mark."""
    b.drive(RX, 0)
    await b.wait(brk)
    b.drive(RX, 1)
    await b.wait(mark)
    for n, value in enumerate(data):
        bits = [0] + [value >> k & 1 for k in range(8)] + [n != bad, 1]
        for v in bits[:after] if n == cut else bits:
            b.drive(RX, int(v))
            await b.wait(bit)
        if n == cut:
            return
        await b.wait(gap)


async def two_packets(b, data, setup, after):
    async def both():
        await play(b, data, **setup)
        await play(b, after, brk=176)
        await b.wait(20)
    task, got = cocotb.start_soon(both()), []
    while not task.done() or await b.rx_level(0):
        got += await b.get(0, await b.rx_level(0))
    return got


@cocotb.test()
async def cross_dmx512_rx_table7(dut):
    """The shortest break and mark at the low bit rate, the high bit rate with
    a mark of 12 us, no mark before the break, a mark between slots, a long break."""
    b, r = await receiver(dut), rng('cross dmx rx')
    for name, setup in (('slow', dict(bit=4.08)),
                        ('fast', dict(bit=3.92, mark=12)), ('gap', dict(gap=300, mark=500)), ('long break', dict(brk=3000)),
                        ('typical', dict(brk=176, mark=12))):
        data = [0, 0, 255] + [r.randrange(256) for _ in range(5)]
        task = cocotb.start_soon(play(b, data, **setup))
        got = await b.get(0, len(data), 4500)
        await task
        assert got == slot_words(data), (name, [hex(w) for w in got])


@cocotb.test()
async def cross_dmx512_rx_breaks_in_a_row(dut):
    """8.9: receivers recover from several breaks in a row."""
    b = await receiver(dut)
    for _ in range(3):
        b.drive(RX, 0)
        await b.wait(100)
        b.drive(RX, 1)
        await b.wait(20)
    got = await two_packets(b, [0, 7, 9], {}, [0, 1, 2])
    clean = [w for w in got if not w & 0x100]
    assert clean == slot_words([0, 7, 9]) + slot_words([0, 1, 2]), [hex(w) for w in got]


@cocotb.test()
async def cross_dmx512_rx_bad_slots(dut):
    """9.1: the slot without a stop bit and all after it are dropped. The next
    packet is whole. Also with the error in the START code."""
    b = await receiver(dut)
    for name, setup, good in (('slot', dict(bad=2), 2), ('start code', dict(bad=0), 0)):
        data, after = [0, 0x5A, 0xF0, 0x81, 0x7E, 0xFF], [0, 0xC3, 0x3C]
        got = await two_packets(b, data, setup, after)
        clean = [w for w in got if not w & 0x100]
        assert clean == slot_words(data[:good]) + slot_words(after), (
            name, [hex(w) for w in got])


@cocotb.test()
async def cross_dmx512_rx_shortest_mark_fast(dut):
    """FV-20. Table 7: a mark after break of 8 us and bits of 3.92 us are both
    allowed. The START code 0 was read as 0x80 at some phases."""
    b = await receiver(dut)
    for n in range(12):
        task = cocotb.start_soon(play(b, [0, 0, 255], bit=3.92, gap=n * .09))
        got = await b.get(0, 3, 2000)
        await task
        await b.wait(10 + n * .13)
        assert got == slot_words([0, 0, 255]), (n, [hex(w) for w in got])


@cocotb.test()
async def cross_dmx512_rx_break_inside_a_slot(dut):
    """FV-21. Definition 3.3 and table 7: a low of 88 us after a fall is
    a break. Here a controller restarts inside a slot, so that the low of the
    slot runs into a break of 176 us. The packet behind it must be read."""
    b, data, after = await receiver(dut), [0, 0x5A, 0xF0, 0x81], [0, 0xC3, 0x3C]
    got = await two_packets(b, data, dict(cut=3), after)
    clean = [w for w in got if not w & 0x100]
    assert clean == slot_words(data[:3]) + slot_words(after), [hex(w) for w in got]


# Added with the fix, by a session that had read the program.
@cocotb.test()
async def cross_dmx512_rx_break_at_every_bit(dut):
    """FV-21 with the shortest break, 88 us, at every bit of the slot. The bit
    before the break is a 1, so the fall is the start of the break. The bit
    time is at one end of its range or the other: BLIND_SEED swaps them."""
    b = await receiver(dut)
    for n in range(2, 10):
        bit = (3.92, 4.08)[(n + SEED) % 2]
        cut = 1 << n - 2 | 1                    # bit n - 2 is the last one sent
        after = [0, 0xC3 ^ n, 0x3C]

        async def both():
            await play(b, [0, cut], bit=bit, cut=1, after=n)
            await play(b, after, bit=bit, brk=88)
            await b.wait(20)
        task, got = cocotb.start_soon(both()), []
        while not task.done() or await b.rx_level(0):
            got += await b.get(0, await b.rx_level(0))
        clean = [w for w in got if not w & 0x100]
        assert clean == slot_words([0]) + slot_words(after), (n, bit, [hex(w) for w in got])
        assert len(got) == 5, (n, bit, 'the cut slot is not reported')


@cocotb.test()
async def cross_dmx512_rx_old_mark(dut):
    """FV-78. A lighting desk in the sigrok recordings sends a mark after break
    of 4 us. The standard asks a receiver for 8. The program lost its packets."""
    b = await receiver(dut)
    for n in range(12):
        data = [0, 0, 255, 0x80]
        task = cocotb.start_soon(play(b, data, brk=308, mark=4, gap=n * .09))
        got = await b.get(0, len(data), 2000)
        await task
        await b.wait(10 + n * .13)
        assert got == slot_words(data), (n, [hex(w) for w in got])
