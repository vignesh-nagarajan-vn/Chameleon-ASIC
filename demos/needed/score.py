"""Compares what the readers said with truth.toml, as README.md fixes it.

    python3 score.py --collect FOLDER   reads each FOLDER/CASE-GROUP-N/answer.txt, and writes answers.json
    python3 score.py --write            the tables of README.md, from answers.json
    python3 score.py --check            fails if they are stale
    python3 score.py --test             invented answers with a known result

Every reader folder is counted. One without an answer, or without the line ANSWER, is wrong.
"""

import json
import pathlib
import re
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
ANSWERS, PAGE = HERE / 'answers.json', HERE / 'README.md'
START, END = '<!-- results: score.py --write -->\n', '<!-- end of results -->'
GROUPS = ('tool', 'source')


def truth():
    return {case['name']: case for case in tomllib.loads((HERE / 'truth.toml').read_text())['case']}


def parse(text):
    """The last of each of the three lines at the end of an answer."""
    def last(word, pattern):
        found = re.findall(r'^[\s>*`-]*%s[\s*`:]+%s' % (word, pattern), text, re.M)
        return found[-1] if found else None
    line, sure = last('ANSWER', r'`?([\w./-]+:\d+)'), last('SURE', r'(\d+)')
    return dict(what=(last('WHAT', r'(.+)') or '').strip('*` '), answer=line, sure=int(sure) if sure else None)


def judge(reader, case):
    """(a true line?, the right function?)"""
    if not reader['answer']:
        return False, False
    path, _, line = reader['answer'].rpartition(':')
    same = path.split('/')[-1] == case['file'].split('/')[-1]
    return same and int(line) in case['lines'], same and case['function'][0] <= int(line) <= case['function'][1]


def collect(folder):
    rows = []
    for place in sorted(pathlib.Path(folder).glob('*-*-*')):
        name, group, n = place.name.rsplit('-', 2)
        if name not in truth() or group not in GROUPS:
            continue
        file = place / 'answer.txt'
        rows.append(dict(case=name, group=group, reader=int(n), sessions=len(list((place / 'sessions').glob('[0-9].gdb'))),
                         **parse(file.read_text() if file.exists() else '')))
    ANSWERS.write_text('[\n%s\n]\n' % ',\n'.join(map(json.dumps, rows)))
    print('score.py: %d readers, %d with an answer' % (len(rows), sum(bool(r['answer']) for r in rows)))


def tables(readers):
    cases = truth()
    rows = ['| Case | Reader | Sessions | The line it named | A true line? | The right function? | Sure | What it said |',
            '|---|---|---|---|---|---|---|---|']
    sums = {group: [] for group in GROUPS}
    order = {name: n for n, name in enumerate(cases)}
    for r in sorted(readers, key=lambda r: (order[r['case']], GROUPS.index(r['group']), r['reader'])):
        line, function = judge(r, cases[r['case']])
        sums[r['group']].append((line, function, r['sure']))
        rows.append('| `%s` | %s %d | %s | %s | **%s** | %s | %s | %s |' % (
            r['case'], r['group'].upper(), r['reader'], r['sessions'] if r['group'] == 'tool' else '', r['answer'] or 'none',
            'Yes' if line else 'No', 'Yes' if function else 'No', '' if r['sure'] is None else r['sure'], r['what'].replace('|', '/')))

    def mean(values):
        values = [v for v in values if v is not None]
        return '%.0f' % (sum(values) / len(values)) if values else 'no such reader'
    out = ['| Group | Readers | Named a true line | Named the right function | How sure, when the line was true | How sure, when it was not |',
           '|---|---|---|---|---|---|']
    for group in GROUPS:
        found = sums[group]
        out.append('| %s | %d | **%d of %d** | %d of %d | %s | %s |' % (
            group.upper(), len(found), sum(f[0] for f in found), len(found), sum(f[1] for f in found), len(found),
            mean(f[2] for f in found if f[0]), mean(f[2] for f in found if not f[0])))
    true = ['| Case | Kind | From | What did it | The other places |', '|---|---|---|---|---|']
    for name, case in cases.items():
        source = 'planted' if case['source'] == 'planted' else '[a fix in Zephyr](%s), the program around it is ours' % case['source']
        true.append('| `%s` | %s | %s | `%s`, line %s. %s. | %s. |' % (
            name, case['kind'], source, case['file'], ' or '.join(map(str, case['lines'])), case['what'], case['others']))
    return '\n'.join([*out, '', *rows, '', '### The true lines', '', *true])


def page(readers):
    head, start, rest = PAGE.read_text().partition(START)
    _, end, tail = rest.partition(END)
    assert end, 'README.md has no place for the results'
    return head + start + (tables(readers) if readers else 'No reader has been started yet.') + '\n' + end + tail


def test():
    cases = truth()
    name, case = next(iter(cases.items()))
    said = parse('I think **it** is this.\n\nWHAT it is old\nANSWER %s:%d\nSURE 80\n' % (case['file'], case['lines'][0]))
    assert said == dict(what='it is old', answer='%s:%d' % (case['file'], case['lines'][0]), sure=80), said
    assert judge(said, case) == (True, True)
    assert judge(dict(answer='%s:%d' % (case['file'], case['function'][1])), case)[1]
    assert judge(dict(answer='src/main.c:1'), case) == (False, False) == judge(parse('no idea'), case)
    assert parse('**ANSWER** `src/a.c:12`\n**SURE** 5')['answer'] == 'src/a.c:12'
    for case in cases.values():
        assert all(case['function'][0] <= n <= case['function'][1] for n in case['lines']), case['name']
        place = HERE / 'cases' / case['name'] / case['file'].removeprefix('src/')
        assert case['source'] != 'planted' or place.exists(), place
    assert '**1 of 2**' in tables([dict(case=name, group='tool', reader=1, sessions=2, **said),
                                   dict(case=name, group='tool', reader=2, sessions=6, **parse(''))])
    print('score.py: the invented answers have the known result')


def main(arguments):
    readers = json.loads(ANSWERS.read_text()) if ANSWERS.exists() else []
    if arguments[:1] == ['--collect'] and len(arguments) == 2:
        collect(arguments[1])
    elif arguments == ['--write']:
        PAGE.write_text(page(readers))
    elif arguments == ['--check']:
        if page(readers) != PAGE.read_text():
            sys.exit('score.py: the results in README.md are stale. Run score.py --write')
    elif arguments == ['--test']:
        test()
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
