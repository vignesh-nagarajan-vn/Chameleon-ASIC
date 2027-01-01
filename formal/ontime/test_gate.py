"""gate.py, as a user calls it: the verdict and the exit code. Run with pytest, or python3 formal/ontime/test_gate.py."""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAMS = os.path.join(HERE, '..', '..', 'programs')


def gate(path, *more):
    p = subprocess.run([sys.executable, os.path.join(HERE, 'gate.py'), path if os.path.isabs(path) else os.path.join(PROGRAMS, path), *more],
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def test_on_time():
    code, text = gate('uart_tx/uart_tx.cham')
    assert code == 0 and 'ON TIME' in text


def test_late_inside_a_frame():
    code, text = gate('ws2812/ws2812.cham')
    assert code == 1 and 'LATE line 14' in text


def test_allowed_by_the_user():
    assert gate('ws2812/ws2812.cham', '--allow', 'host')[0] == 0


def test_another_program_of_the_user(tmp_path):
    """The stop bit of this UART waits for the next word with the line low: no protocol file knows it."""
    path = tmp_path / 'mine.cham'
    path.write_text('.program mine\n.side_set 1\n.wrap_target\n    pull block side 0\n    set x, 7 side 1\nbit:\n    out pins, 1\n    jmp x--, bit\n.wrap\n')
    code, text = gate(str(path), '--set', 'div=10')
    assert code in (0, 1) and 'waits for the host' in text


def test_nonsense(tmp_path):
    path = tmp_path / 'bad.cham'
    path.write_text('.program bad\n    fly away\n')
    assert gate(str(path))[0] == 2


if __name__ == '__main__':
    import pytest
    sys.exit(pytest.main(['-q', __file__]))
