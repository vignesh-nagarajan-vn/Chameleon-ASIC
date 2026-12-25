"""AC'97 through the chip pins (public draw #42), 16 times slower than the
real link: the chip is the controller and the codec on the same four wires."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, bits, number, rng, stack, named, refused

SIGROK_ID = 'ac97'
RATE = 15e6
SYNC, CLK, OUT, IN = LINES = tuple(bidir(k) for k in range(4))
CHANNELS = {'sync': 0, 'clk': 1, 'out': 2, 'in': 3}
CLASSES = ('slot-out-tag', 'slot-out-cmd-addr', 'slot-out-cmd-data', 'slot-out-03', 'slot-out-04',
           'slot-in-tag', 'slot-in-sts-addr', 'slot-in-sts-data', 'slot-in-03', 'slot-in-04',
           'warning', 'error')


def frame(slots):
    """256 bits: the tag with a valid bit for each slot, then the slots."""
    tag = [1] + [int(k in slots) for k in range(1, 13)] + [0, 0, 0]
    return tag + [v for k in range(1, 13) for v in bits(slots.get(k, 0), 20)]


def said(way, slots, read):
    valid = number([int(k in slots) for k in range(1, 13)])
    tag, address = 'slot-%s-tag' % way, 'slot-%s-%s-addr' % (way, 'cmd' if way == 'out' else 'sts')
    lines = [(tag, 'READY: 1'), (tag, 'VALID: %3x' % valid), (tag, 'CODEC: 0')]
    if way == 'out':
        lines.append((address, 'READ' if read else 'WRITE'))
    lines.append((address, 'ADDR: %2x' % (slots[1] >> 12 & 0x7F)))
    if way == 'in':
        lines.append((address, 'REQ:   0'))
    lines.append((address.replace('addr', 'data'), 'DATA: %4x' % (slots[2] >> 4)))
    return lines + [('slot-%s-0%d' % (way, k), '%05x' % slots[k]) for k in (3, 4)]


def check(samples, want):
    ann = named(SIGROK_ID, stack([(SIGROK_ID, {})], samples, RATE, CHANNELS), *CLASSES)
    # Two or more frames, all the same, and maybe the start of one more.
    n = len(want)
    assert len(ann) >= 2 * n, len(ann)
    for k in range(len(ann) // n):
        got = ann[k * n:k * n + n]
        assert sorted(got) == sorted(want), (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_ac97_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('ac97')
    read = r.randrange(2)
    register, value = 2 * r.randrange(64), 0 if read else r.randrange(1 << 16)
    out = {1: read << 19 | register << 12, 2: value << 4, 3: r.randrange(1 << 20),
           4: r.randrange(1 << 20)}
    back = {1: register << 12, 2: r.randrange(1 << 16) << 4, 3: r.randrange(1 << 20),
            4: r.randrange(1 << 20)}
    codec = await b.load(2, 'ac97/ac97_codec.cham', 1 / 15, base=0x80, outs=(CLK, IN),
                         ins=(SYNC, OUT), in_right=False, out_base=1, in_base=1)
    control = await b.load(3, 'ac97/ac97_controller.cham', 1 / 15, base=0x100, outs=(SYNC, OUT),
                           ins=(CLK, IN), in_right=False, in_base=1)
    sent, answer = frame(out), frame(back)
    # SYNC is high for 16 bits, from the last bit of the frame before.
    pairs = [int(k == 255 or k < 15) | v << 1 for k, v in enumerate(sent)]
    await b.spi.write(control.labels['out'], [
        sum(v << 2 * n for n, v in enumerate(pairs[k:k + 16])) for k in range(0, 256, 16)])
    await b.spi.write(codec.labels['out'], [
        sum(v << n for n, v in enumerate(answer[k:k + 16])) for k in range(0, 256, 16)])
    for prog in (codec, control):              # the host SPI reads one word ahead
        await b.spi.write(prog.labels['in'] + 16, [0])
    await b.start(3)
    await b.wait(2)
    begin = b.us()
    await b.start(2)
    b.begin = begin
    await b.get(2, 1)                          # the codec has a frame
    await b.get(3, 2)
    await b.wait(600)
    samples = b.samples(LINES, RATE)
    for prog, want in ((codec, sent), (control, answer)):
        words = await b.spi.read(prog.labels['in'], 16)
        assert [v for w in words for v in bits(w & 0xFFFF, 16)] == want, words
    want = said('out', out, read) + said('in', back, read)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('slot-in-04', '%05x' % (back[4] ^ 1))]))
    up = [t for t, v in b.edges(SYNC, b.begin)[1:] if v][1]
    at = up + (1 + 16 + 40 + 5) * 20 / 15      # a bit of slot 3
    dut._log.info(refused(check, b.samples(LINES, RATE, flip=[(OUT, at, at + 20 / 15)]), want))
