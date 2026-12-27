"""A circuit for each of ten protocols that exist, and sigrok as a third reader.

    python3 judge/known.py            # NEC, SIRC, RC-5, DALI, DSI, LIN, DMX512, S.Bus, CEC, Qi
    python3 judge/known.py --faults   # the circuits from wrong sheets: each has to be noticed

The sheets are those of tools/chameleon/protogen/known.py. The circuits come from the
same generator as those of the random protocols, unchanged. The chip runs the compiled
program at the protocol's real rate, and sigrok reads both wires.
"""
import argparse
import concurrent.futures
import os
import random

import run as judge
from chameleon.protogen import compiler, known, wire


def order(sheet):
    """Takes values in the order of the wire apart: (host values, payload)."""
    users = [f['type'] == 'user' for f in sheet['fields'] if f['type'] in ('user', 'payload')]

    def apart(words):
        user, payload, at = [], [], 0
        n = len(words) - sum(users)
        for u in users:
            (user if u else payload).extend(words[at:at + (1 if u else n)])
            at += 1 if u else n
        return user + payload
    return apart


def on_wire(sheet, user, payload):
    user, out = iter(user), []
    for f in sheet['fields']:
        if f['type'] == 'user':
            out.append(next(user))
        elif f['type'] == 'payload':
            out += payload
    return out


def frame(sheet, values, rng, damage=None, pause=0):
    t = judge.frame_for(sheet, rng, damage, pause)
    if damage:                          # the place was drawn for other values: draw it again
        t['glitch' if damage == 'chip' else 'flip'] = -1
    t['user'], t['payload'] = values(rng)
    t['words'] = on_wire(sheet, t['user'], t['payload'])
    if damage == 'bit':
        t['flip'] = rng.randrange(len(t['payload']) * judge.sheets.payload(sheet)['bits'])
    if damage == 'chip':
        t['glitch'] = rng.randrange(len(sheet['head']), len(wire.send(sheet, t['user'], t['payload'])))
    return t


def one(bench, place, name, seed, rounds):
    """What was wrong, in words."""
    sheet, values, _, _ = known.ALL[name]()
    build, wrong, apart = compiler.build(sheet), [], order(sheet)
    chip = judge.CLOCK / sheet['chip_rate']
    for r in range(rounds):
        rng = random.Random('%s/%s/%d' % (seed, name, r))
        frames = [values(rng) for _ in range(4)]
        damage = [None] * 4 if r == 0 else [None, None, 'bit', None, 'chip', None]
        sent = [frame(sheet, values, rng, d, judge.PAUSE if k % 2 else 0) for k, d in enumerate(damage)]
        length = sum(len(wire.send(sheet, *f)) + sheet['gap'] + 40 for f in frames + [
            (t['user'], t['payload']) for t in sent])
        bench.p.stdin.write('W\n')
        got = bench.job(build, place, place, sheet, sheet, rng, [on_wire(sheet, *f) for f in frames], sent,
                        round(length * chip) * 2 + 1000000, 20000 + round(60 * chip))
        for side in 'HL':
            for f in got[side]:
                f['values'] = apart(f['values'])
        got['R'] = [apart(v) for v in got['R']]
        disagree = []
        good = judge.judge_input(sheet, sent, got, {}, disagree)
        wrong += disagree
        heard = [f['values'] if f['ok'] else f for f in got['H']]
        if heard != [u + p for u, p in frames]:
            wrong.append('the circuit reads %s from the chip, not %s' % (heard, frames))
        if r == 0 and good != [t['user'] + t['payload'] for t in sent]:
            wrong.append('the circuit does not read the frames of the other circuit')
        first = len(good) if r == 0 else sum(f['ok'] for f in got['L'][:judge.NOISY])
        if got['R'][:first] != good[:first]:
            wrong.append('the chip reports %s, the circuit reads %s' % (got['R'], good))
        if r == 0:                      # only good frames: sigrok reads the wires out of and into the chip
            for wave, said in (got['O'], frames), (got['I'], [(t['user'], t['payload']) for t in sent]):
                try:
                    other = known.judge(name, known.sampled([(0, sheet['idle'])] + wave, sheet['chip_rate']), said)
                except (IndexError, ValueError):    # a decoder that finds no frame at all
                    other = 'sigrok cannot read the wire'
                if other:
                    wrong.append(other)
    return wrong


def main():
    a = argparse.ArgumentParser()
    a.add_argument('names', nargs='*', default=list(known.ALL))
    a.add_argument('--rounds', type=int, default=4)
    a.add_argument('--faults', action='store_true')
    o = a.parse_args()
    folder = os.path.join(judge.BUILD, 'circuits-known' + '-faults' * o.faults)
    named = [(n, dict(known.ALL[n]()[0])) for n in o.names]
    for _, s in named:                  # the rate is only a comment in the circuit
        s['chip_rate'] = round(s['chip_rate'])
    kinds = judge.generate(named, folder, 'known' if o.faults else None)
    exe = judge.build_group(folder, o.names, 'known' + '-faults' * o.faults, judge.build_chip())
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        found = list(pool.map(lambda k: one(judge.Bench(exe), k, o.names[k], 'known', o.rounds), range(len(o.names))))
    bad = 0
    for name, wrong in zip(o.names, found):
        if o.faults:
            bad += not wrong
            print('%-12s %-20s %s' % (name, kinds[name], 'noticed' if wrong else 'NOT NOTICED'))
        else:
            bad += bool(wrong)
            print('%-12s %s' % (name, '; '.join(wrong)[:600] or 'pass'))
    return bool(bad)


if __name__ == '__main__':
    raise SystemExit(main())
