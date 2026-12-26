"""A translator: the chip hears protocol A on one pin and speaks protocol B on another.

    build(a, b) -> Build, or raises DoesNotFit with the reason

    python3 -m chameleon.protogen.translate KEY FIRST LAST      # pairs 2i - 1, 2i of a key
    python3 -m chameleon.protogen.translate a.json b.json       # two data sheets

The receiver of A and the sender of B come from compiler.py, unchanged but for their ends:
the receiver leaves a frame in memory instead of telling the host, and the sender takes the
next one from there. Engine 2 carries the message from one to the other. The host loads the
chip and starts it, and has no part in what follows.

What a translation is, for the chip and for the judge (carried() below):

  The message of a good frame of A is the bits of its values, in the order of the wire, the
  highest bit of each value first. It fills the values of a frame of B in the same way: the
  fields in front of the payload, then the payload. If it is too long for one frame, it goes
  on in the next. If it ends early, the last value is filled up with zeros, and so is a
  payload of fixed length. A payload has at least one unit. Fields of B behind the payload
  are 0. A damaged frame of A is not passed on.
"""
import argparse
import concurrent.futures
import json
import os
import random
import re
import threading

from .. import asm, host
from . import bench, compiler, draw, sheet as sheets, wire
from .compiler import RX, TX, Compiler, DoesNotFit

CARRY = 2                           # the engine between the two
READY, TAKEN = 0, 1                 # event flags: a frame for the sender; the sender has it


def widths(sheet):
    """Bits of the values: (in front of the payload, a unit of it, behind it)."""
    all_ = [(f['type'], f['bits']) for f in sheet['fields'] if f['type'] in ('user', 'payload')]
    at = [t for t, _ in all_].index('payload')
    return [w for _, w in all_[:at]], all_[at][1], [w for _, w in all_[at + 1:]]


# ------------------------------------------------------------ the judge's half
def carried(a, b, user, payload):
    """The frames of B, (user, payload) each, for the values of a frame of A."""
    front, unit, back = widths(a)
    sizes = front + [unit] * len(payload) + back
    bits = ''.join(format(v, '0%db' % w) for v, w in zip(sheets.host_words(a, user, payload), sizes))
    front, unit, back = widths(b)
    p, out = sheets.payload(b), []
    while bits or not out:
        values = []
        for w in front:
            values.append(int(bits[:w].ljust(w, '0'), 2))
            bits = bits[w:]
        units = []
        while len(units) < p['max'] and (bits or not units or p['fixed']):
            units.append(int(bits[:unit].ljust(unit, '0'), 2))
            bits = bits[unit:]
        out.append((values + [0] * len(back), units))
    return out


# ------------------------------------------------------------ the chip's half
class Half(compiler.Code):
    """The code of compiler.py with other ends."""

    def e(self, *lines):
        if lines == ('pull block', 'mov x, osr', 'st x, [{TN}]', 'st x, [{TCNT}]'):
            lines = ('wait 1 flag %d consume' % READY, 'ld x, [{TNEW}]') + lines[2:]
        elif lines and lines[0] == 'ld osr, [{HEAD0}]':     # the whole frame is in memory
            lines = ('evt sig %d' % (1 << TAKEN),) + lines
        elif 'push noblock' in lines and self.sending:
            lines = tuple(x for x in lines if x != 'push noblock')
        elif 'push noblock' in lines:                       # X is the start of the buffer
            at = lines.index('push noblock')
            lines = lines[:at] + ('st isr, [x + 1023]', 'mov isr, null') + lines[at + 1:]
        super().e(*lines)

    def words(self, name, values):
        if name in ('RXA', 'RXB'):                          # end and start of a frame that waits
            super().words(name + 'FULL', [0])
        super().words(name, values)


def half(sheet, sending, inline=False, step=1):
    """The lines, the data and the Compiler of one direction."""
    m = Compiler(sheet, inline, step)
    m.c = c = Half()
    c.sending = sending
    m.path, paths = 0, []
    if sending:
        m.sender()
        c.words('TNEW', [0])
    else:
        for m.path in ((0, 1) if m.tree else (0,)):
            c.lines, c.data = [], []
            paths.append(m.receiver())
    m.crc_step()
    m.parity_step()
    if m.s['whiten']:
        w = m.payload['bits']
        bits = wire.white(m.s['whiten'], w * m.most)
        c.words('WHITE', [int(bits[i:i + w], 2) for i in range(0, len(bits), w)])
    if not sending:
        for name in ('RXA', 'RXB'):
            c.words(name, [0] * (m.users + m.most))
        c.words('RCUR', [0])
        c.words('RALT', [0])
        for path in paths:
            m.budget(path)
    mark = 'b_' if sending else 'a_'                        # both halves use the same names
    names = {line[:-1] for line in c.lines if line.endswith(':')}
    lines = [re.sub(r'[A-Za-z_]\w*', lambda x: mark + x[0] if x[0] in names - KEEP else x[0], line)
             if not line.startswith(' ') or re.match(r'\s*(jmp|call)\b', line) else line for line in c.lines]
    lines = [re.sub(r'\{(\w+)\}', lambda x: '{%s%s}' % (mark, x[1]), line) for line in lines]
    return m, lines, [(mark + name, values) for name, values in c.data]


KEEP = {'x', 'y', 'c', 'z'}         # never a label


def carrier(a, b):
    """Engine 2. ISR collects a value of B, OSR holds one of A with its next bit lowest,
    X and Y are the bits still to go in each, less one."""
    c = compiler.Code()
    front, unit, back = widths(b)
    fixed = sheets.payload(b)['fixed']
    c.label('carry')
    c.e('mov isr, null', 'set y, {b_TXIN}', 'st y, [{GDST}]')
    c.label('g_wait')
    c.e('ld y, [{GFULL}]', 'ld xy, [y + 0]', 'jmp !x, g_wait')
    before, size, after = widths(a)
    c.e('st x, [{GSRC}]', 'sub y, x')
    if before + after:
        c.e('sub y, %d' % len(before + after))
    c.e('st y, [{GCNT}]', 'call g_fresh')

    def take(w):
        c.e('st x, [{GX}]', 'ld y, [{GSRC}]', 'ld x, [y++]', 'st y, [{GSRC}]', 'mov osr, ::x',
            'out null, %d' % (32 - w), 'ld x, [{GX}]', 'set y, %d' % (w - 1), 'call g_move')

    for w in before:
        take(w)
    c.label('g_units')
    take(size)
    c.e('ld y, [{GCNT}]', 'sub y, 1', 'st y, [{GCNT}]', 'jmp !z, g_units')
    for w in after:
        take(w)
    c.label('g_end')
    c.e('ld y, [{GWIDTH}]', 'jmp x!=y, g_pad', 'ld y, [{GDST}]', 'cmp y, {b_TXIN}', 'jmp z, g_done')
    if not fixed:
        c.e('cmp y, {PAY1}', 'jmp c, g_last')
    c.label('g_pad')
    c.e('in null, 1', 'jmp x--, g_pad', 'call g_unit', 'jmp g_end')
    if not fixed:
        c.label('g_last')
        c.e('call g_send')
    c.label('g_done')                                       # the buffer is free, on to the other
    c.e('ld y, [{GFULL}]', 'set x, 0', 'st x, [y + 0]', 'ld x, [{GNEXT}]', 'st y, [{GNEXT}]',
        'st x, [{GFULL}]', 'jmp g_wait')
    c.label('g_move')
    c.e('in osr, 1', 'out null, 1', 'jmp x--, g_same', 'call g_unit')
    c.label('g_same')
    c.e('jmp y--, g_move', 'ret')
    c.label('g_unit')                                       # a value of B is full
    c.e('st y, [{GY}]', 'ld y, [{GDST}]', 'st isr, [y++]', 'mov isr, null', 'st y, [{GDST}]',
        'cmp y, {PAYEND}', 'jmp z, g_send', 'jmp g_fresh2')
    c.label('g_fresh')
    c.e('st y, [{GY}]')
    c.label('g_fresh2')
    if front:
        c.e('ld y, [{GDST}]', 'cmp y, {PAY0}', 'jmp c, g_unit_b', 'ld x, [y + {FRONT}]', 'jmp g_new')
        c.label('g_unit_b')
    c.e('set x, %d' % (unit - 1))
    c.label('g_new')
    c.e('st x, [{GWIDTH}]', 'ld y, [{GY}]', 'ret')
    c.label('g_send')                                       # the stack holds two calls, so this one is a jump
    c.e('ld y, [{GDST}]')
    if back:
        c.e('set x, 0', *['st x, [y++]'] * len(back), 'ld y, [{GDST}]')
    c.e('sub y, {PAY0}', 'st y, [{b_TNEW}]', 'evt sig %d' % (1 << READY), 'wait 1 flag %d consume' % TAKEN,
        'set y, {b_TXIN}', 'st y, [{GDST}]', 'jmp g_fresh2')
    for name in ('GSRC', 'GCNT', 'GDST', 'GWIDTH', 'GX', 'GY', 'GFULL', 'GNEXT'):
        c.words(name, [0])
    c.words('GFRONT', [w - 1 for w in front])
    return c.lines, c.data


def join(a, b, inline, step):
    ma, la, da = half(a, False, inline, step)
    mb, lb, db = half(b, True)
    lg, dg = carrier(a, b)
    lines, data = lb + la + lg, db + da + dg
    size, places, words = sum(line.startswith(' ') for line in lines), {}, []
    for name, values in data:
        places[name] = size + len(words)
        words += values
    if size + len(words) > host.PM_WORDS:
        raise DoesNotFit('memory: %d words' % (size + len(words)))
    front = widths(b)[0]
    places['PAY0'] = places['b_TXIN'] + len(front)
    places['PAY1'] = places['PAY0'] + 1
    places['PAYEND'] = places['PAY0'] + sheets.payload(b)['max']
    places['FRONT'] = (places['GFRONT'] - places['b_TXIN']) % 1024
    text = re.sub(r'\{(\w+)\}', lambda x: str(places[x[1]]), '\n'.join(lines))
    assert 'push' not in text and 'pull' not in text and text.count('consume') == 2, 'compiler.py has other ends'
    program = asm.assemble_one('.program translator\n' + text + '\n')
    for name, value in (('a_RCUR', 'a_RXA'), ('a_RALT', 'a_RXB'), ('GFULL', 'a_RXAFULL'), ('GNEXT', 'a_RXBFULL')):
        words[places[name] - size] = places[value]
    out = compiler.Build()
    out.words, out.code, out.text = list(program.words) + words, size, text
    out.users, out.txin, out.inline, out.step = 0, places['b_TXIN'], inline, step
    out.writes = writes(ma, mb, out, program.labels)
    return out


def writes(ma, mb, b, labels):
    """compiler.py's own register values for each lane, then three engines."""
    names = {'tx': 0, 'rx': 0}
    lanes = [[w for w in m.writes(b, names) if w[0] // 0x40 == host.lane_addr(lane, 0) // 0x40]
             for m, lane in ((mb, TX), (ma, RX))]
    shared = [w for w in mb.writes(b, names) if w[0] in (0, host.xbar_out_addr(0), host.X_LANE_IN)]
    out = shared + lanes[0] + lanes[1]
    config = dict(wrap_bottom=0, wrap_top=0x3FF, side_count=0)
    for engine, label in ((TX, 'b_tx'), (RX, 'a_rx'), (CARRY, 'carry')):
        out.append((host.engine_addr(engine, host.CFG0), host.cfg_words(
            dict(config, entry=labels[label]), 0x100, out_right=engine != RX, in_right=False)))
    return out + [(host.engine_addr(e, host.CONTROL), [host.CTRL_START]) for e in (CARRY, RX, TX)]


def build(a, b):
    """The shortest program that is fast enough, as in compiler.build()."""
    c, why = Compiler(a), None
    steps = [n for n in range(1, 9) if n == 1 or not c.tree and n * c.n <= 8]
    for inline, step in [(False, 1)] + [(True, n) for n in steps if not c.native]:
        try:
            return join(a, b, inline, step)
        except DoesNotFit as e:
            if why is None or str(e).startswith('speed'):
                why = e
    raise why


# ------------------------------------------------------------ both at the pins
def stimulus(a, b, rng, values):
    """(edges of A's wire, the frames of B to expect, how many of A's the judge refuses).
    Three pairs of frames, each pair as close as the data sheet of A allows. The first of
    the second pair is damaged. The next pair comes when B has had the time for the last."""
    idle, chip = a['idle'], bench.CLOCK / a['chip_rate'] * (1 + rng.uniform(-bench.SKEW, bench.SKEW))
    slow = bench.CLOCK / b['chip_rate']
    level, edges, want, refused = idle, [(0, idle)], [], 0
    time = 40 * chip + rng.random()
    for number in range(6):
        user, payload = values(a, rng)
        flip = None
        if number == 2:
            flip = rng.randrange(len(payload)), rng.randrange(sheets.payload(a)['bits'])
        chips = wire.send(a, user, payload, flip)
        for i, c in enumerate(chips + str(idle)):
            if int(c) != level:
                level = int(c)
                edges.append((round(time + (i + rng.uniform(-bench.SHIFT, bench.SHIFT)) * chip), level))
        if number % 2 == 0:
            busy = 0
        try:
            got = wire.receive(a, str(idle) * 20 + chips + str(idle) * 400)
            new = carried(a, b, *got[:2])
            want += new
            busy += sum((len(wire.send(b, *f)) + b['gap'] + 20) * slow + 3000 * (len(sum(f, [])) + 8) for f in new)
        except wire.Bad:
            refused += 1
        time += (len(chips) + a['gap']) * chip + (busy if number % 2 else 0)
    return edges, want, refused, busy


def trial(chip, a, b, seed, build_=None, values=bench.values, look=None):
    """One pair: a dict with 'result' pass, fail or refused, and details."""
    try:
        built = build_ or build(a, b)
    except DoesNotFit as e:
        return dict(result='refused', why=str(e))
    edges, want, refused, busy = stimulus(a, b, random.Random(seed), values)
    rest = round(busy + 20 * bench.CLOCK / b['chip_rate']) + 20000
    got, wave, (clocks, _) = chip.job(built, edges, [], edges[-1][0] + 2 * rest + 400000, rest)
    row = dict(result='pass', words=len(built.words), inline=built.inline, step=built.step, clocks=clocks,
               heard=6 - refused, spoken=len(want))
    why = bench.judge_sent(b, wave, want) or look and look(wave, want)
    if why or got:
        row.update(result='fail', why=why or 'the host got something')
    return row


def control(chip, a, b, seed, side):
    """trial() with a program for a changed A or B: 'pass' means that it was caught."""
    other, what = bench.changed((a, b)[side], random.Random(seed + '/control'))
    if not other:
        return dict(result='refused', why='no change shows')
    try:
        built = build(*((other, b), (a, other))[side])
    except DoesNotFit as e:
        return dict(result='refused', why=str(e))
    row = trial(chip, a, b, seed, built)
    row.update(result='pass' if row['result'] == 'fail' else 'fail', changed='%s: %s' % ('AB'[side], what))
    return row


def pair(key, index):
    return draw.draw(key, 2 * index - 1)[0], draw.draw(key, 2 * index)[0]


def load(path):
    with open(path) as f:
        return sheets.check(json.load(f))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('key', help='or the data sheet of A')
    p.add_argument('first', help='or the data sheet of B')
    p.add_argument('last', type=int, nargs='?')
    p.add_argument('--control', action='store_true')
    p.add_argument('--above', type=int, default=0, help='only pairs with both chip rates above this')
    p.add_argument('--jobs', type=int, default=os.cpu_count())
    p.add_argument('--out')
    p.add_argument('--build', default=os.path.join(bench.HERE, 'build'))
    o = p.parse_args()
    exe = bench.verilate(o.build)
    if o.last is None:
        row = trial(bench.Chip(exe), load(o.key), load(o.first), 'own')
        print(row)
        return row['result'] != 'pass'
    local = threading.local()

    def one(index):
        if not hasattr(local, 'chip'):
            local.chip = bench.Chip(exe)
        a, b = pair(o.key, index)
        row = dict(index=index, a=a['code']['name'], b=b['code']['name'], rates=[a['chip_rate'], b['chip_rate']])
        try:
            seed = '%s/%d/pair' % (o.key, index)
            row.update(control(local.chip, a, b, seed, index % 2) if o.control else trial(local.chip, a, b, seed))
        except Exception as e:                              # a crash is a failure, not a gap
            row.update(result='fail', why='%s: %s' % (type(e).__name__, e))
            local.chip = bench.Chip(exe)
        return row

    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        slow = {i: min(s['chip_rate'] for s in pair(o.key, i)) for i in range(int(o.first), o.last + 1)}
        order = sorted((i for i in slow if slow[i] >= o.above), key=slow.get)
        rows = sorted(pool.map(one, order), key=lambda r: r['index'])
    if o.out:
        with open(o.out, 'w', newline='\n') as f:
            f.write('[\n' + ',\n'.join(json.dumps(r) for r in rows) + '\n]\n')
    for r in rows:
        if r['result'] == 'fail':
            print(r)
    count = {k: sum(r['result'] == k for r in rows) for k in ('pass', 'fail', 'refused')}
    print('%(pass)d pass, %(fail)d fail, %(refused)d refused by the compiler' % count)
    return 1 if count['fail'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
