#!/usr/bin/env python3
"""Finds the seeds for board/examples/deeptest.py.

    python3 board/gates/choose.py CIRCUIT        blocks that can be used, and that see broken gates
    python3 board/gates/choose.py --check        do the blocks in deeptest.py still give their checksum?

A block can be used if the chip gives the same answers whatever the host's timing is, and
whatever was in the registers and the memory at power-up. That is tried on the Verilog, with
random times between all edges of the host. Then cover.cpp says which of 3,000 random broken
gates each block sees, and a block that sees nothing new is left out.
"""
import argparse
import array
import collections
import os
import random
import struct
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, '..', 'build')
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'examples')]
import deeptest                                                                         # noqa: E402

TRIALS = 64                                             # of each block, each with a host of another speed
PACES = (4, 6, 9, 14, 20, 30, 45, 70, 100, 250)         # clocks between two edges of the host while engines run
PAUSES = (0, 0, 500, 1500, 20000)                       # the longest time for which the host does something else
PINS = 0xFF7F                                           # all but MISO


def script(block, rng=None, pace=4, longest=0):
    """The block at the pins, as records of cover.cpp: with every time random, if there is an rng.
    And how many bits of the answers belong to each word."""
    half = 4

    def time():
        return half if rng is None else half + rng.randrange(2 * half)
    out, words, up = array.array('I'), [], 0x10000

    def pause():
        return rng.randrange(longest) if longest and rng.random() < .5 else 0

    def frame(head, data, count=0):
        out.extend((time(), up, 0))
        ui = 0
        for w, n in [(head, 24)] + [(w, 32) for w in data] + ([(0, 8)] if count else []):
            for i in range(n - 1, -1, -1):
                ui = (w >> i & 1) << 5
                out.extend((time(), up | ui, 0, time(), up | ui | 64, 0))
        for _ in range(32 * count):
            out.extend((time(), up, 128, time(), up | 64, 0))
        words.extend([32] * count)
        out.extend((time(), up, 0, 2 * half + time() + pause(), up | 128, 0))
    out.extend((20, 128, 0, 20, up | 128, 0))
    for writes, levels, reads in block:
        for address, data in writes:
            if address & 0x103F == 0x1008 and address < 0x1100:
                half = pace                                     # an engine starts
            frame(0x010000 | address, data)
        for ui in levels:
            ui = ui & 31 | (0xFF00 if ui & 256 else 0)          # a pull-up holds a pad that the chip does not drive
            for bit in (rng or random.Random(0)).sample([*range(5), *range(8, 16)], 13):      # one pin after the other
                if (ui ^ up) >> bit & 1:
                    up ^= 1 << bit
                    out.extend((time(), up | 128, 0))
            out.extend((3000 + (rng.randrange(3000) if rng else 0) + pause(), up | 128, PINS))
            words.append(1)
        half = 4
        for address, count in reads:
            frame(0x020000 | address, [], count)
        half = pace
    return out, words


def collect(raw, words):
    """The words that the host reads"""
    out, at = [], 0
    for n in words:
        if n == 1:
            out.append(raw[at])
        else:
            v = 0
            for b in raw[at:at + 32]:
                v = v << 1 | b >> 7
            out.append(v)
        at += n
    assert at == len(raw)
    return out


def checksum(answers, words):
    """As play() in deeptest.py makes it"""
    seen = bytearray()
    for a, bits in zip(answers, words):
        seen += bytes((a & 127, a >> 8)) if bits == 1 else a.to_bytes(4, 'big')
    return zlib.crc32(seen)


class Rtl:
    def __init__(self):
        self.process = subprocess.Popen([os.path.join(BUILD, 'rtl_pins')], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def play(self, records, words, power):
        self.process.stdin.write(struct.pack('<II', power, len(records) // 3) + records.tobytes())
        self.process.stdin.flush()
        raw = array.array('I')
        raw.frombytes(self.process.stdout.read(4 * sum(words)))
        return collect(raw, words)


def steady(rtl, block, trials=TRIALS):
    """The checksum of the answers, if they are the same whatever the host's timing is, and
    whatever was in the chip before. Else None."""
    known = None
    for k in range(trials):
        rng = random.Random(k)
        records, words = script(block, rng, rng.choice(PACES), rng.choice(PAUSES)) if k else script(block)
        out = rtl.play(records, words, 1 + k)
        known = known or out
        if out != known:
            break
    rtl.process.stdin.close()
    rtl.process.wait()
    return checksum(known, words) if out == known else None


def play_all(blocks, trials=TRIALS):
    """[a checksum, or None] for [(seed, block)], each with a chip of its own"""
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        return list(pool.map(lambda b: steady(Rtl(), b, trials), blocks))


def good(first, last):
    """(seed, checksum) of the blocks that can be used"""
    seeds = range(first, last)
    return [(s, right) for s, right in zip(seeds, play_all(deeptest.block(s) for s in seeds)) if right is not None]


def check():
    """The table in deeptest.py against the Verilog. With another program every block has to fail."""
    seeds, right = zip(*deeptest.SEEDS)
    found = play_all((deeptest.block(s) for s in seeds), 8)          # the full trials were run once, to choose them
    good = sum(a == b for a, b in zip(found, right))
    blocks = [deeptest.block(s) for s in seeds]
    for rounds in blocks:
        rounds[0][0][0][1][0] ^= 1 << 27                # another first instruction for the first engine
    noticed = sum(a != b for a, b in zip(play_all(blocks, 1), right))
    print('%d of %d blocks give the checksum in deeptest.py, with %d hosts of different speed each. With one bit of '
          'a program changed, %d do not' % (good, len(seeds), 8, noticed))
    return not good == noticed == len(seeds)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('circuit', nargs='?')
    a.add_argument('--first', type=int, default=1)
    a.add_argument('--last', type=int, default=230)
    a.add_argument('--faults', type=int, default=3000)
    a.add_argument('--check', action='store_true')
    o = a.parse_args()
    if o.check:
        return check()
    import check_cover
    import faults
    blocks = good(o.first, o.last)
    chosen = [(f['net'], f['value']) for f in faults.draw(o.circuit, o.faults, 'choose')[1]]
    with tempfile.TemporaryDirectory() as folder:
        files = []
        for seed, _ in blocks:
            files.append(os.path.join(folder, str(seed)))
            with open(files[-1], 'wb') as f:
                f.write(script(deeptest.block(seed))[0].tobytes())
        seen, _ = check_cover.cover(o.circuit, chosen, files)
    new = collections.Counter(seen.values())
    rows = ['(%d, 0x%08x)' % row for k, row in enumerate(blocks) if new[k]]
    print('%d of %d blocks can be used, %d see something new, %d of %d faults seen'
          % (len(blocks), o.last - o.first, len(rows), len(seen), len(chosen)))
    print('SEEDS = (' + ',\n         '.join(', '.join(rows[i:i + 5]) for i in range(0, len(rows), 5)) + ')')


if __name__ == '__main__':
    sys.exit(main())
