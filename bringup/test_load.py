"""load.py, as a user calls it. Run with pytest, or python3 bringup/test_load.py.

Here `mpremote` is a stand-in that keeps the script it was to run. test_load_chip.py runs such a script on the RTL."""

import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAMS = os.path.join(HERE, '..', 'programs')
OWN = """.program mine
.side_set 1
.wrap_target
    pull block side 0
    set x, 7 side 1
bit:
    out pins, 1
    jmp x--, bit
.wrap
"""


@pytest.fixture
def load(tmp_path):
    """load(file, options...) gives (exit code, what it said, the script that reached the board or None)."""
    sent = tmp_path / 'sent.py'
    fake = tmp_path / 'bin' / 'mpremote'
    fake.parent.mkdir()
    fake.write_text('#!/bin/sh\n[ "$1 $2" = "resume run" ] && cp "$3" %s\n' % sent)
    fake.chmod(0o755)

    def go(path, *more):
        sent.unlink(missing_ok=True)
        p = subprocess.run([sys.executable, os.path.join(HERE, 'load.py'), os.path.join(PROGRAMS, path), *more],
                           capture_output=True, text=True, env={**os.environ, 'PATH': '%s:%s' % (fake.parent, os.environ['PATH'])})
        assert 'Traceback' not in p.stderr, p.stderr
        return p.returncode, p.stdout, sent.read_text() if sent.exists() else None
    return go


def test_on_time_loads(load):
    code, said, script = load('uart_tx/uart_tx.cham')
    assert code == 0 and said.startswith('ON TIME') and 'await chip.start(0)' in script


def test_late_is_refused(load):
    code, said, script = load('ws2812/ws2812.cham')
    assert code == 1 and script is None
    assert said.startswith('NOT LOADED. Line 14 of ws2812.cham (out x, 1 side 0 [2]) waits for the host.')
    assert 'The chip cannot refuse a program' in said


def test_allow_late_loads(load):
    code, said, script = load('ws2812/ws2812.cham', '--allow-late')
    assert code == 0 and 'Line 14' in said and script


def test_the_narrow_way(load):
    assert load('ws2812/ws2812.cham', '--allow', 'host@14')[0] == 0
    code, _, script = load('ws2812/ws2812.cham', '--allow', 'host@15')
    assert code == 1 and script is None


def test_not_every_path(load):
    """The one program of the library that the gate cannot follow."""
    code, said, script = load('aud/aud_receive.cham')
    assert code == 2 and script is None and 'could not follow every path' in said
    assert load('aud/aud_receive.cham', '--allow-late')[0] == 0


def test_another_program_of_the_user(load, tmp_path):
    path = tmp_path / 'mine.cham'
    path.write_text(OWN)
    options = '--set', 'div=10', '--pads', 'uo0=0', '--inputs', 'ui0'
    code, said, script = load(str(path), *options)
    assert code == 1 and script is None and 'Line 4 of mine.cham (pull block side 0) waits for the host' in said
    code, _, script = load(str(path), *options, '--allow', 'host')
    assert code == 0 and '(4352, [0])' in script


@pytest.mark.parametrize('options', [['--set', 'speed=3'], ['--pads', 'uo7=0'], ['--inputs', 'ui5'], ['--engine', '3'], ['--program', 'other']])
def test_a_wrong_option_loads_nothing(load, options):
    code, said, script = load('uart_tx/uart_tx.cham', *options, '--allow-late')
    assert code == 2 and script is None and said.startswith('NOT LOADED')


def test_a_mistake_in_the_program(load, tmp_path):
    path = tmp_path / 'bad.cham'
    path.write_text('.program bad\n    fly away\n')
    code, _, script = load(str(path), '--allow-late')
    assert code == 2 and script is None


if __name__ == '__main__':
    sys.exit(pytest.main(['-q', __file__]))
