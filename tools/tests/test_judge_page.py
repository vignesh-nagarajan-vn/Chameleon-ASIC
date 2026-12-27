"""judge/README.md and its picture follow from the rows of the full CI run in judge/results/."""
import json
import os
import subprocess
import sys

JUDGE = os.path.join(os.path.dirname(__file__), '..', '..', 'judge')


def test_the_page_follows_from_the_rows():
    subprocess.run([sys.executable, os.path.join(JUDGE, 'report.py'), '--check'], check=True)


def test_every_protocol_and_pair_is_there_once():
    for name, count in ('protocols', 1000), ('pairs', 500), ('faults', 1000), ('area', 1000):
        with open(os.path.join(JUDGE, 'results', name + '.json'), encoding='utf-8') as f:
            rows = json.load(f)['rows']
        assert [r['index'] for r in rows] == list(range(1, count + 1))
        assert name == 'area' or all(r['result'] in ('pass', 'refused') for r in rows)


def test_the_second_number_follows_from_its_rows():
    """number.py also checks that the randomness is the hash of the beacon's signature."""
    subprocess.run([sys.executable, os.path.join(JUDGE, 'second-number', 'number.py'), '--check'], check=True)
