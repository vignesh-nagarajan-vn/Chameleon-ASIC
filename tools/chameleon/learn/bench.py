"""Listen, learn, speak: the exam on the chip's RTL, at its pins.

    python3 -m chameleon.learn.bench KEY FIRST LAST [--jobs N] [--out FILE]
    python3 -m chameleon.learn.bench KEY FIRST LAST --control FILE

from tools/, with Verilator. For each protocol that KEY draws:

  Heard     The chip records 24 frames with record.cham. The learner gets the time stamps that
            the host read back and nothing else, and writes a data sheet that reads
            every recorded frame. Or it gives up and says why.
  Speaks    The compiler makes programs from the learned sheet. The chip sends four
            new messages, and the inventor's receiver, wire.receive() with the sheet as it was
            drawn, accepts each and reads a payload that was not in the recording.
  Listens   At the same time the chip hears eight fresh frames of the inventor, four of them
            with one damaged payload bit. It accepts those that the inventor's receiver
            accepts and no other.

Learned is both of the last two. The learned sheet is never compared with the
inventor's, because several sheets describe the same wire: the wire decides.

--control takes the learned sheets of an earlier run (its --out) and tests the exam: three
things that have to fail do fail.
"""
import argparse
import concurrent.futures
import json
import os
import random
import re

from ..protogen import bench, compiler, draw, sheet as sheets, wire
from . import GaveUp, hear, learner, record, traffic

HERE = os.path.dirname(os.path.abspath(__file__))
LOOSE = .25                         # chips by which a run may miss a whole number


def simulators(build=os.path.join(HERE, 'build')):
    """The two programs, from the same frozen Verilog: one records, one speaks."""
    return record.verilate(os.path.join(build, 'record')), verilated(os.path.join(build, 'speak'))


def verilated(build):
    os.makedirs(build, exist_ok=True)
    return bench.verilate(build)


def said(sheet, edges):
    """(the frames on a wire, None), or (.., what is wrong with it), for a receiver that knows
    the sheet: each run has to be a whole number of its chips, and the gap has to be there."""
    idle, chip = sheet['idle'], bench.CLOCK / sheet['chip_rate']
    if edges[0][1] != idle:
        return [], 'the line does not idle at %d' % idle
    frames, text = [], ''
    for (a, level), (b, _) in zip(edges[1:], edges[2:] + [(float('inf'), 0)]):
        run = (b - a) / chip
        if level == idle and run > sheet['gap'] - 1:
            frames.append(text)
            text = ''
        elif run > sheets.max_run(sheet) + 1 or abs(run - round(run)) > LOOSE:
            return frames, 'a level is held for %.2f chips' % run
        else:
            text += str(level) * round(run)
    return frames, None


def exam(chip, truth, mine, seed, values=bench.values, look=None):
    """truth: the inventor's sheet. mine: the learned one. A dict with 'result' learned,
    wrong or refused. look(wave) is another judge of what the chip sends."""
    try:
        build = compiler.build(mine)
    except compiler.DoesNotFit as e:
        try:
            compiler.build(truth)
        except compiler.DoesNotFit as e:
            return dict(result='refused', why=str(e))
        return dict(result='wrong', why='the learned sheet does not fit: %s' % e)
    heard, _ = traffic.traffic(truth, seed, values)
    said_, idle = traffic.news(mine, [wire.send(truth, *f) for f in heard], random.Random(seed + '/say')), str(mine['idle'])
    frames, flips, edges = traffic.fresh(truth, seed, values)
    chips = sum(len(wire.send(mine, *f)) + mine['gap'] + 20 for f in said_)
    most = max(edges[-1][0], round(chips * bench.CLOCK / mine['chip_rate'])) * 2 + 400000
    received, wave, _ = chip.job(build, edges, [sheets.host_words(mine, *f) for f in said_], most,
                                 20000 + round(20 * bench.CLOCK / mine['chip_rate']))
    row = dict(result='learned', words=len(build.words), message=said_[0], damaged=len(flips))
    # Speaks
    spoken, why = said(truth, wave)
    read = [traffic.reading(truth, f) for f in spoken]
    if not why and len(spoken) != len(said_):
        why = '%d frames on the wire, not %d' % (len(spoken), len(said_))
    why = why or next(filter(None, (traffic.judge_said(truth, f, heard) for f in spoken)), None)
    if not why and len({repr(r) for r in read}) != len({repr(m) for m in said_}):
        why = 'different messages are read as equal ones'
    why = why or look and look(wave, read)
    row['spoken'] = spoken
    if why:
        row.update(result='wrong', speaks=why)
    # Listens: what the learned sheet reads, frame by frame, and the chip says the same
    lines = [wire.send(truth, *f, flips.get(n)) for n, f in enumerate(frames)]
    right = [traffic.reading(truth, c) for c in lines]
    own = [traffic.reading(mine, c) for c in lines]
    row['refuses'] = sum(r is None for r in right)
    why = traffic.judge_heard(right, own)
    if received != [sheets.host_words(mine, *o) for o in own if o]:
        why = why or 'the chip reports %d frames, the inventor %d%s' % (
            len(received), len(right) - row['refuses'], ' (other values)' * (len(received) == sum(map(bool, own))))
    if why:
        row.update(result='wrong', listens=why)
    return row


def learned(recorder, truth, seed, values=bench.values):
    """(row, sheet or None): what the learner makes of the chip's recording."""
    takes = record.record(recorder, traffic.traffic(truth, seed, values)[1])
    row = dict(edges=sum(len(t[2]) for t in takes))
    try:
        row['frames'] = len(hear.ways(takes)[0].frames)
        mine = learner.learn(takes)
    except GaveUp as e:
        row.update(result='gave up', why=str(e))
        return row, None
    return row, mine


def trial(recorder, chip, truth, seed, values=bench.values, look=None):
    row, mine = learned(recorder, truth, seed, values)
    if mine:
        row.update(exam(chip, truth, mine, seed, values, look), sheet=mine)
    return row


def damaged(truth, row, rng):
    """The judge gets the frames that the chip sent, with one payload bit inverted: how many
    it refuses, and how many there were."""
    p, refused = sheets.payload(truth), 0
    for f in row['spoken']:
        user, payload = traffic.reading(truth, f)
        flip = rng.randrange(len(payload)), rng.randrange(p['bits'])
        refused += traffic.reading(truth, wire.send(truth, user, payload, flip)) is None
    return refused, len(row['spoken'])


def changed(sheet, rng):
    """The sheet with one detail changed, and which. Only details that no other change can
    make up for. The order of a field, say, without a check behind it is only another name for
    the same wire."""
    options = [(sheet, 'head')] + [(sheet['stuff'], 'n')] * bool(sheet['stuff'])
    options += [(sheet['wrap'], 'parity')] * bool(sheet['wrap'] and sheet['wrap']['parity'])
    for f in sheet['fields']:
        options += [(f, name) for name in ('value', 'add', 'poly', 'init') if name in f]
    rng.shuffle(options)
    for part, name in options:
        s = json.loads(json.dumps(sheet))
        twin = s if part is sheet else s['fields'][sheet['fields'].index(part)] if part in sheet['fields'] else \
            s[next(k for k in ('stuff', 'wrap') if sheet[k] is part)]
        if name == 'head':
            place = len(part['head']) - 1 - rng.randrange(min(len(part['head']), part['mark']) - 1)
            twin['head'] = part['head'][:place] + '10'[int(part['head'][place])] + part['head'][place + 1:]
        elif name == 'parity':
            twin['parity'] = {'even': 'odd', 'odd': 'even'}[part['parity']]
        elif name in ('n', 'add'):
            twin[name] = part[name] + (1 if name == 'add' or part['n'] < 7 else -1)
        elif name == 'poly':
            twin['poly'] = part['poly'] ^ 2
        else:
            twin[name] = part[name] ^ 1 << rng.randrange(part['bits'])
        try:
            return sheets.check(s), '%s of %s' % (name, part.get('type', 'the line'))
        except sheets.SheetError:
            pass
    return None, 'nothing'


def control(chip, truth, mine, other, seed):
    """What has to fail: a changed learned sheet, the sheet of another protocol, and
    a judge of damaged frames. Only for sheets that passed the exam."""
    rng, row = random.Random(seed + '/control'), {}
    wrong, what = changed(mine, rng)
    for name, sheet in ('changed', wrong), ('other', other):
        if sheet:
            try:
                compiler.build(sheet)
                r = exam(chip, truth, sheet, seed)
                row[name] = 'caught' if r['result'] == 'wrong' else 'missed'
            except compiler.DoesNotFit:
                row[name] = 'does not fit'
    row['change'] = what
    row['check'] = any(f['type'] in sheets.CHECKS for f in truth['fields'])
    return row


NAMES = 'NRZ', 'NRZI', 'Manchester', 'Biphase', 'Miller', 'Two pulses', 'Random state machine', 'Random block code'


def family(name):
    """The line code as the page calls it."""
    short = {n.lower(): n for n in NAMES}
    short.update(pulse='Two pulses', machine='Random state machine')
    if name in short:
        return short[name]
    return NAMES[7]


tools = {}


def worker(simulator_paths):
    tools['paths'] = simulator_paths


def chip():
    if 'chip' not in tools:
        tools['chip'] = bench.Chip(tools['paths'][1])
    return tools['chip']


def one(key, index, sheet=None, other=None):
    """A row of the results. sheet: a learned one, for the control."""
    truth, _ = draw.draw(key, index)
    seed = '%s/%d/learn' % (key, index)
    row = dict(index=index, code=truth['code']['name'], chip_rate=truth['chip_rate'])
    try:
        if sheet:
            row.update(control(chip(), truth, sheet, other, seed))
        else:
            if 'wire' not in tools:
                tools['wire'] = record.Wire(tools['paths'][0])
            row.update(trial(tools['wire'], chip(), truth, seed))
            if row['result'] == 'learned':
                row['inverted'] = damaged(truth, row, random.Random(seed + '/inverted'))
                row['check'] = any(f['type'] in sheets.CHECKS for f in truth['fields'])
            row.pop('spoken', None)
    except Exception as e:                          # a crash is no pass
        row.update(result='wrong', why='crash: %s: %s' % (type(e).__name__, e))
        tools.pop('chip', None), tools.pop('wire', None)
    return row


def cost(sheet):
    """Which protocol to start first: the slow lines."""
    return sheet['chip_rate']


def count(rows):
    out = {}
    for r in rows:
        out.setdefault(family(r['code']), []).append(r['result'])
    return {n: {k: out[n].count(k) for k in ('learned', 'gave up', 'wrong', 'refused')} for n in NAMES if n in out}


def table(rows):
    lines = ['| Line code | Learned | Gave up | Wrong | Refused by the compiler | Of |', '|---|---|---|---|---|---|']
    by = count(rows)
    total = {k: sum(c[k] for c in by.values()) for k in ('learned', 'gave up', 'wrong', 'refused')}
    for name, c in list(by.items()) + [('**All**', total)]:
        lines.append('| %s | %s | %d |' % (name, ' | '.join(str(v) for v in c.values()), sum(c.values())))
    return '\n'.join(lines)


def main():
    a = argparse.ArgumentParser()
    a.add_argument('key')
    a.add_argument('first', type=int)
    a.add_argument('last', type=int)
    a.add_argument('--control', metavar='FILE', help='the --out of an earlier run')
    a.add_argument('--jobs', type=int, default=os.cpu_count())
    a.add_argument('--out')
    a.add_argument('--above', type=int, default=0, help='only chip rates above this, for a quick look')
    a.add_argument('--build', default=os.path.join(HERE, 'build'))
    o = a.parse_args()
    paths = simulators(o.build)
    rate = {i: draw.draw(o.key, i)[0]['chip_rate'] for i in range(o.first, o.last + 1)}
    order = sorted((i for i in rate if rate[i] >= o.above), key=rate.get)
    more = {}
    if o.control:
        with open(o.control) as f:
            sheet = {r['index']: r['sheet'] for r in json.load(f) if r['result'] == 'learned'}
        order = [i for i in order if i in sheet]
        ring = sorted(sheet)
        more = {i: (sheet[i], sheet[ring[ring.index(i) - 1]]) for i in order}
    with concurrent.futures.ProcessPoolExecutor(o.jobs, initializer=worker, initargs=(paths,)) as pool:
        jobs = [pool.submit(one, o.key, i, *more.get(i, ())) for i in order]
        rows = []
        for job in concurrent.futures.as_completed(jobs):
            r = job.result()
            rows.append(r)
            print(r['index'], r['code'], r['chip_rate'], {k: r[k] for k in ('result', 'why', 'speaks', 'listens', 'changed', 'other', 'inverted', 'frames') if k in r}, flush=True)
    rows.sort(key=lambda r: r['index'])
    if o.out:
        with open(o.out, 'w', newline='\n') as f:
            f.write('[\n' + ',\n'.join(json.dumps(r) for r in rows) + '\n]\n')
    if o.control:
        for name in 'changed', 'other':
            print(name, {k: sum(r.get(name) == k for r in rows) for k in ('caught', 'missed', 'does not fit')})
        return any(r.get(n) == 'missed' for r in rows for n in ('changed', 'other'))
    print(table(rows))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
