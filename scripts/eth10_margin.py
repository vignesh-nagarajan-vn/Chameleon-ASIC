#!/usr/bin/env python3
"""Receive margin of programs/10base_t/eth10_rx.cham.

    python scripts/eth10_margin.py            # writes docs/eth10-rx-margin.md
    python scripts/eth10_margin.py --frames 5 --out /tmp/quick.md

Sections 1 to 3 of the report run the committed Verilog (src/chameleon.v with
the SRAM model) compiled by Verilator. The script only sees the chip's pins:
it loads the program over the host SPI and drives ui_in[0] with the frames of
test/eth10_partner.py. Section 4 runs lane settings on the golden lane model.
The random numbers are seeded by the point, so a rerun gives the same table.
"""

import argparse
import ctypes
import multiprocessing
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'test')]

from chameleon import asm, host  # noqa: E402
from chameleon.lane import Lane  # noqa: E402
import eth10_partner as partner  # noqa: E402

CLOCK_NS = 1000 / 60
E, RX_PIN, BUFFER, WORDS = 1, 0, 0x100, 0x180
CS_N, SCK, MOSI, MISO = 7, 6, 5, 7
SCK_HALF = 6                  # clocks: 5 MHz

PPM = (-200, -100, 0, 100, 200)
JITTER = (0, 4, 8, 8.3, 9, 10, 13.5)
WIDE_PPM = (-300000, -250000, -200000, -100000, 100000, 200000, 250000, 300000)


# ---------------------------------------------------------------- the chip

def build(into):
    src = [os.path.join(ROOT, 'src', f) for f in ('chameleon.v', 'sram_bb.v')]
    src += [os.path.join(ROOT, 'test', 'sram_model', f) for f in
            ('RM_IHPSG13_1P_1024x32_c2_bm_bist.v', 'RM_IHPSG13_1P_core_behavioral_bm_bist.v')]
    lib = os.path.join(into, 'chip.so')
    done = subprocess.run(
        ['verilator', '--cc', '--exe', '--build', '-j', '4', '-O3', '--no-timing',
         '-Wno-fatal', '-Wno-lint', '-Wno-style', '-Wno-COMBDLY', '-DFUNCTIONAL', '-DSIM',
         '-CFLAGS', '-fPIC -O3', '-LDFLAGS', '-shared', '--prefix', 'Vtop',
         '--top-module', 'tt_um_vignesh_nagarajan_vn_chameleon',
         '-Mdir', os.path.join(into, 'obj'), '-o', lib,
         *src, os.path.join(ROOT, 'scripts', 'eth10_margin.cpp')],
        capture_output=True, text=True)
    if done.returncode:
        sys.exit(done.stdout[-2000:] + done.stderr[-4000:])
    return lib


class Chip:
    """The chip with eth10_rx running, driven clock by clock at its pins."""

    def __init__(self, lib):
        self.lib = ctypes.CDLL(lib)
        self.lib.chip_new.restype = ctypes.c_void_p
        self.lib.chip_run.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p,
                                      ctypes.c_long, ctypes.c_int]
        self.chip = self.lib.chip_new()
        self.run(bytes([1 << CS_N]) * 10, rst_n=0)
        self.wait(10)
        prog = asm.assemble_file(
            os.path.join(ROOT, 'programs', '10base_t', 'eth10_rx.cham'), 0x40)[0]
        self.write(prog.base, prog.words)
        for reg, value in host.eth10_rx_lane_regs():
            self.write(host.lane_addr(1, reg), [value])
        pin = host.in_pin_ui(RX_PIN)
        self.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=pin)])
        self.write(host.xbar_in_addr(E), [host.input_selects([pin])])
        self.write(host.engine_addr(E, host.CFG0), host.cfg_words(prog.config(), 0x100))
        self.write(host.engine_addr(E, host.CONTROL), [host.CTRL_START])
        self.wait(200)
        self.has_buffer = False

    def run(self, ui, rst_n=1):
        uo = ctypes.create_string_buffer(len(ui))
        self.lib.chip_run(self.chip, bytes(ui), uo, len(ui), rst_n)
        return uo.raw

    def wait(self, clocks):
        self.run(bytes([1 << CS_N]) * clocks)

    def spi(self, out):
        ui, rises = bytearray(SCK_HALF), []
        for byte in out:
            for k in range(7, -1, -1):
                v = (byte >> k & 1) << MOSI
                ui += bytes([v]) * SCK_HALF
                rises.append(len(ui) - 1)
                ui += bytes([v | 1 << SCK]) * SCK_HALF
        ui += bytes(SCK_HALF) + bytes([1 << CS_N]) * (2 * SCK_HALF)
        uo = self.run(ui)
        bits = [uo[i] >> MISO & 1 for i in rises]
        return [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]

    def write(self, addr, words):
        self.spi(host.write_frame(addr, words))

    def read(self, addr, count=1):
        return host.parse_read(self.spi(host.read_frame(addr, count)), count)

    def receive(self, frame, line_edges, phase, check):
        """Send one frame. True if the chip reports it whole with a good FCS."""
        if not self.has_buffer:
            self.write(host.engine_addr(E, host.TX_FIFO), [host.eth10_rx_buffer(BUFFER, WORDS)])
            self.has_buffer = True
        self.run(sampled(line_edges, phase, idle=1 << CS_N))
        if not self.read(host.engine_addr(E, host.FIFO_STATUS))[0] >> 2 & 3:
            return False
        self.has_buffer = False
        word = self.read(host.engine_addr(E, host.RX_FIFO))[0]
        length, ok, _ = host.eth10_rx_frame(word, BUFFER)
        if ok:
            assert length == len(frame), 'good FCS with a wrong length'
            if check:
                words = self.read(BUFFER, (length + 3) // 4)
                data = b''.join(w.to_bytes(4, 'little') for w in words)[:length]
                assert data == frame, 'good FCS with wrong data'
        return ok


def sampled(line_edges, phase, idle=0, tail=600):
    """What the chip's clock samples: the level at every clock, from a line
    that starts 30 + phase clocks in and is quiet for `tail` clocks after."""
    out, level = bytearray(), 0
    for t, new in line_edges:
        n = -int(-(t / CLOCK_NS + 30 + phase) // 1)      # first clock at or after t
        out += bytes([idle | level]) * (n - len(out))
        level = new
    return bytes(out) + bytes([idle]) * tail


def chip_point(job):
    lib, ppm, jitter, shape, octets, frames = job
    rng = random.Random(repr((ppm, jitter, shape, octets)))
    chip, good = Chip(lib), 0
    for k in range(frames):
        f = partner.with_fcs(rng.randbytes(octets - 4))
        e = partner.frame_edges(f, ppm=ppm, jitter_ns=jitter, rng=rng, shape=shape)
        good += chip.receive(f, e, rng.random(), check=k == 0)
    return good


# ----------------------------------------------------------- the lane model

MODES = {'Manchester': 0x142, 'NRZ': 0x102, 'NRZ, inverted': 0x502}
IDLE_BITS = (0, 1, 2, 8)
SEARCH_JITTER = (0, 4, 8, 9)
LDIVS = sorted({v for n in range(0x200, 0xC01, 0x20) for v in (n, n - 1) if v >= 0x200})


def lane_receives(setting, frame, ppm, jitter, rng):
    mode, idle_bits, ldiv = setting
    lane = Lane()
    lane.write_cfg(0, ldiv)
    lane.write_cfg(5, host.lane_ctrl(32, idle_bits=idle_bits))
    lane.write_cfg(6, host.lane_sync(0xAAAB, 16))
    lane.write_mode(MODES[mode])
    lane.step(0, 0)
    lane.rx_arm()
    want, got = partner.bits_of(frame), []
    e = partner.frame_edges(frame, ppm=ppm, jitter_ns=jitter, rng=rng)
    for v in sampled(e, rng.random(), tail=30):
        lane.step(v, 0)
        n = lane.rx_count
        if n >= 8:
            got += [lane.rx_data >> i & 1 for i in range(n)]
            lane.take_rx(n)
            if got != want[:len(got)]:
                return False
    got += [lane.rx_data >> i & 1 for i in range(lane.rx_count)]
    return got[:len(want)] == want


def lane_score(job):
    """How many of the points, in order, the setting receives without losing
    one of `frames` frames."""
    setting, points, octets, frames = job
    for k, (ppm, jitter) in enumerate(points):
        rng = random.Random(repr((ppm, jitter, octets)))
        for _ in range(frames):
            f = partner.with_fcs(rng.randbytes(octets - 4))
            if not lane_receives(setting, f, ppm, jitter, rng):
                return k
    return len(points)


# --------------------------------------------------------------- the report

def table(head, rows):
    lines = ['| ' + ' | '.join(map(str, r)) + ' |' for r in [head] + rows]
    return '\n'.join([lines[0], '|' + '---|' * len(head)] + lines[1:])


def ranges(ldivs):
    """Neighboring values of LDIVS joined into ranges, as text."""
    at, out = [LDIVS.index(v) for v in sorted(ldivs)], []
    for i in at:
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ', '.join('%.3f to %.3f' % (LDIVS[a] / 256, LDIVS[b] / 256) if a != b
                     else '%.3f' % (LDIVS[a] / 256) for a, b in out)


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--frames', type=int, default=20, help='frames per point')
    p.add_argument('--long', type=int, default=400, help='frames per point, section 2')
    p.add_argument('--jobs', type=int, default=4)
    p.add_argument('--out', default=os.path.join(ROOT, 'docs', 'eth10-rx-margin.md'))
    a = p.parse_args()
    command = 'python scripts/eth10_margin.py'
    if (a.frames, a.long) != (20, 400):
        command += ' --frames %d --long %d' % (a.frames, a.long)

    with tempfile.TemporaryDirectory() as tmp, multiprocessing.Pool(a.jobs) as pool:
        lib = build(tmp)
        grid = [(lib, ppm, j, 'extreme', 1518, a.frames) for j in JITTER for ppm in PPM]
        uniform = [(lib, 100, j, 'uniform', 1518, a.frames) for j in JITTER]
        wide = [(lib, ppm, 0, 'extreme', 1518, a.frames) for ppm in WIDE_PPM]
        part = a.long // 4
        # Four chips per long point: the frame length is part of the seed.
        long = [(lib, ppm, 8, 'extreme', 1518 - k, part) for ppm in (-100, 100)
                for k in range(4)]
        jobs = long + grid + uniform + wide
        good = dict(zip(jobs, pool.map(chip_point, jobs, chunksize=1)))

        settings = [(m, i, d) for m in MODES for i in IDLE_BITS for d in LDIVS]
        points = [(ppm, j) for j in SEARCH_JITTER for ppm in (100, -100)]
        scores = dict(zip(settings, pool.map(
            lane_score, [(s, points, 256, 4) for s in settings], chunksize=8)))

    n = a.frames
    text = ['# 10BASE-T receive margin', '', 'Generated by:', '', '```bash', command, '```', '',
            'Program: [eth10_rx.cham](../programs/10base_t/eth10_rx.cham). Sender: '
            '[eth10_partner.py](../test/eth10_partner.py), with its own clock. The offset is '
            'the sender\'s clock against the chip\'s. "Extreme" jitter moves every edge by '
            'exactly plus or minus the stated time, at random. "Uniform" jitter moves it '
            'anywhere between. The line is ideal otherwise: no noise, no unequal rise and '
            'fall, no metastable samples. A frame counts when the chip reports a good FCS; '
            'the first frame of each point is also read back and compared.', '',
            '## 1. Offset and jitter, on the RTL', '',
            'Frames received out of %d, 1518 octets each, extreme jitter.' % n, '']
    text.append(table(['Edge jitter'] + ['%+d ppm' % q if q else '0 ppm' for q in PPM],
                      [['+/-%g ns' % j] + [good[lib, q, j, 'extreme', 1518, n] for q in PPM]
                       for j in JITTER]))
    text += ['', 'Same at +100 ppm with uniform jitter:', '',
             table(['Edge jitter'] + ['+/-%g ns' % j for j in JITTER],
                   [['Received'] + [good[j] for j in uniform]]), '',
             '## 2. More frames at +/-8 ns, on the RTL', '',
             table(['Offset', 'Jitter', 'Frames sent', 'Received'],
                   [['%+d ppm' % q, 'extreme, +/-8 ns', 4 * part,
                     sum(good[j] for j in long if j[1] == q)] for q in (-100, 100)]),
             '', 'Frame lengths 1515 to 1518 octets.', '',
             '## 3. Offset alone, on the RTL', '',
             'Frames received out of %d, 1518 octets each, no jitter.' % n, '',
             table(['Offset'] + ['%+g%%' % (q / 1e4) for q in WIDE_PPM],
                   [['Received'] + [good[j] for j in wide]]), '',
             '## 4. Lane settings, on the golden lane model', '',
             'Every combination of codec (%s), `IDLE_BITS` (%s) and `LDIV` from 2 to 12 '
             'in steps of 1/8, each with its neighbor 1/256 below: %d settings, 4 frames of '
             '256 octets per point, extreme jitter. The table lists the `LDIV` values that '
             'receive all frames at both +100 and -100 ppm.'
             % (', '.join(MODES), ', '.join(map(str, IDLE_BITS)), len(settings)), '']
    rows = []
    for m in MODES:
        for i in IDLE_BITS:
            row = ['%s, `IDLE_BITS` %d' % (m, i)]
            for k in range(len(SEARCH_JITTER)):
                row.append(ranges([d for d in LDIVS if scores[m, i, d] >= 2 * k + 2])
                           or 'none')
            rows.append(row)
    text += [table(['Setting'] + ['+/-%g ns' % j for j in SEARCH_JITTER], rows), '',
             'The first column is too kind to `LDIV` 2.000 to 2.496. Four short frames for each '
             'offset came through, but the [proof](../formal/timing/README.md) shows that longer '
             'ones can lose a bit there. From 2.500 to 2.996 the proof agrees.', '']
    with open(a.out, 'w') as out:
        out.write('\n'.join(text))
    print('\n'.join(text))


if __name__ == '__main__':
    main()
