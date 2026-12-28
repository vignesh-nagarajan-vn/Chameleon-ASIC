"""A real remote control, heard and learned.

    python3 -m chameleon.learn.remote [NAME] [--out FILE]      # from tools/, 5 minutes

The sigrok project has recordings that people made of their own devices with a logic
analyzer. This one is a remote control for a satellite receiver: somebody pressed power
and the ten digits. Its edges go to the simulated chip at their real times. The learner gets
what the chip wrote down. Then the chip runs the learned sheet: it reads the same recording as
messages, and it sends four messages that are not in the recording. sigrok reads both.

Pauses are cut to 20 ms. Nothing else is changed. The recording is in the public domain and
is fetched by test/recordings/capture.py.
"""
import argparse
import json
import os
import random
import sys

from .. import oracle
from ..protogen import compiler, sheet as sheets
from . import GaveUp, bench, hear, learner, record, traffic

sys.path.append(os.path.join(bench.bench.ROOT, 'test', 'recordings'))
NAMES = dict(kathrein='ir/rc-6/kathrein/kathrein_rc674_numbers.sr',
             philips='ir/rc-6/philips/philips_rc2143604_numbers.sr',
             philips2='ir/rc-6/philips/philips_unknown_numbers.sr')


def sigrok(line):
    """What the decoder for RC-6 reads: the texts of each message."""
    import capture
    out = []
    for _, _, (row, t) in oracle.decode('ir_rc6', capture.samples([line], 5e5, 20000), 5e5, {'ir': 0},
                                        {'polarity': 'active-low'}, annotations=True):
        if row == 3:
            out.append([])
        if row >= 3 and out:
            out[-1].append(t[0])
    return [' '.join(m) for m in out]


def trial(name):
    import capture
    (line,), _ = capture.shorten([capture.Recording(NAMES[name]).line('IR')], 20000)
    edges = [(0, line.first)] + [(round(t * 60), line.first ^ ~n & 1) for n, t in enumerate(line.edges)]
    row = dict(name=name, edges=len(edges) - 1)
    paths = bench.simulators()
    takes = record.record(record.Wire(paths[0]), edges)
    try:
        heard = hear.ways(takes)[0]
        mine = learner.learn(takes)
    except GaveUp as e:
        row.update(result='gave up', why=str(e))
        return row
    row.update(frames=len(heard.frames), different=len(set(heard.frames)), sheet=mine)
    build = compiler.build(mine)
    new = traffic.news(mine, heard.frames, random.Random(name))
    received, wave, _ = bench.bench.Chip(paths[1]).job(
        build, edges, [sheets.host_words(mine, *f) for f in new], 2 * edges[-1][0] + 400000,
        20000 + round(40 * hear.CLOCK / mine['chip_rate']))
    spoken = capture.Line(wave[0][1], [c / 60 for c, _ in wave[1:]], wave[-1][0] / 60 + 20000)
    row.update(new=new, received=received, recorded=sigrok(line), said=sigrok(spoken))
    return row


def main():
    a = argparse.ArgumentParser()
    a.add_argument('name', nargs='?', default='kathrein', choices=list(NAMES))
    a.add_argument('--out')
    o = a.parse_args()
    row = trial(o.name)
    if o.out:
        with open(o.out, 'w', newline='\n') as f:
            f.write('[\n%s\n]\n' % json.dumps(row))
    if 'sheet' not in row:
        print('The learner gives up. ' + row['why'])
        return
    print('%(edges)d edges, %(frames)d frames, %(different)d different' % row)
    print(sheets.text(row['sheet'], 'The data sheet that the learner wrote'))
    print('\nThe recording, as sigrok reads it, and as the chip reads it with the learned sheet:')
    for a_, b in zip(row['recorded'], row['received']):
        print('  %-60s %s' % (a_, ' '.join('%X' % w for w in b)))
    print('\nWhat the chip was told to send, and what sigrok reads on the wire:')
    for a_, b in zip(row['new'], row['said'] + ['nothing'] * 4):
        print('  %-30s %s' % (a_, b))


if __name__ == '__main__':
    main()
