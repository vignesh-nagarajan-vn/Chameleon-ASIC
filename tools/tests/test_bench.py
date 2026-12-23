"""scripts/bench.py: the page follows the wiring, and a run is recorded."""

import importlib.util
import json
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
spec = importlib.util.spec_from_file_location('bench', os.path.join(ROOT, 'scripts', 'bench.py'))
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def test_page_is_current():
    with open(bench.PAGE, encoding='utf-8') as f:
        assert f.read() == bench.page()


def test_every_demo_of_the_workflow_is_on_the_bench():
    with open(os.path.join(ROOT, '.github', 'workflows', 'demos.yaml'), encoding='utf-8') as f:
        text = f.read()
    for name, s in bench.SETUPS.items():
        assert os.path.exists(os.path.join(ROOT, s['run'])), name
        assert s['run'] in text, name
        for value in s.get('env', {}).values():
            assert 'SCENE=' + value in text, name


def fake(tmp_path, monkeypatch, body, needs=()):
    script = tmp_path / 'demo.py'
    script.write_text(body)
    monkeypatch.setattr(bench, 'OUT', str(tmp_path / 'out'))
    monkeypatch.setitem(bench.SETUPS, 'fake', dict(
        does='test', run=str(script), needs=list(needs), logs=[str(tmp_path / '*.log')],
        parts=[bench.SPI], judge='nobody'))
    (tmp_path / 'old.log').write_text('from before')
    os.utime(tmp_path / 'old.log', (1, 1))
    result = bench.run('fake')
    runs = list((tmp_path / 'out').glob('*')) if (tmp_path / 'out').exists() else []
    return result, runs


def test_a_run_leaves_a_record(tmp_path, monkeypatch):
    result, (folder,) = fake(tmp_path, monkeypatch, 'print("hello")\nopen(%r, "w").write("new")\n'
                             % str(tmp_path / 'new.log'))
    record = json.loads((folder / 'run.json').read_text())
    assert result is True and record['result'] == 'PASS'
    assert (folder / 'transcript.txt').read_text() == 'hello\n'
    logs = [p.name for p in folder.glob('*.log')]
    assert any('new' in n for n in logs) and not any('old' in n for n in logs)


def test_a_failing_demo_fails(tmp_path, monkeypatch):
    result, (folder,) = fake(tmp_path, monkeypatch, 'import sys\nsys.exit(3)\n')
    assert result is False
    assert json.loads((folder / 'run.json').read_text())['exit'] == 3


def test_a_missing_program_is_not_a_pass(tmp_path, monkeypatch):
    result, runs = fake(tmp_path, monkeypatch, 'print("no")\n', needs=['no-such-program-here'])
    assert result is None and not runs
    monkeypatch.setattr(sys, 'argv', ['bench.py', 'fake'])
    monkeypatch.setitem(bench.SETUPS['fake'], 'needs', ['no-such-program-here'])
    with pytest.raises(SystemExit) as stop:
        bench.main()
    assert stop.value.code == 1
