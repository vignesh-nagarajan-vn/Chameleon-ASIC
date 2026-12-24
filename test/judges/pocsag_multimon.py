#!/usr/bin/env python3
"""multimon-ng as the judge of programs/pocsag, at 1200 and 2400 bit/s.

    python3 test/judges/pocsag_multimon.py [--frames]

The chip sends pages at the real rate. Its data pin, 1 = the lower frequency,
becomes the output of an FM receiver: -0.5 for a 1 and 0.5 for a 0. There is
no radio here. multimon-ng must print the address, the function and the text
of every page. --frames prints the code words of the fixed page that
test/test_cross_pocsag_chip.py keeps, and those of each rate. SEED picks other pages.
"""

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'realrate')]
from board import Board, asm, build, host, out, rng, ROOT  # noqa: E402
from pulses import multimon, multimon_version  # noqa: E402

DATA, KEY = out(0), out(1)
RATE = 22050
KEPT = (1234567, 3, 'HELLO PAGER')


def page(address, function, text, numeric=False):
    """Host words of one page: the address word, then 20 bits a word."""
    words = [(address >> 3) << 13 | function << 11 | 8 | address & 7]
    if numeric:
        bits = [('0123456789*U -)('.index(c) >> k) & 1 for c in text for k in range(4)]
        fill = [0, 0, 1, 1]                                     # spaces
    else:
        bits = [ord(c) >> k & 1 for c in text for k in range(7)]
        fill = [0]
    while len(bits) % 20:
        bits += fill[:20 - len(bits) % 20]
    for k in range(0, len(bits), 20):
        words.append(1 << 31 | sum(b << 30 - i for i, b in enumerate(bits[k:k + 20])))
    return words


def record(baud, words, change=None, crc_poly=0x369):
    with Board() as b:
        b.write(host.lane_addr(0, host.L_DIV), [round(60e6 / baud * 256)])
        b.write(host.lane_addr(0, host.L_CTRL), [host.lane_ctrl(10)])
        for offset, word in host.lane_crc_preset('a', 10, crc_poly, 0, 0):
            b.write(host.lane_addr(0, offset), [word])
        b.load(0, 'pocsag/pocsag_tx.cham', 1, outs=[KEY], change=change)
        b.write(host.xbar_out_addr(DATA), [host.route(host.src_lane(0))])
        b.start(0)
        b.wait_us(100)
        b.put(0, words, poll_us=1000)
        assert b.until(KEY, 0, 40 * 544e6 / baud), 'the transmitter stays on'
        start = [t for t, v in b.edges(KEY) if v][0]
        return b.pulses(DATA, start), b.us() - start


def code_words(pulses, baud):
    """Everything after the preamble, as 32-bit words in hex."""
    bits = ''.join(str(v) * round(w * baud / 1e6) for v, w in pulses)
    bits = bits[bits.index(f'{0x7CD215D8:032b}'):]
    return ['%08x' % int(bits[k:k + 32], 2) for k in range(0, len(bits) - 31, 32)]


def read(pulses, baud, *options):
    samples, t, n = [0.0] * 2000, 0, 0
    for level, us in pulses:
        t += us
        samples += [-0.5 if level else 0.5] * (round(t * RATE / 1e6) - n)
        n = round(t * RATE / 1e6)
    text = multimon(samples + [0.0] * 4000, f'POCSAG{baud}', *options)
    return re.findall(r'POCSAG\d+: Address:\s*(\d+)\s+Function: (\d)(?:\s+(\w+):\s+(.*?))?\s*$',
                      text, re.M)


def messages(name):
    """Three pages at 2400 bit/s, two at 1200: a second of chip
    time takes the computer about a minute."""
    r = rng('pocsag ' + name)
    letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz 0123456789'
    result = []
    for n in {'1200': [20], '2400': [25, 40]}[name]:
        text = ''.join(r.choice(letters) for _ in range(n)).strip()
        result.append((r.randrange(8, 1 << 21), 3, text, False))
    text = ''.join(r.choice('0123456789') for _ in range(10))
    result.insert(1, (r.randrange(8, 1 << 21), 0, text, True))
    return result


def main():
    build()
    print('judge:', multimon_version())
    failed = 0

    def line(ok, text):
        nonlocal failed
        failed += not ok
        print('ok  ' if ok else 'FAIL', text)
    rates = (1200, 2400)
    words = asm.assemble_file(os.path.join(ROOT, 'programs/pocsag/pocsag_tx.cham'))[0]
    mask = next(k for k, w in enumerate(words.words) if w & 0xFFFF == 0xE299 and w >> 27 == 18)
    one = [w for m in messages('1200')[:1] for w in page(*m)]
    with ThreadPoolExecutor(4) as pool:
        good = [pool.submit(record, baud, [w for m in messages(str(baud)) for w in page(*m)])
                for baud in rates]
        poly = pool.submit(record, 2400, one, None, 0x36B)
        parity = pool.submit(record, 2400, one, {mask: words.words[mask] ^ 0x0F3C})
        good, poly, parity = [f.result() for f in good], poly.result()[0], parity.result()[0]
    for baud, (pulses, length) in zip(rates, good):
        if '--frames' in sys.argv:
            print(*code_words(pulses, baud))
        got = read(pulses, baud)
        want = [(str(a), str(f), 'Numeric' if n else 'Alpha', text)
                for a, f, text, n in messages(str(baud))]
        got = [(a, f, k, t.split('<')[0].rstrip()) for a, f, k, t in got]
        for w in want:
            line(w in got, f'{baud} bit/s, address {w[0]}, {w[2]}: "{w[3]}"')
        line(len(got) == len(want), f'{baud} bit/s: {len(got)} pages in {length / 1e6:.2f} s')
    pulses, _ = record(2400, page(*KEPT))
    got = read(pulses, 2400)
    line([g[:2] + g[3:] for g in got] == [(str(KEPT[0]), str(KEPT[1]), KEPT[2])],
         f'the page kept for the chip test: "{KEPT[2]}"')
    if '--frames' in sys.argv:
        print(*code_words(pulses, 2400))
    text = messages('1200')[0][2]

    def clean(pulses):
        """Does the judge give the text with its error correction off?"""
        return [t for _, _, _, t in read(pulses, 2400, '-b', '0') if text in t]
    good_one = record(2400, one)[0]
    line(clean(good_one), 'one page again, with the error correction of the judge off')
    line(not clean(poly), 'control: one bit wrong in the lane\'s polynomial: no text')
    line(not clean(parity), 'control: one wrong word in the program, the parity mask: no text')
    print('FAIL' if failed else 'PASS', f'{failed} wrong')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
