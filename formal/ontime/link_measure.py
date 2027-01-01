"""Measures the sets of link_predictions.json on the RTL: does one host serve them all? (rules.md section 7)

    python3 formal/ontime/link_measure.py            # 14 sets, 4 start phases each, writes link_results.json
    python3 formal/ontime/link_measure.py --short    # one set of each kind at one phase, compared with the saved result
    python3 formal/ontime/link_measure.py --control  # the same devices and host with fewer programs, adds `control` to the file
    python3 formal/ontime/link_measure.py --own      # small programs made for this file, prints only

Each run has one SPI host and a device on every wire (test_link_rtl.py). Sets predicted to fit get the
host that link.py names, and the devices send as fast as they may. The others get a host that serves
the earliest deadline first and knows all levels without asking, and devices at the nominal rate.
What counts as wrong is read from the pads and over SPI: a late edge, a wrong bit, a lost or wrong
word, RX_OVERFLOW, TX_DROP.
"""

import argparse
import hashlib
import json
import multiprocessing
import os
import random
import subprocess
import sys
import tempfile
import time

import library
import link
import rtl
from library import HERE, ROOT
from chameleon import asm, host

rtl.WORK = os.environ.get('ONTIME_LINK') or os.path.join(tempfile.gettempdir(), 'ontime_link')
PHASES = 4
STOP, TAIL, LAST = 150_000, 30_000, 400_000     # clocks of a run that should have no error
SHORT = ('ws2812 spi_target', 'uart_rx tdm_controller')
BIT_CAN, BIT_DMX, BIT_UART, BIT_WS = 120, 240, 60, 75


# ------------------------------------------------------------------ what each program has on its wire

class Wire:
    """The lines of a program, the device on them, the words of the host, and the judge of its output pads.

    lines     engine inputs, engine outputs that always drive, engine outputs that are released at times
    traffic   (rng, fast, last) -> {'device', 'data', 'tx', 'period', 'lag', ...} for test_link_rtl.py
    judge     (edges of the first output, words that the host pushed) -> list of what is wrong, or None"""

    def __init__(self, inputs, outputs, tri, traffic, judge=None, rx=None, echo=False, filters=None):
        self.inputs, self.outputs, self.tri = inputs, outputs, tri
        self.traffic, self.judge, self.rx, self.echo, self.filters = traffic, judge, rx, echo, filters or {}


def some(rng, n, bits):
    return [rng.getrandbits(bits) for _ in range(n)]


def serial(full, lag):
    def traffic(rng, fast, last):
        bit = BIT_UART * (0.98 if fast else 1)
        return dict(device='Serial', data=dict(bit=bit, full=full, words=some(rng, last // 580, 8)), period={'rx': 10 * bit}, lag=lag)
    return traffic


def dmx_in(rng, fast, last):
    bit = 235.2 if fast else BIT_DMX            # 3.92 us or 4 us
    return dict(device='Dmx', data=dict(bit=bit, brk=5280, mab=480, packet=20 if fast else 513, words=some(rng, last // 2500, 8)),
                period={'rx': 11 * bit}, lag=90)


def dac_in(rng, fast, last):
    frame = 700 if fast else 824
    return dict(device='Dac', data=dict(frame=frame, words=some(rng, last // 700, 11)), period={'rx': frame}, lag=32)


def spi_in(rng, fast, last):
    n = last // 3200 + 4
    return dict(device='SpiController', data=dict(half=200, words=some(rng, n, 8)), period={'rx': 3200, 'tx': 3200}, lag=20,
                wire_takes=True, tx=[[rng.randrange(255), 3200, False] for _ in range(n)], release=0)


def i2s_in(rng, fast, last):
    return dict(device='I2sController', data=dict(half=78.125, bits=16, words=some(rng, last // 2400, 16)), period={'rx': 2500}, lag=20)


def i2s_out(rng, fast, last):
    """The host sends one word to start the clock, and then silence: sending may rest."""
    return dict(device='Codec', data=dict(kind='i2s', bits=16, line=0, words=some(rng, last // 600, 16)), period={'rx': 625}, lag=30,
                tx=[[13, 0, False], [0xA5C30000, 60, False]], release=0)


def tdm_out(rng, fast, last):
    n = last // 1876 + 4
    return dict(device='Codec', data=dict(kind='tdm', bits=32, line=3, words=some(rng, n, 32)), period={'rx': 1876, 'tx': 1876}, lag=36,
                tx=[[w, 1920 if k < 2 else 1876, False] for k, w in enumerate(some(rng, n, 32))], release=0)


def ws_out(rng, fast, last):
    return dict(tx=[[w, 2400, True] for w in some(rng, last // 2400 + 4, 32)])


def uart_out(rng, fast, last):
    return dict(tx=[[w, 600, True] for w in some(rng, last // 600 + 4, 8)])


def dmx_out(rng, fast, last):
    """Packets of 24 slots, the shortest without idle time."""
    tx = []
    for _ in range(last // 74_880 + 2):
        b = some(rng, 24, 8)
        tx += [[24, 0, True]] + [[int.from_bytes(bytes(b[k:k + 4]), 'little'), 0, False] for k in range(0, 24, 4)]
    return dict(tx=tx)


def can_frame(ident, data):
    """Bits of a CAN 2.0A data frame on the line, from the start bit to the end of the intermission, and how many of them
    come before the first data bit and before data bit 32."""
    msb = lambda v, n: [v >> n - 1 - i & 1 for i in range(n)]
    bits = [0] + msb(ident, 11) + [0, 0, 0] + msb(len(data), 4) + [b for d in data for b in msb(d, 8)]
    crc = 0
    for b in bits:
        crc = crc << 1 ^ (0x4599 if b ^ crc >> 14 & 1 else 0)
        crc &= 0x7FFF
    line, run, at = [], 0, []
    for k, b in enumerate(bits + msb(crc, 15)):
        if k in (19, 51):
            at.append(len(line))
        run = run + 1 if line and line[-1] == b else 1
        line.append(b)
        if run == 5:
            line.append(1 - b)
            run = 1
    return line + [1] * 13, at


def can_out(rng, fast, last):
    """Frames with 8 bytes. A word is taken before the line has sent what came before it."""
    tx, rest = [], 0
    for _ in range(last // 13_000 + 2):
        ident, data = rng.getrandbits(11), bytes(some(rng, 8, 8))
        line, at = can_frame(ident, data)
        words = host.can_words(ident, data)
        tx += [[words[0], rest, True], [words[1], at[0] * BIT_CAN, False], [words[2], (at[1] - at[0]) * BIT_CAN, False]]
        rest = (len(line) - at[1]) * BIT_CAN + 60
    return dict(tx=tx)


# ------------------------------------------------------------------ the judges of the output pads

class Line:
    """One output pad as a list of (clock, level), with a place to read from."""

    def __init__(self, edges, whole=True):
        self.edges, self.whole = edges, whole       # `whole`: the run went on until the last word was on the line

    def at(self, clock):
        v = 0
        for c, x in self.edges:
            if c > clock:
                break
            v = x
        return v

    def next(self, clock, level):
        """First change to this level from `clock` on."""
        return next((c for c, v in self.edges if c >= clock and v == level), None)

    def part(self, clock):
        """The same line without what was long before this clock. Keeps reading fast."""
        k = max((i for i, (c, _) in enumerate(self.edges) if c <= clock), default=0)
        self.edges = self.edges[k:]


def off_grid(line, start, end, bit, loose=4):
    """First edge in a frame that is not a whole number of bits behind its start."""
    for c, _ in line.edges:
        if start < c < end:
            d = (c - start + bit / 2) % bit - bit / 2
            if abs(d) > loose:
                return c
    return None


def judge_ws(line, pushed):
    """All bits of a strip follow each other every 75 clocks, whatever the words are. The line may end with the strip only."""
    res, rises = [], [c for c, v in line.edges if v]
    falls = [c for c, v in line.edges if not v and rises and c > rises[0]]
    bits = [b - a > 37 for a, b in zip(rises, falls)]
    got = [int(''.join('01'[b] for b in bits[k:k + 32]), 2) for k in range(0, len(bits) // 32 * 32, 32)]
    off = [c - BIT_WS * k for k, c in enumerate(rises)]
    low = high = off[0] if off else 0
    for k, d in enumerate(off):
        low, high = min(low, d), max(high, d)
        if high - low > 4:
            res.append('bit %d of word %d comes %d clocks late at clock %d' % (k % 32, k // 32, high - low, rises[k]))
            break
    return res + compare(got, [w for _, w in pushed], 'word on the line', line.whole)


def judge_uart(line, pushed):
    res, got, t = [], [], 0
    while True:
        t = line.next(t, 0)
        if t is None:
            break
        line.part(t)
        b = [line.at(t + BIT_UART * k + 30) for k in range(10)]
        bad = off_grid(line, t, t + 9.5 * BIT_UART, BIT_UART)
        if bad or b[0] or not b[9]:
            res.append('an edge or stop bit of byte %d is wrong near clock %d' % (len(got), bad or t))
            break
        got.append(sum(v << k for k, v in enumerate(b[1:9])))
        t += round(9.5 * BIT_UART)
    return res + compare(got, [w & 255 for _, w in pushed], 'byte on the line')


def judge_dmx(line, pushed):
    """Breaks of 92 us, marks of 12 us, breaks 1204 us apart, 4 us a bit. Slots may come late: E1.11 allows a mark of up to 1 s."""
    words, res, got, t, before = [w for _, w in pushed], [], [], 0, None
    want = []
    while words:
        n = words.pop(0)
        part = b''.join(w.to_bytes(4, 'little') for w in words[:-(-n // 4)])
        words = words[-(-n // 4):]
        want.append(list(part[:n]))
    for data in want:
        t = line.next(t, 0)
        up = t is not None and line.next(t, 1)
        if not up or up - t < 92 * 60:
            return res + ['no break where one should be, near clock %s' % t]
        if before is not None and t - before < 1204 * 60:
            res.append('breaks too close at clock %d' % t)
        before, mark = t, up
        for k in range(len(data)):
            t = line.next(mark, 0)
            if t is None or not k and t - up < 12 * 60:
                return res + ['slot %d is missing or too early near clock %d' % (k, mark)]
            line.part(t)
            b = [line.at(t + BIT_DMX * i + 120) for i in range(11)]
            bad = off_grid(line, t, t + 10.5 * BIT_DMX, BIT_DMX)
            if bad or b[0] or b[9:] != [1, 1]:
                return res + ['an edge or stop bit of slot %d is wrong near clock %d' % (k, bad or t)]
            got.append(sum(v << i for i, v in enumerate(b[1:9])))
            mark = t + round(10.5 * BIT_DMX)
        t = mark
    return res + compare(got, [b for d in want for b in d], 'slot on the line')


def judge_can(line, pushed):
    """Every frame bit for bit as a CAN node has to see it, stuff bits and CRC included, and all edges on the grid of its start."""
    words, t = [w for _, w in pushed], 0
    for n in range(0, len(words), 3):
        head, data = words[n], words[n + 1:n + 3]
        rev = lambda v, k: int(format(v & (1 << k) - 1, '0%db' % k)[::-1], 2)
        ident = rev(head >> 1, 11)
        want, _ = can_frame(ident, bytes(rev(w >> 8 * k, 8) for w in data for k in range(4)))
        t = line.next(t, 0)
        if t is None:
            return ['frame %d is missing' % (n // 3)]
        line.part(t)
        end = t + len(want) * BIT_CAN
        got = [line.at(t + BIT_CAN * k + 60) for k in range(len(want))]
        bad = off_grid(line, t, end - 60, BIT_CAN)
        if got != want or bad:
            k = next((k for k, (a, b) in enumerate(zip(got, want)) if a != b), None)
            return ['frame %d is wrong at bit %s, clock %s' % (n // 3, k, bad or t + BIT_CAN * (k or 0))]
        t = end - 60
    return []


def compare(got, want, what, whole=True):
    """`got` has to begin as `want` does, and if the run was whole, nothing may be missing."""
    for k, (a, b) in enumerate(zip(got, want)):
        if a != b:
            return ['%s %d is 0x%X and not 0x%X' % (what, k, a, b)]
    if whole and len(got) != len(want) or len(got) > len(want):
        return ['%d times %s, and not %d' % (len(got), what, len(want))]
    return []


WIRES = {
    'ws2812': Wire([], [0], [], ws_out, judge_ws),
    'uart_tx': Wire([], [4], [], uart_out, judge_uart),
    'dmx512_tx': Wire([], [0], [], dmx_out, judge_dmx),
    'can_tx': Wire([], ['lane'], [], can_out, judge_can),
    'uart_rx': Wire([0], [], [], serial(9.5, 30), rx=True),
    'lane_uart_rx': Wire(['lane'], [], [], serial(8.6, 24), rx=True),
    'dmx512_rx': Wire([0], [], [], dmx_in, rx=True),
    'tlc5620_dac': Wire([0, 1, 2, 3], [], [], dac_in, rx=True, filters={1: 4}),
    'spi_target': Wire([0, 1, 3], [], [2], spi_in, rx=True, echo=True),
    'i2s_target': Wire([0, 1, 2], [0], [], i2s_in, rx=True),
    'i2s_controller': Wire([0], [0, 1, 2], [], i2s_out, rx=True),
    'tdm_controller': Wire([3], [0, 1, 2], [], tdm_out, rx=True, echo=True),
}


# ------------------------------------------------------------------ one set as a run

class Member:
    """One program of a set: words in memory, settings and what link.py knows of it."""

    def __init__(self, key, setup, words):
        self.name = link.short(key)
        self.setup, p = setup, link.Program(key, setup, words)
        with open(os.path.join(ROOT, 'programs', key.split('#')[0]), encoding='utf-8') as f:
            self.source = f.read()
        self.config = library.config(setup)
        assert not setup.get('patched') and not setup['memory']
        self.lane = next((l for l in (0, 1) if 'lane sel %d' % l in self.source), None) if p.lanes else None
        self.regs = (setup.get('lanes') or {}).get(str(self.lane))
        self.timed = bool(p.streams) and all(s['timed'] for s in p.streams)
        self.background = not p.streams

    @property
    def wire(self):
        return WIRES[self.name]

    def at(self, base, lane):
        """The program from address `base` on, on this lane."""
        text = self.source if lane == self.lane else self.source.replace('lane sel %d' % self.lane, 'lane sel %d' % lane)
        pick = lambda at: next(p for p in asm.assemble(text, at) if p.name == self.name)
        return pick(base - pick(0).base)


def job_of(members, which, phase, order, last, name):
    """The run for test_link_rtl.py, and for each program its first output pad."""
    rng = random.Random(int(hashlib.sha256(('%s %d' % (name, phase)).encode()).hexdigest(), 16))
    fast = which != 'edf'
    memory, free, setup, programs, firsts = {}, 0, [], [], []
    zero, one = host.SRC_CONST0, host.SRC_CONST1
    outs, bidir = [zero] * 6, [host.route(zero, zero)] * 8
    ins, drive, tri = list(range(13)), list(range(6)) , list(range(7, -1, -1))
    lanes, xl, filters = [], [None] * 4, {}

    def pad_in():
        pad = ins.pop(0)
        if pad >= 5:
            tri.remove(pad - 5)
        return pad
    for e, m in enumerate(members):
        lane = m.lane
        if lane is not None:
            lane = lane if lane not in lanes else 1 - lane
            assert lane not in lanes
            lanes.append(lane)
            setup.append([host.LANE + 0x80 * lane, m.regs[:7]])
            setup.append([host.LANE + 0x80 * lane + 8, m.regs[8:]])
        if (m.name, lane) not in memory:
            prog = memory[m.name, lane] = m.at(free, lane)
            free += len(prog.words)
            setup.append([prog.base, prog.words])
        prog = memory[m.name, lane]
        cfg = dict(m.config)
        for k in ('entry', 'wrap_bottom', 'wrap_top', 'side_count'):
            cfg.pop(k)
        setup.append([host.engine_addr(e, host.CFG0), host.cfg_words(prog.config(), **cfg)])
        pin, pout, sel = {}, {}, [None] * 8
        for k in m.wire.tri:
            n = tri.pop(0)
            ins.remove(n + 5)
            bidir[n] = host.route(host.src_engine(e, k), host.src_engine(e, k))
            pout[str(k)] = 6 + n
        for k in m.wire.outputs:
            n = drive.pop(0)
            outs[n] = host.route(host.src_lane(lane) if k == 'lane' else host.src_engine(e, k))
            pout['0' if k == 'lane' else str(k)] = n
        for k in m.wire.inputs:
            n = pad_in()
            if k == 'lane':
                xl[2 * lane], k = n, 0
            else:
                sel[k] = n
            pin[str(k)] = n
            if k in m.wire.filters:
                filters[n] = m.wire.filters[k]
        setup.append([host.xbar_in_addr(e), [host.input_selects(sel)]])
        t = dict({'device': None, 'data': None, 'tx': [], 'period': {}, 'lag': 0, 'release': rng.randrange(6000)}, **m.wire.traffic(rng, fast, last))
        period = max(list(t['period'].values()) + [1000])
        t.update(name=m.name, skew=rng.randrange(16), begin=6000 + rng.randrange(int(2 * period)), timed=m.timed, background=m.background)
        t['in'], t['out'] = pin, pout
        programs.append(t)
        firsts.append(next(iter(pout.values()), None))
    setup += [[host.xbar_out_addr(0), outs], [host.xbar_bidir_addr(0), bidir], [host.X_LANE_IN, [host.lane_input_selects(*xl)]],
              [host.X_FILTER_UI, list(host.filter_words(filters))]]
    names = [m.name for m in members]
    favour = names.index(order.split()[0]) if order and 'after every' in order else None
    return {'setup': setup, 'programs': programs, 'host': which, 'favour': favour, 'stop': STOP if fast else last,
            'tail': TAIL, 'last': LAST if fast else last, 'early': not fast}, firsts


def play(job):
    """One simulation. As rtl.simulate, with the other test module."""
    with tempfile.TemporaryDirectory(dir=rtl.WORK) as d:
        path, out = os.path.join(d, 'job.json'), os.path.join(d, 'out.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(job, f)
        env = dict(os.environ, COCOTB_TEST_MODULES='test_link_rtl', COCOTB_TOPLEVEL='tb', TOPLEVEL_LANG='verilog', LINK_JOB=path, LINK_OUT=out,
                   COCOTB_RESULTS_FILE=os.path.join(d, 'results.xml'), PYGPI_PYTHON_BIN=rtl.config_of('--python-bin'),
                   PYTHONPATH=os.pathsep.join([HERE, os.environ.get('PYTHONPATH', '')]),
                   GPI_USERS=rtl.config_of('--libpython') + ';' + rtl.config_of('--pygpi-entry-point'))
        r = subprocess.run(['vvp', '-m', rtl.config_of('--lib-entry', 'vpi', 'icarus'), os.path.join(rtl.WORK, 'sim.vvp'), '-none'],
                           cwd=d, env=env, capture_output=True, text=True)
        if not os.path.exists(out):
            raise RuntimeError('the simulation failed:\n' + (r.stdout + r.stderr)[-3000:])
        with open(out, encoding='utf-8') as f:
            return json.load(f)


def judge(members, job, firsts, r):
    """What is wrong in one run: {program: [text, ...]}, from the pads, the words and the status bits."""
    res = {}
    for e, (m, p, pad, q) in enumerate(zip(members, job['programs'], firsts, r['programs'])):
        bad = []
        if m.wire.judge:
            edges = []
            for c, v in r['pads']:
                b = v >> pad & 1
                if not edges or edges[-1][1] != b:
                    edges.append((c, b))
            pushed = q['pushed']
            bad += m.wire.judge(Line(edges, job['host'] != 'edf'), pushed)
        if m.wire.rx:
            got, sent = [w for _, w in q['got']], q['sent']
            full = [w for c, w in sent if c <= r['end'] - p['lag']]
            want = [w for _, w in sent]
            k = next((k for k, (a, b) in enumerate(zip(got, want)) if a != b), None)
            if k is not None:
                bad.append('received word %d is 0x%X and not 0x%X, clock %d' % (k, got[k], want[k], sent[k][0]))
            elif len(got) < len(full):
                bad.append('%d of %d received words are missing' % (len(full) - len(got), len(full)))
            elif not full:
                bad.append('nothing was received')
        if m.wire.echo:
            want = [w for w, _, _ in p['tx']]
            k = next((k for k, (_, a) in enumerate(q['seen']) if k >= len(want) or a != want[k]), None)
            if k is not None:
                bad.append('sent word %d is 0x%X and not 0x%X, clock %d' % (k, q['seen'][k][1], want[k], q['seen'][k][0]))
        if r['overflow'] >> e & 1:
            bad.append('RX_OVERFLOW')
        if bad:
            res['%d %s' % (e, m.name)] = bad
    if r['host_status'] & host.HOST_STATUS_TX_DROP:
        res['chip'] = ['TX_DROP']
    return res


def measure(task):
    members, which, phase, order, last, name = task
    t = time.time()
    job, firsts = job_of(members, which, phase, order, last, name)
    r = play(job)
    return {'phase': phase, 'wrong': judge(members, job, firsts, r), 'clocks': r['end'], 'link_busy': round(r['busy'] / r['end'], 3),
            'frames': r['frames'], 'words': {'%d %s' % (e, m.name): [len(q['pushed']), len(q['got'])]
                                             for e, (m, q) in enumerate(zip(members, r['programs']))}}, round(time.time() - t, 1)


def length(members, share):
    """Clocks after which even the best host is behind: what the FIFOs can take up, over what comes too much. Plus a tenth and a start."""
    streams = sum(1 for m in members for s in link.WIRE[m.name].values() if isinstance(s, dict) and s.get('word'))
    return int(1.1 * (4 * link.WORD * streams + 4 * link.HEAD_READ) / (share - 1)) + 30_000


def tasks_of(only=None, phases=range(PHASES)):
    chosen, words = library.read('chosen.json'), link.verdicts()
    res = []
    for s in library.read('link_predictions.json')['measure']:
        name = ' '.join(link.short(k) for k in s['programs'])
        if only and name not in only:
            continue
        members = [Member(k, chosen[k], words) for k in s['programs']]
        fits = s['result'] == 'fits'
        for phase in phases:
            res.append((s, (members, s['host'] if fits else 'edf', phase, s.get('order'), LAST if fits else length(members, s['share']), name)))
    return res


def control_tasks():
    """Not part of the rules, added after the first run: the host `edf` and the same devices with each program of the sets
    that do not fit alone, and with each of these sets without one program. If a program alone had an error, the fault would be
    in the device or the judge, and the error of the whole set would show nothing."""
    chosen, words = library.read('chosen.json'), link.verdicts()
    sets = [s['programs'] for s in library.read('link_predictions.json')['measure'] if s['result'] != 'fits']
    less = sorted({(k,) for s in sets for k in s}) + sorted({tuple(s[:i] + s[i + 1:]) for s in sets for i in range(len(s))} - {(k,) for s in sets for k in s})
    res = []
    for keys in less:
        members = [Member(k, chosen[k], words) for k in keys]
        said = link.decide([link.Program(k, chosen[k], words) for k in keys])['result']
        res.append((dict(result=said), (members, 'edf', 0, None, 60_000, ' '.join(m.name for m in members))))
    return res


# ------------------------------------------------------------------ programs of our own, to try this file

OWN = {
    'own_tx': """
.program own_tx
    set pins, 1, 0
    set pindirs, 1, 1
.wrap_target
    pull block
    set x, 7
bit:
    out pins, 1 [2]
    jmp x--, bit
.wrap
""",
    'own_serial': """
.program own_serial
    wait 1 pin 0
.wrap_target
    wait 0 pin 0
    set x, 7 [4]
bit:
    in pins, 1 [2]
    jmp x--, bit
    in null, 24
    push noblock
.wrap
""",
    'own_codec': """
.program own_codec
.side_set 2
    set pins, 4, 0       side 0
    set pindirs, 7, 7    side 0
    pull block           side 0
    nop                  side 0b10 [1]
    nop                  side 0b11 [1]
.wrap_target
    out pins, 1          side 0
    set x, 29            side 0
    in pins, 1           side 1 [1]
bit:
    out pins, 1          side 0 [1]
    in pins, 1           side 1
    jmp x--, bit         side 1
    out pins, 1          side 0b10
    pull noblock         side 0b10
    in pins, 1           side 0b11
    push noblock         side 0b11
.wrap
""",
    'own_spi': """
.program own_spi
    set pindirs, 4, 4
    wait 0 pin 3
.wrap_target
    mov osr, ~null
    pull noblock
    set y, 7
bit:
    out pins, 1
    wait 1 pin 0
    in pins, 1
    wait 0 pin 0
    jmp y--, bit
    push noblock
.wrap
""",
    'own_i2s': """
.program own_i2s
    wait 1 pin 1
    wait 0 pin 1
    wait 1 pin 0
    wait 0 pin 0
.wrap_target
    set x, 15
bit:
    wait 1 pin 0
    in pins, 1
    wait 0 pin 0
    jmp x--, bit
    push noblock
.wrap
""",
    'own_dac': """
.program own_dac
.wrap_target
    set x, 1
    mov isr, x
    set x, 10
bit:
    wait 1 pin 0
    wait 0 pin 0
    in pins, 1
    jmp x--, bit
    wait 0 pin 2
    set x, 4
    in x, 3
    push noblock
.wrap
""",
}


def judge_own(line, pushed):
    """Words of 8 bits with a 1 first and a 0 last, every 34 ticks of 72 clocks."""
    res, got, first = [], [], line.next(1, 1)
    for k in range(len(pushed)):
        t = first + 34 * 72 * k
        if not any(c == t and v for c, v in line.edges):
            return ['word %d does not begin at clock %d' % (k, t)]
        got.append(sum(line.at(t + 4 * 72 * i + 140) << 7 - i for i in range(8)))
    return res + compare(got, [w >> 24 for _, w in pushed], 'word on the line')


def own_out(rng, fast, last):
    return dict(tx=[[(rng.getrandbits(6) << 1 | 0x80) << 24, 34 * 72, True] for _ in range(last // 2448 + 4)])


def own_tasks():
    """Sets of the programs above, with the host and the result that they should have."""
    WIRES.update(own_tx=Wire([], [0], [], own_out, judge_own), own_serial=Wire([0], [], [], serial(9.5, 30), rx=True),
                 own_codec=Wire([3], [0, 1, 2], [], tdm_out, rx=True, echo=True), own_spi=Wire([0, 1, 3], [], [2], spi_in, rx=True, echo=True),
                 own_i2s=Wire([0, 1, 2], [], [], i2s_in, rx=True), own_dac=Wire([0, 1, 2, 3], [], [], dac_in, rx=True, filters={1: 4}))
    base = dict(out_right=False, in_right=False, autopull=False, autopush=False, pull_bits=32, push_bits=32, side_base=0, out_base=0, in_base=0)
    conf = {'own_tx': dict(div=18 * 256), 'own_serial': dict(div=960, in_right=True), 'own_codec': dict(div=938, out_base=2, in_base=3),
            'own_spi': dict(div=256, out_base=2, in_base=1, pull_bits=8, push_bits=8), 'own_i2s': dict(div=256, in_base=2),
            'own_dac': dict(div=256, in_base=1)}

    def member(name):
        m = Member.__new__(Member)
        m.name, m.source, m.lane, m.regs = name, OWN[name], None, None
        m.config = dict(base, entry=0, wrap_bottom=0, wrap_top=0, side_count=0) | conf[name]
        m.timed, m.background = name == 'own_tx', False
        return m
    sets = [('fits', 'edf', None, 'own_serial'), ('fits', 'edf', None, 'own_codec'), ('fits', 'edf', None, 'own_spi'),
            ('fits', 'edf', None, 'own_i2s'), ('fits', 'edf', None, 'own_dac'), ('fits', 'asking', None, 'own_tx'),
            ('fits', 'timed', None, 'own_tx own_tx'), ('does not fit', 'timed', None, 'own_tx own_tx own_spi'), ('fits', 'timed', 'own_tx after every other turn', 'own_tx own_spi'),
            ('does not fit', 'edf', None, 'own_serial own_serial'), ('does not fit', 'edf', None, 'own_codec own_serial'),
            ('does not fit', 'edf', None, 'own_spi own_serial own_i2s')]
    return [(dict(result=want, programs=names.split()), ([member(n) for n in names.split()], which, 0, order, 60_000, names))
            for want, which, order, names in sets]


# ------------------------------------------------------------------ main

def run(tasks, jobs):
    """Results in the order of the tasks."""
    res = []
    with multiprocessing.Pool(jobs) as pool:
        for (s, task), (r, seconds) in zip(tasks, pool.imap(measure, [t for _, t in tasks])):
            right = bool(r['wrong']) == (s['result'] != 'fits')
            print('%-5s %-12s %s, phase %d, %s: %d clocks, link busy %.0f %%, %.0f s' % (
                '' if s['result'] == 'open' else 'right' if right else 'WRONG', s['result'], task[5], r['phase'], task[1], r['clocks'], 100 * r['link_busy'], seconds), flush=True)
            for who, bad in r['wrong'].items():
                print('       ', who, '; '.join(bad), flush=True)
            res.append(dict(r, set=task[5], predicted=s['result'], host=task[1], right=right))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--short', action='store_true')
    ap.add_argument('--own', action='store_true')
    ap.add_argument('--control', action='store_true')
    ap.add_argument('--jobs', type=int, default=2)
    a = ap.parse_args()
    rtl.build()
    if a.own:
        sys.exit(not all(r['right'] for r in run(own_tasks(), a.jobs)))
    if a.control:
        data = library.read('link_results.json')
        data['control'] = [{k: v for k, v in r.items() if k != 'right'} for r in run(control_tasks(), a.jobs)]
        library.write('link_results.json', data)
        return
    if a.short:
        saved = {(r['set'], r['phase']): r for r in library.read('link_results.json')['runs']}
        new = run(tasks_of(SHORT, [0]), a.jobs)
        if any(json.loads(json.dumps(r)) != saved[r['set'], r['phase']] for r in new):
            sys.exit('a run differs from link_results.json')
        return
    runs = run(tasks_of(), a.jobs)
    sets = {}
    for r in runs:
        s = sets.setdefault(r['set'], {'predicted': r['predicted'], 'right': 0, 'phases': 0})
        s['phases'] += 1
        s['right'] += r['right']
    library.write('link_results.json', {'sets': sets, 'runs': runs})
    print(sum(s['right'] == s['phases'] for s in sets.values()), 'of', len(sets), 'sets as predicted')


if __name__ == '__main__':
    main()
