#!/usr/bin/env python3
"""Signals of real devices, played into the chip.

    python3 test/recordings/run.py                # every recording, some minutes
    python3 test/recordings/run.py --short        # one of each protocol, 3 minutes
    python3 test/recordings/run.py cec dsi        # some protocols
    python3 test/recordings/run.py --save         # keeps the counts in results.json
    python3 test/recordings/page.py               # writes docs/recordings.md from them

The sigrok project collects recordings that people made of their own devices
with a logic analyzer. Each one is played on an input pin of the chip, edge by
edge at its real speed, in the Verilator model of test/realrate/board.py. The
receive program of that protocol listens, and the host reads its words over
SPI. The sigrok decoder reads the same edges. The two lists are
compared, and docs/recordings.md says where they differ and why.
JOBS sets the number of simulations at a time, SHARD=1/4 runs a quarter."""

import difflib
import functools
import glob
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, 'results.json')
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'realrate')]
from board import Board, build, out, ui  # noqa: E402
from capture import DUMPS, Line, Recording, cut, fetch, samples, shorten  # noqa: E402
from chameleon import host, oracle  # noqa: E402
from standin import i2c_target, mdio, spi_target, usable as standin  # noqa: E402

LEFT = dict(in_right=False)


# The two readers.

def judge(decoder, lines, rate, channels, stack=(), tail=0, **options):
    """[(annotation row, text)] of a sigrok decoder, or of a stack of them."""
    out_ = oracle.decode(decoder, samples(lines, rate, tail), rate,
                         {c: n for n, c in enumerate(channels)}, options, annotations=not stack)
    for name, opts in stack:
        out_ = oracle.decode_stacked(name, out_, opts, annotations=True)
    return [(row, texts[0]) for _, _, (row, texts) in out_]


def rows(notes, *keep):
    return [t for row, t in notes if row in keep]


class Player:
    """A chip whose inputs are the lines of a recording."""

    def __init__(self, lines, speed=1):
        self.b, self.lines, self.speed = Board(), lines, speed
        for n, line in enumerate(lines):
            self.b.drive(ui(n), line.first)
        self.b.wait_us(5)
        self.size = 0

    def load(self, engine, path, tick_us, count=1, **cfg):
        prog = self.b.load(engine, path, tick_us / self.speed, base=self.size,
                           ins=[ui(n) for n in range(count)], **cfg)
        self.size += len(prog.words)
        return prog

    def run(self, engines, idle_us, poll_us=20, first=(), lead_us=0, each=None,
            idle=None):
        """Starts the engines, plays everything and collects the RX words of
        each engine. `each` is called for every word instead, or each[engine].
        `idle` is called in between."""
        b, got = self.b, {e: [] for e in engines}
        b.start(*engines)
        for e, word in first:
            b.put(e, [word])
        begin = b.us() + 5 + lead_us / self.speed
        for n, line in enumerate(self.lines):
            times = [0] + [t / self.speed for t in line.edges] + [line.length / self.speed]
            level = line.first
            if line.edges:
                # The first level is on the pin already, so play from the first edge.
                pulses = [(level ^ 1 ^ k & 1, t1 - t0)
                          for k, (t0, t1) in enumerate(zip(times[1:], times[2:]))]
                b.play(ui(n), pulses, at=begin + times[1])
        end = begin + (max(x.length for x in self.lines) + idle_us) / self.speed
        while b.us() < end:
            busy = False
            for e in engines:
                for _ in range(b.levels(e)[1]):
                    word = b.read(host.engine_addr(e, host.RX_FIFO))[0]
                    got[e].append((each[e] if isinstance(each, dict) else each)(word)
                                  if each else word)
                    busy = True
            if idle:
                idle()
            if not busy:
                b.wait_us(min(poll_us, max(0.1, end - b.us())))
        self.b.close()
        return got if len(engines) > 1 else got[engines[0]]


# One function for each protocol: (recording) -> lines, what the chip read,
# what sigrok read. Both as lists of short texts.

def only(name, *lines, quiet=20e3, window=None):
    r = Recording(name)
    x = [r.line(n) for n in lines]
    if window:
        x = cut(x, *window)
    return shorten(x, quiet)[0]


def wire(name):
    """The demodulated line of a remote control or a sensor."""
    names = Recording(name).names
    return next(n for n in ('IR', 'IR Toy IRRX', 'IRToy IRRX', 'D0', 'RFID', '0', '1')
                if n in names)


def samplenum():
    """As in test/realrate/run.py: pysigrok made read-only what the decoder
    ir_nec writes."""
    cls = oracle.get_decoder('ir_nec')

    def get(self):
        at, value = getattr(self, '_assigned', (None, None))
        return value if at == self.input.samplenum else self.input.samplenum
    cls.samplenum = property(get, lambda self, value: setattr(
        self, '_assigned', (self.input.samplenum, value)))


def ir_nec(name):
    lines = only(name, wire(name), quiet=20e3)
    p = Player(lines)
    p.load(0, 'ir_nec/nec_rx.cham', 562.5 / 16)
    chip = []
    for w in p.run([0], 20e3, 500):
        status = w >> 24
        chip.append('repeat' if status == 1 else 'error' if status else
                    f'address {w & 0xFFFF:04X} command {w >> 16 & 255:02X}')
    samplenum()
    sigrok, address = [], 0
    for row, t in judge('ir_nec', lines, 5e5, ['ir']):
        value = int(t.split('0x')[1], 16) if '0x' in t and 6 <= row <= 9 else 0
        if row == 6:
            address = value
        elif row == 7:
            address |= value << 8
        elif row == 8:
            sigrok.append(f'address {address:04X} command {value:02X}')
        elif row == 10:
            sigrok.append('repeat')
    return lines, chip, sigrok


def ir_rc5(name):
    lines = only(name, wire(name), quiet=20e3)
    p = Player(lines)
    p.load(0, 'ir_rc5/rc5_rx.cham', 889 / 16, **LEFT)
    chip = ['error' if w >> 15 & 1 else
            f'toggle {w >> 11 & 1} address {w >> 6 & 31} command {w & 63 | (~w >> 6 & 64)}'
            for w in p.run([0], 20e3, 500)]
    notes, sigrok, now = judge('ir_rc5', lines, 5e5, ['ir'], protocol='extended'), [], {}
    for row, t in notes:
        number = re.search(r'\d+', t)
        if row in (3, 4, 5):
            now[max(row, 4)] = number[0]
        elif row == 6 and t[:7] == 'Command':
            sigrok.append(f'toggle {now[4]} address {now[5]} command {number[0]}')
    return lines, chip, sigrok


def ir_rc6(name):
    lines = only(name, wire(name), quiet=20e3)
    p = Player(lines)
    p.load(0, 'ir_rc6/ir_rc6_rx.cham', 444.4 / 8, **LEFT)
    words, chip = p.run([0], 20e3, 500), []
    for data, info in zip(words[::2], words[1::2]):
        count = info >> 8 & 63
        chip.append('error' if info >> 15 & 1 else f'mode {info >> 1 & 7} toggle {info & 1} '
                    + f'data {data:0{count // 4}X}')
    sigrok = []
    for row, t in judge('ir_rc6', lines, 5e5, ['ir'], polarity='active-low'):
        value = t.split()[-1]
        if row == 3:
            sigrok.append(f'mode {value}')
        elif row > 3:               # after the customer code come four digits
            sigrok[-1] += {4: ' toggle ', 5: ' data ', 6: ''}[row] + (
                value if row < 6 or 'mode 0' in sigrok[-1] else value.zfill(4))
    # Some frames it leaves after the toggle bit. The next ones are the same key.
    return lines, chip, [t for t in sigrok if 'data' in t]


def ir_sirc(name):
    lines = only(name, wire(name), quiet=20e3)
    p = Player(lines)
    p.load(0, 'ir_sirc/ir_sirc_rx.cham', 600 / 16)
    chip = []
    for w in p.run([0], 20e3, 500):
        count = w >> 24 & 31
        text = f'command {w & 127:02X} address {w >> 7 & (31 if count != 15 else 255):02X}'
        chip.append('error' if w >> 31 else
                    text + (f' extended {w >> 12 & 255:02X}' if count == 20 else ''))
    sigrok = []
    for row, t in judge('ir_sirc', lines, 1e6, ['ir']):
        if row == 4:
            sigrok.append(f'command {t[-2:]}')
        elif row in (5, 6):
            sigrok[-1] += f' {"address" if row == 5 else "extended"} {t[-2:]}'
    return lines, chip, sigrok


def cec(name):
    """Four followers at a time, one on each engine, listen for the devices
    that somebody talks to."""
    lines = only(name, 'CEC', quiet=20e3)
    sigrok = [t.replace(':', ' ').upper()
              for t in rows(judge('cec', lines, 1e5, ['cec']), 7)]
    to = sorted({int(t[1], 16) for t in sigrok if t[1] != 'F'})[:4] or [0]
    p = Player(lines)
    for e in range(len(to)):
        if e == 0:
            p.load(0, 'cec/cec_rx.cham', 50, **LEFT)
        else:
            p.size = 0
            p.load(e, 'cec/cec_rx.cham', 50, **LEFT)
    got = p.run(list(range(len(to))), 20e3, 1000, first=list(enumerate(to)))
    got = got if len(to) > 1 else {0: got}
    chip, expected = [], []
    for e, own in enumerate(to):
        frames = []
        for w in got[e]:
            if w >> 9 & 1:
                frames.append([])
            if frames:
                frames[-1].append(f'{w >> 1 & 255:02X}')
        chip += [f'to {own:X}: ' + ' '.join(f) for f in frames]
        expected += [f'to {own:X}: ' + t for t in sigrok if t[1] in (f'{own:X}', 'F')]
    return lines, chip, expected


def dali(name):
    lines = only(name, 'D0')
    te = 1e6 / 2400
    p = Player(lines)
    p.load(0, 'dali/dali_gear.cham', te / 16, **LEFT)
    chip = [f'{w >> 8:02X} {w & 255:02X}' for w in p.run([0], 20e3, 500)]
    raw = [t[-2:] for t in rows(judge('dali', lines, 1e5, ['dali']), 7) if t[:3] == 'Raw']
    return lines, chip, [' '.join(x) for x in zip(raw[::2], raw[1::2])]


def dsi(name):
    lines = only(name, 'D0')
    p = Player(lines)
    p.load(0, 'dsi/dsi_gear.cham', 833.333 / 16, **LEFT)
    chip = ['error' if w >> 8 else f'level {w:02X}' for w in p.run([0], 20e3, 500)]
    return lines, chip, ['level ' + t[-2:] for t in rows(judge('dsi', lines, 1e5, ['dsi']), 3)
                         if 'Data' in t]


def dcf77(name):
    """One minute has 60 s, so this one runs 1,000 times faster than life."""
    lines = only(name, 'DATA', quiet=1e9)
    p = Player(lines, 1000)
    p.load(0, 'dcf77/dcf77_receiver.cham', 4000)
    words, chip = p.run([0], 2e6, 50), []
    for first, second in zip(words[::2], words[1::2]):
        bits = [second >> k & 1 for k in range(32)] + [first >> k & 1 for k in range(27)]
        if first >> 27 not in (27, 28):
            chip.append('incomplete minute')
            continue

        def bcd(at, n):
            return sum(v * (1, 2, 4, 8, 10, 20, 40, 80)[k] for k, v in enumerate(bits[at:at + n]))
        chip.append(f'{bcd(29, 6):02d}:{bcd(21, 7):02d} {bcd(36, 6)}.{bcd(45, 5)}.{bcd(50, 8)}')
    notes = judge('dcf77', lines, 1e3, ['data'])
    sigrok, now = [], {}
    for row, t in notes:
        number = re.search(r'\d+', t)
        if row in (8, 10, 12, 14, 15) and number:
            now[row] = int(number[0])
        if row == 15 and len(now) == 5:
            sigrok.append(f'{now[10]:02d}:{now[8]:02d} {now[12]}.{now[14]}.{now[15]}')
            now = {}
    return lines, chip, sigrok


def pjdl(name):
    lines = only(name, 'D0')
    p = Player(lines)
    p.load(0, 'pjdl/pjdl_receive.cham', 44 / 16)
    frames = [[]]
    for w in p.run([0], 5e3):
        if w < 256:
            frames[-1].append(f'{w:02x}')
        elif frames[-1]:
            frames.append([])
    sigrok = [re.sub(' (WAIT|SHORT).*', '', t).replace('INIT ', '')
              for t in rows(judge('pjdl', lines, 1e6, ['data'], mode=1), 9)]
    return lines, [' '.join(x) for x in frames if x], sigrok


def qi(name):
    lines = only(name, '0')
    p = Player(lines)
    p.load(0, 'qi/qi_rx.cham', 6.25)
    packets = [[]]
    for w in p.run([0], 20e3, 200):
        if w == 0x400:
            packets.append([])
        else:
            good = (w & 255).bit_count() + (w >> 8 & 1) & 1 and w >> 9
            packets[-1].append(f'{w & 255:02X}' if good else '??')
    sigrok = [[]]
    for row, t in judge('qi', lines, 25e4, ['qi']):
        if row == 4:
            sigrok[-1].append(t)
        elif row in (6, 7):
            sigrok.append([])
    return lines, *([' '.join(x).upper() for x in y if x] for y in (packets, sigrok))


def em4100(name):
    lines = only(name, wire(name), window=(0, 600e3))
    p = Player(lines)
    p.load(0, 'em4100/em4100_reader.cham', 8, **LEFT)
    words = p.run([0], 10e3, 500)
    chip = [f'{a & 255:02X}{b:08X}' if a < 256 else 'error'
            for a, b in zip(words[::2], words[1::2])]
    return lines, chip, [t[-10:] for t in rows(judge('em4100', lines, 1e6, ['data']), 9)]


def sae_j1850_vpw(name):
    """The probe of this recording makes every active pulse 32 us longer than
    the standard has it: 96 us for 64, which J1850 already calls a long one. With
    #straight the pulses get their length back."""
    name, _, straight = name.partition('#')
    lines = only(name, 'D0')
    if straight:
        first, e, moved, edges = lines[0].first, [], 0, []
        for t in lines[0].edges:                   # without pulses under 2 us
            if e and t - e[-1] < 2:
                e.pop()
            else:
                e.append(t)
        for k, t in enumerate(e):
            moved += 32 * (first ^ k & 1)          # this edge ends an active pulse
            edges.append(t - moved)
        lines = [Line(first, edges, lines[0].length - moved)]
    p = Player(lines)
    p.b.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(0): 8})[0]])
    p.load(0, 'sae_j1850_vpw/sae_j1850_vpw_rx.cham', 2, autopush=True, push_bits=8, **LEFT)
    chip = [f'{w:02X}' if w < 256 else {0x100: 'bad CRC', 0x101: 'end', 0x102: 'break'}[w]
            for w in p.run([0], 5e3)]
    return lines, [t for t in chip if t != 'end'], \
        rows(judge('sae_j1850_vpw', lines, 1e6, ['data']), 3)


def wiegand(name):
    lines = only(name, '0', '1', quiet=60e3)
    p = Player(lines)
    p.load(0, 'wiegand/wiegand_controller.cham', 10, count=2, **LEFT)
    words, chip = p.run([0], 40e3, 200), []
    for high, low, count in zip(words[::3], words[1::3], words[2::3]):
        chip.append('error' if count >> 15 else f'{high << 32 | low:0{count}b}'
                    if count <= 32 else f'{high:032b}{low:0{count - 32}b}')
    return lines, chip, [t.split()[-1] for t in
                         rows(judge('wiegand', lines, 2e4, ['d0', 'd1'], bitwidth_ms=4), 1)]


def dmx512(name):
    r = Recording(name)
    lines = only(name, 'DMX+' if 'DMX+' in r.names else 'DMX', window=(0, 250e3))
    p = Player(lines)
    p.load(0, 'dmx512/dmx512_rx.cham', 1)
    chip = [f'{w >> 9 & 1023}: ' + ('error' if w >> 8 & 1 else str(w & 255))
            for w in p.run([0], 2e3, 5)]
    notes = judge('uart', lines, 2e6, ['rx'], baudrate=250000, stop_bits=2.0,
                  stack=[('dmx512', {})])
    return lines, chip, [t.replace('STARTCODE ', '0: ').replace('DATABYTE ', '')
                         for t in rows(notes, 4, 5)]


def caliper(name):
    lines = only(name, 'CLK', 'DATA', quiet=15e3)
    p = Player(lines)
    p.load(0, 'caliper/caliper_reader.cham', 17, count=2, in_base=1)
    chip = []
    for w in p.run([0], 10e3, 500):
        if w >> 24:
            chip.append('error')
            continue
        value = (-1 if w >> 20 & 1 else 1) * (w & 0xFFFFF)
        chip.append(f'{value / 2000:.4f}in' if w >> 23 else f'{value / 100:.2f}mm')
    sigrok = rows(judge('caliper', lines, 1e6, ['clk', 'data']), 0)
    return lines, chip, [f'{float(t[:-2]):.{4 if t[-2:] == "in" else 2}f}{t[-2:]}' for t in sigrok]


def signature(name):
    """An HP signature analyzer. The file name has the right signature, from the
    service manual of the board under test. The clock is 1 MHz, the most that the
    program takes. The recordings have 6 to 24 samples in a period, so some
    periods look 17 % too short. They are played at 0.8 times the speed."""
    r = Recording(name)
    lines = cut([r.line(n) for n in ('DATA', 'START', 'STOP', 'CLOCK')], 0, 2.1e5)
    p = Player(lines, 0.8)
    p.b.write(host.X_FILTER_UI, [host.filter_words({host.in_pin_ui(n): 8 for n in range(3)})[0]])
    p.load(0, 'signature/sig_analyser.cham', 0.8 / 15, 4, **LEFT)
    chip = [''.join('0123456789ACFHPU'[w >> n & 15] for n in (12, 8, 4, 0))
            for w in p.run([0], 100, 200)]
    sigrok = rows(judge('signature', lines, r.rate, ['data', 'start', 'stop', 'clk'],
                        clk_edge='f'), 4)
    return lines, chip, sigrok


def rc_encode(name):
    lines = only(name, 'D0', quiet=20e3)
    p = Player(lines)
    p.load(0, 'rc_encode/rc_encode_rx.cham', 310 / 8)
    chip = [' '.join({0: '0', 3: '1', 2: 'f'}.get(w >> n & 3, '?') for n in range(0, 24, 2))
            for w in p.run([0], 20e3, 500)]
    sigrok, bits = [], []
    for row, t in judge('rc_encode', lines, 1e5, ['data']):
        if row < 4:
            bits.append(t)
        elif row == 4:
            sigrok.append(' '.join(bits[-12:]) if len(bits) >= 12 else 'cut')
            bits = []
    return lines, chip, sigrok


def stepper_motor(name):
    """Two axes of a machine that moves. The host reads the position faster than
    the steps come."""
    r = Recording(name)
    chip, sigrok, lines = [], [], []
    for step, direction in (('5', '6'), ('3', '4')):
        lines = [r.line(step), r.line(direction)]
        p, seen = Player(lines), []
        prog = p.load(0, 'stepper_motor/stepper_count.cham', 1 / 15, 2)

        def look():
            v = p.b.read(prog.labels['position'])[0] & 0xFFFF
            v -= (v & 0x8000) << 1
            if v and v not in seen[-1:]:
                seen.append(v)
        p.run([0], 200, 10, idle=look)
        chip += [f'{step}: {v}' for v in seen]
        sigrok += [f'{step}: {t.split()[0]}' for row, t in
                   judge('stepper_motor', lines, r.rate, ['step', 'dir']) if row == 1]
    return lines, chip, sigrok


def xy2_100(name):
    r = Recording(name)
    lines = [r.line(n) for n in ('CLK', 'SYNC', 'DATA', '3')]
    p = Player(lines)
    prog = p.load(0, 'xy2_100/xy2_100_rx.cham', 1 / 15, 4, in_base=2)

    def place(tail):
        head = p.b.read(prog.labels['first'])[0]
        pairs = [head >> k & 1 for k in range(32)] + [tail >> k & 1 for k in range(24, 32)]
        word = int(''.join(map(str, pairs[0::2])), 2)
        good = bin(word).count('1') % 2 == 0
        return f'{word >> 1 & 0xFFFF}' if good and word >> 17 == 1 else 'error'
    chip = p.run([0], 20, 1, each=place)
    sigrok = rows(judge('xy2_100', lines[:3], r.rate, ['clk', 'sync', 'data']), 6)
    # The scanner stands still. The host reads the last position, not every one.
    return lines, *([t for k, t in enumerate(x) if x[k - 1:k] != [t]] for x in (chip, sigrok))


def flexray(name):
    """Channel A. The host checks both CRCs. It has eight buffers for frames of
    up to 16 data bytes, because the next frame can follow after 10 us."""
    lines = [Recording(name).line('A')]
    p = Player(lines)
    prog = p.load(0, 'spdif/spdif_rx.cham', 1 / 15)
    lanes(p, 1, [(host.L_DIV, 6 << 8), (host.L_CTRL, host.lane_ctrl(idle_bits=0)),
                 (host.L_SYNC, host.lane_sync(0b0110, 4))])
    p.b.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])
    count = (5 + 16 + 3) * 10 // 32 + 1
    orders = [count - 1 | count * k << 16 for k in range(8)]

    def crc(bits, width, poly, start):
        reg = start
        for v in bits:
            reg = (reg << 1 ^ (poly if reg >> width - 1 ^ v else 0)) & (1 << width) - 1
        return reg

    def frame(_):
        orders.append(orders.pop(0))
        p.b.write(host.engine_addr(0, host.TX_FIFO), [orders[1]])
        words = p.b.read(prog.labels['ring'] + (orders[-1] >> 16), count)
        raw = [w >> k & 1 for w in words for k in range(32)]
        body = [v for k in range(24) for v in raw[10 * k:10 * k + 8]]

        def number(a, b):
            return int(''.join(map(str, body[a:b])), 2)
        end = 40 + 16 * number(16, 23)
        if (end > 168 or crc(body[3:23], 11, 0x385, 0x01A) != number(23, 34)
                or crc(body[:end], 24, 0x5D6DCB, 0xFEDCBA) != number(end, end + 24)):
            return 'error'
        data = ''.join(f'{number(k, k + 8):02x}' for k in range(40, end, 8))
        return f'frame {number(5, 16)} cycle {number(34, 40)} {data}'
    chip = p.run([0], 200, 1, first=[(0, w) for w in orders[:2]], each=frame)
    sigrok = []
    for row, t in judge('flexray', lines, 1e8, ['channel']):
        if row == 8:
            sigrok.append(f'frame {t.split()[-1]}')
        elif row == 11:
            sigrok[-1] += f' cycle {t.split()[-1]} '
        elif row == 12:
            sigrok[-1] += t.split('0x')[1]
    return lines, chip, sigrok


def i2s(name):
    lines = only(name, 'CLOCK', 'FRAME', 'DATA', window=(0, 200e3))
    p = Player(lines)
    p.load(0, 'i2s/i2s_target.cham', 4 / 60, count=3, in_base=2, out_right=False, **LEFT)
    chip = [f'{w:08x}' for w in p.run([0], 100, 5)]
    return lines, chip, [t[-8:] for t in rows(judge('i2s', lines, 12e6, ['sck', 'ws', 'sd']),
                                              0, 1)]


def miller(name):
    lines = only(name, '0')
    bit = 128 / 13.56
    p = Player(lines)
    p.load(0, 'miller/miller_rx.cham', bit / 32, autopush=True, push_bits=16, **LEFT)
    chip, words = [], []
    for w in p.run([0], 1e3, 5):
        if not w >> 16:
            words.append(w)
            continue
        total = ~w & 0xFFFF
        bits = ''.join(f'{v:016b}' for v in words[:-1])
        rest = total - len(bits)
        chip.append(bits + (f'{words[-1]:b}'.zfill(rest)[-rest:] if rest else ''))
        words = []
    return lines, chip, [t.replace(' ', '') for t in
                         rows(judge('miller', lines, 5e7, ['data'], baudrate=105938), 1)]


def lanes(p, number, regs):
    for reg, value in regs:
        p.b.write(host.lane_addr(number, reg), [value])


def goodcrc(message):
    return len(message) == 4 and int(message, 16) & 0x701F == 1


def without(line, windows):
    """The line without the edges in some time windows."""
    kept, level, now = [], line.first, line.first
    for t in line.edges:
        now ^= 1
        if not any(a <= t <= b for a, b in windows) and now != level:
            kept.append(t)
            level = now
    return Line(line.first, kept, line.length)


def usb_power_delivery(name):
    """The chip is a port that answers every message with GoodCRC, as the
    real device did. Two answers at once would collide, so the recorded ones are
    taken off the line. sigrok reads the line with them."""
    r = Recording(name)
    lines = only(name, max(r.names, key=lambda n: len(r.line(n).edges)), quiet=3e3)
    notes = oracle.decode('usb_power_delivery', samples(lines, 4e6, 2e3), 4e6, {'cc1': 0},
                          annotations=True)
    whole, begin, packets = lines, 0, []
    for start, end, (row, texts) in notes:
        if row == 1:
            begin = start / 4
        elif row == 3:
            packets.append([begin, end / 4, texts[0][2:]])
        elif row in (4, 5, 6) and packets:
            packets[-1][1] = end / 4
            if row == 4:
                packets[-1][2] += ' ' + texts[0].split(']')[1]
    answers = [p for p in packets if goodcrc(p[2])]
    lines = [without(lines[0], [(a - 2, b + 6) for a, b, _ in answers])]
    p = Player(lines)
    p.load(0, 'usb_power_delivery/usb_pd.cham', 4 / 60)
    lanes(p, 0, [(host.L_DIV, 100 << 8), (host.L_CTRL, host.lane_ctrl(idle_bits=2)),
                 (host.L_SYNC, host.lane_sync(0x4444, 16))])
    lanes(p, 1, [(host.L_DIV, 0x400)]
          + host.lane_crc_preset('a', 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF)
          + [(host.L_CTRL, host.lane_ctrl(32)), (host.L_SYNC, host.lane_sync(0, 1))])
    p.b.write(host.X_LANE_IN, [host.lane_input_selects(lane0_p=host.in_pin_ui(0))])

    def message(word):
        if word >> 10 & 3:
            return ('', 'reset', 'error')[word >> 10 & 3]
        head = p.b.read(word & 0x3FF)[0]
        count = head >> 12 & 7
        data = p.b.read((word & 0x3FF) + 1, count) if count else []
        return ' '.join([f'{head & 0xFFFF:04x}'] + [f'{d:08x}' for d in data])
    chip = p.run([0], 2e3, 10, each=message)
    return whole, chip, [t for _, _, t in packets if not goodcrc(t)]


def can(name):
    r = Recording(name)
    rate = 250e3 if 'nmea' in name else 125e3
    lines = only(name, 'CAN_RX' if 'CAN_RX' in r.names else 0, quiet=1e3, window=(0, 1.5e6))
    p = Player(lines)
    bit = 60e6 / rate
    p.load(0, 'can/can_rx.cham', host.can_rx_div(bit) / 256 * 4 / 60)
    lanes(p, 1, host.can_rx_lane_regs(bit))
    p.b.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])

    def frame(word):
        ident, extended, remote, dlc, data = host.can_rx_frame(p.b.read(word & 0x3FF, 4))
        return f'{ident:x}{"x" if extended else ""} [{dlc}] {data.hex(" ")}'.strip()
    chip = p.run([0], 1e3, 20, each=frame)
    sigrok = []
    for row, t in judge('can', lines, 2e6, ['can_rx'], nominal_bitrate=int(rate)):
        if row in (3, 5):
            if row == 5:            # the decoder gives the first 11 bits alone before
                sigrok.pop()
            sigrok.append(re.search(r'0x([0-9a-f]+)', t)[1] + ('x' if row == 5 else ''))
        elif row == 10:
            sigrok[-1] += ' [' + t.split()[-1] + ']'
        elif row == 0:
            sigrok[-1] += ' ' + t[-2:]
    return lines, chip, sigrok


PIDS = {1: 'OUT', 9: 'IN', 5: 'SOF', 13: 'SETUP', 3: 'DATA0', 11: 'DATA1', 2: 'ACK', 10: 'NAK',
        14: 'STALL', 12: 'PRE'}


def usb_ls(name):
    lines = only(name, 'Demi Moore', 'David Prowse', quiet=1e3, window=(0, 400e3))
    p = Player(lines)
    p.load(0, 'usb_ls/usb_ls_rx.cham', 1 / 15, autopush=True, push_bits=32, **LEFT)
    lanes(p, 1, [(host.L_DIV, 40 << 8), (host.L_CTRL, 0x610), (host.L_SYNC, host.lane_sync(1, 8))]
          + host.lane_crc_preset('a', 16, 0x8005, 0xFFFF, 0xFFFF, 0x800D))
    p.b.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0),
                                                       lane1_n=host.in_pin_ui(1))])
    chip, part = [], []
    for w in p.run([0], 100, 1):
        n = w & 255
        if not part or not (w >> 16 == 0 and 4 * len(part) - 3 <= n <= 4 * len(part)):
            part.append(w)
            continue
        rest = n % 4 or 4
        data = b''.join(v.to_bytes(4, 'big') for v in part[:-1]) + part[-1].to_bytes(4, 'big')[-rest:]
        part, pid = [], PIDS.get(data[0] & 15, '?')
        if data[0] >> 4 ^ data[0] & 15 != 15 or pid == '?':
            chip.append('error')
        elif pid[:4] == 'DATA':
            chip.append(f'{pid} ' + data[1:-2].hex(' ').upper() if w >> 15 & 1 else 'error')
        elif len(data) == 3:
            chip.append(f'{pid} address {data[1] & 127} endpoint '
                        f'{data[1] >> 7 | (data[2] & 7) << 1}')
        else:
            chip.append(pid)
    notes = judge('usb_signalling', lines[::-1], 24e6, ['dp', 'dm'], signalling='low-speed',
                  stack=[('usb_packet', {'signalling': 'low-speed'})])
    return lines, [t.strip() for t in chip], usb_packets(notes)


def usb_packets(notes):
    """The packets of sigrok's usb_packet as texts like those above."""
    found = []
    for row, t in notes:
        key, _, value = t.partition(': ')
        if key == 'PID':
            found.append(value)
        elif key == 'Address' and found[-1] != 'SOF':
            found[-1] += ' address ' + value
        elif key == 'Endpoint':
            found[-1] += ' endpoint ' + value
        elif key == 'Databyte':
            found[-1] += ' ' + value
        elif 'error' in t.lower() or 'invalid' in t.lower():
            found.append('bad')
    return found


def am230x(name):
    """Here the chip is the host: it asks, and the recorded answer of the
    sensor starts when the chip lets the line go."""
    names = Recording(name).names
    wire_ = 'SDA' if 'SDA' in names else 'RHT_IO'
    line = Recording(name).line(wire_)
    edges, answers, k = line.edges, [], 0
    while k + 84 <= len(edges):         # a long low, then 83 edges of an answer
        down = line.first ^ k & 1       # edge k ends this level
        if not down and k and edges[k] - edges[k - 1] > 150 and edges[k + 83] - edges[k] < 7e3:
            answers.append([t - edges[k] for t in edges[k:k + 85] if t < edges[k] + 7e3])
            k += 83
        else:
            k += 1
    small = 'dht11' in name
    pad, b, chip = 8, Board(od=[8]), []
    b.load(0, 'am230x/am230x_host.cham', 1, outs=[pad], ins=[pad], in_right=False,
           autopush=True, push_bits=32)
    b.drive(pad, 1)
    b.start(0)
    for a in answers[:12]:
        b.put(0, [1 << 16 | 1000])
        assert b.until(pad, 0, 5e3) and b.until(pad, 1, 5e3)
        b.play(pad, [(k & 1, t1 - t0) for k, (t0, t1) in enumerate(zip(a[1:], a[2:] + [a[-1] + 9]))],
               at=b.us() + a[1])
        word, check = b.get(0, 2, 20e3)
        assert check & 255 == sum(word.to_bytes(4, 'big')) & 255, 'checksum'
        t = word & 0x7FFF
        chip.append(f'{word >> 24}.0 % {t >> 8}.0 C' if small else
                    f'{(word >> 16) / 10:.1f} % {t / 10 * (-1 if word >> 15 & 1 else 1):.1f} C')
        b.wait_us(300)
    b.close()
    lines = only(name, wire_, quiet=30e3)
    sigrok = rows(judge('am230x', lines, 1e6, ['sda'],
                        device='dht11' if small else 'am230x/rht'), 5, 6)
    sigrok = [f'{h.split()[1]} % {t.split()[1]} C' for h, t in zip(sigrok[::2], sigrok[1::2])]
    return cut(lines, 0, len(answers) * 5e3), chip, sigrok[:12]


def ook_oregon(name):
    """The chip gives the Manchester bits. They are compared with the bits
    that sigrok's ook gives, both without the preamble, whose first bits depend
    on where a reader starts."""
    lines = only(name, 'D0')
    p = Player(lines)
    p.load(0, 'ook/ook_rx.cham', 1e6 / 1024 / 16, autopush=True, **LEFT)
    chip, words = [], []
    got = p.run([0], 20e3, 200)
    while got:                          # full words, the rest, then the number of bits
        for n in range(1, len(got)):
            if got[n] < 1000 and got[n] // 32 == n - 1:
                break
        else:
            break
        bits = ''.join(f'{w:032b}' for w in got[:n - 1])
        rest = got[n] % 32
        chip.append(bits + (f'{got[n - 1]:032b}'[-rest - 1:-1] if rest else ''))
        got = got[n + 1:]
    raw = oracle.decode('ook', samples(lines, 25e3), 25e3, {'data': 0})
    sigrok = [''.join(b[2] for b in d) for _, _, d in raw]
    chip, sigrok = ([re.sub('^(11+|[01]*?(?=00|11))', '', t) for t in x] for x in (chip, sigrok))
    # One of them may see a bit more in the last edge.
    for k, (x, y) in enumerate(zip(chip, sigrok)):
        if abs(len(x) - len(y)) < 3:
            chip[k], sigrok[k] = x[:len(y)], y[:len(x)]
    return lines, chip, sigrok


def uart(name):
    channel, baud = next(v for k, v in UARTS.items() if k in name)
    lines, bit = [Recording(name).line(channel)], 1e6 / baud
    # A reader can only start in a pause of the sender.
    level, edges = lines[0].first, [0] + lines[0].edges
    pause = next((a for k, (a, b) in enumerate(zip(edges, edges[1:]))
                  if level ^ k & 1 and b - a > 11 * bit), 0)
    lines = cut(shorten(cut(lines, pause, 1e12), 5e3)[0], 0, 250e3)
    p = Player(lines)
    p.load(0, 'uart_rx/uart_rx.cham', 1e6 / baud / 4, autopush=True, push_bits=32)
    chip = ['error' if w >> 8 & 1 else f'{w & 255:02x}' for w in p.run([0], 5e3, 10)]
    sigrok = [t for t in rows(judge('uart', lines, 16 * baud, ['rx'], baudrate=baud, format='hex'),
                              0)]
    return lines, chip, [t.lower() for t in sigrok]


# Part of the file name: (wire, bit/s). All send 8 bits without parity, or 7
# bits with parity, which looks the same.
UARTS = {
    'gps/': ('TX', 9600), 'amulet': ('Pin 1', 115200), '6200-2nm': (0, 1200),
    'cyrustek': ('RX', 2400), 'rockband': ('RX', 31250), 'falcosoft': ('CH1', 31250),
    'pan1321': (0, 115200), 'trekstor': ('TX', 115200), 'ut-d04': ('RX', 2400),
    'ut61e': ('SDO', 19200), 'va18b': ('RX', 2400), 'flowmeter': ('RXTX', 9600), 'wizmodbus': ('RX', 9600),
}


# protocol: (function, files, what the devices are)
RUNS = {
    'cec': (cec, 'cec/*.sr', 'a Sony TV with a Yamaha and a Denon amplifier'),
    'usb_power_delivery': (usb_power_delivery, 'usb_power_delivery/**/*.sr',
                           'chargers with a MacBook, a Chromebook Pixel, a ThinkPad and a '
                           'sink module'),
    'qi': (qi, 'qi/**/*.sr', 'two wireless charging receivers'),
    'can': (can, 'can/[mn]*/**/*.sr', 'a Microchip demo board, and a boat: GPS and fuel flow '
            'on NMEA 2000'),
    'sae_j1850_vpw': (sae_j1850_vpw, 'sae-j1850/**/*.sr', 'a General Motors engine computer'),
    'dmx512': (dmx512, 'dmx512/**/*.sr', 'stage lighting desks of five makers'),
    'dali': (dali, 'dali/**/*.sr', 'a Rako lighting controller with its ballasts'),
    'dsi': (dsi, 'dsi/**/*.sr', 'a Rako dimmer'),
    'em4100': (em4100, 'rfid/*4*/**/*.sr', 'cards and key fobs. The file name has the number'),
    'wiegand': (wiegand, 'wiegand/**/*.sr', 'a card reader'),
    'miller': (miller, 'miller/**/*.sr', 'an MFRC522 card reader'),
    'dcf77': (dcf77, 'dcf77/**/*.sr', 'the time signal of Germany, off the air'),
    'ir_nec': (ir_nec, 'ir/nec/**/*.sr', 'three remote controls'),
    'ir_rc5': (ir_rc5, 'ir/rc-5/**/*.sr', 'a remote control'),
    'ir_rc6': (ir_rc6, 'ir/rc-6/**/*.sr', 'three remote controls'),
    'ir_sirc': (ir_sirc, 'ir/sirc/*.sr', 'Sony remote controls'),
    'am230x': (am230x, 'am230x/**/*.sr', 'eight types of humidity sensor'),
    'ook_oregon': (ook_oregon, 'ook/oregon/**/*.sr', 'four weather sensors'),
    'uart': (uart, 'uart/**/*.sr', 'multimeters, a scale, a GPS receiver, a music keyboard, '
             'Bluetooth modules, an e-book reader, a display and Modbus devices'),
    'usb_ls': (usb_ls, 'usb/hid/mouse/logitech_rx250/*.sr', 'a Logitech mouse'),
    'pjdl': (pjdl, 'pjon/**/*.sr', 'two microcontroller boards'),
    'caliper': (caliper, 'caliper/*.sr', 'a digital caliper. The file name has the length'),
    'signature': (signature, 'signature/[0-9U]*.sr', 'a Hewlett-Packard instrument. The file name '
                  'has the signature of its service manual'),
    'rc_encode': (rc_encode, 'rc/pt2262/**/*.sr', 'a remote control for mains sockets'),
    'stepper_motor': (stepper_motor, 'stepper_motor/smoothieware/smoothieware_snippet.sr',
                      'two axes of a machine with stepper motors'),
    'xy2_100': (xy2_100, 'xy2-100/*.sr', 'a laser scanner controller'),
    'flexray': (flexray, 'flexray/**/*.sr', 'a FlexRay evaluation board'),
    'i2c_target': (i2c_target, 'i2c/**/*.sr', 'the controllers of many boards. The chip answers in '
                   'place of the memory, clock or sensor'),
    'mdio': (mdio, 'mdio/lan8720a/*.sr', 'the station that asks a LAN8720A network transceiver. '
             'The chip answers in its place'),
    'spi_target': (spi_target, 'spi/[am][da][fx][47][32][51]*/*[9z].sr', 'two microcontrollers, one with a display '
                   'driver and one with a synthesizer. The chip answers in place of the device'),
    'i2s': (i2s, 'i2s/**/2ch-32bit-8khz.sr', 'an audio stream'),
}


def files(protocol):
    root = fetch()
    found = sorted(os.path.relpath(f, root) for f in
                   glob.glob(os.path.join(root, RUNS[protocol][1]), recursive=True))
    if protocol == 'sae_j1850_vpw':
        found += [f + '#straight' for f in found]
    # 9600_8o2, vc940 and brainchild send 8 bits and parity: programs/uart_rx takes 8.
    # The mouse sends 1.5 Mbit/s. Four recordings have 0.3 to 3.3 samples in a bit.
    found = [f for f in found if not re.search('_(500khz|1_51|3_12|5mhz)', f) or '12_5' in f]
    # The I2C recordings with a line for SCL and one for SDA, and under 5 s long.
    if protocol == 'i2c_target':
        found = [f for f in found if standin(f)]
    return [f for f in found if protocol != 'uart' or
            any(k in f for k in UARTS) and '8o2' not in f]


def one(protocol, name):
    begin = time.time()
    try:
        lines, chip, sigrok = RUNS[protocol][0](name)
        length = max(x.length for x in lines) / 1e3
    except Exception as error:      # one failed run must not hide the others
        import traceback
        return protocol, name, 0, [repr(error), traceback.format_exc()], [], time.time() - begin
    return protocol, name, length, chip, sigrok, time.time() - begin


def shortest(old):
    """One recording of each protocol, the one with the least to simulate. The
    chip's clock runs at 60 MHz, so that is the length."""
    return [(p, min((f for f in old[p] if old[p][f][2]), key=lambda f: old[p][f][0]))
            for p in old if p != 'dcf77']


def main():
    words = [a for a in sys.argv[1:] if a[0] != '-']
    wanted = [a for a in words if a in RUNS] or list(RUNS)
    parts = [a for a in words if a not in RUNS]
    build()
    jobs = [(p, f) for p in wanted for f in files(p)
            if not parts or any(x in f for x in parts)]
    old = json.load(open(RESULTS)) if os.path.exists(RESULTS) else {}
    if '--short' in sys.argv:
        jobs = shortest(old)
    part, of = map(int, os.environ.get('SHARD', '0/1').split('/'))
    jobs = jobs[part::of]
    results, changed = [], 0
    with ProcessPoolExecutor(int(os.environ.get('JOBS', 5))) as pool:
        for job in as_completed([pool.submit(one, *j) for j in jobs]):
            protocol, name, length, chip, sigrok, seconds = job.result()
            errors = sum(x in ('error', 'bad CRC') for x in chip)
            chip = [x for x in chip if x not in ('error', 'bad CRC')]
            same = sum(m.size for m in difflib.SequenceMatcher(None, chip, sigrok, False)
                       .get_matching_blocks())
            row = [round(length, 1), same, len(sigrok), len(chip), errors]
            print(f'{"same" if chip == sigrok and chip else "DIFF"} {name}: {length:.0f} ms, '
                  f'chip {len(chip)} and {errors} errors, sigrok {len(sigrok)}, same {same}, '
                  f'{seconds:.0f} s', flush=True)
            if chip != sigrok or '-v' in sys.argv:
                print('   chip  ', chip[:12], '\n   sigrok', sigrok[:12])
            if name in old.get(protocol, {}) and old[protocol][name] != row:
                print('   not as in results.json:', old[protocol][name])
                changed += 1
            if chip or sigrok or errors:        # some have no message at all
                results.append([protocol, name, row, chip, sigrok])
    if 'RESULT' in os.environ:
        with open(os.environ['RESULT'], 'w') as f:
            json.dump(sorted(results), f)
    if '--save' in sys.argv:
        for protocol, name, row, _, _ in results:
            old.setdefault(protocol, {})[name] = row
        with open(RESULTS, 'w', newline='\n') as f:
            f.write('{\n' + ',\n'.join(' %s: {\n%s}' % (json.dumps(p), ',\n'.join(
                '  %s: %s' % (json.dumps(n), json.dumps(old[p][n])) for n in sorted(old[p])))
                for p in RUNS if p in old) + '\n}\n')
        return 0
    print(f'{len(results)} recordings, {changed} not as in results.json')
    return changed > 0


if __name__ == '__main__':
    sys.exit(main())
