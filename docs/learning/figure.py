"""The figure of docs/learning: one protocol heard, understood and answered.

    python3 docs/learning/figure.py --run KEY INDEX    # on the chip (Verilator), saves example.json
    python3 docs/learning/figure.py                    # from it: figure.svg, and the example in README.md
    python3 docs/learning/figure.py --check            # fail if one of them is stale
"""
import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
from chameleon.learn import bench, hear, learner, record, traffic  # noqa: E402
from chameleon.protogen import draw, sheet as sheets, wire  # noqa: E402

SAVED, FIGURE = os.path.join(HERE, 'example.json'), os.path.join(HERE, 'figure.svg')
PAGE = os.path.join(HERE, 'README.md')
START, END = '<!-- example: written by figure.py -->', '<!-- end of the example -->'
INK, SOFT = '#172d46', '#46596d'
KINDS = dict(head=('#eef1f4', SOFT), const=('#eef1f4', SOFT), length=('#fdf1df', '#8a5300'), user=('#f3ecfa', '#6b3fa0'),
             payload=('#edf4fb', '#255aa1'), check=('#e3f6f1', '#007666'))


def run(key, index):
    truth, _ = draw.draw(key, index)
    seed, paths = '%s/%d/learn' % (key, index), bench.simulators()
    takes = record.record(record.Wire(paths[0]), traffic.traffic(truth, seed)[1])
    heard, mine = hear.ways(takes)[0], learner.learn(takes)
    row = bench.exam(bench.bench.Chip(paths[1]), truth, mine, seed)
    assert row['result'] == 'learned', row
    first = min(heard.frames, key=len)
    new = min(row['spoken'], key=len)
    first, new = (f + str(heard.idle) * 40 for f in (first, new))
    save = dict(key=key, index=index, stamps=[s - takes[0][2][0] for s in takes[0][2][:12]], edges=sum(len(t[2]) for t in takes),
                frames=len(heard.frames), chip=heard.chip, idle=heard.idle, heard=first, said=new, mine=mine, truth=truth,
                values=traffic.reading(mine, first), new=traffic.reading(mine, new), read=traffic.reading(truth, new),
                others=[traffic.reading(truth, f) for f in row['spoken']])
    with open(SAVED, 'w', newline='\n') as f:
        json.dump(save, f)
        f.write('\n')


def places(sheet, chips, payload):
    """[(kind, first chip, end)] of the parts of a frame. Without stuffing."""
    at, state, out = len(sheet['head']), 0, [('head', 0, len(sheet['head']))]
    code, wrap = sheet['code'], sheet['wrap']
    if code.get('level'):
        state = int(sheet['head'][-1])
    over = len(wrap['before'] + wrap['after']) + (wrap['parity'] is not None) if wrap else 0
    for f in sheet['fields']:
        for _ in range(len(payload) if f['type'] == 'payload' else 1):
            begin, bits = at, 0
            while bits < f['bits'] + over:
                word, state = next((w, s) for w, s in code['table'][state] if chips.startswith(w, at))
                at, bits = at + len(word), bits + code['bits']
            out.append(('check' if f['type'] in sheets.CHECKS else f['type'], begin, at))
    return out


def text(x, y, words, size=13, color=INK, weight='normal', anchor='start', family=''):
    return '<text x="%.1f" y="%.1f" font-size="%s" fill="%s" font-weight="%s" text-anchor="%s"%s>%s</text>' % (
        x, y, size, color, weight, anchor, family and ' font-family="%s"' % family, html.escape(words))


def draw_it():
    with open(SAVED) as f:
        d = json.load(f)
    mine, left, width = d['mine'], 30, 900
    rows = [('heard', d['heard'], d['values'], None), ('understood', d['heard'], d['values'], 1), ('answered', d['said'], d['new'], 1)]
    ends = [places(mine, c, v[1])[-1][2] for _, c, v, _ in rows]
    step = (width - 2 * left) / (max(ends) + 6)
    out, y = [], 78
    crc = next(f for f in mine['fields'] if f['type'] in sheets.CHECKS)
    title = 'Protocol %d, on one wire of the simulated chip' % d['index']
    say = dict(heard=('Heard', 'The chip stores only the times of the edges, here in clocks: %s ...' % ' '.join(map(str, d['stamps'][:9]))),
               understood=('Understood', 'From %d such frames the learner writes a data sheet: %s, a %d-bit %s' % (
                   d['frames'], bench.family(mine['code']['name']).lower().replace('nrz', 'NRZ'), crc['bits'], crc['type'].upper())),
               answered=('Answered', 'The chip sends a new message in the same protocol'))
    hexa = lambda v, f: '%0*X' % ((f['bits'] + 3) // 4, v)
    for name, chips, values, bands in rows:
        head, line = say[name]
        out += [text(left, y, head, 16, weight='bold'), text(left + 104, y, line, 13, SOFT)]
        top, high, low = y + 14, y + 40, y + 66
        parts = places(mine, chips, values[1])
        if bands:
            users, units = list(values[0]), list(values[1])
            fields = [None] + [f for f in mine['fields'] for _ in range(len(values[1]) if f['type'] == 'payload' else 1)]
            bits = 0
            for (kind, a, b), f in zip(parts, fields):
                fill, ink = KINDS[kind]
                xa, xb = left + a * step, left + b * step
                label = dict(head='head', const='const', length='length', check=crc['type'].upper()).get(kind)
                if kind == 'payload':
                    label = hexa(units.pop(0), f)
                elif kind == 'user':
                    label = hexa(users.pop(0), f)
                out.append('<rect x="%.1f" y="%d" width="%.1f" height="78" fill="%s"/>' % (xa, top, xb - xa - 2, fill))
                out.append('<rect x="%.1f" y="%d" width="%.1f" height="3" fill="%s"/>' % (xa, top, xb - xa - 2, ink))
                if len(label) * 7.6 < xb - xa:
                    out.append(text((xa + xb) / 2 - 1, top + 18, label, 12, ink, 'bold', 'middle'))
            high, low = y + 52, y + 80
        level = lambda c: high if c == '1' else low
        path, now = 'M%.1f %d' % (left - 12, level(str(d['idle']))), str(d['idle'])
        for i, c in enumerate(chips[:parts[-1][2]] + str(d['idle'])):
            if c != now:
                path += 'H%.1fV%d' % (left + i * step, level(c))
                now = c
        out.append('<path d="%sH%d" fill="none" stroke="%s" stroke-width="1.6"/>' % (path, width - 12, INK))
        y = low + 44
    names = [('payload', 'payload'), ('length', 'length'), ('user', 'value of the host'), ('check', 'check'), ('const', 'always the same')]
    used = {k for k, _, _ in places(mine, d['said'], d['new'][1])}
    x = left
    for kind, word in names:
        if kind in used or kind == 'const':
            out.append('<rect x="%.1f" y="%d" width="12" height="12" fill="%s" stroke="%s"/>' % (x, y - 26, *KINDS[kind]))
            out.append(text(x + 18, y - 16, word, 12, SOFT))
            x += 34 + 7 * len(word)
    read = ' '.join('%X' % v for v in d['read'][0] + d['read'][1])
    out.append(text(left, y + 8, "The inventor's receiver accepts it and reads %s, which was never on the wire before." % read, 14, '#007666', 'bold'))
    y += 28
    begin = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" font-family="Arial, sans-serif">' % (width, y),
             '<title>%s: heard, understood, answered</title>' % html.escape(title),
             '<rect width="%d" height="%d" fill="white"/>' % (width, y),
             text(left, 36, 'Heard, understood, answered', 22, weight='bold'),
             text(left + 330, 36, title, 13, SOFT)]
    return '\n'.join(begin + out + ['</svg>']) + '\n'


def example():
    with open(SAVED) as f:
        d = json.load(f)
    values = lambda v: '`%s`' % ' '.join('%X' % x for x in v[0] + v[1])
    gaps = [b - a for a, b in zip(d['stamps'], d['stamps'][1:])]
    return '\n'.join([
        '**What the chip heard.** %s edges in %d frames. The first times, in clocks of 16.7 ns: `%s ...`. The pauses between '
        'them are `%s ...`. The learner finds that all of them are multiples of about %.1f clocks.' % (
            format(d['edges'], ',d'), d['frames'], ' '.join(map(str, d['stamps'])), ' '.join(map(str, gaps)), d['chip']), '',
        '**The data sheet that the learner wrote:**', '', '```text', sheets.text(d['mine']).rstrip(), '```', '',
        '**The data sheet of the inventor,** which only the judge has:', '', '```text', sheets.text(d['truth']).rstrip(), '```', '',
        '**The new message.** The host picked %s, in the terms of the learned sheet. The chip sent it. The inventor\'s receiver '
        'accepts it and reads %s, in the terms of its own sheet. No recorded frame had this payload.' % (
            values(d['new']), values(d['read']))])


def put(path, new, check):
    with open(path, encoding='utf-8') as f:
        old = f.read()
    if check and old != new:
        sys.exit(path + ' is stale: run figure.py')
    if old != new:
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(new)


def main(args):
    if args[:1] == ['--run']:
        run(args[1], int(args[2]))
        open(FIGURE, 'a').close()
    put(FIGURE, draw_it(), args == ['--check'])
    with open(PAGE, encoding='utf-8') as f:
        text = f.read()
    before, rest = text.split(START)
    put(PAGE, before + START + '\n\n' + example() + '\n\n' + END + rest.split(END)[1], args == ['--check'])


if __name__ == '__main__':
    main(sys.argv[1:])
