#!/usr/bin/env python3
"""multimon-ng as the judge of programs/morse, sender.

    python3 test/judges/morse_multimon.py

The chip keys a tone of 800 Hz, and multimon-ng's CW demodulator must print the
text. The chip runs 100 times faster than 20 words per minute, and the
recording is stretched 100 times before it becomes sound: 20 words per minute
take 150 s of computer time for one word. SEED picks other texts.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'realrate')]
from board import Board, asm, build, out, rng, ROOT  # noqa: E402
from pulses import multimon, multimon_version  # noqa: E402

SCALE = 100
UNIT = 60e3                     # us, 20 words per minute
RATE = 22050
PROGRAM = 'morse/morse_tx.cham'
START = 'PARIS PARIS '          # multimon-ng learns the speed from the first letters


def record(text, change=None):
    with Board() as b:
        b.load(0, PROGRAM, UNIT / SCALE / 24, outs=[out(0)], change=change)
        b.start(0)
        b.wait_us(5 * UNIT / SCALE)
        b.put(0, map(ord, text), poll_us=200)
        while b.levels(0)[0]:
            b.wait_us(1000)
        b.wait_us(30 * UNIT / SCALE)
        return [(v, w * SCALE) for v, w in b.pulses(out(0))]


def read(pulses):
    samples, t = [], 0
    for level, us in pulses:
        for _ in range(round(us * RATE / 1e6)):
            samples.append(level * 0.5 * math.sin(2 * math.pi * 800 * t / RATE))
            t += 1
    return ' '.join(multimon(samples, 'MORSE_CW').split())


def main():
    build()
    print('judge:', multimon_version())
    r = rng('morse judge')
    letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    failed = 0

    def line(ok, text):
        nonlocal failed
        failed += not ok
        print('ok  ' if ok else 'FAIL', text)
    order = r.sample(letters, 36)
    texts = [''.join(order[k:k + 6]) for k in range(0, 36, 6)]      # every letter and figure
    text = START + ' '.join(texts)
    good = record(text)
    got = read(good)
    line(got == text, f'chip sends "{text}": multimon-ng reads "{got}"')
    marks = [k for k, (v, w) in enumerate(good) if v]
    dash = next(k for k in marks[len(marks) // 2:] if good[k][1] > 2 * UNIT)
    damaged = list(good)
    damaged[dash] = (1, UNIT)
    got = read(damaged)
    line(got != text and len(got) == len(text), f'control: a dash cut to a dot: "{got}"')
    # The word of the table that holds A gets the one of N.
    prog = asm.assemble_file(os.path.join(ROOT, 'programs', PROGRAM))[0]
    table = prog.labels['table']
    got = read(record('PARIS PARIS PARIS', {table + 0x21: prog.words[table + 0x2E]}))
    line('PNRIS' in got and 'PARIS' not in got,
         f'control: one wrong word in the program (A is sent as N): "{got}"')
    print('FAIL' if failed else 'PASS', f'{failed} wrong')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
