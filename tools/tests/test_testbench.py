"""The SystemVerilog testbench runs today's programs, and its page names every rule."""
import re
import subprocess
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parents[2] / 'testbench'


def test_programs_are_fresh():
    subprocess.run([sys.executable, str(BENCH / 'programs.py'), '--check'], check=True)


def test_every_rule_has_a_planted_fault():
    rules = {r for f in BENCH.glob('*_rules.sv') for r in re.findall(r'^\s*(\w+): assert property', f.read_text(), re.M)}
    planted = set(re.findall(r'\w+:(\w+)', re.search(r'FAULTS="(.*?)"', (BENCH / 'run.sh').read_text(), re.S)[1]))
    assert rules == planted
    page = (BENCH / 'README.md').read_text()
    assert not [r for r in rules if '`%s`' % r not in page]
