"""The scripts of the first exam, ../../real-bugs, under other names: this folder has a
fetch.py and a score.py too. Nothing of them is changed."""

import importlib
import pathlib
import sys

PLACE = str(pathlib.Path(__file__).resolve().parents[2] / 'real-bugs')
NAMES = ('fetch', 'score', 'judge')

ours = {name: sys.modules.pop(name) for name in NAMES if name in sys.modules}
sys.path.insert(0, PLACE)
fetch, score, judge = (importlib.import_module(name) for name in NAMES)
sys.path.remove(PLACE)
for name in NAMES:
    del sys.modules[name]
sys.modules.update(ours)
