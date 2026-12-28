"""One protocol from start to end, in a simulation of the chip.

    python3 -m chameleon.learn KEY INDEX        # from tools/, with Verilator
"""
import argparse

from ..protogen import draw, sheet as sheets, wire
from . import bench, hear, record, traffic


def show(text, width=96):
    return '\n'.join('    ' + text[i:i + width] for i in range(0, len(text), width))


def main():
    a = argparse.ArgumentParser()
    a.add_argument('key')
    a.add_argument('index', type=int)
    o = a.parse_args()
    truth, _ = draw.draw(o.key, o.index)
    seed = '%s/%d/learn' % (o.key, o.index)
    paths = bench.simulators()
    print('The number "%s" invented protocol %d. The chip listens to %d of its frames, in simulation.' % (
        o.key, o.index, traffic.HEARD), flush=True)
    recorder = record.Wire(paths[0])
    takes = record.record(recorder, traffic.traffic(truth, seed)[1])
    recorder.close()
    print('%d edges recorded. The first of them, in clocks of 60 MHz: %s' % (
        sum(len(t[2]) for t in takes), ' '.join(str(s - takes[0][2][0]) for s in takes[0][2][:16])))
    try:
        heard = hear.ways(takes)[0]
        print('One chip lasts %.2f clocks. The first frame of %d:' % (heard.chip, len(heard.frames)))
        print(show(heard.frames[0]))
        mine = bench.learner.learn(takes)
    except bench.GaveUp as e:
        print('\nThe learner gives up. ' + str(e))
        print('\n' + sheets.text(truth, "The inventor's data sheet, which the learner never saw"))
        return 1
    print('\n' + sheets.text(mine, 'The data sheet that the learner wrote'))
    print('\n' + sheets.text(truth, "The inventor's data sheet, which the learner never saw"))
    row = bench.exam(bench.bench.Chip(paths[1]), truth, mine, seed)
    if row['result'] == 'refused':
        print('\nThe compiler refuses both sheets. ' + row['why'])
        return 1
    if 'spoken' in row:
        print('\nThe chip runs the learned sheet and sends four new messages. The first one on the wire:')
        print(show(row['spoken'][0] if row['spoken'] else 'nothing'))
        for f in row['spoken']:
            got = traffic.reading(truth, f)
            print("The inventor's receiver %s" % (
                'refuses it' if got is None else 'accepts it and reads %s' % ' '.join('%X' % v for v in got[0] + got[1])))
        print('Then the inventor sends %d fresh frames, %d of them damaged. The inventor\'s receiver refuses %d. The chip %s' % (
            traffic.FRESH, row['damaged'], row['refuses'], 'does the same.' if 'listens' not in row else 'does not: ' + row['listens']))
    print('\nResult: ' + '. '.join([row['result']] + [row[k] for k in ('why', 'speaks') if k in row]))
    return row['result'] != 'learned'


if __name__ == '__main__':
    raise SystemExit(main())
