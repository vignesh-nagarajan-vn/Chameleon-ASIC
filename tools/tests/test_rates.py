"""docs/rates.md comes from docs/rates.json, and the search is sound."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

import rates  # noqa: E402

DATA = json.loads((ROOT / 'docs/rates.json').read_text())


def search(passes, good, limit, step=1):
    return rates.edge(lambda v: {'ok': passes(v), 'error': None if passes(v) else f'at {v}'},
                      good, limit, step)


def test_report_is_current():
    assert (ROOT / 'docs/rates.md').read_text() == rates.render(DATA), \
        'run: python scripts/rates.py --render'


def test_a_program_without_a_sweep_is_counted():
    def rest(programs):
        text = rates.render({**DATA, 'programs': programs})
        return int(re.search(r'The other (\d+) programs have no sweep', text)[1])
    assert rest(DATA['programs'] + ['new/thing']) == rest(DATA['programs']) + 1


def test_every_entry_passes_at_the_test_setting():
    for name, entry in DATA['entries'].items():
        for cond in ('rtl', 'pads'):
            assert entry[cond]['runs'][str(entry[cond]['default']['value'])], name


def test_edge_finds_the_last_pass():
    assert search(lambda v: v >= 7, 80, 1) == (7, 'at 6', [])
    assert search(lambda v: v <= 100, 80, 200, 5) == (100, 'at 105', [])
    assert search(lambda v: True, 80, 1) == (1, None, [])


def test_edge_does_not_depend_on_the_hint():
    for hint in range(1, 81):
        found = rates.edge(lambda v: {'ok': v >= 7, 'error': f'at {v}'}, 80, 1, 1, hint)
        assert found == (7, 'at 6', []), hint


def test_edge_reports_a_pass_beyond_a_failure():
    value, _, odd = search(lambda v: v >= 7 or v == 5, 80, 1)
    assert (value, odd) == (7, [5])


def test_edge_does_not_trust_a_pass_with_a_failure_behind_it():
    # 8 fails, so 9 is the answer and the pass at 7 is only reported.
    assert search(lambda v: v >= 7 and v != 8, 80, 1) == (9, 'at 8', [7])
