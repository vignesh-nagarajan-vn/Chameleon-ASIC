#!/usr/bin/env python3
"""multimon-ng as the judge of programs/ax25, at 1200 bit/s.

    python3 test/judges/ax25_multimon.py [--frames]

The chip sends AX.25 frames with Bell 202 tones, at the real rate. Its tone pin
is a pulse density signal. A resistor and a capacitor would make audio of it;
here each audio sample is the mean of the pin over 1/22050 s. There is no
radio. multimon-ng's AFSK1200 demodulator must print the call signs and the
text of every frame. It drops frames with a wrong check sequence. --frames
prints the bits of the frame that test/test_cross_ax25_chip.py keeps. SEED
picks other frames.
"""

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'realrate')]
from board import Board, asm, bidir, build, host, out, rng, ROOT  # noqa: E402
from pulses import multimon, multimon_version  # noqa: E402

LINE, TONE, KEY = bidir(0), out(0), out(1)
RATE = 22050
KEPT = ('N0CALL-7', 'APRS', '>Chameleon~~')


def frame(source, target, text):
    """An unnumbered information frame, AX.25 2.2 section 3, without the check
    sequence. A command of version 2: the C bit is 1 in the target's address and
    0 in the source's (6.1.2)."""
    def address(call, last):
        name, _, number = call.partition('-')
        return bytes(ord(c) << 1 for c in name.ljust(6)) + bytes([
            last | int(number or 0) << 1])
    a = address(target, 0xE0) + address(source, 0x61)
    return a + b'\x03\xf0' + text.encode()


def host_words(data, flags=16):
    return [len(data) | flags - 1 << 16] + [
        int.from_bytes(data[k:k + 4], 'little') for k in range(0, len(data), 4)]


def record(frames, poly=0x1021, change=None):
    """The chip sends the frames. Returns the pulses of the tone, of the line
    while the transmitter is on, and the time on air in us."""
    with Board() as b:
        b.write(host.lane_addr(0, host.L_DIV), [round(60e6 / 1200 * 256)])
        b.write(host.lane_addr(0, host.L_CTRL), [host.lane_ctrl(16, stuff_n=5)])
        for offset, word in host.lane_crc_preset('a', 16, poly, 0xFFFF, 0xFFFF):
            b.write(host.lane_addr(0, offset), [word])
        size = len(b.load(0, 'ax25/ax25_tx.cham', 1, outs=[KEY], change=change).words)
        b.write(host.xbar_bidir_addr(LINE - 8), [host.route(host.src_lane(0),
                                                            host.src_engine(0, 0))])
        b.load(1, 'ax25/afsk_tone.cham', 1 / 15, base=size, outs=[None, TONE], ins=[LINE])
        b.start(1, 0)
        b.wait_us(1000)
        b.put(0, [w for f in frames for w in host_words(f)], poll_us=1000)
        assert b.until(KEY, 0, 5e6), 'the transmitter stays on'
        start = next(t for t, v in b.edges(KEY) if v)
        return b.pulses(TONE), b.pulses(LINE, start), b.us() - start


def audio(pulses):
    """The mean of the pin over every sample."""
    samples, total, left, step = [], 0, 1e6 / RATE, 1e6 / RATE
    for level, us in pulses:
        while us >= left:
            samples.append(((total + level * left) / step - 0.5) * 1.6)
            us, total, left = us - left, 0, step
        total += level * us
        left -= us
    return samples


def read(pulses):
    """[(source, target, text)]. The judge marks a command of version 2 with ^."""
    text = multimon(audio(pulses) + [0.0] * 4000, 'AFSK1200')
    found = re.findall(r'AFSK1200: fm (\S+) to (\S+) UI\^ pid=F0\n(.*)\n', text)
    return [(a, b.removesuffix('-0'), t) for a, b, t in found]


def main():
    build()
    print('judge:', multimon_version())
    r, failed = rng('ax25'), 0

    def line(ok, text):
        nonlocal failed
        failed += not ok
        print('ok  ' if ok else 'FAIL', text)
    letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    messages = [(''.join(r.choice(letters) for _ in range(6)) + f'-{r.randrange(1, 16)}',
                 ''.join(r.choice(letters) for _ in range(5)),
                 ''.join(chr(r.randrange(0x21, 0x7F)) for _ in range(r.randrange(8, 40))))
                for _ in range(4)]
    # The second `lane mode` turns stuffing on. Without it `~` looks like a flag.
    words = asm.assemble_file(os.path.join(ROOT, 'programs/ax25/ax25_tx.cham'))[0].words
    mode = next(k for k, w in enumerate(words) if w >> 27 == 11 and w & 0x7FFF == 0b0110101)
    with ThreadPoolExecutor(4) as pool:
        good = [pool.submit(record, [frame(*m) for m in messages[k:k + 2]]) for k in (0, 2)]
        kept = pool.submit(record, [frame(*KEPT)])
        poly = pool.submit(record, [frame(*KEPT)], 0x1001)
        stuff = pool.submit(record, [frame(*KEPT)], 0x1021, {mode: words[mode] ^ 16})
    for k, job in zip((0, 2), good):
        pulses, _, length = job.result()
        got = read(pulses)
        for m in messages[k:k + 2]:
            line(m in got, f'{m[0]} to {m[1]}: {m[2]}')
        line(len(got) == 2, f'{len(got)} frames in one transmission of {length / 1e6:.2f} s')
    pulses, bits, _ = kept.result()
    line(read(pulses) == [KEPT], f'the frame kept for the chip test: {KEPT[2]}')
    if '--frames' in sys.argv:
        print(''.join(str(v) * round(w * 1200 / 1e6) for v, w in bits))
    got = read(poly.result()[0])
    line(not got, f'control: one bit wrong in the CRC polynomial: {got or "nothing"}')
    got = read(stuff.result()[0])
    line(KEPT not in got, f'control: one wrong word in the program, no stuffing: {got or "nothing"}')
    print('FAIL' if failed else 'PASS', f'{failed} wrong')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
