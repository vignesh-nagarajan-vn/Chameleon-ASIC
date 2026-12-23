"""docs/lane-matrix.md and its figure follow the programs and chip tests."""

import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip('cocotb')
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')


def matrix(root, *args):
    return subprocess.run([sys.executable, os.path.join(root, 'scripts', 'lane_matrix.py'), *args],
                          capture_output=True, text=True)


def test_committed_matrix_is_current():
    result = matrix(ROOT, '--check')
    assert result.returncode == 0, result.stderr


@pytest.fixture
def copy(tmp_path):
    for name in ('scripts', 'test', 'tools', 'programs', 'docs', 'demos/usb'):
        shutil.copytree(os.path.join(ROOT, name), tmp_path / name,
                        ignore=shutil.ignore_patterns('sim_build', 'obj_dir', 'out', '__pycache__',
                                                      '*.fst', '*.xml'))
    return tmp_path


def edit(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_changed_instruction_and_register_are_stale(copy):
    """Both sources count: a LANE instruction, then only a register write."""
    program, test = copy / 'programs/can/can_tx.cham', copy / 'test/test_can_chip.py'
    edit(program, 'lane mode 0x15 ', 'lane mode 0x35 ')
    assert 'stale' in matrix(copy, '--check').stderr
    matrix(copy)
    assert '| `can_tx` | 0 | TX | NRZ, NRZI |' in (copy / 'docs/lane-matrix.md').read_text()
    assert matrix(copy, '--check').returncode == 0
    edit(test, '0x250F', '0x2410')
    assert 'stale' in matrix(copy, '--check').stderr
    matrix(copy)
    row = next(line for line in (copy / 'docs/lane-matrix.md').read_text().split('\n')
               if '`can_tx`' in line)
    # test_indep_can_tx_chip.py also sets this lane, still to 5 and 15.
    assert '| 4 equal, 5 equal | 15, 16 | A |' in row, row


def test_new_programs_are_not_left_out(copy):
    """One without a lane gets an empty row. One with a lane needs a test."""
    folder = copy / 'programs' / 'newcomer'
    folder.mkdir()
    (folder / 'plain.cham').write_text('.program plain\n    nop\n')
    matrix(copy)
    row = next(line for line in (copy / 'docs/lane-matrix.md').read_text().split('\n')
               if '`plain`' in line)
    assert not row.split('`plain`')[1].strip('| ')
    (folder / 'laned.cham').write_text('.program laned\n    lane mode 1\n')
    result = matrix(copy)
    assert result.returncode and 'laned.cham uses a lane' in result.stderr
