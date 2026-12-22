"""The coverage classification must stop the report when it no longer fits
the RTL, and must never count a justified line as a hit."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    'coverage_report', ROOT / 'scripts' / 'coverage_report.py')
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

RTL = 'case (a)\n0:\n  b <= c;\ndefault:\n  b <= d;\nendcase\n'


def write(tmp_path, entries, rtl=RTL, digest=None):
    source = tmp_path / 'x.v'
    source.write_text(rtl)
    path = tmp_path / 'classified.json'
    path.write_text(json.dumps({
        'rtl_sha256': digest or hashlib.sha256(rtl.encode()).hexdigest(),
        'entries': entries}))
    return path, source


def entry(**kw):
    return {'lines': [2, 3], 'text': ['0:', 'b <= c;'], 'what': 'w', **kw}


GOOD = entry(**{'class': 'reason', 'reason': 'r'})


def test_classes_are_counted_apart(tmp_path):
    entries = report.classified(*write(tmp_path, [
        GOOD, {**GOOD, 'lines': [4, 5], 'text': ['default:', 'b <= d;'],
               'class': 'proof', 'task': 't', 'bound': 30}]))
    groups = report.split_misses({1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 4}, entries)
    assert groups == {'proof': [], 'bounded': [4, 5], 'reason': [2, 3], 'unexplained': [1]}


def test_a_missed_line_with_a_test_is_unexplained(tmp_path):
    entries = report.classified(*write(tmp_path, [entry(**{'class': 'test', 'by': 't'})]))
    assert report.split_misses({2: 0, 3: 1}, entries)['unexplained'] == [2]


def test_a_hit_on_an_unreachable_line_stops(tmp_path):
    with pytest.raises(SystemExit, match='claim is wrong'):
        report.split_misses({2: 1}, report.classified(*write(tmp_path, [GOOD])))


@pytest.mark.parametrize('entries, digest, message', [
    ([GOOD], '0' * 64, 'Classify the uncovered lines again'),
    ([{**GOOD, 'lines': [3, 4]}], None, 'the text differs'),
    ([GOOD, GOOD], None, 'two entries'),
    ([entry(**{'class': 'reason'})], None, 'without its field'),
    ([entry(**{'class': 'proof', 'task': 't'})], None, 'must state its bound')])
def test_a_file_that_does_not_fit_stops(tmp_path, entries, digest, message):
    with pytest.raises(SystemExit, match=message):
        report.classified(*write(tmp_path, entries, digest=digest))
