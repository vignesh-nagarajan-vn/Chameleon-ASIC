"""The predictions next to the measurements of docs/rates.json: python -m chameleon.speed.compare"""

import json
import sys
import tomllib

from .__main__ import PREDICTIONS, RULES, div
from .check import ROOT


def rows():
    """(program, pads, end, predicted, measured), for each end that one of the two has."""
    measured = json.loads((ROOT / 'docs' / 'rates.json').read_text(encoding='utf-8'))['entries']
    for name, p in json.loads(PREDICTIONS.read_text(encoding='utf-8')).items():
        if 'bench' not in p:
            continue
        for ours, theirs in ('rtl', 'rtl'), ('derated', 'pads'):
            m = measured[p['bench']['entry']][theirs]
            yield name, theirs, 'fastest', p['bench'][ours]['fastest'], m['fast']['value']
            slow = m.get('slow', {}).get('value')
            if slow or p['bench'][ours]['slowest']:
                yield name, theirs, 'slowest', p['bench'][ours]['slowest'], slow


def apart():
    """{(program, end): why}, for each end where something else than a rule stops the chip test."""
    files = {p.stem: tomllib.loads(p.read_text(encoding='utf-8')) for p in RULES.glob('*.toml')}
    return {(n, end): why for n, d in files.items() for end, why in d.get('bench', {}).get('apart', {}).items()}


def main():
    all_rows = list(rows())
    print('| Program | Pads | End | Predicted `DIV` | Measured `DIV` |\n|---|---|---|---|---|')
    for name, pads, end, a, b in all_rows:
        print(f"| `{name}` | {'10 ns' if pads == 'pads' else 'ideal'} | {end} | {div(a)} | {div(b)} |")
    same = sum(a == b for *_, a, b in all_rows)
    floor = sum(a == b == 256 for *_, a, b in all_rows)
    print(f'{same} of {len(all_rows)} equal, {floor} of them at the smallest divider')
    why = apart()
    for name, pads, end, a, b in all_rows:
        if a != b:
            print(f"{name}, {pads}, {end}: {why.get((name, end), 'NO REASON KNOWN')}")
    return any(a != b and (name, end) not in why for name, _, end, a, b in all_rows)


if __name__ == '__main__':
    sys.exit(main())
