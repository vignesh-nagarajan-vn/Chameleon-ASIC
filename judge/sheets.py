"""The data sheets for the generator, as S-expressions, one on a line.

    python3 judge/sheets.py KEY [FIRST LAST]     sheets drawn by tools/chameleon/protogen/draw.py
    python3 judge/sheets.py --json FILE          sheets from a JSON file (one, or a list)

KEY may be the word 'beacon': the randomness of docs/random-protocols/beacon.json.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
from chameleon.protogen import draw  # noqa: E402


def key_of(word):
    if word == 'beacon':
        with open(os.path.join(HERE, '..', 'docs', 'random-protocols', 'beacon.json')) as f:
            return json.load(f)['randomness']
    return word


def atom(x):
    return '"%s"' % x if isinstance(x, str) else str(x).lower() if isinstance(x, bool) else str(x)


def record(**items):
    return '(' + ' '.join('(%s %s)' % kv for kv in items.items()) + ')'


def option(x):
    return '()' if x is None else '(%s)' % x


def field(f):
    kind = f['type']
    if kind == 'const':
        k = '(Const (value %d))' % f['value']
    elif kind == 'user':
        k = 'User'
    elif kind == 'length':
        k = '(Length (add %d))' % f['add']
    elif kind == 'payload':
        k = '(Payload (max %d) (fixed %s))' % (f['max'], atom(f['fixed']))
    else:
        s = '(Crc (poly %d))' % f['poly'] if kind == 'crc' else kind.capitalize()
        k = '(Check (sum %s) (init %d) (xorout %d) (start %d))' % (
            s, f['init'], f['xorout'], f['start'])
    return record(bits=f['bits'], order=f['order'].capitalize(), kind=k)


def sexp(s, name):
    code = s['code']
    table = '(%s)' % ' '.join('(%s)' % ' '.join('("%s" %d)' % (c, n) for c, n in row)
                              for row in code['table'])
    stuff, wrap, whiten = s['stuff'], s['wrap'], s['whiten']
    return record(
        name=name, chip_rate=s['chip_rate'], idle=s['idle'], gap=s['gap'], head=atom(s['head']),
        mark=s['mark'], max_run=s.get('max_run', 10),
        code=record(name=atom(code['name']), bits=code['bits'], level=atom(code.get('level', False)),
                    table=table),
        stuff=option(stuff and record(n=stuff['n'], kind=stuff['kind'].capitalize())),
        wrap=option(wrap and record(before=atom(wrap['before']), after=atom(wrap['after']),
                                    parity=option(wrap['parity'] and wrap['parity'].capitalize()))),
        whiten=option(whiten and record(**whiten)),
        fields='(%s)' % ' '.join(field(f) for f in s['fields']))


def main(args):
    if args[0] == '--json':
        with open(args[1]) as f:
            sheets = json.load(f)
        for i, s in enumerate(sheets if isinstance(sheets, list) else [sheets]):
            print(sexp(s, 'json%d' % (i + 1)))
        return
    first, last = map(int, args[1:3]) if len(args) > 1 else (1, 1000)
    for i in range(first, last + 1):
        print(sexp(draw.draw(key_of(args[0]), i)[0], 'p%d' % i))


if __name__ == '__main__':
    main(sys.argv[1:])
