#!/usr/bin/env python3
"""rtl_433 as the judge of programs/ook_sensor, at the real rate.

    python3 test/judges/weather_rtl433.py [--frames]

The chip plays two weather sensors of two makers, with one program and two
tables that are in its memory at the same time: an AcuRite 609TXC (the gap
carries the bit, a sum as checksum) and a Fine Offset WH2 (the mark carries
the bit, a CRC-8). rtl_433 gets the pulses of the pin with all its default
decoders on, and must name the sensor, its id, temperature and humidity.
There is no radio: the pin is the signal that keys a 433 MHz transmitter.
--frames prints the frames for test/test_cross_ook_sensor_chip.py. SEED picks
other readings.
"""

import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'realrate')]
from board import Board, build, out, rng  # noqa: E402
from pulses import rtl_433, rtl_433_version  # noqa: E402

TABLES = (0x100, 0x110)


def symbol(mark, gap):
    return mark | gap << 16


def acurite(ident, tenths, humidity, crc=None):
    data = [ident, 0x20 | tenths >> 8 & 15, tenths & 255, humidity]
    data.append(sum(data) & 255 if crc is None else crc)
    return (symbol(500, 1000), symbol(500, 2000), 0, symbol(500, 8900), 40, 3), data


def fine_offset(ident, tenths, humidity, crc=None):
    t = -tenths | 0x800 if tenths < 0 else tenths               # sign and magnitude
    data = [0x40 | ident >> 4, (ident & 15) << 4 | t >> 8, t & 255, humidity]
    c = 0
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = (c << 1 ^ (0x131 if c & 128 else 0)) & 255
    return (symbol(1524, 1036), symbol(544, 1036), 0, symbol(0, 30000), 48, 2), \
        [0xFF] + data + [c if crc is None else crc]


def table(settings, data):
    data = data + [0] * (-len(data) % 4)
    return list(settings) + [int.from_bytes(bytes(data[k:k + 4]), 'big')
                             for k in range(0, len(data), 4)]


def record(readings, change=None):
    """Sends each (sensor, frame) in turn. Returns the pulses of each."""
    with Board() as b:
        b.load(0, 'ook_sensor/ook_sensor.cham', 1, outs=[out(0)], change=change, out_right=False)
        b.start(0)
        result = []
        for k, frame in enumerate(readings):
            b.write(TABLES[k % 2], table(*frame))
            b.wait_us(50e3)
            start = b.us()
            b.put(0, [TABLES[k % 2]])
            idle = 0
            while idle < 60e3:
                b.wait_us(10e3)
                e = b.edges(out(0), start)
                idle = b.us() - e[-1][0] if len(e) > 1 else 0
            result.append(b.pulses(out(0), start))
        return result


def readings(name):
    """Two readings of each sensor, the makers in turn: (model, values, frame)."""
    r, result = rng('weather ' + name), []
    for _ in range(2):
        for make, model in ((acurite, 'Acurite-609TXC'), (fine_offset, 'Fineoffset-WH2')):
            ident, tenths, hum = r.randrange(1, 256), r.randrange(-300, 500), r.randrange(10, 99)
            result.append((model, (ident, tenths / 10, hum), make(ident, tenths, hum)))
    return result


def main():
    build()
    print('judge:', rtl_433_version())
    failed = 0

    def line(ok, text):
        nonlocal failed
        failed += not ok
        print('ok  ' if ok else 'FAIL', text)

    def read(pulses):
        """What rtl_433 says: a set, because a sensor repeats itself."""
        return {(m['model'], m.get('id'), m.get('temperature_C'), m.get('humidity'))
                for m in rtl_433(pulses)}
    sent = readings('good')
    a, w = acurite(77, 215, 40), fine_offset(77, 215, 40)
    broken = [acurite(77, 215, 40, crc=a[1][4] ^ 1), fine_offset(77, 215, 40, crc=w[1][5] ^ 1)]
    with ThreadPoolExecutor(4) as pool:
        good = [pool.submit(record, [f for _, _, f in sent[k:k + 2]]) for k in (0, 2)]
        bad = pool.submit(record, broken)
        wrong = pool.submit(record, [a, w], WRONG)
        good = [p for f in good for p in f.result()]
        bad, wrong = bad.result(), wrong.result()
    for (model, (i, t, h), frame), pulses in zip(sent, good):
        got = read(pulses)
        if '--frames' in sys.argv:
            print(model, i, t, h, bytes(frame[1]).hex())
        line(got == {(model, i, t, h)}, f'{model} id {i}, {t} C, {h} %: rtl_433 reads '
             + '; '.join(' '.join(map(str, g)) for g in got))
    for name, runs in (('a wrong checksum', bad), ('one wrong word in the program', wrong)):
        for model, pulses in zip(('Acurite-609TXC', 'Fineoffset-WH2'), runs):
            got = read(pulses)
            line(not any(g[0] == model for g in got), f'control: {name}, {model}: rtl_433 reads '
                 + ('; '.join(' '.join(map(str, g)) for g in got) or 'nothing'))
    print('FAIL' if failed else 'PASS', f'{failed} wrong')
    return bool(failed)


# The control program takes two bits at a time from the data in place of one.
def _wrong():
    from board import ROOT, asm
    prog = asm.assemble_file(os.path.join(ROOT, 'programs/ook_sensor/ook_sensor.cham'))[0]
    k = next(k for k, w in enumerate(prog.words) if w >> 27 == 6 and w >> 15 & 7 == 2)
    return {k: prog.words[k] + 1}               # out x, 1 -> out x, 2


WRONG = _wrong()

if __name__ == '__main__':
    sys.exit(main())
