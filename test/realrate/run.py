#!/usr/bin/env python3
"""Slow protocols at their real rate, judged by sigrok.

    python3 test/realrate/run.py                 # all of them, on 3 cores
    python3 test/realrate/run.py ir_nec morse    # some of them
    python3 test/realrate/run.py --page          # and writes docs/real-rate.md

The protocol's chip tests run faster than the standard, because its messages
take a tenth of a second or more. Here the divider is the one for the nominal
rate, in the Verilator model of board.py. A program of the chip sends one real
message. A sigrok decoder reads the pin at the nominal rate, and the chip's own
receiver, if there is one, hears the same pin on a second engine.
SEED picks other messages. JOBS sets the number of simulations at a time.
"""

import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from board import Board, bidir, build, out, rng, ui, ROOT  # noqa: E402
from chameleon import oracle  # noqa: E402

PAGE = os.path.join(ROOT, 'docs', 'real-rate.md')
TX, RX = out(0), ui(0)
LEFT = dict(out_right=False, in_right=False)


def notes(decoder, samples, rate, channels, **options):
    """[(annotation row, texts)]"""
    return [(row, texts) for _, _, (row, texts) in
            oracle.decode(decoder, samples, rate, channels, options, annotations=True)]


def writable_samplenum():
    """sigrok's ir_nec assigns samplenum to place one annotation, which
    pysigrok made read-only. As in libsigrokdecode, the value holds until the
    next wait() and the read position does not move."""
    cls = oracle.get_decoder('ir_nec')

    def get(self):
        at, value = getattr(self, '_assigned', (None, None))
        return value if at == self.input.samplenum else self.input.samplenum
    cls.samplenum = property(get, lambda self, value: setattr(
        self, '_assigned', (self.input.samplenum, value)))


def infrared(name, tick, words, decoder, options, load, us, rx_words):
    """One frame from the sender to sigrok and to the chip's receiver."""
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, name + '_tx.cham', tick, outs=[TX], **load).words)
    b.load(1, name + '_rx.cham', tick, base=size, ins=[RX], **load)
    b.start(1, 0)
    b.wait_us(10e3)
    b.put(0, words)
    b.wait_us(us)
    got = b.get(1, rx_words, 40e3)
    return b, notes(decoder, b.samples([TX], 1e6), 1e6, {'ir': 0}, **options), got


def ir_nec(r):
    writable_samplenum()
    a, c = r.randrange(256), r.randrange(256)
    b, ann, got = infrared('ir_nec/nec', 562.5 / 16, [a | (a ^ 255) << 8 | c << 16], 'ir_nec',
                           {'polarity': 'active-low'}, {}, 100e3, 1)
    fields = [int(t[0].split('0x')[1], 16) for row, t in ann if '0x' in t[0] and row > 5][:4]
    return b, f'address {a:#04x}, command {c:#04x}', \
        [(fields, [a, a ^ 255, c, c ^ 255]), (got, [a | (a ^ 255) << 8 | c << 16])]


def ir_rc5(r):
    a, c = r.randrange(32), r.randrange(64)
    word = c | a << 6 | 1 << 12     # bit 12: no extended command
    b, ann, got = infrared('ir_rc5/rc5', 889 / 16, [word], 'ir_rc5', {'protocol': 'extended'},
                           LEFT, 60e3, 1)
    fields = [int(m[1]) for _, t in ann if (m := re.match(r'(?:Address|Command): (\d+) ', t[0]))]
    return b, f'address {a}, command {c}', \
        [(fields, [a, c]), ([w & 0x1FFF for w in got], [word])]


def ir_rc6(r):
    code = r.randrange(1 << 16)
    b, ann, got = infrared('ir_rc6/ir_rc6', 444.4 / 8, [0x80000000 | 15 << 22, code << 16],
                           'ir_rc6', {'polarity': 'active-low'}, LEFT, 60e3, 2)
    fields = [int(t[0].split(': ')[-1], 16) for row, t in ann if row in (5, 6)]
    return b, f'mode 0, address {code >> 8:#04x}, command {code & 255:#04x}', \
        [(fields, [code >> 8, code & 255]), (got[:1], [code])]


def ir_sirc(r):
    c, d = r.randrange(128), r.randrange(32)
    b, ann, got = infrared('ir_sirc/ir_sirc', 600 / 16, [c | d << 7 | 11 << 20], 'ir_sirc', {},
                           {}, 45e3, 1)
    fields = [int(t[-1].split(':')[-1], 16) for row, t in ann if row in (4, 5)]
    return b, f'12 bits, command {c:#04x}, device {d:#04x}', \
        [(fields, [c, d]), ([w & 0xFFF for w in got], [c | d << 7])]


def modbus(r):
    """A request from one sender, the reply from a second one, 19200 8E1."""
    bit = 1e6 / 19200
    values = [r.randrange(65536) for _ in range(2)]
    request = bytes([17, 3, 0, 0x6B, 0, 2])
    reply = bytes([17, 3, 4]) + b''.join(v.to_bytes(2, 'big') for v in values)
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, 'modbus/modbus_tx.cham', bit / 16, outs=[TX]).words)
    b.load(1, 'modbus/modbus_rx.cham', bit / 16, base=size, ins=[RX])
    more = len(b.programs[1].words)
    b.load(2, 'modbus/modbus_tx.cham', bit / 16, base=size + more, outs=[out(1)])
    for at, data in ((0x280, request), (0x290, reply)):
        b.write(at, [int.from_bytes(data[k:k + 4], 'little') for k in range(0, len(data), 4)])
    b.start(0, 1, 2)
    b.put(1, [0x200])
    b.wait_us(50 * bit)
    b.put(0, [0x280 | len(request) << 16])
    got = b.get(1, 1, 200 * bit)
    b.wait_us(11 * bit)
    b.put(2, [0x290 | len(reply) << 16])
    b.wait_us(160 * bit)
    uart = oracle.decode('uart', b.samples([TX, out(1)], 1e6), 1e6, {'tx': 0, 'rx': 1},
                         {'baudrate': 19200, 'parity': 'even'})
    texts = [t[0] for _, _, (_, t) in oracle.decode_stacked('modbus', uart, annotations=True)]
    want = ['Slave ID: 17', 'Function 3: Read Holding Registers', 'Start at address 0x6B / 30108',
            'Read 2 units of data', 'CRC correct', 'Slave ID: 17',
            'Function 3: Read Holding Registers', 'Byte count: 4',
            *(f'0x{v:04X} / {v}' for v in values), 'CRC correct']
    heard = b''.join(w.to_bytes(4, 'little') for w in b.read(0x200, 2))[:6]
    return b, f'read 2 registers, reply {values[0]:#06x} {values[1]:#06x}', \
        [(texts, want), (([w >> 16 for w in got], heard), ([0], request))]


def protected(i):
    p = [i >> k & 1 for k in range(6)]
    return i | (p[0] ^ p[1] ^ p[2] ^ p[4]) << 6 | (1 ^ p[1] ^ p[3] ^ p[4] ^ p[5]) << 7


def lin(r):
    """Header and response of one frame, 19200 bit/s."""
    bit, i, data = 1e6 / 19200, r.randrange(1, 0x3C), [r.randrange(256) for _ in range(8)]
    pid = protected(i)
    b = Board()
    b.wire(TX, RX)                  # the transceiver returns what the node sends
    b.write(0x300, [0] * 64)
    b.write(0x300 + i, [pid | 8 << 8 | 1 << 12 | 0x340 << 16])
    b.write(0x340, data)
    b.load(0, 'lin/lin_node.cham', bit / 64, outs=[TX], ins=[RX])
    b.start(0)
    b.wait_us(30 * bit)
    b.put(0, [pid])
    got = b.get(0, 1, 200 * bit)
    b.wait_us(20 * bit)
    uart = oracle.decode('uart', b.samples([TX], 1e6), 1e6, {'rx': 0}, {'baudrate': 19200})
    texts = [t[0] for _, _, (_, t) in oracle.decode_stacked('lin', uart, annotations=True)]
    total = pid
    for v in data:
        total = (total + v) % 255 or 255
    want = ['Break condition', 'Sync', f'ID: {i:02X} Parity: {pid >> 6} (ok)',
            *(f'Data: 0x{v:02X}' for v in data), f'Checksum: 0x{255 - total % 255:02X}']
    return b, f'ID {i:#04x}, 8 bytes', \
        [([t for t in texts if t != 'Checksum invalid'], want), ([w & 0xFFF for w in got], [pid])]


def wiegand(r):
    """A 26-bit card."""
    site, card = r.randrange(256), r.randrange(65536)
    b = Board()
    b.wire(TX, RX)
    b.wire(out(1), ui(1))
    size = len(b.load(0, 'wiegand/wiegand_reader.cham', 20, outs=[TX, out(1)],
                      out_right=False).words)
    b.load(1, 'wiegand/wiegand_controller.cham', 10, base=size, ins=[RX, ui(1)], in_right=False)
    b.start(1, 0)
    b.wait_us(40e3)
    b.put(0, [0x116, (site << 16 | card) << 8])
    b.wait_us(30e3)
    got = b.get(1, 3, 40e3)
    ann = notes('wiegand', b.samples([TX, out(1)], 1e6), 1e6, {'d0': 0, 'd1': 1}, bitwidth_ms=2)
    value = site << 16 | card
    bits = f'{value:024b}'
    bits = str(bits[:12].count('1') % 2) + bits + str(1 - bits[12:].count('1') % 2)
    return b, f'26 bits, site {site}, card {card}', \
        [([t[0] for row, t in ann if row == 1 and 'bits' in t[0]], [f'26 bits {bits}']),
         (got, [0, int(bits, 2), 26])]


def dali(r):
    """A query and its answer on one open-drain line, 1200 bit/s."""
    te, a, level = 1e6 / 2400, r.randrange(64), r.randrange(256)
    frame = (a << 1 | 1) << 8 | 0xA0
    b = Board()
    b.wire(TX, RX)
    b.wire(out(1), RX)
    size = len(b.load(0, 'dali/dali_controller.cham', te / 16, outs=[TX], ins=[RX], **LEFT).words)
    b.load(1, 'dali/dali_gear.cham', te / 16, base=size, outs=[out(1)], ins=[RX], **LEFT)
    b.start(0, 1)
    b.wait_us(40 * te)
    b.put(0, [frame << 16 | 0x8000])
    heard = b.get(1, 1, 60 * te)
    b.put(1, [level << 24])
    answer = b.get(0, 1, 60 * te)
    b.wait_us(5 * te)
    ann = notes('dali', b.samples([RX], 1e5), 1e5, {'dali': 0})
    texts = [t[0] for row, t in ann if row == 7 and t[0][0] == 'R']
    return b, f'query the level of address {a}, answer {level}', \
        [(texts, [f'Raw data: {frame >> 8:02X}', f'Raw data: {frame & 255:02X}',
                  f'Reply: {level:02X}']),
         ((heard, answer), ([frame], [level]))]


def morse(r):
    """Seven characters at 20 words a minute."""
    unit, text = 60e3, 'CQ' + ' ' + ''.join(r.choice('EISHTMO05') for _ in range(2))
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, 'morse/morse_tx.cham', unit / 24, outs=[TX]).words)
    b.load(1, 'morse/morse_rx.cham', unit / 24, base=size, ins=[RX])
    b.start(1, 0)
    b.wait_us(5 * unit)
    b.put(0, map(ord, text), poll_us=5e3)
    got = []
    while b.levels(0)[0] or not got or b.edges(TX)[-1][0] > b.us() - 8 * unit:
        got += b.get(1, 1, 2 * unit, poll_us=5e3)
    ann = notes('morse', b.samples([TX], 2e3), 2e3, {'data': 0}, timeunit=unit / 1e6)
    return b, f'"{text}", 20 words a minute', \
        [([t[0] for row, t in ann if row == 4], text.lower().split()),
         (''.join(chr(w & 255) for w in got).strip(), text)]


def rc_encode(r):
    """One word of 12 characters, four times, 375 us a short pulse."""
    code = ''.join(r.choice('01f') for _ in range(12))
    word = sum({'0': 0, '1': 3, 'f': 2}[c] << 2 * k for k, c in enumerate(code))
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, 'rc_encode/rc_encode_tx.cham', 375, outs=[TX]).words)
    b.load(1, 'rc_encode/rc_encode_rx.cham', 375 / 8, base=size, ins=[RX])
    b.start(1, 0)
    b.wait_us(5e3)
    b.put(0, [word])
    got = b.get(1, 4, 250e3)
    b.wait_us(5e3)
    ann = notes('rc_encode', b.samples([TX], 1e5), 1e5, {'data': 0})
    bits = ''.join(t[0] for row, t in ann if row < 4)
    return b, f'code {code}, 4 times', \
        [(bits, code * 4), ([w & 0xFFFFFF for w in got], [word] * 4)]


def am230x(r):
    """Host and sensor on one open-drain line."""
    humidity, t = r.randrange(200, 900), r.randrange(-200, 500)
    word = humidity << 16 | abs(t) | (0x8000 if t < 0 else 0)
    data = list(word.to_bytes(4, 'big'))
    pads, line = [bidir(0), bidir(1)], RX
    b = Board(od=pads)
    for p in pads:
        b.wire(p, line)
    size = len(b.load(0, 'am230x/am230x_host.cham', 1, outs=pads[:1], ins=[line],
                      in_right=False, autopush=True, push_bits=32).words)
    b.load(1, 'am230x/am230x_sensor.cham', 1, base=size, outs=pads[1:], ins=[line], **LEFT)
    b.start(0, 1)
    b.put(1, [word])
    b.wait_us(200)
    b.put(0, [16 << 16 | 1000])
    got = b.get(0, 2, 20e3)
    b.wait_us(200)
    ann = notes('am230x', b.samples([line], 1e6), 1e6, {'sda': 0}, device='am230x')
    texts = [int(x[1], 16) for row, x in ann if row == 4] + [x[1] for row, x in ann if row > 4]
    return b, f'{humidity / 10} %, {t / 10} C', \
        [(texts, data + [sum(data) & 255, f'RH = {humidity / 10:.1f} %',
                         f'T = {t / 10:.1f} °C', 'OK']),
         (got, [word, sum(data) & 255])]


# name: (function, rate, how much faster the first chip test runs)
RUNS = {
    'ir_nec': (ir_nec, 'bursts of 562.5 us', 500),
    'ir_rc5': (ir_rc5, 'half bits of 889 us', 784),
    'ir_rc6': (ir_rc6, 'half bits of 444 us', 400),
    'ir_sirc': (ir_sirc, 'units of 600 us', 200),
    'modbus': (modbus, '19200 bit/s, 8E1', 49),
    'lin': (lin, '19200 bit/s', 12),
    'wiegand': (wiegand, 'one bit in 1 ms', 100),
    'dali': (dali, '1200 bit/s', 64),
    'rc_encode': (rc_encode, 'short pulse 375 us', 656),
    'am230x': (am230x, 'bits of 76 and 120 us', 7.5),
    'morse': (morse, 'units of 60 ms', 33333),
}


def one(name):
    start = time.time()
    b, message, checks = RUNS[name][0](rng('real rate ' + name))
    b.close()
    return b, message, checks, time.time() - start


def main():
    names = [a for a in sys.argv[1:] if a[0] != '-'] or list(RUNS)
    build()
    failed, rows = 0, []
    with ThreadPoolExecutor(int(os.environ.get('JOBS', 3))) as pool:
        for name, job in [(n, pool.submit(one, n)) for n in names]:
            try:
                b, message, checks, seconds = job.result()
            except Exception as error:      # one failed run must not hide the others
                failed += 1
                print('FAIL', name, type(error).__name__, error, flush=True)
                continue
            good = [got == want for got, want in checks]
            failed += not all(good)
            print('ok  ' if all(good) else 'FAIL', name, message,
                  f'{b.us() / 1e3:.0f} ms of chip time, {seconds:.0f} s', flush=True)
            for ok, who, (got, want) in zip(good, ('sigrok', 'the chip'), checks):
                if not ok:
                    print('     ', who, 'gives', got, 'and not', want)
            divs = ', '.join(dict.fromkeys(f'`0x{b.divs[e]:06X}`' for e in sorted(b.divs)))
            says = ['reads it' if g else 'WRONG' for g in good]
            rows.append(f'| [{name}](../programs/{name}/README.md) | {RUNS[name][1]} | {divs} | '
                        f'{RUNS[name][2]} times | {message} | {b.us() / 1e3:.0f} ms | '
                        f'{max(seconds, 1):.0f} s | {says[0]} | {says[1]} |')
    if '--page' in sys.argv:
        text = open(PAGE).read()
        head, rest = text.split('<!-- table -->\n')[0], text.split('<!-- end -->')[1]
        with open(PAGE, 'w') as f:
            f.write(head + '<!-- table -->\n' + '\n'.join(
                ['| Protocol | Rate | `DIV` | Its chip test is faster by | Message | '
                 'Simulated time | Computer time | sigrok | Receiver on the chip |',
                 '|' + '---|' * 9] + rows) + '\n<!-- end -->' + rest)
    return failed


if __name__ == '__main__':
    sys.exit(bool(main()))
