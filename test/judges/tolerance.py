#!/usr/bin/env python3
"""How far off may the times be? Each judge against sigrok's decoder.

    python3 test/judges/tolerance.py

One recorded message of the chip for each protocol is made faster and slower,
all times by the same factor. Both judges get the same pulses. The script
prints the range around 1 in which each of them still reads the same message.
"""

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'realrate')]
import guest  # noqa: E402
import ir_kernel  # noqa: E402
import morse_multimon  # noqa: E402
import rc_rtl433  # noqa: E402
from board import build  # noqa: E402
from pulses import rtl_433  # noqa: E402
from run import notes, writable_samplenum  # noqa: E402

FACTORS = [x / 100 for x in (50, 55, 60, 65, 70, 75, 80, 85, 88, 90, 92, 94, 96, 98, 100,
                             102, 104, 106, 108, 110, 112, 115, 120, 125, 130, 135, 140, 150)]
IR = {'nec': ('ir_nec', {'polarity': 'active-low'}, (6, 7, 8, 9)),
      'rc5': ('ir_rc5', {'protocol': 'extended'}, (5, 6)),
      'rc6': ('ir_rc6', {'polarity': 'active-low'}, (5, 6)),
      'sirc': ('ir_sirc', {}, (4, 5))}


def sampled(pulses, rate):
    out, t = [], 0
    for level, us in pulses:
        t += us
        out += [level] * (round(t * rate / 1e6) - len(out))
    return out


def sigrok(decoder, pulses, options, rows, rate, channel):
    try:
        ann = notes(decoder, sampled(pulses, rate), rate, {channel: 0}, **options)
    except Exception as error:
        return repr(error)
    return [t[0] for row, t in ann if row in rows]


def around(read):
    """The range of factors around 1 with the answer that 1 gives."""
    want = read[1.0]
    assert want, 'the judge does not read the message itself'
    ends = []
    for way in (-1, 1):
        k = FACTORS.index(1.0)
        while 0 <= k + way < len(FACTORS) and read[FACTORS[k + way]] == want:
            k += way
        ends.append(FACTORS[k])
    return '%.2f to %.2f' % tuple(ends)


def main():
    build()
    writable_samplenum()
    with ThreadPoolExecutor(3) as pool:
        ir = {n: pool.submit(ir_kernel.send, n, None, ir_kernel.first(n)) for n in IR}
        rc = pool.submit(rc_rtl433.record, '01Z01Z01Z01Z')
        cw = pool.submit(morse_multimon.record, morse_multimon.START + 'Q7')
        ir = {n: f.result()[1][0] for n, f in ir.items()}
        rc, cw = rc.result(), cw.result()
    files, rows = {}, []
    for n, train in ir.items():
        for f in FACTORS:
            files[f'/in/{n}_{f}'] = ''.join(
                f'{"space" if k & 1 else "pulse"} {round(w * f)}\n' for k, w in enumerate(train))
    files['/in/list'] = '\n'.join(x[4:] for x in files) + '\n'
    files['/in/codes'] = ''
    _, text = guest.run(ir_kernel.SCRIPT, files, [
        'rc-core', 'ir-nec-decoder', 'ir-rc5-decoder', 'ir-rc6-decoder', 'ir-sony-decoder',
        'rc-loopback'], ['ir-ctl', 'ir-keytable'])
    kernel = {}
    for block in text.split('SEND ')[1:]:
        name, rest = block.split('MAKE ')[0].split('\n', 1)
        kernel[name] = re.findall(r'lirc protocol\((\w+)\): scancode = (0x[0-9a-f]+)', rest)
    for n, (decoder, options, wanted) in IR.items():
        rows.append((decoder, 'Linux kernel', around({f: kernel[f'{n}_{f}'] for f in FACTORS}),
                     around({f: sigrok(decoder, [(1, 2e4)] + [
                         (k & 1, w * f) for k, w in enumerate(ir[n])] + [(1, 5e4)],
                         options, wanted, 1e6, 'ir') for f in FACTORS})))
    scaled = {f: [(v, w * f) for v, w in rc] for f in FACTORS}
    rows.append(('rc_encode', 'rtl_433', around(
        {f: [m.get('tristate') or m.get('data') for m in rtl_433(p, 30)]
         for f, p in scaled.items()}),
        around({f: sigrok('rc_encode', p, {}, range(5), 1e5, 'data')
                for f, p in scaled.items()})))
    scaled = {f: [(v, w * f) for v, w in cw] for f in FACTORS}
    rows.append(('morse', 'multimon-ng', around(
        {f: morse_multimon.read(p)[-4:] for f, p in scaled.items()}),
        around({f: sigrok('morse', p, {'timeunit': 0.06}, (4,), 2e3, 'data')
                for f, p in scaled.items()})))
    for row in rows:
        print('%-10s %-13s %s   sigrok %s' % row)


if __name__ == '__main__':
    main()
