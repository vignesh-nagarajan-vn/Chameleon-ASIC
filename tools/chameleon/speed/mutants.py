"""Which of the changes in docs/mutation-firmware.json does the tool see?

    python -m chameleon.speed.mutants

Those are changes of one instruction. Some of them no chip test noticed. A change counts as seen when a
rule that the program keeps at its own setting is broken after it, or when an event of a rule never
comes any more."""

import json
import sys
import tomllib
from collections import Counter

from .check import HERE, ROOT, Sheet


def verdict(sheet, words, before):
    try:
        sheet.explore(words)
    except Exception as e:
        return 'not read', [str(e)]
    broken = [r.name for r, _ in sheet.all_broken(sheet.nominal) if r.name not in before[0]]
    gone = [r.name for r in sheet.rules if not r.ways and r.name not in before[1]]
    return ('rule broken' if broken else 'event gone' if gone else 'nothing'), broken + gone


def state(sheet):
    return {r.name for r, _ in sheet.all_broken(sheet.nominal)}, {r.name for r in sheet.rules if not r.ways}


def main():
    data = json.loads((ROOT / 'docs' / 'mutation-firmware.json').read_text(encoding='utf-8'))
    rules = {'programs/' + tomllib.loads(p.read_text(encoding='utf-8'))['program']: p for p in (HERE / 'rules').glob('*.toml')}
    rows = []
    for m in data['mutants'] + data['again']['mutants']:
        if m['file'] not in rules or m['program']:
            continue
        for klass in Sheet(rules[m['file']]).classes:
            sheet = Sheet(rules[m['file']], klass).explore()
            before = state(sheet)
            words = list(sheet.prog.words)
            words[m['word']] = words[m['word']] & ~m['field'] & 0xFFFFFFFF | m['set'] if 'set' in m else \
                words[m['word']] & ~m['field'] & 0xFFFFFFFF | (words[m['word']] + m['add'] & m['field'])
            sees, names = verdict(sheet, words, before)
            rows.append(dict(id=m['id'], program=rules[m['file']].stem, bus=klass, change=m['text'], sees=sees, rules=names,
                             tests=('noticed later' if 'later' in m else m['result']) if m['result'] == 'survived' else 'noticed'))
    best = {}
    order = ['rule broken', 'event gone', 'not read', 'nothing']
    for r in rows:
        if r['id'] not in best or order.index(r['sees']) < order.index(best[r['id']]['sees']):
            best[r['id']] = r
    for r in best.values():
        if r['tests'] != 'noticed':
            print(r)
    for (tests, sees), n in sorted(Counter((r['tests'], r['sees']) for r in best.values()).items()):
        print(f'{tests:14} {sees:12} {n}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
