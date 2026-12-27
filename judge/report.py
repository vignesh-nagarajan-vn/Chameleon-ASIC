"""Writes the results in README.md and circuits.svg from the rows in results/.

    python3 judge/report.py            write both
    python3 judge/report.py --check    fail if one of them is stale

The rows come from the log of a full CI run: judge/run.py from-log LOG judge/results
"""
import argparse
import collections
import json
import math
import os
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
START, END = '<!-- results: written by report.py -->', '<!-- end of results -->'
INK, SOFT, FILL, PAPER = '#172d46', '#5b6b7c', '#7f9fc4', '#ffffff'


CHANGED = dict(Around_a_unit='Start, stop or parity bit', Constant='Constant field', Final_xor='Final XOR of the check',
               Head='Head of the frame', Length_offset='What the length counts', Line_code='Line code',
               Order_of_a_field='Bit order of a field', Order_of_the_check='Bit order of the check',
               Polynomial='Polynomial', Start_value='Start value of the check', Stuffing_length='Stuffing length',
               Whitening='Whitening')


def load(name, folder=os.path.join(HERE, 'results')):
    with open(os.path.join(folder, name + '.json'), encoding='utf-8') as f:
        return json.load(f)


def table(head, rows):
    return ['| %s |' % ' | '.join(head), '|%s' % ('---|' * len(head))] + [
        '| %s |' % ' | '.join(str(c) for c in row) for row in rows] + ['']


def count(rows):
    return collections.Counter(r['result'] for r in rows)


def same_verdict(rows, folder):
    """How often the first judge gave the same result, from the published rows."""
    first = {r['index']: r['result'] for r in load('results', os.path.join(ROOT, 'docs', folder))['rows']}
    other = [r['index'] for r in rows if first[r['index']] != r['result']]
    return len(rows) - len(other), other


def noise(rows):
    """Words of run.noise(), in three groups."""
    kinds = collections.Counter()
    where = collections.defaultdict(set)
    for r in rows:
        for text, n in r.get('noise', {}).items():
            kind = ('same' if text.startswith('as the circuit') else
                    'takes' if text.startswith('takes') else
                    'misses' if text.startswith('misses') else 'other')
            kinds[kind] += n
            where[kind].add(r['index'])
    return kinds, where


def text(data):
    run, protocols, pairs, faults, area = (data[k] for k in ('run', 'protocols', 'pairs', 'faults', 'area'))
    out = [START, '']
    link = '[run %s](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/%s)' % (run['run'], run['run'])
    out += ['From %s on `%s`, %d rounds of every protocol and pair.' % (link, run['commit'][:7], protocols['rounds']), '']
    rows = []
    for name, what, folder in ('protocols', protocols['rows'], 'random-protocols'), ('pairs', pairs['rows'], 'translator'):
        c, (same, other) = count(what), same_verdict(what, folder)
        ran = [r for r in what if r['result'] != 'refused']
        rows.append(('1,000 protocols, both directions' if name == 'protocols' else '500 pairs of the translator',
                     '**%d**' % c['pass'], c['fail'], c['refused'],
                     '%d of %d' % (same - c['refused'], len(ran)) + (' (not: %s)' % ', '.join(map(str, other)) if other else ''),
                     '{:,}'.format(sum(r['sent'] + r['heard'] for r in ran)),
                     sum('disagree' in r for r in ran)))
    out += table(('', 'Pass', 'Fail', 'No program', 'Same result as the first judge', 'Frames',
                  'Runs where the two judges read a frame differently'), rows)
    ran = [r for r in protocols['rows'] + pairs['rows'] if r['result'] != 'refused']
    out += ['{:.1f} billion clocks of the chip. The circuits refused {:,} damaged frames.'.format(
        sum(r['clocks'] for r in ran) / 1e9, sum(r['refused_frames'] for r in ran)), '']

    out += ['**A wrong detail in the circuit.** One detail of the sheet is changed, and the circuit is built from the wrong sheet. The chip still has the program for the right one. The judge has to notice.', '']
    kinds = collections.Counter(r['fault'] for r in faults['rows'] if 'fault' in r)
    found = collections.Counter(r['fault'] for r in faults['rows'] if 'fault' in r and r['result'] == 'pass')
    out += table(('Changed', 'Noticed'), [(CHANGED[k], '%d of %d' % (found[k], n)) for k, n in sorted(kinds.items())] +
                 [('**All**', '**%d of %d**' % (sum(found.values()), sum(kinds.values())))])
    out += ['In %d of the %d both directions fail, and in the others only one does.' % (
        sum(bool(r.get('both')) for r in faults['rows']), sum(found.values())), '']

    kinds, where = noise(ran)
    total = sum(kinds.values())
    out += ['**One inverted chip on the wire.** The last two frames of every round are one with a single inverted chip and a good one right behind it. They do not count for pass or fail, because the published test has no such frame.', '']
    out += table(('The chip', 'Rounds', 'Protocols and pairs'), [
        ('does what the circuit does', '{:,} of {:,}'.format(kinds['same'], total), len(where['same'])),
        ('accepts the frame that the circuit refuses', kinds['takes'], len(where['takes'])),
        ('misses the good frame behind', kinds['misses'], len(where['misses'])),
        ('reads something else', kinds['other'], len(where['other']))])

    chip, rows = area['chip'], area['rows']
    rx, tx, both = ([r['receiver'] for r in rows], [r['sender'] for r in rows], [r['receiver'] + r['sender'] for r in rows])
    out += ['**Area.** Yosys, the cells of the chip\'s process, no layout. The chip is counted the same way, with its SRAM macro (140,000 µm²).', '']
    out += table(('', 'Smallest', 'Half are below', 'Largest'), [
        (name, *('{:,.0f} µm²'.format(v) for v in (min(a), statistics.median(a), max(a))))
        for name, a in (('Receiver', rx), ('Sender', tx), ('Both', both))])
    out += ['The chip: {:,} µm². So **{:.0f} average circuits are as large as the chip**, and all 1,000 are {:.0f} times as large.'.format(
        chip['area'], chip['area'] / statistics.mean(both), sum(both) / chip['area']), '', END]
    return '\n'.join(out)


def picture(data):
    """Every circuit as a square, to the scale of the chip's square."""
    area = data['area']
    talks = {r['index'] for r in data['protocols']['rows'] if r['result'] == 'pass'}
    rows = sorted(area['rows'], key=lambda r: -(r['receiver'] + r['sender']))
    scale = 0.15                                        # pixels per micrometre
    side = math.sqrt(area['chip']['area']) * scale
    left, right, top, gap = 28 + side + 36, 960 - 28, 92, 3
    out, x, y, high = [], left, top, 0
    for r in rows:
        s = math.sqrt(r['receiver'] + r['sender']) * scale
        if x + s > right:
            x, y, high = left, y + high + gap, 0
        high = max(high, s)
        look = 'fill="%s"' % FILL if r['index'] in talks else 'fill="%s" stroke="%s" stroke-width="1"' % (PAPER, SOFT)
        d = 0 if r['index'] in talks else .5
        out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" %s/>' % (x + d, y + d, s - 2 * d, s - 2 * d, look))
        x += s + gap
    bottom = y + high + 28
    none = len(rows) - len(talks)
    head = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 %.0f" font-family="Arial, sans-serif" fill="%s">' % (bottom, INK),
            '<title>One chip next to 1,000 circuits that each speak one protocol, to scale</title>',
            '<rect width="960" height="%.0f" fill="%s"/>' % (bottom, PAPER),
            '<text x="28" y="36" font-size="20" font-weight="bold">One frozen chip, and a circuit for each protocol</text>',
            '<text x="28" y="60" font-size="14" fill="%s">Every square has the area of its cells. %s circuits speak with the chip%s</text>' % (
                SOFT, '{:,}'.format(len(talks)), '. The %d hollow ones are for protocols too fast for it' % none if none else ''),
            '<rect x="28" y="%d" width="%.1f" height="%.1f" fill="%s"/>' % (top, side, side, INK),
            '<text x="28" y="%.0f" font-size="14" font-weight="bold">Chameleon</text>' % (top + side + 20),
            '<text x="28" y="%.0f" font-size="13" fill="%s">with its memory</text>' % (top + side + 38, SOFT)]
    return '\n'.join(head + out + ['</svg>', ''])


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--check', action='store_true')
    o = a.parse_args()
    data = {k: load(k) for k in ('run', 'protocols', 'pairs', 'faults', 'area')}
    page = os.path.join(HERE, 'README.md')
    with open(page, encoding='utf-8') as f:
        old = f.read()
    new = old[:old.index(START)] + text(data) + old[old.index(END) + len(END):]
    stale = []
    for path, want in (page, new), (os.path.join(HERE, 'circuits.svg'), picture(data)):
        have = open(path, encoding='utf-8').read() if os.path.exists(path) else None
        if have != want:
            stale.append(os.path.basename(path))
            if not o.check:
                with open(path, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(want)
    if o.check and stale:
        print('stale: %s. Run python3 judge/report.py' % ', '.join(stale))
    return bool(o.check and stale)


if __name__ == '__main__':
    raise SystemExit(main())
