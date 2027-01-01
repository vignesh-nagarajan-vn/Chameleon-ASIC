"""One SPI link, four engines: can one host serve a set of programs?

    python3 formal/ontime/link.py                # write link_predictions.json
    python3 formal/ontime/link.py --check        # fail if the file is not what this script writes
    python3 formal/ontime/link.py --show A B ..  # one set, by the names of its programs

Three answers. **fits**: one of the two hosts described below is on time for every binding deadline,
at every phase of the engines against each other. **does not fit**: there is allowed traffic at which
no host can be on time, not even one that knows the future. **open**: neither was shown.
"""

import argparse
import hashlib
import itertools
import json
import multiprocessing
import os
import re
import sys

import library
from library import HERE, ROOT
from timing import Timing

# ---------------------------------------------------------------- the cost of a transfer
# All numbers are clocks of the 60 MHz chip. Line numbers are those of docs/host-interface.md.

BIT = 12                        # line 19: SCK at most 5 MHz. The host always runs at 5 MHz
WORD = 32 * BIT                 # lines 31, 32: a data word has 32 bits
WRITE_HEAD = 24                 # bits before the first data bit of a write. Line 31: command, two address bytes
READ_HEAD = 32                  # the same for a read. Lines 32, 37: and one turnaround byte
CS_HIGH = 4                     # line 21: CS_N high between two frames
CS_HOLD = 6                     # half a bit from the last fall of SCK to the rise of CS_N. Our choice: no line says it
SAMPLED = 24                    # line 37: a read word is fetched in the turnaround byte, so after 24 bits at the earliest
LAG = 16                        # lines 18, 19: two flip-flops, edge detection and the FIFO (about 5), and the host's own look
FIFO = 2                        # entries of a FIFO each way. Line 66: levels 0 to 2


def write(words):
    """Clocks of one frame that writes `words` words, with the pause behind it."""
    return (WRITE_HEAD + 32 * words) * BIT + CS_HOLD + CS_HIGH


def read(words):
    return (READ_HEAD + 32 * words) * BIT + CS_HOLD + CS_HIGH


STATUS = read(1)                                # line 66, and line 68: the driver reads FIFO_STATUS first
STATUS_TAIL = STATUS - SAMPLED * BIT            # from the moment that the levels are taken to the end of the frame
FIRST_PUSH = write(1)                           # the first word of a burst is in the FIFO
FIRST_POP = (READ_HEAD + 1) * BIT               # lines 65, 68: a word leaves the FIFO at its first bit
OTHER_FRAME = read(2)                           # the longest frame for work that may wait. The host cuts longer ones

# The best that any host can do: no status reads, no hold time.
HEAD_WRITE = WRITE_HEAD * BIT - BIT // 2 + CS_HIGH
HEAD_READ = READ_HEAD * BIT - BIT // 2 + CS_HIGH


# ---------------------------------------------------------------- what the wire asks for
# The certificate counts a wait for a device or a lane as 0. So its deadlines hold for a device of any speed,
# and they are too strict for a real one. This table says how fast the words of a program come or go on a real
# line, with the settings of chosen.json.
#   word    clocks from one word to the next at the nominal rate, when the line never rests. It is used for
#           "does not fit". It is missing if the protocol lets the program rest.
#   least   the same for the fastest sender allowed here. It is used for "fits"
#   first   clocks from the first word of a frame to the moment at which the second is needed
#   second  clocks from a take to the moment at which the second word behind it is needed
#   words   words until the next rest, None if the line may go on without an end
#   memory  words of program memory that the host has to read for each FIFO word, in the shortest frame
#   timed   the program makes the time itself, so a host that knows it need not read FIFO_STATUS

WIRE = {
    'ws2812': {'tx': dict(word=2400, least=2400, timed=True),
               'source': 'programs/ws2812/README.md:7-16: 32 bits of 10 ticks, a tick is 7.5 clocks'},
    'uart_rx': {'rx': dict(word=600, least=588),
                'source': 'programs/uart_rx/uart_rx.cham:1-2: a tick is a quarter of a bit, so 1 Mbit/s here. 10 bits, sender up to 2 % fast'},
    'lane_uart_rx': {'rx': dict(word=600, least=588),
                     'source': 'programs/lane_uart/README.md:16: LDIV 60 clocks is 1 Mbit/s. 10 bits, sender up to 2 % fast'},
    'usb_ls_tx': {'tx': dict(first=960, second=2240, timed=True),
                  'source': 'programs/usb_ls/README.md: the first word has 24 bits for the line, a data word 32, 40 clocks a bit'},
    'sbus_rx': {'rx': dict(word=3600, least=3528, words=25),
                'source': 'programs/sbus_futaba/README.md: 200 kbit/s in the test, 12 bits a byte, 25 bytes a frame, up to 2 % fast'},
    'dmx512_rx': {'rx': dict(word=2640, least=2587, words=513),
                  'source': 'programs/dmx512/README.md: one word per 44 us, bit times from 3.92 us'},
    'dmx512_tx': {'tx': dict(first=450000, second=450000),
                  'source': 'verdicts/a-m.json: a packet may be 977 ms late in all, and has at most 130 words'},
    'i2s_controller': {'rx': dict(word=625, least=625, timed=True), 'tx': dict(first=625, second=1250, timed=True),
                       'source': 'programs/i2s/README.md:20-27, 41-49: 48 kHz with 16 bits, one word each way per half frame. '
                                 'A frame without a left word is silent, so sending may rest'},
    'i2s_target': {'rx': dict(word=2500, least=2499), 'tx': dict(first=2499, second=4998),
                   'source': 'test/test_i2s_chip.py chip_i2s_target: SCK 384 kHz, 16 bits. Sending may rest as in the controller'},
    'tdm_controller': {'rx': dict(word=1876, least=1876, timed=True), 'tx': dict(word=1876, least=1876, timed=True),
                       'source': 'programs/tdm_audio/README.md: one word each way per 32 bit clocks, BCLK 1.024 MHz'},
    'tdm_target': {'rx': dict(word=1875, least=1874), 'tx': dict(word=1875, least=1874),
                   'source': 'programs/tdm_audio/README.md: one word each way per 32 bit clocks, BCLK 1.024 MHz'},
    'spi_target': {'rx': dict(word=3200, least=3200), 'tx': dict(word=3200, least=3200),
                   'source': 'programs/spi_target/README.md: long selections are tested with half periods of 200 clocks, 8 bits a word'},
    'tlc5620_dac': {'rx': dict(word=824, least=675),
                    'source': 'programs/tlc5620/README.md: 11 clocks at 1 MHz, LOAD 250 ns. Our controller sends one frame in 824 clocks'},
    'mdio_phy': {'rx': dict(word=1536, least=1536),
                 'source': 'programs/mdio/README.md: writes of 64 bits at 2.5 MHz, no idle between them'},
    'can_rx': {'rx': dict(word=5640, least=5583, memory=4),
               'source': 'programs/can/README.md: a frame without data is 47 bits with its pause, 120 clocks a bit here, sender up to 1 % fast'},
    'can_tx': {'tx': dict(first=2280, second=6120, timed=True),
               'source': 'verdicts/a-m.json: the line goes idle 19 bits after the first word and 32 after a later one, 120 clocks a bit here'},
    'xy2_100_rx': {'rx': dict(word=600, least=600, memory=1),
                   'source': 'programs/xy2_100/README.md: a frame every 10 us, one part in the FIFO and one in memory'},
    'eth10_rx': {'rx': dict(word=4032, least=4032, memory=16), 'tx': dict(word=4032, least=4032),
                 'source': 'IEEE 802.3: the shortest frame takes 67.2 us with preamble and gap. One buffer, one report and 64 bytes each'},
    'modbus_rx': {'rx': dict(word=5280, least=5174, memory=1), 'tx': dict(word=5280, least=5174),
                  'source': 'programs/modbus/README.md: 4 bytes of 11 bits and a silence of 3.5, 64 clocks a bit here'},
}

# Words of program memory that the host moves for each FIFO word of a program with a binding deadline, at most.
MEMORY = {'can_rx': 4, 'ac97_codec': 32, 'ac97_controller': 32, 'eth10_rx': 380, 'lfast_rx': 9, 'lin_node': 8,
          'maple_rx': 80, 'modbus_rx': 64, 'usb_pd': 8, 'xy2_100_rx': 1}

# Buffers whose place the host gives in a word, so the settings do not show their size.
BUFFERS = {'eth10_rx': 380, 'modbus_rx': 64, 'modbus_tx': 64, 'sd_host': 8}


# Pads that a program really uses, where its instructions read or write all eight pins at once, or read its own line
# on another pin. From the comment at the top of the program.
PADS = {
    'dsi_controller': (0, 1, 0), 'i2c_controller': (0, 0, 2), 'i2c_transfer': (0, 0, 2), 'i2c_target': (0, 0, 2),
    'microwire_eeprom': (3, 0, 1), 'ps2_device': (0, 0, 2), 'qi_tx': (0, 0, 1), 'spi_target': (3, 0, 1), 'swd': (0, 1, 1),
    'tlc5620_dac': (4, 0, 0), 'wiegand_controller': (2, 0, 0), 'xy2_100_tx': (0, 4, 0),
}


# ---------------------------------------------------------------- one program

def short(key):
    return key.split('#')[1]


def verdicts():
    found = {}
    for name in ('a-m.json', 'n-z.json'):
        found.update(library.read(os.path.join('verdicts', name)))
    return found


def real_div(key, setup, page):
    """DIV at the real rate: from the table of docs/real-rate.md, else the factor that the test gives, else the DIV of the test."""
    div = setup['config']['div']
    row = page.get(key.split('/')[0])
    if not row:
        m = re.search(r'(?:SCALE|SPEED|scale) ?=? ?([\d_.]+)|comment: ([\d ]+) times', setup.get('fast_source') or '')
        return round(div * float((m[1] or m[2]).replace('_', '').replace(' ', ''))) if m else div
    factor, divs = row
    near = min(divs, key=lambda d: max(d / div / factor, factor * div / d))
    if 1 / 1.15 < near / div / factor < 1.15:
        return near
    return div if div in divs else round(div * factor)


def real_rates():
    page = {}
    with open(os.path.join(ROOT, 'docs', 'real-rate.md'), encoding='utf-8') as f:
        for line in f:
            m = re.match(r'\| \[\w+\]\(\.\./programs/(\w+)/', line)
            if m:
                cell = [c.strip() for c in line.split('|')]
                page[m[1]] = (float(cell[4].split()[0]), [int(d, 16) for d in re.findall(r'0x([0-9A-F]+)', cell[3])])
    return page


class Program:
    """What the link has to know of one program: its deadlines, its rate on the wire, its pads, lanes and words."""

    def __init__(self, key, setup, words, div=None, wire=None, free=None):
        self.key, self.name = key, short(key)
        self.followed = os.path.exists(library.path(key))
        self.setup = setup
        div0 = setup['config']['div']
        self.div = div or div0
        self.scale = self.div / div0
        wire = wire or WIRE.get(self.name, {})
        fixed = wire.get('fixed', False)                # the numbers are for this DIV already
        self.streams, self.unknown, self.waits_for_host = [], [], True
        prog, image, self.lines = library.image(key, setup)
        outside = {int(a) for a in setup['memory']} - set(range(prog.base, prog.base + len(image)))
        self.words = len(image) + max(len(outside), BUFFERS.get(self.name, 0))
        if not self.followed:
            self.pads = self.lanes = None
            return
        cert = library.load(key)
        cert['config']['div'] = self.div
        tm = self.tm = Timing(cert, self.lines, setup['input_from'])
        said = words.get(key, {})
        verdict = lambda a: said.get(str(self.lines[a]), {}).get('verdict', 'unknown')
        self.waits_for_host = any('host' in w['who'] for w in tm.waits.values()) or self.name in BUFFERS
        rows = [] if free else tm.deadlines()
        for way, one, two in (('tx', 'take1', 'take2'), ('rx', None, 'give2')):
            bind = [r for r in rows if r['table'] == two and verdict(r['to']) != 'allowed']
            bind1 = [r for r in rows if r['table'] == one and verdict(r['to']) != 'allowed']
            if not bind and not bind1:
                continue
            kinds = {verdict(r['to']) for r in bind + bind1}
            w = {k: v if fixed or not isinstance(v, int) or k in ('words', 'memory', 'timed') else v * self.scale
                 for k, v in wire.get(way, {}).items()}
            jitter = 4 * -(-self.div // 256)            # one tick: where in its tick the program sees the wire
            second = min((r['clocks'] for r in bind), default=None)
            if w.get('least'):
                second = max(second or 0, 2 * w['least'] - jitter)
            if w.get('second'):
                second = max(second or 0, w['second'] - jitter)
            rest = [r['clocks'] for r in bind1 if verdict(r['from']) == 'allowed']
            first = min(rest, default=None)
            if w.get('first'):
                first = max(first or 0, w['first'] - jitter)
            gap = w.get('least') or min((r['clocks'] for r in rows if r['table'] == one), default=0)
            s = {'way': way, 'second': second, 'first': first, 'gap': gap, 'kind': 'broken' if 'broken' in kinds else 'unknown',
                 'word': w.get('word'), 'words': w.get('words'), 'least': w.get('least'), 'timed': w.get('timed', False),
                 'memory': MEMORY.get(self.name, 0) if way == 'rx' else 0, 'memory_least': w.get('memory', 0),
                 'line': sorted({self.lines[r['to']] for r in bind + bind1})}
            self.streams.append(s)
        self._pads()
        if self.name in PADS:
            self.pads = dict(zip(('in', 'out', 'both'), PADS[self.name]))

    def _pads(self):
        """Pads by kind, {'in', 'out', 'both'}, and the number of lanes."""
        tm, setup = self.tm, self.setup
        used, lanes, driven = set(), set(), {}
        states = tm.at
        mapped = setup['inputs']
        whole = [k for k in range(8) if mapped[k] is not None]
        isa = sys.modules['timing'].isa
        for a in states:
            d = tm.ins[a]
            n = d['name']
            if d['illegal']:
                continue
            src = isa.WAIT_SRCS[d['src']] if n == 'wait' else isa.IN_SRCS[d['src']] if n == 'in' else isa.MOV_SRCS[d['src']] if n == 'mov' else ''
            if n == 'wait' and src in ('pin', 'edge'):
                used.add(d['arg'] & 7)
            elif n == 'wait' and src == 'pattern':
                known = all(s[2] >> 8 == 255 for s in states[a])
                used |= {k for k in whole if not known or any(s[1] >> 8 >> k & 1 for s in states[a])}
            elif n in ('jmp', 'call', 'ret') and isa.CONDS[d['cond']].strip('!') == 'pin':
                used.add(d['idx'])
            elif n == 'in' and src == 'pins':
                used |= {setup['config']['in_base'] + i & 7 for i in range(min(d['n'] or 32, 8))}
            elif n == 'mov' and src == 'pins':
                used |= set(whole)
            if n == 'lane':
                lanes |= {s[17] for s in states[a]} if isa.LANE_SUBS[d['sub']] != 'sel' else {d['arg'] & 1}
        lanes.discard(2)
        self.lanes = len(lanes)
        reads = {mapped[k] for k in used if mapped[k] is not None}
        for lane in lanes:
            for half in range(2):
                pin = setup['xbar']['XL'] >> 8 * lane + 4 * half & 15
                if pin < 13:
                    reads.add('ui%d' % pin if pin < 5 else 'uio%d' % (pin - 5))
        for p in tm.written():
            driven[p['pad']] = p['od'] or (p['oe'] is not None and self._lets_go(p['oe']))
        for p in setup.get('lane_pads') or []:
            if p['src'].split()[1] in {str(l) for l in lanes}:
                driven[p['pad']] = p['oe'] is not None
        both = {p for p, free in driven.items() if free or p in reads}
        self.pads = {'in': len(reads - both), 'out': len(set(driven) - both), 'both': len(both)}

    def _lets_go(self, m):
        """Can the program release the pad whose enable is engine pin `m`, once it has driven it?"""
        seen = {s[20] >> m & 1 if s[21] >> m & 1 else None for s in self.tm.cert['states']}
        if None in seen:
            return True
        first_on = next(i for i, s in enumerate(self.tm.cert['states']) if s[20] >> m & 1) if 1 in seen else None
        if first_on is None:
            return False
        reach, todo = {first_on}, [first_on]
        while todo:
            for j in self.tm.cert['next'][todo.pop()]:
                if j not in reach:
                    reach.add(j)
                    todo.append(j)
        return any(not self.tm.cert['states'][i][20] >> m & 1 for i in reach)

    def row(self):
        return {'div': round(self.div / 256, 4), 'words': self.words, 'pads': self.pads, 'lanes': self.lanes,
                'streams': [{k: (round(v) if isinstance(v, float) else v) for k, v in s.items() if v is not None} for s in self.streams]}


# ---------------------------------------------------------------- fits together in the chip

def room(ps):
    """None if the programs fit together in memory, pads and lanes, else what is missing."""
    if sum(p.words for p in ps) > 1024:
        return 'memory'
    if len(ps) > 4:
        return 'engines'
    if any(p.pads is None for p in ps):
        return None
    if sum(p.lanes for p in ps) > 2:
        return 'lanes'
    n = {k: sum(p.pads[k] for p in ps) for k in ('in', 'out', 'both')}
    if n['both'] + max(0, n['in'] - 5) + max(0, n['out'] - 6) > 8:
        return 'pads'
    return None


# ---------------------------------------------------------------- does not fit: the best host there can be

def overload(ps):
    """Share of the link that the wire asks for, if it is more than any host can give. Else None.

    Every stream that never rests needs WORD clocks of the link per word, and the words of memory with it.
    A stream can go without the link for 3 words at most, two in the FIFO and the one in the engine, and we allow a
    tenth of a word for a push that may stand still a little. So a visit
    to one stream lasts as long as that for any other, and each visit has the head of a frame. All of this is
    less than a real host needs: it knows when a word is due, never asks, and keeps a frame open as long as it likes.
    At both ends of the stretch one frame may already be under way and the FIFOs may be full or empty.
    """
    live = [(s, p) for p in ps for s in p.streams if s['word'] and s['kind'] == 'broken']
    best = None
    spans = sorted({s['words'] * s['word'] if s['words'] else float('inf') for s, _ in live})
    for span in spans:
        on = [s for s, _ in live if not s['words'] or s['words'] * s['word'] >= span]
        share = sum(WORD * (1 + s['memory_least']) / s['word'] for s in on)
        for s in on:
            others = [3.1 * t['word'] - (HEAD_WRITE if t['way'] == 'tx' else HEAD_READ) for t in on if t is not s]
            if others:
                head = HEAD_WRITE if s['way'] == 'tx' else HEAD_READ
                share += head * WORD / s['word'] / max(min(others), WORD)
        credit = sum(4 * WORD * (1 + s['memory_least']) for s in on) + 4 * HEAD_READ
        if share > 1 and (span == float('inf') or (share - 1) * span > credit):
            best = max(best or 0, share)
    return best


# ---------------------------------------------------------------- fits: two hosts that can be built

def turn(p, asks, count):
    """(clocks of one turn for a program, {way: clocks from the start of the turn until its first word is done})."""
    t = STATUS if asks else 0
    done = {}
    for s in p.streams:
        if s['way'] == 'tx':
            done['tx'] = t + FIRST_PUSH
            t += write(FIFO)
        else:
            done['rx'] = t + FIRST_POP
            n = count.get(id(s), FIFO)
            t += read(n)
            if s['memory']:
                t += n * read(s['memory'])
    return t, done


def served(ps, timed, skip_unknown=False):
    """The order in which this host goes round, if it is on time for all, else None.

    The host takes one program after the other. In its turn it reads FIFO_STATUS once, fills the TX FIFO with one frame
    and empties the RX FIFO with one frame. If `timed`, it leaves out the status for programs that make the time
    themselves, because it knows when they take and give (the host makes the clock of the chip and starts the programs).
    Work that may wait gets one frame of at most two words per round. Either all have one turn per round, or one
    favoured program has a turn after every other one.

    A place that gets free right after the levels were taken is seen in the next turn of that program. So its word comes
    at most one round and the part of the turn up to it later, and this has to be less than `second`.
    """
    def rests(s):
        return skip_unknown and s['kind'] == 'unknown'
    work = []
    for p in ps:
        keep = [s for s in p.streams if not rests(s)]
        if keep:
            q = Program.__new__(Program)
            q.__dict__.update(p.__dict__, streams=keep)
            work.append(q)
    other = OTHER_FRAME if any(p.waits_for_host and (not p.streams or any(rests(s) for s in p.streams) or len(p.streams) < 2)
                               and may_wait(p, skip_unknown) for p in ps) else 0
    if not work:
        return 'any order'
    for s in (s for p in work for s in p.streams):
        if s['second'] is None or (s['first'] is not None and s['first'] < WORD + LAG):
            return None
    asks = [not (timed and all(s['timed'] for s in p.streams)) for p in work]
    for favour in [None] + list(range(len(work))) if len(work) > 1 or other else [None]:
        count = {}
        for _ in range(4):
            turns = [turn(p, a, count) for p, a in zip(work, asks)]
            gaps = []
            for i in range(len(work)):
                rest = [turns[j][0] for j in range(len(work)) if j != favour]
                if favour is None:
                    gaps.append(sum(t for t, _ in turns) + other)
                elif i == favour:
                    gaps.append(turns[i][0] + max(rest + [other]))
                else:
                    gaps.append(sum(rest) + other + (len(rest) + bool(other)) * turns[favour][0])
            new = {id(s): 1 for i, p in enumerate(work) for s in p.streams
                   if s['way'] == 'rx' and s['least'] and gaps[i] < s['least'] - 64}
            if new == count:
                break
            count = new
        good = True
        for i, p in enumerate(work):
            for s in p.streams:
                late = gaps[i] + turns[i][1][s['way']] - (SAMPLED * BIT if asks[i] else 0) + LAG
                if s['gap'] < WORD:
                    late += WORD                        # both places got free at once: the second word of the burst
                good &= late <= s['second']
        if good:
            return 'in turn' if favour is None else '%s after every other turn' % work[favour].name
    return None


def may_wait(p, skip_unknown):
    """Has the program a host wait that is not a binding one?"""
    lines = {n for s in p.streams if not (skip_unknown and s['kind'] == 'unknown') for n in s['line']}
    return any('host' in w['who'] and p.lines[a] not in lines for a, w in p.tm.waits.items())


def decide(ps):
    """{'result': ..., 'why': ...} for programs that run at the same time."""
    lost = [p.name for p in ps if not p.followed]
    share = overload([p for p in ps if p.followed])
    if share:
        return {'result': 'does not fit', 'share': round(share, 3)}
    if lost:
        return {'result': 'open', 'why': 'not followed completely: ' + ', '.join(lost)}
    for timed in (False, True):
        how = served(ps, timed)
        if how:
            return {'result': 'fits', 'host': 'timed' if timed else 'asking', 'order': how}
    res = {'result': 'open', 'why': 'neither shown'}
    unknown = sorted({'%s line %s' % (p.name, n) for p in ps for s in p.streams if s['kind'] == 'unknown' for n in s['line']})
    if unknown and (served(ps, False, True) or served(ps, True, True)):
        res['why'] = 'fits if a late host is allowed here: ' + ', '.join(unknown)
    return res


# ---------------------------------------------------------------- sets, pairs and the ones to measure

# The programs for which link_measure.py has the other end of the wire, and a judge.
POOL = ['ws2812', 'uart_rx', 'lane_uart_rx', 'dmx512_rx', 'dmx512_tx', 'i2s_controller', 'i2s_target', 'tdm_controller',
        'spi_target', 'tlc5620_dac', 'mdio_phy', 'can_tx', 'uart_tx']
MEASURED = {'fits': 6, 'does not fit': 8}


def pick(programs):
    """The sets to measure. All sets of 2 to 4 programs of POOL, a program at most twice, that have room in the chip, in the order
    of the SHA-256 of their names. From `does not fit`, the sets that fit as soon as any one program is left out or are
    open then. From `fits`, the sets that no longer fit, or have no room, whatever program of POOL is added (or have four).
    The first of each kind, no two with the same programs that have a deadline."""
    known = {}

    def answer(names):
        if names not in known:
            ps = [programs[n] for n in names]
            known[names] = 'no room' if room(ps) else decide(ps)['result']
        return known[names]
    sets = [c for n in (2, 3, 4) for c in itertools.combinations_with_replacement(POOL, n) if max(map(c.count, c)) < 3]
    sets.sort(key=lambda c: hashlib.sha256(' '.join(c).encode()).hexdigest())
    res, seen = [], set()
    for want, number in MEASURED.items():
        found = 0
        for c in sets:
            if found == number:
                break
            if answer(c) != want:
                continue
            if want == 'fits':
                edge = len(c) == 4 or all(answer(tuple(sorted(c + (n,), key=POOL.index))) != 'fits' for n in POOL)
            else:
                edge = all(answer(c[:i] + c[i + 1:]) != 'does not fit' for i in range(len(c)))
            bound = tuple(n for n in c if programs[n].streams)
            if edge and bound not in seen:
                seen.add(bound)
                found += 1
                res.append(dict(decide([programs[n] for n in c]), programs=[programs[n].key for n in c]))
    return res


def named(words, chosen):
    """The sets of sets.json."""
    res = []
    for s in library.read('sets.json')['sets']:
        ps, notes = [], []
        for m in s['programs']:
            if m.get('no_host_words'):
                notes.append('%s: %s' % (m['program'], m['no_host_words']))
                continue
            setup = chosen[m['program']]
            ps.append(Program(m['program'], setup, words, m.get('div'), m.get('wire'), m.get('free')))
            if m.get('free'):
                notes.append('%s: %s' % (m['program'], m['free']))
        r = decide(ps) if ps else {'result': 'fits', 'host': 'asking', 'order': 'any order'}
        res.append(dict(r, name=s['name'], source=s['source'], programs=[m['program'] for m in s['programs']],
                        **({'notes': notes} if notes else {})))
    return res


_ps = []


def pair_row(i):
    row = {}
    for j in range(i, len(_ps)):
        ps = [_ps[i], _ps[j]]
        lack = room(ps)
        r = {'result': 'no room', 'why': lack} if lack else decide(ps)
        kind = r['result']
        if kind == 'open' and r['why'].startswith('fits if'):
            kind = 'open, fits if the unknown waits are allowed'
        if kind == 'does not fit':
            kind += ', one alone already' if overload(ps[:1]) or overload(ps[1:]) else ', only together'
        if kind == 'fits':
            kind += ', nothing binds' if not any(p.streams for p in ps) else ', %s host' % r['host']
        row.setdefault(kind, []).append(_ps[j].name)
    return _ps[i].name, row


def pairs(programs):
    global _ps
    _ps = programs
    with multiprocessing.Pool() as pool:
        rows = dict(pool.map(pair_row, range(len(programs)), chunksize=4))
    count = {}
    for row in rows.values():
        for kind, names in row.items():
            count[kind] = count.get(kind, 0) + len(names)
    total = {k: sum(n for kind, n in count.items() if kind.split(',')[0] == k) for k in ('fits', 'does not fit', 'open', 'no room')}
    return {'total': total, 'parts': dict(sorted(count.items())), 'pairs': rows}


def build():
    chosen, words, page = library.read('chosen.json'), verdicts(), real_rates()
    keys = sorted(chosen)
    test = [Program(k, chosen[k], words) for k in keys]
    real = [Program(k, chosen[k], words, real_div(k, chosen[k], page)) for k in keys]
    assert len({p.name for p in test}) == len(test)
    for p in test:
        for way in ('tx', 'rx'):
            if way in WIRE.get(p.name, {}) and p.followed:
                assert any(s['way'] == way and s['kind'] == 'broken' for s in p.streams), (p.name, way)
    by = {p.name: p for p in test}
    cost = {'write 1': write(1), 'write 2': write(2), 'read 1': read(1), 'read 2': read(2), 'status': STATUS,
            'ideal word': WORD, 'ideal head of a write': HEAD_WRITE, 'ideal head of a read': HEAD_READ}
    alone = {p.name: decide([p]) for p in test if p.streams or not p.followed}
    return {'clocks': cost, 'programs': {p.key: p.row() for p in test if p.streams},
            'without a binding deadline': [p.name for p in test if p.followed and not p.streams],
            'alone': alone, 'named': named(words, chosen), 'measure': pick(by),
            'pairs with the settings of the tests': pairs(test),
            'pairs with every slow protocol at its real rate': pairs(real)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--show', nargs='+')
    a = ap.parse_args()
    if a.show:
        chosen, words = library.read('chosen.json'), verdicts()
        full = {short(k): k for k in chosen}
        ps = [Program(full[n], chosen[full[n]], words) for n in a.show]
        for p in ps:
            print(p.name, json.dumps(p.row()))
        print('room:', room(ps) or 'enough', decide(ps))
        return
    data = build()
    if a.check:
        if library.read('link_predictions.json') != json.loads(json.dumps(data)):
            sys.exit('link_predictions.json is stale: run formal/ontime/link.py')
        return
    library.write('link_predictions.json', data)
    for s in data['named'] + data['measure']:
        print('%-14s %s' % (s['result'], s.get('name') or ' + '.join(short(k) for k in s['programs'])),
              {k: v for k, v in s.items() if k in ('share', 'host', 'order', 'why')})
    for k in data:
        if k.startswith('pairs'):
            print(k, data[k]['total'], data[k]['parts'])


if __name__ == '__main__':
    main()
