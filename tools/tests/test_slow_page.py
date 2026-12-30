"""docs/slow-wires.md is written from the results, and a test that has no result is noticed."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'test' / 'slow'))
# Other tests load a `bench` of their own. Give this page its own, and give theirs back.
others = {k: sys.modules.pop(k) for k in ('bench', 'run', 'wires', 'page') if k in sys.modules}
import page  # noqa: E402
for k in ('bench', 'run', 'wires', 'page'):
    sys.modules.pop(k, None)
sys.modules.update(others)
sys.path.remove(str(ROOT / 'test' / 'slow'))


def test_page_is_new():
    assert subprocess.run([sys.executable, ROOT / 'test/slow/page.py', '--check']).returncode == 0


@pytest.mark.skipif(not page.DATA.exists(), reason='no run yet')
def test_a_lost_result_is_noticed():
    rows = [json.loads(x) for x in page.DATA.read_text().splitlines()]
    assert page.missing(rows) == []
    assert page.missing(rows[1:]) == [f"{rows[0]['module']}.{rows[0]['test']}: no result"]
    half = copy.deepcopy(rows)
    k = next(k for k, r in enumerate(rows) if r['runs']['all']['0'] == '')
    del half[k]['runs']['all']['0.5']
    assert page.missing(half) == [f"{rows[k]['module']}.{rows[k]['test']}: no run all 0.5"]
