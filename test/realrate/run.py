#!/usr/bin/env python3
"""Slow protocols at their real rate, judged by sigrok.

    python3 test/realrate/run.py                 # all of them, on 3 cores
    python3 test/realrate/run.py ir_nec morse    # some of them
    python3 test/realrate/run.py --short         # without the two that take minutes to hours
    python3 test/realrate/run.py --page          # and writes their rows into docs/real-rate.md

The protocol's chip tests run faster than the standard, because its messages
take a tenth of a second or more. Here the divider is the one for the nominal
rate, in the Verilator model of board.py. A program of the chip sends one real
message. A sigrok decoder reads the pin at the nominal rate, and the chip's own
receiver hears the same pin on a second engine. Where the other side has to
answer (sda2506, sle44xx, swim), a model of the device does, and the chip has to
get its answer.
SEED picks other messages. JOBS sets the number of simulations at a time.
"""

import ast
import datetime
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from board import Answering, Board, bidir, build, out, rng, ui, ROOT  # noqa: E402
from chameleon import host, oracle  # noqa: E402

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
        [(texts, want), ([w & 0xFFF for w in got], [pid])]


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


# The rest borrows data sheets, device models and sigrok calls from the chip tests.

def borrow(name, **rates):
    """The names of test/test_NAME_chip.py without its tests. `rates` replaces its
    constants for the time, which are those of a faster run."""
    with open(os.path.join(ROOT, 'test', 'test_%s_chip.py' % name), encoding='utf-8') as f:
        tree = ast.parse(f.read())
    tree.body = [n for n in tree.body if not getattr(n, 'decorator_list', None) and not
                 (isinstance(n, (ast.Import, ast.ImportFrom)) and
                  (getattr(n, 'module', None) or n.names[0].name).split('.')[0] in ('cocotb', 'test', 'blind_bench'))]
    names = dict(ROOT=ROOT, oracle=oracle, CLOCK_HZ=60e6, __name__=name, out=out, ui=ui,
                 bidir=bidir, annotations=lambda ann, row: [t[0] for _, _, (a, t) in ann if a == row])
    exec(compile(tree, name, 'exec'), names)
    names.update(rates)
    return SimpleNamespace(**names)


def talk(b, sender, words, receiver, count, timeout_us):
    """Words into one engine while the words of another one come out."""
    words, got, end = list(words), [], b.us() + timeout_us
    while (words or len(got) < count) and b.us() < end:
        if words and b.levels(sender)[0] < 2:
            b.write(host.engine_addr(sender, host.TX_FIFO), [words.pop(0)])
        got += b.get(receiver, 1, 0) if b.levels(receiver)[1] else []
        b.wait_us(20)
    return got


def caliper(r):
    """One reading, then the next one for its quiet time."""
    t = borrow('caliper', RATE=1e6)
    value = t.packet(-r.randrange(1, 15000))
    b = Board()
    b.wire(TX, RX)
    b.wire(out(1), ui(1))
    size = len(b.load(0, 'caliper/caliper.cham', 17, outs=[TX, out(1)], out_base=1).words)
    b.load(1, 'caliper/caliper_reader.cham', 17, base=size, ins=[RX, ui(1)], in_base=1)
    b.put(0, [value | 25 << 24])
    b.start(1, 0)
    got = b.get(1, 1, 60e3)
    b.wait_us(105e3)
    seen, _ = t.sigrok(b.samples([TX, out(1)], 1e6))
    return b, t.reading(value), [(seen, [t.reading(value)]), (got, [value])]


def dsi(r):
    """Two dimming levels."""
    levels = [r.randrange(256) for _ in range(2)]
    t = borrow('dsi', RATE=1e5)
    bit = 1e6 / 1200
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, 'dsi/dsi_controller.cham', bit / 8, outs=[TX], out_right=False,
                      pull_bits=8).words)
    b.load(1, 'dsi/dsi_gear.cham', bit / 16, base=size, ins=[RX], in_right=False)
    b.start(1, 0)
    b.wait_us(5 * bit)
    b.put(0, levels)
    got = b.get(1, 2, 80 * bit)
    b.wait_us(10 * bit)
    return b, 'levels %d and %d' % tuple(levels), \
        [(t.decoded(b.samples([TX], 1e5)), [(t.START, v) for v in levels]), (got, levels)]


def sae_j1850_vpw(r):
    """An engine computer is asked for a value."""
    data = [0x68, 0x6A, 0xF1, 0x01, r.randrange(256)]
    t = borrow('sae_j1850_vpw', STEP=1, SPEEDUP=60, US=1)
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, 'sae_j1850_vpw/sae_j1850_vpw_tx.cham', 2, outs=[TX], ins=[RX],
                      **LEFT).words)
    b.load(1, 'sae_j1850_vpw/sae_j1850_vpw_rx.cham', 2, base=size, ins=[RX], autopush=True,
           push_bits=8, **LEFT)
    b.start(1, 0)
    b.wait_us(400)
    got = talk(b, 0, t.tx_words(data), 1, 7, 20e3)
    sent = b.get(0, 1, 2e3)
    b.wait_us(400)
    want = t.with_crc(data)
    return b, 'request ' + ' '.join('%02x' % v for v in data), \
        [(t.sigrok(b.samples([TX], 1e6)), [want]), ((got, sent), (want + [t.GOOD], [t.SENT]))]


def em4305(r):
    """A word written to the tag, on a carrier of 125 kHz."""
    t = borrow('em4305', STEP=1, SPEEDUP=60, P=8)
    command = (t.WRITE, r.randrange(5, 14), r.getrandbits(32))
    want = t.expected_bits(*command)
    coil, envelope = bidir(0), bidir(1)
    b = Board()
    b.wire(envelope, RX)
    size = len(b.load(0, 'em4305/em4305_reader.cham', 8, in_right=False).words)
    more = len(b.load(1, 'em4305/em4305_tag.cham', 8, base=size, ins=[RX], in_right=False).words)
    b.load(2, 'em4305/em4305_carrier.cham', 4, base=size + more, in_right=False)
    field = host.src_engine(0, 0)
    b.write(host.xbar_bidir_addr(0), [
        host.route(host.src_engine(2, 0), host.src_pass(host.in_pin_uio(1))),
        host.route(field, field)])
    b.start(1, 2, 0)
    b.wait_us(5e3)              # sigrok takes less than 300 periods for bits
    b.put(0, t.host_words(*command))
    got = b.get(1, 2, 60e3)
    b.wait_us(3e3)
    frames = t.sigrok(b.samples([coil], 1e6))
    assert len(frames) == 1 and len(got) == 2, (frames, got)
    t.check_decoded(frames[0], *command)
    heard = '{:032b}{:0{}b}'.format(*got, len(want) - 32)
    return b, 'word %d becomes %#010x' % command[1:], \
        [(frames[0]['bits'], want), (heard, ''.join(map(str, want)))]


def t55xx(r):
    """A block written to the tag, on a carrier of 125 kHz."""
    t = borrow('t55xx')
    data, block = r.getrandbits(32), r.randrange(1, 8)
    bits = t.write_bits(data, block)
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, 't55xx/t55xx_reader.cham', 4, outs=[TX], out_right=False,
                      autopull=True, pull_bits=32).words)
    b.load(1, 't55xx/t55xx_tag.cham', 2, base=size, ins=[RX], in_right=False, autopush=True,
           push_bits=32)
    b.start(1, 0)
    b.wait_us(1000)
    got = talk(b, 0, t.reader_words(bits), 1, 3, 60e3)
    b.wait_us(1000)
    seen, _ = t.sigrok(b.samples([TX], 1e6), 8)
    heard = '{:032b}{:0{}b}'.format(*got[:2], len(bits) - 32), got[2:]
    return b, 'block %d becomes %#010x' % (block, data), \
        [(seen, t.expected(data, block)), (heard, (''.join(map(str, bits)), [len(bits)]))]


def em4100(r):
    """A tag that repeats its number."""
    t = borrow('em4100', RATE=1e6)
    tag = r.randrange(1 << 40)
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, 'em4100/em4100_tag.cham', 16, outs=[TX], **LEFT).words)
    b.load(1, 'em4100/em4100_reader.cham', 8, base=size, ins=[RX], **LEFT)
    b.start(1, 0)
    b.put(0, [tag >> 32, tag & 0xFFFFFFFF])
    got = b.get(1, 4, 120e3)
    b.wait_us(20e3)
    seen, rows, columns = t.sigrok(b.samples([TX], 1e6))
    return b, 'tag %010x' % tag, \
        [((set(seen), rows, columns), ({tag}, 0, 0)), (got, [tag >> 32, tag & 0xFFFFFFFF] * 2)]


def dcf77(r):
    """Two minutes. sigrok and the receiver both have to hear the end of one, a
    line without a pulse for more than a second, before they can read the next."""
    t = borrow('dcf77', RATE=250)
    first = t.moment(r)
    times = [first, first + datetime.timedelta(minutes=1)]
    b = Board()
    b.wire(TX, RX)
    size = len(b.load(0, 'dcf77/dcf77_source.cham', 4000, outs=[TX], autopull=True).words)
    b.load(1, 'dcf77/dcf77_receiver.cham', 4000, base=size, ins=[RX])
    b.start(1, 0)
    for at in times:
        b.put(0, t.source_words(t.minute_bits(at)), poll_us=20e3)
    got = b.get(1, 2, 150e6, poll_us=20e3)
    seen, warnings = t.sigrok(b.samples([TX], 250))
    want = t.expected(times[1])
    heard = [t.receiver_minute(*got[k:k + 2])[:2] for k in range(0, len(got), 2)]
    return b, f'{times[1]:%Y-%m-%d %H:%M}, after the end of another minute', \
        [([{k: m.get(k) for k in want} for m in seen], [want]),
         (heard, [(t.fields(times[1]), True)])]


def qi(r):
    """A telephone reports how well it receives."""
    t = borrow('qi')
    value = r.randrange(256)
    data = t.packet(0x01, value)
    b = Board()
    size = len(b.load(0, 'qi/qi_tx.cham', 25, outs=[t.TX], ins=[t.TX]).words)
    b.load(1, 'qi/qi_rx.cham', 6.25, base=size, ins=[t.TX])
    b.start(1, 0)
    b.wait_us(1000)
    got = talk(b, 0, t.words(data), 1, 4, 60e3)
    b.wait_us(2000)
    ann = oracle.decode('qi', b.samples([t.TX], t.RATE), t.RATE, {'qi': 0}, annotations=True)
    return b, 'signal strength %d' % value, \
        [([t.annotations(ann, k) for k in (5, 6, 1)],
          [['Signal Strength: %d' % value], ['Checksum OK'], []]), (got, t.received(data))]


def cec(r):
    """One device asks another one for something on the HDMI cable."""
    t = borrow('cec')
    frame = [t.OWN, 0x44, r.randrange(256)]
    pads, line = [bidir(0), bidir(1)], RX
    b = Board(od=pads)
    for p in pads:
        b.wire(p, line)
    size = len(b.load(0, 'cec/cec_tx.cham', 150, outs=pads[:1], ins=[line], od=pads,
                      out_right=False, pull_bits=16).words)
    b.load(1, 'cec/cec_rx.cham', 50, base=size, outs=pads[1:], ins=[line], od=pads,
           in_right=False)
    b.start(1, 0)
    b.put(1, [t.OWN])
    b.wait_us(5e3)
    got = talk(b, 0, t.words(frame), 1, 3, 200e3)
    sent = b.get(0, 1, 20e3)
    b.wait_us(12e3)
    ann = oracle.decode('cec', b.samples([line], t.RATE), t.RATE, {'cec': 0}, annotations=True)
    return b, 'key %02x pressed, from 0 to 4' % frame[2], \
        [([t.annotations(ann, 7), [x[-3:] for x in t.annotations(ann, 8)], t.annotations(ann, 9)],
          [[t.text(frame)], ['ACK'], []]), ((got, sent), (t.blocks(frame), [0]))]


class Eeprom:
    """An SDA 2506 as its data sheet has it: 16 bits go in while CE is high. Then
    one clock starts an erase or a write, which lasts until CE rises again, or
    clocks move a byte out."""

    def __init__(self, cells):
        self.cells, self.bits, self.old = cells, [0] * 16, (0, 0, 0)
        self.now, self.begin, self.reading, self.low, self.took = 0, None, None, False, []

    def step(self, clk, ce, d, us):
        self.now += us
        was_clk, was_ce, _ = self.old
        self.old = clk, ce, d
        if ce and not was_ce:
            address, data = (sum(v << k for k, v in enumerate(self.bits[a:z]))
                             for a, z in ((8, 15), (0, 8)))
            if self.begin:
                start, erase = self.begin
                self.took.append((self.now - start) / 1e3)
                self.cells[address] = 0xFF if erase else self.cells[address] & data
            self.begin, self.reading, self.low = None, None, False
        if was_clk and not clk:
            if ce:
                self.bits = self.bits[1:] + [d]
            elif self.bits[15]:
                self.begin = self.begin or (self.now, d)
            else:
                if self.reading is None:
                    byte = self.cells[sum(v << k for k, v in enumerate(self.bits[8:15]))]
                    self.reading = [byte >> k & 1 for k in range(8)]
                self.low = bool(self.reading) and not self.reading.pop(0)
        return self.low


def sda2506(r):
    """The memory of a television: a cell is erased, written and read."""
    t = borrow('sda2506')
    address, value, grain = r.randrange(128), r.randrange(256), 15
    part = Eeprom({address: r.randrange(256)})
    b = Answering(t.D, grain, od=[t.D])
    b.load(0, 'sda2506/sda2506.cham', 8 / 3, outs=[t.CLK, t.D, t.CE], ins=[None, t.D], out_base=1,
           in_base=1)
    b.start(0)
    b.wait_us(10)
    b.device = lambda pins: part.step(*(pins >> p & 1 for p in (t.CLK, t.CE, t.D)), grain / 60)
    b.pins = 1 << t.D
    got = talk(b, 0, [t.word(t.ERASE, address, value), t.word(t.WRITE_AGAIN),
                      t.word(t.READ, address)], 0, 3, 40e3)
    b.wait_us(50)
    ann = t.decoded(SimpleNamespace(samples=lambda pins, rate, flip: b.samples(pins, rate)))
    return b, 'cell %02x becomes %02x' % (address, value), \
        [(t.annotations(ann, 2) + [x for x in t.annotations(ann, 3) if ':' not in x],
          ['Erase: %02X' % address, 'Write to %02X: %02X' % (address, value), 'read',
           '%02X' % value]),
         ((got, [10 <= ms <= 20 for ms in part.took]), ([0x100, 0x100, value], [True] * 2))]


def swim(r):
    """The start of a debug session: the real activation, a write and a read."""
    t = borrow('swim', THIN=1, CLOCK_HZ=12e6)
    data, line = [r.randrange(256) for _ in range(2)], bidir(0)
    b, target = Answering(line, 1, od=[line]), t.Target()
    b.load(1, 'swim/swim_host.cham', 1 / 15, ins=[line], in_right=False)
    b.start(1)
    b.device = lambda pins: target.step(pins >> line & 1)
    b.pins = 1 << line
    b.put(1, [t.LINE, 3750])
    got = b.get(1, 1, 20e3)
    begin = got and abs((got[0] & 0x3FF) - 120) <= 2
    got = talk(b, 1, t.wotf(0x01A5C3, data) + t.rotf(0x01A5C3, 2), 1, 4, 5e3)
    b.wait_us(50)
    sync = ('line', 'synchronization frame')
    return b, 'activation at 1 and 2 kHz, 2 bytes written and read', \
        [(t.decoded(b.samples([line], 12e6)), [sync, ('line', 'enter sequence'), sync]
          + t.seen_write(0x01A5C3, data) + t.seen_read(0x01A5C3, data)),
         ((begin, got), (True, [t.DONE] + data + [t.DONE]))]


def sle44xx(r):
    """The card is unlocked with its code, and one byte is written and read."""
    grain, io = 8, bidir(1)
    t = borrow('sle44xx')
    card, value = t.Card(t.US / grain, seed=r.randrange(1000)), r.randrange(256)
    b = Answering(io, grain, od=[io])
    b.load(1, 'sle44xx/sle44xx_reader.cham', 2.5, ins=[None, io], side_base=0, out_base=1,
           in_base=1)
    b.start(1)
    b.wait_us(10)

    def device(pins):
        lines = pins >> 8 & 7
        return card.step(lines, not lines & t.IO and not card.low)
    b.device, b.pins = device, 1 << io
    want, got = [(t.ATR_ROW, 'Answer To Reset: ' + t.hexes(card.main[:4]))], []

    def do(words, count):
        b.write(host.engine_addr(1, host.TX_FIFO), words)
        got.append(b.get(1, count, 20e3))
        return got[-1]
    good = [do([t.RESET | 4], 4) == card.main[:4]]
    for ctrl, addr, data, text in (
            (t.UPDATE_SEC, 0, 3, 'update security memory'),
            *((t.COMPARE, k + 1, v, 'compare verification data') for k, v in enumerate(card.psc)),
            (t.UPDATE_SEC, 0, 0xFF, 'update security memory'),
            (t.UPDATE, 0x81, value, 'update main memory')):
        good.append(do([0, ctrl | addr << 8 | data << 16], 1) == [card.busy - 1])
        want += [(t.CMD_ROW, text + ', addr %02x, data %02x' % (addr, data)), (t.PROC_ROW, None)]
    good.append(do([1, t.READ | 0x81 << 8 | t.BREAK_CMD], 1) == [value] == [card.main[0x81]])
    want += [(t.CMD_ROW, 'read main memory, addr 81'), (t.OUT_ROW, 'Outgoing: %02x' % value),
             (t.INTR_ROW, 'Interrupt')]
    b.wait_us(60)
    rows = [(d[0], None if d[0] == t.PROC_ROW else d[1][0]) for _, _, d in oracle.decode(
        'sle44xx', b.samples([bidir(0), io, bidir(2)], 2e6), 2e6, {'clk': 0, 'io': 1, 'rst': 2},
        annotations=True) if d[0] in (t.ATR_ROW, t.CMD_ROW, t.OUT_ROW, t.PROC_ROW, t.INTR_ROW)]
    return b, 'unlocked, byte 0x81 becomes %#04x' % value, [(rows, want), (good, [True] * 8)]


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
    'sda2506': (sda2506, '12.8 ms for a write', 10),
    'cec': (cec, 'bits of 2.4 ms', 250),
    'qi': (qi, '2 kbit/s', 46.875),
    'em4100': (em4100, 'bits of 512 us', 240),
    'em4305': (em4305, '125 kHz field', 60),
    't55xx': (t55xx, '125 kHz field', 60),
    'caliper': (caliper, '24 bits in 8.5 ms', 200),
    'dsi': (dsi, '1200 bit/s', 100),
    'sae_j1850_vpw': (sae_j1850_vpw, '10.4 kbit/s', 15),
    'sle44xx': (sle44xx, '50 kHz clock', 8),
    'swim': (swim, 'activation at 1 and 2 kHz', 6.25),
    'morse': (morse, 'units of 60 ms', 33333),
    'dcf77': (dcf77, 'one bit a second', 60000),
}


def one(name):
    start = time.time()
    b, message, checks = RUNS[name][0](rng('real rate ' + name))
    b.close()
    return b, message, checks, time.time() - start


def main():
    names = [a for a in sys.argv[1:] if a[0] != '-'] or \
        [n for n in RUNS if '--short' not in sys.argv or n not in ('morse', 'dcf77')]
    build()
    failed, rows = 0, {}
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
            rows[name] = (f'| [{name}](../programs/{name}/README.md) | {RUNS[name][1]} | {divs} | '
                          f'{RUNS[name][2]} times | {message} | {b.us() / 1e3:.0f} ms | '
                          f'{max(seconds, 1):.0f} s | {says[0]} | {says[1]} |')
    if '--page' in sys.argv and not failed:     # a failed run must not leave its old row
        text = open(PAGE, encoding='utf-8').read()
        head, rest = text.split('<!-- table -->\n')[0], text.split('<!-- end -->')[1]
        rows = dict(re.findall(r'^(?=\| \[(\w+)\])(.*)$', text, re.M)) | rows
        with open(PAGE, 'w', encoding='utf-8', newline='\n') as f:
            f.write(head + '<!-- table -->\n' + '\n'.join(
                ['| Protocol | Rate | `DIV` | Its chip test is faster by | Message | '
                 'Simulated time | Computer time | sigrok | The chip itself |',
                 '|' + '---|' * 9] + [rows[n] for n in RUNS if n in rows]) + '\n<!-- end -->' + rest)
    return failed


if __name__ == '__main__':
    sys.exit(bool(main()))
