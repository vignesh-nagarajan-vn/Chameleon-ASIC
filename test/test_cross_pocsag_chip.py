"""POCSAG transmitter (programs/pocsag) through the chip pins, 1000 times
faster than 1200 bit/s.

The pages of cross_pocsag_judged were sent by the chip at the real rate and
read by multimon-ng (test/judges/pocsag_multimon.py). Its code words are kept
here, so this file needs no other program. The receiver below knows the
standard (ITU-R M.584) and nothing of the program: it finds the
synchronisation, divides every code word by the generator polynomial, checks
the parity and the frame of each address, and reads the text."""

import os

import cocotb
from cocotb.triggers import ClockCycles

from test import reset, ROOT
from blind_bench import CLOCK_PS, Bench, out, rng
from chameleon import asm, host

SCALE = 1000
BIT = 50 * CLOCK_PS / 1e6 * SCALE       # 833.3 us of protocol time, 50 clocks
DATA, KEY = out(0), out(1)
SYNC, IDLE = 0x7CD215D8, 0x7A89C197

# Address 1234567, function 3, "HELLO PAGER". Read by multimon-ng 1.3.0.
JUDGED = (1234567, 3, 'HELLO PAGER')
JUDGED_WORDS = [0x4B5A1A25, 0x89A2634D, 0xCCF905DE, 0xC160F7C9, 0x9A2944D3]


def page(address, function, text):
    """Host words: the address word, then 20 bits of 7-bit characters each."""
    bits = [ord(c) >> k & 1 for c in text for k in range(7)]
    bits += [0] * (-len(bits) % 20)
    words = [(address >> 3) << 13 | function << 11 | 8 | address & 7]
    for k in range(0, len(bits), 20):
        words.append(1 << 31 | sum(b << 30 - i for i, b in enumerate(bits[k:k + 20])))
    return words


async def lane(spi, poly=0x369):
    """The settings of lane 0."""
    await spi.write(host.lane_addr(0, host.L_DIV), [round(60e6 / 1.2e6 * 256)])
    await spi.write(host.lane_addr(0, host.L_CTRL), [host.lane_ctrl(10)])
    for offset, word in host.lane_crc_preset('a', 10, poly, 0, 0):
        await spi.write(host.lane_addr(0, offset), [word])


async def setup(dut, poly=0x369):
    b = Bench(dut, await reset(dut), scale=SCALE)
    await lane(b.spi, poly)
    await b.load(0, 'pocsag/pocsag_tx.cham', SCALE / 15, outs=[KEY])
    await b.spi.write(host.xbar_out_addr(DATA), [host.route(host.src_lane(0))])
    await b.start(0)
    return b


async def send(b, words):
    """Queue the words and wait until the transmitter is off again."""
    start = b.us()
    await b.put(0, words)
    assert await b.until(KEY, 0, timeout=5 * 544 * BIT) is not None, 'the transmitter stays on'
    return start


def line_bits(b, start):
    """The bits while the transmitter is on. Every edge is on the bit grid."""
    on = [t for t, v in b.edges(KEY, start) if v and t > start][0]
    off = [t for t, v in b.edges(KEY, start) if not v and t > on][0]
    edges = [(t, v) for t, v in b.edges(DATA, start) if on < t <= off]
    first = edges[0][0] - BIT                       # the idle line is 1, as the first bit
    for t, _ in edges:
        off_grid = abs((t - first) / BIT - round((t - first) / BIT))
        assert off_grid < 0.05, 'an edge %.2f bits off' % off_grid
    level, bits = 1, []
    for (t, v), (u, _) in zip([(first, 1)] + edges, edges + [(off, 0)]):
        bits += [v] * round((u - t) / BIT)
    return bits


def receive(bits):
    """[(address, function, text)] and the code words of each batch."""
    assert bits[:576] == [1, 0] * 288, 'the preamble'
    bits, batches, pages, message = bits[576:], [], [], False
    # The transmitter goes off a moment after the last bit.
    assert len(bits) % 544 <= 1, '%d bits after the preamble' % len(bits)
    words = [int(''.join(map(str, bits[k:k + 32])), 2) for k in range(0, len(bits) - 31, 32)]
    for k in range(0, len(words), 17):
        assert words[k] == SYNC, 'batch %d starts with %08x' % (k // 17, words[k])
        batches.append(words[k + 1:k + 17])
        for slot, word in enumerate(batches[-1]):
            rest = word >> 1
            for n in range(30, 9, -1):
                if rest >> n & 1:
                    rest ^= 0b11101101001 << n - 10
            assert rest == 0 and bin(word).count('1') % 2 == 0, 'code word %08x' % word
            if word == IDLE:
                pages.append(None)
                message = False
            elif word >> 31:
                message = True
                assert pages and pages[-1] is not None, 'a message word without an address'
                pages[-1][2].extend(word >> 30 - n & 1 for n in range(20))
            else:
                # M.584-2, 1.2: an idle word between a message and an address.
                assert not message, 'no idle word after a message'
                pages.append(((word >> 13 & 0x3FFFF) << 3 | slot >> 1, word >> 11 & 3, []))
    result = []
    for address, function, data in filter(None, pages):
        text = ''.join(chr(sum(data[k + n] << n for n in range(7)))
                       for k in range(0, len(data) - 6, 7))
        result.append((address, function, text.rstrip('\0')))
    return result, batches


@cocotb.test()
async def cross_pocsag_idle(dut):
    """Started without a host word: the transmitter is off and the line is 1.
    This test loads the chip without Bench, so that scripts/lane_matrix.py can
    read the lane's settings from it."""
    spi = await reset(dut)
    await lane(spi)
    prog = asm.assemble_file(os.path.join(ROOT, 'programs/pocsag/pocsag_tx.cham'))[0]
    await spi.write(prog.base, prog.words)
    await spi.write(host.engine_addr(0, host.CFG0), host.cfg_words(prog.config(), 0x100))
    await spi.write(host.xbar_out_addr(1), [host.route(host.src_engine(0, 0))])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
    await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    await ClockCycles(dut.clk, 500)
    assert (int(dut.uo_out.value) >> 1 & 1, int(dut.uo_out.value) & 1) == (0, 1)


@cocotb.test()
async def cross_pocsag_judged(dut):
    """The page that multimon-ng has read, code word by code word."""
    b = await setup(dut)
    start = await send(b, page(*JUDGED))
    pages, batches = receive(line_bits(b, start))
    assert pages == [JUDGED]
    assert batches == [[IDLE] * 14 + JUDGED_WORDS[:2], JUDGED_WORDS[2:] + [IDLE] * 13], \
        [' '.join('%08x' % w for w in x) for x in batches]


@cocotb.test()
async def cross_pocsag_random(dut):
    """Two random pages queued together: each address waits for its frame, and
    both texts are whole."""
    b, r = await setup(dut), rng('pocsag')
    letters = [chr(c) for c in range(0x20, 0x7F)]
    pages = [(r.randrange(8, 1 << 21), r.randrange(4),
              ''.join(r.choice(letters[1:]) for _ in range(r.randrange(1, 24)))) for _ in range(2)]
    start = await send(b, [w for p in pages for w in page(*p)])
    got, _ = receive(line_bits(b, start))
    assert got == pages, (got, pages)


@cocotb.test()
async def cross_pocsag_next_page_at_once(dut):
    """FV-61. A page follows a message whose last code word stands just before
    the frame of its address. There is an idle code word between them, and the
    address goes into the second half of its frame, or into the next batch. An
    address needs no idle word after another address."""
    b = await setup(dut)
    for text, second, slot in (('ABCDEFGH', 0x2002, 5), ('ABCDEFGHIJK', 0x2002, 16 + 4)):
        sent = [(0x1000, 3, text), (second, 1, 'NEXT')]
        start = await send(b, [w for p in sent for w in page(*p)])
        pages, batches = receive(line_bits(b, start))
        assert pages == sent, pages
        words = [w for x in batches for w in x]
        assert words[slot - 1] == IDLE and words[slot] >> 13 == 0x2002 >> 3, slot
        await b.wait(40 * BIT)
    sent = [(0x1000, 1, ''), (0x2000, 2, '')]
    start = await send(b, [w for p in sent for w in page(*p)[:1]])
    pages, batches = receive(line_bits(b, start))
    assert pages == sent and IDLE not in batches[0][:2]


@cocotb.test()
async def cross_pocsag_full_batch(dut):
    """A page that ends with the last code word of a batch: a batch of idle
    words follows and ends it. Then the transmitter is off, and a new page
    starts with a new preamble."""
    b = await setup(dut)
    sent = (0x1000 | 6, 3, 'ABCDEFGH')          # frame 6: 4 slots, 1 + 3 words
    start = await send(b, page(*sent))
    pages, batches = receive(line_bits(b, start))
    assert pages == [sent]
    assert batches[0][12] != IDLE and batches[0][15] != IDLE and batches[1] == [IDLE] * 16
    await b.wait(40 * BIT)
    sent = (0x1000, 0, 'A')
    start = await send(b, page(*sent))
    pages, batches = receive(line_bits(b, start))
    assert pages == [sent] and len(batches) == 1


@cocotb.test()
async def cross_pocsag_negative(dut):
    """The receiver above must notice one wrong bit on the line, and a lane
    with a wrong polynomial."""
    b = await setup(dut, poly=0x36B)
    start = await send(b, page(0x1000, 3, 'HI'))
    for bits in (line_bits(b, start), None):
        try:
            if bits is None:
                b = await setup(dut)
                start = await send(b, page(0x1000, 3, 'HI'))
                bits = line_bits(b, start)
                assert receive(bits)[0] == [(0x1000, 3, 'HI')]
                bits[576 + 32 + 9] ^= 1
            receive(bits)
        except AssertionError as error:
            assert 'code word' in str(error) or 'batch 0' in str(error), error
        else:
            raise RuntimeError('a wrong code word passed')
