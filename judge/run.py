"""The chip against a circuit for every protocol, on wires.

    python3 judge/run.py protocols FIRST LAST        both directions, sheets of docs/random-protocols
    python3 judge/run.py pairs FIRST LAST            the translator pairs of docs/translator
    python3 judge/run.py faults FIRST LAST           circuits from sheets with one wrong detail:
                                                     the judge has to notice in one direction or both
    python3 judge/run.py merge OUT PART...           put the parts of a split run together

  --key KEY       another random number. --rounds N: more values, clocks and edges
  --out FILE      every row as JSON. --jobs N: simulators at a time

Needs the OCaml toolchain once, for the circuits (or CIRCUITS=dir with the files of
'python3 judge/run.py circuits WHAT DIR'), then Verilator.

One protocol, one run of the chip:

  From the chip   four frames. The receiver circuit has to read the values and no error.
  To the chip     the sender circuit makes six: two as close as the sheet allows, one with a
                  wrong bit of payload and a good one right behind it, one with a chip that is
                  inverted on the wire and a good one right behind it. A receiver circuit
                  listens. The chip has to report the frames that the listener accepts, with
                  the same values, and nothing else.
  Clocks          each circuit has its own error of up to 0.5 %, and every edge on a wire
                  moves by up to 5 % of a chip.

Then the first judge (tools/chameleon/protogen/wire.py) looks at the same wires, frame by
frame: 'disagree' in a row says where the two judges differ.
"""
import argparse
import base64
import collections
import concurrent.futures
import gzip
import hashlib
import json
import os
import random
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BUILD = os.path.join(HERE, 'build')
# scripts/env.sh names a folder for the build of hw/, because dune cannot build on a Windows
# drive. The generator here has the same name as the one in hw/, so it gets a folder beside it.
SHARED = os.environ.get('DUNE_BUILD_DIR')
DUNE = os.path.abspath(SHARED) + '-judge' if SHARED else os.path.join(HERE, '_build')
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools')]
import sheets as export  # noqa: E402
from chameleon.protogen import compiler, draw, sheet as sheets, translate, wire  # noqa: E402

CLOCK = 60e6
SKEW, JITTER = .005, .05
PAUSE = 60000                   # clocks for the host to fetch two frames
ERRORS = 'symbol', 'stuffing', 'around', 'length', 'constant', 'check'   # bits of 'errors'
NOISY = 4                       # the frame with an inverted chip, of six
GROUP = 20                      # protocols in one simulator


def beacon(folder):
    with open(os.path.join(ROOT, 'docs', folder, 'beacon.json')) as f:
        return json.load(f)['randomness']


# ------------------------------------------------------------------ building
def run(command, **more):
    r = subprocess.run(command, capture_output=True, text=True, **more)
    if r.returncode:
        raise RuntimeError('%s\n%s%s' % (command[:4], r.stdout[-3000:], r.stderr[-3000:]))
    return r


PINS = dict(rx=(('valid', 1), ('value', 16), ('units', 6), ('frame', 1), ('ok', 1), ('errors', 6)),
            tx=(('line', 1), ('ready', 1), ('index', 6), ('payload', 1)))


def group_module(names):
    """One module with the circuits of some protocols. Only the clocks of the chosen run."""
    ports = ['input [7:0] select', 'input clear', 'input read_clock, read_line',
             'input send_clock, send_start, send_flip', 'input [5:0] send_units', 'input [15:0] send_word']
    body = []
    for role, kind in (('read', 'rx'), ('send', 'tx')):
        for pin, width in PINS[kind]:
            ports.append('output [%d:0] %s_%s' % (width - 1, role, pin))
            body.append('wire [%d:0] %s_%s_all [0:%d];' % (width - 1, role, pin, len(names) - 1))
            body.append('assign %s_%s = %s_%s_all[select];' % (role, pin, role, pin))
        for i, name in enumerate(names):
            pins = ['.clock(%s_clock & (select == %d))' % (role, i), '.clear(clear)']
            pins += ['.%s(%s_%s_all[%d])' % (pin, role, pin, i) for pin, _ in PINS[kind]]
            if kind == 'rx':
                pins.append('.line(%s_line)' % role)
            else:
                pins += ['.%s(send_%s)' % (p, p) for p in ('start', 'flip', 'units', 'word')]
            body.append('judge_%s_%s %s_%d (%s);' % (kind, name, role, i, ', '.join(pins)))
    return 'module judge_group (\n  %s\n);\n  %s\nendmodule\n' % (',\n  '.join(ports), '\n  '.join(body))


def generate(named, folder, faults=None):
    """The circuits of (name, sheet) as Verilog, one file for each name. Returns the
    wrong detail of each name, if any."""
    os.makedirs(folder, exist_ok=True)
    exe = os.path.join(DUNE, 'default', 'bin', 'generate.exe')
    if SHARED or not os.path.exists(exe):       # another checkout may have built there
        run(['dune', 'build', '--root', '.', '--build-dir', DUNE], cwd=HERE)
    text = ''.join(export.sexp(s, name) + '\n' for name, s in named)
    r = run([exe] + (['faults', faults] if faults else []), input=text)
    files = collections.defaultdict(list)
    for module in re.findall(r'^module .*?^endmodule$', r.stdout, re.M | re.S):
        files[re.match(r'module judge_[rt]x_(\w+)', module)[1]].append(module)
    for name, modules in files.items():
        with open(os.path.join(folder, name + '.v'), 'w') as f:
            f.write('\n'.join(modules) + '\n')
    kinds = dict(line.split() for line in r.stderr.splitlines() if line.count(' ') == 1)
    with open(os.path.join(folder, 'faults.json'), 'w') as f:
        json.dump(kinds, f)
    return kinds


QUIET = ['-Wno-fatal', '-Wno-lint', '-Wno-style', '-Wno-TIMESCALEMOD', '-Wno-MULTIDRIVEN']


def build_chip():
    os.makedirs(BUILD, exist_ok=True)
    out = os.path.join(BUILD, 'chip')
    lib = os.path.join(out, 'Vchip__ALL.a')
    sources = [os.path.join(ROOT, 'src', 'chameleon.v'),
               os.path.join(ROOT, 'demos', 'jtag-gdb', 'rtl', 'sram_macro.v')]
    if not os.path.exists(lib) or any(os.path.getmtime(f) > os.path.getmtime(lib) for f in sources):
        run(['verilator', '--cc', '--build', '-j', '4', '-O3', '--x-assign', 'fast', '--x-initial', 'fast',
             *QUIET, '--prefix', 'Vchip', '--top-module', 'tt_um_vignesh_nagarajan_vn_chameleon',
             '-Mdir', out, '-CFLAGS', '-O2', *sources])
    return lib


def build_group(folder, names, tag, lib):
    """The simulator for some protocols."""
    out = os.path.join(BUILD, 'groups', tag)
    os.makedirs(out, exist_ok=True)
    top, exe = os.path.join(out, 'group.v'), os.path.join(out, 'bench')
    files = [os.path.join(folder, n + '.v') for n in names]
    main = os.path.join(HERE, 'bench', 'bench.cpp')
    module, seen = group_module(names), hashlib.sha256()
    for part in [module.encode()] + [open(f, 'rb').read() for f in files + [main, lib]]:
        seen.update(part)
    stamp = os.path.join(out, 'sources.sha256')
    if os.path.exists(exe) and os.path.exists(stamp) and open(stamp).read() == seen.hexdigest():
        return exe
    with open(top, 'w') as f:
        f.write(module)
    run(['verilator', '--cc', '--exe', '--build', '-j', '1', '-O3', '--x-assign', 'fast', '--x-initial',
         'fast', *QUIET, '--prefix', 'Vjudge_group', '--top-module', 'judge_group', '-Mdir', out,
         '-CFLAGS', '-O1 -I' + os.path.dirname(lib), '-o', 'bench', top, *files,
         main, lib])
    with open(stamp, 'w') as f:
        f.write(seen.hexdigest())
    return exe


# ------------------------------------------------------------------ one job
class Bench:
    def __init__(self, exe):
        self.p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def job(self, build, out, in_, sheet_out, sheet_in, rng, host_frames, sent, most, rest):
        lines = ['P %d %s' % (a, ' '.join(map(str, words))) for a, words in build.writes]
        lines += ['N %d' % getattr(build, 'users', 0)]
        lines += ['F %d %s' % (build.txin, ' '.join(map(str, f))) for f in host_frames]
        lines += ['T %d %d %d %d %s' % (len(t['payload']), t['flip'], t['glitch'], t['pause'],
                                        ' '.join(map(str, t['words']))) for t in sent]
        skew = [rng.uniform(-SKEW, SKEW) for _ in range(3)]
        lines.append('J %d %d %r %r %r %r %r %r %d' % (
            out, in_, CLOCK / sheet_out['chip_rate'], CLOCK / sheet_in['chip_rate'], *skew, JITTER,
            rng.randrange(1 << 62)))
        lines.append('G %d %d' % (most, rest))
        self.p.stdin.write('\n'.join(lines) + '\n')
        self.p.stdin.flush()
        got = dict(H=[], L=[], R=[], C=[], O=[], I=[])
        while True:
            line = self.p.stdout.readline().split()
            if not line:
                raise RuntimeError('the simulator ended')
            if line[0] == 'D':
                got['clocks'], got['sent'] = map(int, line[1:])
                return got
            if line[0] == 'C':
                got['C'].append(line[1])
            elif line[0] in 'OI':
                got[line[0]].append((int(line[1]), int(line[2])))
            elif line[0] == 'R':
                got['R'].append(list(map(int, line[1:])))
            else:
                n = list(map(int, line[1:]))
                got[line[0]].append(dict(ok=n[0], errors=n[1], values=n[3:]))


def values(sheet, rng):
    p = sheets.payload(sheet)
    n = p['max'] if p['fixed'] else rng.choice((1, p['max'], rng.randint(1, p['max'])))
    user = [rng.randrange(1 << f['bits']) for f in sheet['fields'] if f['type'] == 'user']
    if rng.random() < .25:
        return user, [rng.choice((0, (1 << p['bits']) - 1))] * n
    return user, [rng.randrange(1 << p['bits']) for _ in range(n)]


def frame_for(sheet, rng, damage=None, pause=0):
    """A frame for the sender circuit. The words are in the order of the wire: no sheet has
    a host value behind the payload."""
    user, payload = values(sheet, rng)
    k, w = sheet['code']['bits'], sheets.payload(sheet)['bits']
    t = dict(user=user, payload=payload, words=user + payload, flip=-1, glitch=-1, pause=pause, damage=damage)
    if damage == 'bit':
        t['flip'] = rng.randrange(len(payload) * w // k)
    if damage == 'chip':
        t['glitch'] = rng.randrange(len(sheet['head']), len(wire.send(sheet, user, payload)))
    return t


def first_judge(sheet, t):
    """What the first judge makes of the frame: (its chips, what it reads or None)."""
    k, w = sheet['code']['bits'], sheets.payload(sheet)['bits']
    flip = None
    if t['flip'] >= 0:
        bit = t['flip'] * k + k - 1
        flip = bit // w, bit % w
    chips = wire.send(sheet, t['user'], t['payload'], flip)
    seen = chips
    if t['glitch'] >= 0:
        g = t['glitch']
        seen = chips[:g] + '10'[int(chips[g])] + chips[g + 1:]
    idle = str(sheet['idle'])
    try:
        user, payload, _ = wire.receive(sheet, idle * 20 + seen + idle * 400)
        return chips, user + payload
    except wire.Bad:
        return chips, None


def judge_input(sheet, sent, got, row, disagree):
    """The wire into the chip: the frames that the listener accepts."""
    good = [f['values'] for f in got['L'] if f['ok']]
    first = [first_judge(sheet, t) for t in sent]
    for n, (t, (chips, _)) in enumerate(zip(sent, first)):
        if n >= len(got['C']) or got['C'][n] != chips + str(sheet['idle']) * (sheet['gap'] - 1):
            disagree.append('frame %d: the two senders differ' % n)
    first_reads = [v for _, v in first if v is not None]
    if first_reads != good:
        disagree.append('receivers: the first reads %s, the second %s' % (first_reads, [
            (f['ok'], f['errors'], f['values']) for f in got['L']]))
    row['refused_frames'] = len(got['L']) - len(good)
    row['damaged'] = {kind: sum(t['damage'] == kind for t in sent) for kind in ('bit', 'chip')}
    row['accepted_damaged'] = len(good) - sum(not t['damage'] for t in sent)
    return good


def noise(total, r, listener, good, sent, tail, say):
    """The last two frames, put into words. They do not decide between pass and fail: the
    published test has no such frame, and the page names them on their own."""
    def flat(frames):
        return [f for v in frames for f in say(v)]

    noisy, behind = sent[NOISY]['words'], sent[NOISY + 1]['words']
    count = total.setdefault('noise', {})
    if tail == flat(good):
        what = 'as the circuit' if len(good) == 1 else 'as the circuit, which accepts the inverted frame'
    elif tail == flat([noisy, behind]):
        what = 'takes the inverted frame'
    elif not tail:
        what = 'misses the good frame behind'
    elif tail == flat([noisy]):
        what = 'takes the inverted frame and misses the good one behind'
    else:
        what = 'other: %s, not %s' % (tail, flat(good))
    refused = [f for f in listener[NOISY:] if not f['ok']]
    if refused and not what.startswith('as'):
        what += ' (the circuit: %s)' % ' and '.join(
            name for b, name in enumerate(ERRORS) if refused[0]['errors'] >> b & 1)
    count[what] = count.get(what, 0) + 1


def trial(bench, place, sheet, seed, program=None, rounds=1):
    try:
        build = program or compiler.build(sheet)
    except compiler.DoesNotFit as e:
        return dict(result='refused', why=str(e))
    total = dict(result='pass', clocks=0, sent=0, heard=0, refused_frames=0, accepted_damaged=0)
    for r in range(rounds):
        rng = random.Random('%s/%d' % (seed, r))
        chip = CLOCK / sheet['chip_rate']
        frames = [values(sheet, rng) for _ in range(4)]
        sent = [frame_for(sheet, rng), frame_for(sheet, rng, pause=PAUSE), frame_for(sheet, rng, 'bit'),
                frame_for(sheet, rng, pause=PAUSE), frame_for(sheet, rng, 'chip'), frame_for(sheet, rng)]
        length = sum(len(wire.send(sheet, *f)) + sheet['gap'] + 40 for f in frames) + sum(
            len(wire.send(sheet, t['user'], t['payload'])) + sheet['gap'] + 40 for t in sent)
        got = bench.job(build, place, place, sheet, sheet, rng, [u + p for u, p in frames], sent,
                        round(length * chip) * 2 + 1000000, 20000 + round(60 * chip))
        row, disagree = {}, []
        good = judge_input(sheet, sent, got, row, disagree)
        want = [dict(ok=1, errors=0, values=u + p) for u, p in frames]
        if got['H'] != want:
            total.update(result='fail', sending='round %d: the circuit reads %s, not %s' % (r, got['H'], want))
        first = [f['values'] for f in got['L'][:NOISY] if f['ok']]
        noise(total, r, got['L'], good[len(first):], sent, got['R'][len(first):], lambda v: [v])
        if got['R'][:len(first)] != first:
            total.update(result='fail', receiving='round %d: the chip reports %s, the circuit reads %s, damage %s' % (
                r, got['R'], got['L'], [(t['damage'], t['flip'], t['glitch']) for t in sent]))
        if disagree:
            total.setdefault('disagree', []).extend('round %d, %s' % (r, d) for d in disagree)
        total['clocks'] += got['clocks']
        total['sent'] += len(got['H'])
        total['heard'] += len(got['R'])
        total['refused_frames'] += row['refused_frames']
        total['accepted_damaged'] += row['accepted_damaged']
    return total


# ------------------------------------------------------------------ pairs
def message(sheet, user, payload):
    """The bits of a frame's values, by section 2 of docs/translator/README.md."""
    sizes = [f['bits'] for f in sheet['fields'] if f['type'] == 'user']
    out = [(v >> i) & 1 for v, w in zip(user, sizes) for i in reversed(range(w))]
    w = sheets.payload(sheet)['bits']
    return out + [(v >> i) & 1 for v in payload for i in reversed(range(w))]


def spoken(sheet, bits):
    """The frames of B for a message: its values, one list for each frame."""
    p = sheets.payload(sheet)
    sizes = [f['bits'] for f in sheet['fields'] if f['type'] == 'user']
    frames, at = [], 0

    def take(width):
        nonlocal at
        value = 0
        for _ in range(width):
            value = value * 2 + (bits[at] if at < len(bits) else 0)
            at += 1
        return value

    while at < len(bits) or not frames:
        frame = [take(w) for w in sizes]
        n = 0
        while n < p['max'] and (n == 0 or p['fixed'] or at < len(bits)):
            frame.append(take(p['bits']))
            n += 1
        frames.append(frame)
    return frames


def frame_chips(sheet, frame):
    users = sum(f['type'] == 'user' for f in sheet['fields'])
    return len(wire.send(sheet, frame[:users], frame[users:]))


def trial_pair(bench, places, a, b, seed, rounds=1):
    try:
        build = translate.build(a, b)
    except compiler.DoesNotFit as e:
        return dict(result='refused', why=str(e))
    total = dict(result='pass', clocks=0, sent=0, heard=0, refused_frames=0, accepted_damaged=0)
    build.txin = 0
    for r in range(rounds):
        rng = random.Random('%s/%d' % (seed, r))
        slow = CLOCK / b['chip_rate']

        def busy(*frames):
            """clocks that B needs to say what these frames of A carry"""
            return sum((frame_chips(b, f) + b['gap'] + 20) * slow + 3000 * (len(f) + 8)
                       for t in frames for f in spoken(b, message(a, t['user'], t['payload'])))

        sent = []
        for damage in (None, 'bit', 'chip'):
            two = [frame_for(a, rng, damage), frame_for(a, rng)]
            two[1]['pause'] = round(busy(*two)) + 1000
            sent += two
        rest = max(t['pause'] for t in sent) + round(60 * slow) + 20000
        chips = sum(frame_chips(a, t['words']) + a['gap'] + 40 for t in sent) * CLOCK / a['chip_rate']
        most = round(2 * chips) + 2 * sum(t['pause'] for t in sent) + 2 * rest + 1000000
        got = bench.job(build, places[1], places[0], b, a, rng, [], sent, most, rest)
        row, disagree = {}, []
        good = judge_input(a, sent, got, row, disagree)
        users = sum(f['type'] == 'user' for f in a['fields'])

        def say(v):
            return spoken(b, message(a, v[:users], v[users:]))

        want = [f for v in good for f in say(v)]
        first = [f for x in got['L'][:NOISY] if x['ok'] for f in say(x['values'])]
        by_first = [u + p for v in good for u, p in translate.carried(a, b, v[:users], v[users:])]
        if by_first != want:
            disagree.append('the message of a frame')
        heard = [f['values'] for f in got['H']]
        noise(total, r, got['L'], good[sum(x['ok'] for x in got['L'][:NOISY]):], sent, heard[len(first):], say)
        if heard[:len(first)] != first or not all(f['ok'] for f in got['H']) or got['R']:
            total.update(result='fail', sending='round %d: the circuit of B reads %s, not %s' % (r, got['H'], want))
        if disagree:
            total.setdefault('disagree', []).extend('round %d, %s' % (r, d) for d in disagree)
        total['clocks'] += got['clocks']
        total['sent'] += len(got['H'])
        total['heard'] += len(good)
        total['refused_frames'] += row['refused_frames']
        total['accepted_damaged'] += row['accepted_damaged']
    return total


# ------------------------------------------------------------------ all of them
def named_sheets(what, key, first, last):
    if what == 'pairs':
        first, last = 2 * first - 1, 2 * last
    return [('p%d' % i, draw.draw(key, i)[0]) for i in range(first, last + 1)]


def summary(what, rows):
    count = collections.Counter(r['result'] for r in rows)
    print('%s: %d pass, %d fail, %d refused by the compiler, %d where the two judges differ' % (
        what, count['pass'], count['fail'], count['refused'], sum('disagree' in r for r in rows)))
    ran = [r for r in rows if r['result'] != 'refused']
    if what != 'faults':
        seen = collections.Counter()
        for r in ran:
            seen.update(r.get('noise', {}))
        print('  after a frame with an inverted chip, the chip:')
        for text, n in seen.most_common():
            print('    %4d  %s' % (n, text))
        print('%d frames read from the chip, %d reported by it, %d refused by the circuit, %d damaged ones taken, '
              '%.1f billion clocks' % (*(sum(r.get(k, 0) for r in ran) for k in (
                  'sent', 'heard', 'refused_frames', 'accepted_damaged')), sum(r.get('clocks', 0) for r in ran) / 1e9))
    else:
        kinds = collections.Counter(r['fault'] for r in ran)
        for kind, n in sorted(kinds.items()):
            print('  %-20s %3d of %3d' % (kind, sum(r['fault'] == kind and r['result'] == 'pass' for r in ran), n))


def main():
    a = argparse.ArgumentParser()
    a.add_argument('what', choices=('protocols', 'pairs', 'faults', 'circuits', 'merge', 'from-log'))
    a.add_argument('args', nargs='*')
    a.add_argument('--key')
    a.add_argument('--rounds', type=int, default=1)
    a.add_argument('--jobs', type=int, default=os.cpu_count())
    a.add_argument('--out')
    a.add_argument('--above', type=int, default=0, help='only lines faster than this, for a quick look')
    o = a.parse_args()
    if o.what == 'circuits':                            # for a run that is split over machines
        what, folder = o.args
        key = o.key or beacon('translator' if what == 'pairs' else 'random-protocols')
        generate(named_sheets(what, key, 1, 500 if what == 'pairs' else 1000), folder,
                 key if what == 'faults' else None)
        return 0
    if o.what == 'from-log':                            # the files that a CI job printed: LOG FOLDER
        with open(o.args[0], encoding='utf-8') as f:
            text = re.sub(r'(?m)^\S+Z ', '', f.read())
        for name, body in re.findall(r'(?ms)^BEGIN ([\w.-]+)$\n(.*?)^END \1$', text):
            with open(os.path.join(o.args[1], name), 'wb') as f:
                f.write(gzip.decompress(base64.b64decode(body)))
            print(name)
        return 0
    if o.what == 'merge':
        rows = []
        for path in o.args[1:]:
            with open(path) as f:
                part = json.load(f)
            rows += part['rows']
        rows.sort(key=lambda r: r['index'])
        save(o.args[0], part['what'], part['key'], part['rounds'], rows)
        summary(part['what'], rows)
        return any(r['result'] == 'fail' for r in rows)
    first, last = map(int, o.args)
    key = o.key or beacon('translator' if o.what == 'pairs' else 'random-protocols')
    named = named_sheets(o.what, key, first, last)
    folder = os.environ.get('CIRCUITS')
    if folder:
        with open(os.path.join(folder, 'faults.json')) as f:
            kinds = json.load(f)
    else:
        folder = os.path.join(BUILD, 'circuits-%s-%s' % (o.what, key[:12]))
        kinds = generate(named, folder, key if o.what == 'faults' else None)
    lib = build_chip()
    # The slow lines are spread over the groups, so that no group takes much longer
    size = 2 if o.what == 'pairs' else 1
    items = [named[i:i + size] for i in range(0, len(named), size)]
    items = [item for item in items if min(s['chip_rate'] for _, s in item) >= o.above]
    items.sort(key=lambda item: min(s['chip_rate'] for _, s in item))
    count = max(1, -(-len(items) * size // GROUP))
    groups = [items[g::count] for g in range(count)]

    def one_group(g):
        names = [name for item in groups[g] for name, _ in item]
        exe = build_group(folder, names, '%s-%d-%d' % (o.what, first, g), lib)
        bench, rows = Bench(exe), []
        for n, item in enumerate(groups[g]):
            name, s = item[0]
            index = (int(name[1:]) + size - 1) // size
            row = dict(index=index, code=s['code']['name'], chip_rate=s['chip_rate'])
            seed = '%s/%d/%s' % (key, index, o.what)
            try:
                if size == 2:
                    row.update(b=item[1][1]['code']['name'], b_rate=item[1][1]['chip_rate'])
                    row.update(trial_pair(bench, (2 * n, 2 * n + 1), s, item[1][1], seed, o.rounds))
                else:
                    row.update(trial(bench, n, s, seed, rounds=o.rounds))
            except Exception as e:                      # a crash is a failure, not a gap
                row.update(result='fail', crash='%s: %s' % (type(e).__name__, e))
                bench = Bench(exe)
            if o.what == 'faults' and row['result'] != 'refused':
                both = 'sending' in row and 'receiving' in row
                noticed = 'sending' in row or 'receiving' in row
                row = dict(index=index, code=row['code'], chip_rate=row['chip_rate'], fault=kinds[name], both=both,
                           result='pass' if noticed and 'crash' not in row else 'fail', crash=row.get('crash'))
            rows.append(row)
        bench.p.stdin.close()
        bench.p.wait()
        return rows

    with concurrent.futures.ThreadPoolExecutor(o.jobs) as pool:
        rows = sorted((r for rows in pool.map(one_group, range(count)) for r in rows), key=lambda r: r['index'])
    if o.out:
        save(o.out, o.what, key, o.rounds, rows)
    for r in rows:
        if r['result'] == 'fail' or 'disagree' in r:
            print(json.dumps(r)[:1500])
    summary(o.what, rows)
    return any(r['result'] == 'fail' for r in rows)


def save(path, what, key, rounds, rows):
    with open(path, 'w', newline='\n') as f:
        f.write('{"what": "%s", "key": "%s", "rounds": %d, "rows": [\n%s\n]}\n' % (
            what, key, rounds, ',\n'.join(json.dumps(r) for r in rows)))


if __name__ == '__main__':
    raise SystemExit(main())
