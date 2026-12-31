"""The translator between random protocols (docs/translator), without the chip. The
workflow `translator` runs it on the RTL."""
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip('sigrokdecode')     # known.py reads with it; the workflow `proofs` has none
from chameleon import host
from chameleon.protogen import bench, known, known_pairs, translate, wire

ROOT = Path(__file__).resolve().parents[2]
PAIRS = range(1, 41)


def sheet(front, unit, back, most, fixed):
    fields = [known.field('user', w) for w in front] + [known.units(most, unit, fixed=fixed)] + \
        [known.field('user', w) for w in back]
    if not fixed:
        fields.insert(0, known.field('length', 8, add=0))
    return known.sheet(9600, 1, 40, '01', '0', '1', fields, wrap=known.uart())


def test_what_a_translation_is():
    """Worked out by hand from the text at the top of translate.py."""
    a = sheet([4], 8, [2], 4, False)
    # 1010 11110000 00000001 11 is 1010 1111 0000 0000 0001 11
    values = [0b1010, 0b11], [0b11110000, 0b00000001]
    assert translate.carried(a, sheet([], 4, [], 9, False), *values) == [([], [10, 15, 0, 0, 1, 12])]
    assert translate.carried(a, sheet([], 4, [], 4, False), *values) == [([], [10, 15, 0, 0]), ([], [1, 12])]
    assert translate.carried(a, sheet([], 4, [], 4, True), *values) == [([], [10, 15, 0, 0]), ([], [1, 12, 0, 0])]
    assert translate.carried(a, sheet([8], 8, [5], 9, False), *values) == [([0b10101111, 0], [0, 0b00011100])]
    assert translate.carried(sheet([], 3, [], 1, True), sheet([8], 8, [], 9, False), [], [5]) == [([0b10100000], [0])]


def test_same_protocol_on_both_sides_changes_nothing():
    s = sheet([7, 3], 9, [], 6, False)
    rng = random.Random(1)
    for _ in range(50):
        values = bench.values(s, rng)
        assert translate.carried(s, s, *values) == [values]


@pytest.mark.parametrize('n', PAIRS)
def test_pairs_fit_or_say_why(n):
    a, b = translate.pair('test', n)
    try:
        built = translate.build(a, b)
    except translate.DoesNotFit as e:
        assert str(e).split(':')[0] in ('speed', 'memory', 'gap')
        return
    assert len(built.words) <= host.PM_WORDS
    for user, payload in translate.carried(a, b, *bench.values(a, random.Random(n))):
        assert wire.receive(b, str(b['idle']) * 20 + wire.send(b, user, payload) + str(b['idle']) * 400)[:2] == \
            (user, payload)


def test_known_pairs_fit():
    assert set(known_pairs.PAIRS) == set(known.ALL)
    for a, b in known_pairs.PAIRS.items():
        translate.build(known.ALL[a]()[0], known.ALL[b]()[0])


def test_page_is_what_the_run_says():
    folder = ROOT / 'docs/translator'
    subprocess.run([sys.executable, str(folder / 'round.py'), '--check'], check=True)
    rows = json.loads((folder / 'results.json').read_text())['rows']
    good, bad, no = (sum(r['result'] == kind for r in rows) for kind in ('pass', 'fail', 'refused'))
    assert len(rows) == 500
    assert f'{good} work, {bad} fail and {no} do not fit' in (ROOT / 'playground/pages/translate.html').read_text()
