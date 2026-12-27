"""The recordings of real devices on the website load the programs of today
(playground/devices.json, written by playground/devices.py)."""
import json
from pathlib import Path

from chameleon import asm

ROOT = Path(__file__).resolve().parents[2]


def test_devices_load_the_programs_of_today():
    devices = json.loads((ROOT / 'playground' / 'devices.json').read_text())
    assert len(devices) == 5
    stale = []
    for name, device in devices.items():
        for path, base in device['programs']:
            words = asm.assemble_file(ROOT / 'programs' / path, base)[0].words
            if [base, list(words)] not in device['writes']:
                stale.append(name)
    assert not stale, 'run playground/devices.py: ' + ', '.join(stale)
