#!/usr/bin/env python3
"""Records the pins of the scenes in scenes.py on the RTL, one line for each clock (playground/record.v).

    PYTHONPATH=tools python3 scripts/livedie/record.py OUT [SCENE...]     OUT/SCENE.txt

Needs iverilog and test/requirements.txt. playground/record.py does the work, in a copy of test/."""
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'playground'))
import record  # noqa: E402


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    names = sys.argv[2:] or re.findall(r'async def scene_(\w+)', (HERE / 'scenes.py').read_text())
    record.build()
    shutil.copy(HERE / 'scenes.py', record.WORK / 'test' / 'livedie_scenes.py')

    def one(name):
        lines = record.run_make('livedie_scenes', 'scene_' + name, 'scene_' + name)
        if lines is None:
            return f'{name}: did not pass, see {record.WORK}/scene_{name}.log'
        (out / f'{name}.txt').write_text('\n'.join(lines) + '\n')
        print(f'{name}: passed, {len(lines)} clocks')
    with ThreadPoolExecutor(4) as pool:
        bad = [b for b in pool.map(one, names) if b]
    sys.exit('\n'.join(bad) or 0)


if __name__ == '__main__':
    main()
