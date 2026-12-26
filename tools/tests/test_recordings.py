"""Each recording that the website replays loads the program of today."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_recordings_load_the_programs_of_today(monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.syspath_prepend(str(ROOT / 'playground'))
    import firmware
    import recording
    paths = sorted(recording.FOLDER.glob('*.rec'))
    assert paths
    stale = [p.stem for p in paths
             if not firmware.programs(p.stem, recording.unpack(p.read_bytes())[0])]
    assert not stale, f'run playground/record.py {" ".join(stale)}'
