"""Maple bus through the chip pins (public draw #6). The chip sends a frame
(maple_tx) and receives the answer of a bench peripheral (maple_rx on two
engines). The roles differ only in the words, so it covers both ends."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import DrawBench, bidir, rng, stack, named, refused
from draw_links import pull_up

SIGROK_ID = 'maple_bus'
RATE = 24e6
A, B = bidir(0), bidir(1)
ODD, EVEN = 1, 2                       # engines: clock A with data B, and the reverse


def frame(command, to, sender, words):
    """Bytes in wire order: number of words, sender, recipient, command, data,
    check byte (XOR)."""
    data = [len(words), sender, to, command]
    for w in words:
        data += list(w.to_bytes(4, 'big'))
    check_byte = 0
    for v in data:
        check_byte ^= v
    return data + [check_byte]


def check(samples, frames):
    want = []
    for data in frames:
        names = ['size', 'source', 'dest', 'command'] + ['data'] * (len(data) - 5) + ['checksum']
        titles = {'size': 'Size', 'source': 'SrcAP', 'dest': 'DstAP', 'command': 'Cmd',
                  'data': 'Data', 'checksum': 'Cksum'}
        want += [('start', 'Start pattern')]
        want += [(n, '%s: %02X' % (titles[n], v)) for n, v in zip(names, data)]
        want += [('end', 'End pattern')]
    got = [g for g in named(SIGROK_ID, stack([(SIGROK_ID, {})], samples, RATE,
                                            {'sdcka': 0, 'sdckb': 1})) if g[0] != 'bit']
    assert got == want, (got, want)


async def peripheral(b, data, phase=0.195):
    """A peripheral's frame: each line change `phase` us apart."""
    async def put(pin, level):
        b.drive(pin, level)
        await b.wait(phase)
    b.drive(B, 1)
    await put(A, 0)
    for _ in range(4):
        await put(B, 0)
        await put(B, 1)
    await put(A, 1)
    stream = [v >> k & 1 for v in data for k in range(7, -1, -1)]
    for first, second in zip(stream[::2], stream[1::2]):
        await put(B, first)
        await put(A, 0)
        await put(B, 1)
        b.drive(A, second)
        await b.wait(phase / 2)
        await put(B, 0)
        await b.wait(phase / 2)
        b.drive(A, 1)
        await b.wait(0.02)
    await put(A, 1)                            # high for a full phase, also after a 0
    await put(B, 1)                            # end: a 1 bit on SDCKB's fall, then SDCKA twice low
    await put(B, 0)
    for level in (0, 1, 0, 1):
        await put(A, level)
    await put(B, 1)
    b.drive(A, None)
    b.drive(B, None)


async def start(b):
    prog = await b.load(0, 'maple_bus/maple_tx.cham', 1 / 15, outs=(A, B), out_right=False,
                        pull_bits=16)
    await b.spi.write(host.engine_addr(0, host.CFG0), [prog.labels['start']])
    rx = {}
    for engine, base, pins in ((ODD, 0x100, (A, B)), (EVEN, 0x200, (B, A))):
        rx[engine] = await b.load(engine, 'maple_bus/maple_rx.cham', 1 / 15, base=base, ins=pins,
                                  in_right=False, in_base=1)
        await b.spi.write(rx[engine].labels['ring'], [0] * 40)     # the SPI reads one word ahead
    await b.start(ODD, EVEN, 0)
    return prog, rx


async def send(b, prog, data):
    body, words = data[:-1], []
    for k in range(0, len(body), 4):
        words.append(int.from_bytes(bytes(body[k:k + 4]), 'big'))
    await b.spi.write(prog.labels['frame'], words + [data[-1]])
    await b.put(0, [len(words) - 1])


async def receive(b, rx, where):
    """The bytes of the next frame. `where` has the first ring word of each
    engine."""
    streams = []
    for engine, head, tail in ((ODD, 1, 2), (EVEN, 4, 1)):
        info = (await b.get(engine, 1))[0]
        end, free = info >> 5 & 63, (info & 31) + 1
        ring, at = rx[engine].labels['ring'], where[engine]
        words = await b.spi.read(ring + at, (end if end > at else 64) - at)
        if 0 < end <= at:                       # the frame goes on at the start of the ring
            words += await b.spi.read(ring, end)
        seen = [w >> k & 1 for w in words[:-1] for k in range(31, -1, -1)]
        seen += [words[-1] >> k & 1 for k in range(32 - free, 0, -1)]
        if engine == EVEN:                      # SDCKB falls once more if the first bit is 0
            head += 1 - streams[0][0]
        streams.append(seen[head:len(seen) - tail])
        where[engine] = end
    odd, even = streams
    assert len(odd) == len(even) and len(odd) % 4 == 0, (len(odd), len(even))
    stream = [v for pair in zip(odd, even) for v in pair]
    data = [int(''.join(map(str, stream[k:k + 8])), 2) for k in range(0, len(stream), 8)]
    total = 0
    for v in data:
        total ^= v
    assert total == 0 and len(data) == 4 * data[0] + 5, data
    return data


def frames(r):
    return (frame(9, 0x20, 0x00, [0x01000000]),
            frame(8, 0x00, 0x20, [0x01000000] + [r.randrange(1 << 32) for _ in range(2)]))


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_maple_exchange(dut):
    """Get condition and its answer, then the same exchange again."""
    b, r = DrawBench(dut, await reset(dut)), rng('exchange')
    pull_up(b, A, B)
    prog, rx = await start(b)
    where, seen = {ODD: 0, EVEN: 0}, []
    for _ in range(2):
        request, answer = frames(r)
        await send(b, prog, request)
        assert await receive(b, rx, where) == request
        await peripheral(b, answer)
        got = await receive(b, rx, where)
        assert got == answer, (got, answer)
        seen += [request, answer]
    samples = b.samples((A, B), RATE)
    check(samples, seen)
    # 2 Mbit/s: 15 ticks for two bits. Falls of SDCKA inside the first word.
    falls = [t for t, v in b.edges(A) if not v][1:17]
    assert abs((falls[-1] - falls[0]) / 15 - 1.0) < 0.2, falls


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_maple_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('negative')
    pull_up(b, A, B)
    prog, rx = await start(b)
    request, _ = frames(r)
    await send(b, prog, request)
    got = await receive(b, rx, {ODD: 0, EVEN: 0})
    assert got == request
    check(b.samples((A, B), RATE), [request])
    wrong = list(request)
    wrong[1] ^= 1
    dut._log.info(refused(check, b.samples((A, B), RATE), [wrong]))
    fall = [t for t, v in b.edges(A) if not v][6]
    dut._log.info(refused(check, b.samples((A, B), RATE, flip=[(B, fall - 0.05, fall + 0.1)]),
                          [request]))


@cocotb.test(timeout_time=20, timeout_unit='ms')
async def chip_maple_ring_end(dut):
    """Two frames of 70 data words, 36 words of the ring each, then a short one.
    The second long one goes over the end of the ring. The host reads each frame
    before the next. The 16 words behind each ring stay as they were (FV-91)."""
    b, r = DrawBench(dut, await reset(dut)), rng('ring end')
    pull_up(b, A, B)
    prog, rx = await start(b)
    mark = [0x5A5A0000 + k for k in range(16)]
    for engine in (ODD, EVEN):
        await b.spi.write(rx[engine].labels['ring'] + 40, [0] * 24 + mark + [0])
    where = {ODD: 0, EVEN: 0}
    request = frame(12, 0x20, 0x00, [r.randrange(1 << 32) for _ in range(70)])
    await send(b, prog, request)
    await b.wait(1100)
    assert await receive(b, rx, where) == request
    answer = frame(8, 0x00, 0x20, [r.randrange(1 << 32) for _ in range(70)])
    await peripheral(b, answer)
    await b.wait(5)
    for engine in (ODD, EVEN):
        behind = await b.spi.read(rx[engine].labels['ring'] + 64, 16)
        written = [k for k in range(16) if behind[k] != mark[k]]
        assert not written, f'engine {engine} wrote {len(written)} words behind its ring: {written}'
    assert where == {ODD: 36, EVEN: 36}, where
    assert await receive(b, rx, where) == answer
    assert where == {ODD: 8, EVEN: 8}, where
    last, _ = frames(r)
    await send(b, prog, last)
    assert await receive(b, rx, where) == last
