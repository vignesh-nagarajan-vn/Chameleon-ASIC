"""The speed limit of a program, read from its code.

    python -m chameleon.speed i2c_transfer            one program, in words
    python -m chameleon.speed --write                 all of them: predictions.json and table.md
    python -m chameleon.speed --check                 fails if those two files are stale

Run it in tools/. The rules of each bus are in chameleon/speed/rules/."""

import argparse
import json
import sys

from .check import HERE, Sheet
from .limits import CLOCK_NS, Event, Setting, paths

RULES = HERE / 'rules'
PREDICTIONS, TABLE = HERE / 'predictions.json', HERE / 'table.md'


def programs():
    return sorted(p.stem for p in RULES.glob('*.toml'))


def rate(sheet, div):
    """The shortest time between two clock edges (or changes of a line without a clock), in Hz."""
    clock = sheet.data['clock']
    start, end = Event(clock['from']), Event(clock['to'])
    ways, _ = paths(sheet.graph, start, end, horizon=20000, shortest=True)
    s = Setting(div, 0, sheet.slow, pads=sheet.pads)
    return round(1e9 / min(float(s.time(start, end, k, False) * CLOCK_NS) for k in ways))


def predict(name):
    path = RULES / (name + '.toml')
    first = Sheet(path)
    out = {'program': first.data['program'], 'document': first.data['document'], 'nominal': first.nominal, 'bus': {}}
    for klass in first.classes:
        sheet = Sheet(path, klass).explore()
        res = sheet.limits()
        res['states'] = len(sheet.graph.nodes)
        if res['fastest']:
            res['rate'] = rate(sheet, res['fastest'])
        out['bus'][klass] = res
    if 'bench' in first.data:
        b = first.data['bench']
        out['bench'] = {'entry': b['entry'], 'step': b['step']}
        for mode, pads in ('rtl', 0), ('derated', 1):
            sheet = Sheet(path, 'bench', pads=pads).explore()
            res = sheet.limits()
            floor, step = max(b.get('floor', 0), res['fastest']), b['step']
            up = -(-floor // step) * step
            out['bench'][mode] = {'fastest': up, 'slowest': res['slowest'] and res['slowest'] // step * step,
                                  'rate': rate(sheet, up), 'first': [s['rule'] for s in res['first']],
                                  'last': [s['rule'] for s in res['last']]}
    return out


def number(hz):
    return f'{hz / 1e6:.3g} MHz' if hz >= 1e6 else f'{hz / 1e3:.3g} kHz'


def div(d):
    return f'{d / 256:.6g}'


def cause(story):
    return (f"{story['rule']}: {story['ns']:.0f} ns, limit {story['limit']:.0f}. "
            f"Line {story['end']}, `{story['line']}`")


def describe(name, p):
    yield f"{name}: programs/{p['program']}"
    yield f"  {p['document']}"
    for klass, r in p['bus'].items():
        yield f"  {klass or 'limits'}:"
        for s in r.get('nominal', []):
            yield f"    broken at its own setting, DIV {div(p['nominal'])}: {cause(s)}"
        if r['fastest'] is None:
            yield '    no setting obeys every rule'
            continue
        yield f"    fastest: DIV {div(r['fastest'])}, {number(r['rate'])}"
        for s in r['first']:
            yield f"      then breaks: {cause(s)}"
        if r['slowest']:
            yield f"    slowest: DIV {div(r['slowest'])}"
            for s in r['last']:
                yield f"      then breaks: {cause(s)}"
        if r['assumes']:
            yield f"    assumes no wait for: {', '.join(r['assumes'])}"


def table(data):
    yield '| Program | Bus | Fastest `DIV` | Clock or bit rate | What breaks first | Line of the program |'
    yield '|---|---|---|---|---|---|'
    for name, p in data.items():
        for klass, r in p['bus'].items():
            if r['fastest'] is None:
                s = r['nominal'][0]
                yield (f"| `{name}` | {klass} | none | | {s['rule']}: {s['ns']:.0f} ns, limit {s['limit']:.0f} "
                       f"| {s['end']}: `{s['line']}` |")
                continue
            s = r['first'][0] if r['first'] else None
            what = f"{s['rule']}: {s['ns']:.0f} ns, limit {s['limit']:.0f}" if s else 'nothing: `DIV` cannot be less than 1'
            line = f"{s['end']}: `{s['line']}`" if s else ''
            yield f"| `{name}` | {klass} | {div(r['fastest'])} | {number(r['rate'])} | {what} | {line} |"


def main(argv=None):
    a = argparse.ArgumentParser(prog='python -m chameleon.speed', description=__doc__.split('\n\n')[0])
    a.add_argument('program', nargs='*', help='a name from chameleon/speed/rules')
    a.add_argument('--write', action='store_true')
    a.add_argument('--check', action='store_true')
    a = a.parse_args(argv)
    data = {name: predict(name) for name in a.program or programs()}
    if not (a.write or a.check):
        for name, p in data.items():
            print('\n'.join(describe(name, p)))
        return 0
    files = {PREDICTIONS: json.dumps(data, indent=1) + '\n', TABLE: '\n'.join(table(data)) + '\n'}
    if a.write:
        for path, text in files.items():
            path.write_text(text, encoding='utf-8')
        return 0
    stale = [path.name for path, text in files.items() if not path.exists() or path.read_text(encoding='utf-8') != text]
    print('stale: ' + ', '.join(stale) if stale else 'up to date')
    return bool(stale)


if __name__ == '__main__':
    sys.exit(main())
