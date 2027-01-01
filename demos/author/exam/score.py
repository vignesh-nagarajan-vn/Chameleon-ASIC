"""The numbers of the author exam. What they mean is fixed in list.md, before any run.

    python3 score.py FOLDER            reads FOLDER/NAME.json, prints each bug and the sums
    python3 score.py FOLDER --write    also results.json
    python3 score.py --test            a small example with known answers, without any driver

One JSON for each bug, as the tool left it:

    {"name": "NAME",
     "stack": [["drivers/x/x.c", 12], ...],         innermost first
     "chain": [["drivers/x/x.c", 12, "text"], ...], from the byte backwards
     "unknown": null or "why the chain ends here"}

A bug without a file is "not run", and counts against all numbers. The drivers come from
$B/src, where fetch.py puts them. The comparison of a line with a fix is score() of
../../real-bugs/score.py, unchanged.
"""

import difflib
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from first import score as first  # noqa: E402
from fetch import bugs, own  # noqa: E402

B = pathlib.Path(os.environ.get('B', HERE / 'build'))
STEPS = 8                               # more steps of a chain are not looked at
HIT, STRICT = ('Line', 'Function', 'Definition'), ('Line', 'Definition')


def texts(bug, side):
    """{path: text} of the driver's own files."""
    root = B / 'src' / bug['name'] / side
    return {path: (root / path).read_text() for f in sorted(root.rglob('*.[ch]'))
            if own(path := str(f.relative_to(root)), bug)}


def fix(old, new):
    """What the fix changed, in the lines of the files before it."""
    return first.read_diff(''.join('\n'.join(difflib.unified_diff(
        old.get(path, '').split('\n'), new.get(path, '').split('\n'), 'a/' + path, 'b/' + path, lineterm='', n=3)) + '\n'
        for path in sorted(old.keys() | new.keys()) if old.get(path) != new.get(path)))


def own_file(named, old):
    """The driver's file that a step names, by its path or by the end of it. None: not the driver's."""
    fits = [path for path in old if path == named or path.endswith('/' + named) or named.endswith('/' + path)]
    return fits[0] if len(fits) == 1 else None


def one(answer, old, changes):
    """All numbers of one bug."""
    places = {}

    def result(named, line):
        path = own_file(named, old)
        if path is None or not 1 <= line <= old[path].count('\n') + 1:
            return None
        if path not in places:
            places[path] = first.Source(old[path])
        return path, line, first.score(path, line, old, changes)

    def function(path, line):
        found = places[path].function(line)
        return (path, *(found or ('the file', 0)))
    stack = [r for r in (result(file, line) for file, line, *_ in answer['stack']) if r]
    steps = answer['chain'][:STEPS]
    chain = [result(file, line) for file, line, *_ in steps]
    inside = [r for r in chain if r]
    on_stack, in_function = {r[:2] for r in stack}, {function(*r[:2]) for r in stack}
    beside = [r for r in inside if r[:2] not in on_stack]
    apart = [r for r in inside if function(*r[:2]) not in in_function]

    def any_of(rows, kinds):
        return any(r[2] in kinds for r in rows)
    return dict(
        sender=stack[0][2] if stack else 'Elsewhere',
        stack=[r[2] for r in stack],
        chain=[r[2] if r else 'not the driver' for r in chain],
        numbers=dict(
            sender=any_of(stack[:1], HIT), stack=any_of(stack, HIT), chain=any_of(inside, HIT),
            sender_strict=any_of(stack[:1], STRICT), stack_strict=any_of(stack, STRICT), chain_strict=any_of(inside, STRICT),
            beside=any_of(beside, HIT), beside_strict=any_of(beside, STRICT), apart=any_of(apart, HIT),
            unknown=bool(answer['unknown'])),
        sizes=dict(
            steps=len(steps), cut=max(0, len(answer['chain']) - STEPS),
            lines=len({(s[0], s[1]) for s in steps}), functions=len({function(*r[:2]) for r in inside}),
            stack=len({r[:2] for r in stack}), stack_functions=len(in_function)),
        unknown=answer['unknown'])


TEXT = [
    ('sender', 'SENDER: the line that sent the byte is in the fix'),
    ('stack', 'STACK: some line of the call stack is in the fix'),
    ('chain', 'CHAIN: some step of the chain is in the fix'),
    ('sender_strict', 'SENDER, only Line and Definition'),
    ('stack_strict', 'STACK, only Line and Definition'),
    ('chain_strict', 'CHAIN, only Line and Definition (STRICT CHAIN)'),
    ('beside', 'CHAIN, only steps that are not a line of the call stack'),
    ('beside_strict', 'the same, only Line and Definition'),
    ('apart', 'CHAIN, only steps in functions that are not on the call stack'),
    ('unknown', 'the chain ends with "I do not know"'),
]


def report(results, total):
    for name, r in results.items():
        print('%-18s sender %-10s stack %-34s chain %s%s' % (
            name, r['sender'], ' '.join(k[0] for k in r['stack']) or '-',
            ' '.join(k[0] for k in r['chain']) or '-', '   unknown: ' + r['unknown'] if r['unknown'] else ''))
    print('(L Line, F Function, D Definition, E Elsewhere, n not the driver)\n')
    sums = {key: sum(r['numbers'][key] for r in results.values()) for key, _ in TEXT}
    for key, text in TEXT:
        print('%3d of %d  %s' % (sums[key], total, text))
    sums['chain_but_not_stack'] = sum(r['numbers']['chain'] and not r['numbers']['stack'] for r in results.values())
    sums['stack_but_not_chain'] = sum(r['numbers']['stack'] and not r['numbers']['chain'] for r in results.values())
    sums['unknown_and_chain'] = sum(r['numbers']['chain'] and r['numbers']['unknown'] for r in results.values())
    print('%3d        bugs where the chain is in the fix and the stack is not, and %d the other way round' % (
        sums['chain_but_not_stack'], sums['stack_but_not_chain']))
    print('%3d        of the bugs that end with "I do not know" have a step in the fix before that' % sums['unknown_and_chain'])
    for what, text in ('steps', 'steps of a chain'), ('lines', 'different lines in a chain'), \
            ('functions', 'functions of the driver in a chain'), ('stack', 'lines of the driver in a call stack'), \
            ('stack_functions', 'functions of the driver in a call stack'):
        sizes = sorted(r['sizes'][what] for r in results.values()) or [0]
        print('%3d to %d, half of them up to %d: %s' % (sizes[0], sizes[-1], sizes[(len(sizes) - 1) // 2], text))
    print('%3d chains were longer than %d steps, and were cut' % (sum(r['sizes']['cut'] > 0 for r in results.values()), STEPS))
    return sums


def test():
    old = {'drivers/x/x.c': '\n'.join([
        '#define SHIFT 1',                              # 1
        'static int put(int value)',                    # 2
        '{',
        '\treturn bus_write(value);',                   # 4
        '}',
        'static int code(int range)',                   # 6
        '{',
        '\tint shifted = range << SHIFT;',              # 8
        '\treturn shifted;',                            # 9
        '}',
        'int set(int range)',                           # 11
        '{',
        '\tint value = code(range);',                   # 13
        '\treturn put(value);',                         # 14
        '}', ''])}
    new = {path: text.replace('SHIFT 1', 'SHIFT 2') for path, text in old.items()}
    answer = {'stack': [['x.c', 4], ['drivers/x/x.c', 14], ['cases/x.c', 3]],
              'chain': [['x.c', 4, ''], ['x.c', 14, ''], ['x.c', 9, ''], ['x.c', 8, ''], ['cases/x.c', 3, '']],
              'unknown': None}
    r = one(answer, old, fix(old, new))
    assert r['sender'] == 'Elsewhere' and r['stack'] == ['Elsewhere'] * 2, r
    assert r['chain'] == ['Elsewhere'] * 3 + ['Definition', 'not the driver'], r
    assert [k for k, v in r['numbers'].items() if v] == ['chain', 'chain_strict', 'beside', 'beside_strict', 'apart'], r
    assert r['sizes'] == dict(steps=5, cut=0, lines=5, functions=3, stack=2, stack_functions=2), r
    long = one({**answer, 'chain': [['x.c', 4, '']] * 8 + [['x.c', 8, '']], 'unknown': 'memory'}, old, fix(old, new))
    assert not long['numbers']['chain'] and long['numbers']['unknown'], long      # the ninth step does not count
    assert long['sizes']['cut'] == 1 and long['sizes']['lines'] == 1, long
    new = {path: text.replace('return shifted', 'return -shifted') for path, text in old.items()}
    r = one(answer, old, fix(old, new))
    assert r['chain'][2:4] == ['Line', 'Function'] and r['numbers']['apart'], r
    print('score.py: the example has the known answers')


def main(folder, *options):
    listed = bugs()
    results = {}
    for bug in listed:
        file = pathlib.Path(folder) / (bug['name'] + '.json')
        if not file.exists():
            print('%-18s not run' % bug['name'])
            continue
        answer = json.loads(file.read_text())
        assert answer['name'] == bug['name'], file
        old = texts(bug, 'before')
        results[bug['name']] = one(answer, old, fix(old, texts(bug, 'after')))
    sums = report(results, len(listed))
    if '--write' in options:
        (HERE / 'results.json').write_text(json.dumps(dict(total=len(listed), sums=sums, bugs=results), indent=1) + '\n')


if __name__ == '__main__':
    test() if sys.argv[1:] == ['--test'] else main(*sys.argv[1:])
