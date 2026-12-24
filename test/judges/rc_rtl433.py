#!/usr/bin/env python3
"""rtl_433 as the judge of programs/rc_encode, at the real rate.

    python3 test/judges/rc_rtl433.py

The chip sends remote control codes with a short pulse of 464 us, the value in
rtl_433's decoder 30, "Generic Remote SC226x EV1527" (on a PT2262 a resistor
sets it). rtl_433 gets the pulses of the pin, not stretched, and must print
the 12 tri-state digits of each of the four words of a code. It writes Z for a
floating digit. SEED picks other codes.
"""

import sys
import os
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'realrate')]
from board import Board, build, out, rng  # noqa: E402
from pulses import rtl_433, rtl_433_version  # noqa: E402

SHORT = 464
PAIR = {'0': 0b00, '1': 0b11, 'Z': 0b10}
ROUNDS = 6
# set x, 23 -> 22: a word of 23 pulses
WRONG = {5: 0x28020016}


def record(code, change=None):
    """The chip sends one code. Returns the pulses on its pin."""
    with Board() as b:
        b.load(0, 'rc_encode/rc_encode_tx.cham', SHORT, outs=[out(0)], change=change)
        b.start(0)
        b.wait_us(5 * SHORT)
        b.put(0, [sum(PAIR[c] << 2 * k for k, c in enumerate(code))])
        b.wait_us(4 * 128 * SHORT + 40 * SHORT)
        return b.pulses(out(0))


def main():
    build()
    print('judge:', rtl_433_version())
    r = rng('rc judge')
    codes = [''.join(r.choice('01Z') for _ in range(12)) for _ in range(ROUNDS)]
    with ThreadPoolExecutor(4) as pool:
        good = list(pool.map(record, codes[:ROUNDS - 1]))
        bad = pool.submit(record, codes[0], WRONG).result()
    failed = 0

    def line(ok, text):
        nonlocal failed
        failed += not ok
        print('ok  ' if ok else 'FAIL', text)
    for code, pulses in zip(codes, good):
        read = [m.get('tristate') for m in rtl_433(pulses, 30)]
        line(read == [code] * 4, f'chip sends {code}: rtl_433 reads {" ".join(map(str, read))}')
    # A short pulse that lasts as long as a long one, in the first word.
    code, pulses = codes[0], list(good[0])
    at = next(k for k, (v, w) in enumerate(pulses) if v and w < 2 * SHORT)
    pulses[at:at + 2] = [(1, 3 * SHORT), (0, SHORT)]
    read = [m.get('tristate') for m in rtl_433(pulses, 30)]
    line(read.count(code) == 3, f'control: one pulse of {code} too long: rtl_433 reads '
         + ' '.join(map(str, read)))
    read = [m.get('tristate') for m in rtl_433(bad, 30)]
    line(code not in read, f'control: one wrong word in the program (23 pulses): rtl_433 reads '
         f'{" ".join(map(str, read)) or "nothing"}')
    print('FAIL' if failed else 'PASS', f'{failed} wrong')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
