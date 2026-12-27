"""The recordings on the page (playground/recordings/), judged outside it.

PYTHONPATH=tools:playground python3 playground/test_replays.py

For each recorded test, the compiled chip gets the recorded inputs, through the
module that the page uses, and must give the recorded outputs on every clock.
The page's reader must find the clocks and the SPI words that recording.py
finds. The comparison must be able to fail: one bent output bit is one
difference at its clock, and an instruction taken out shows on the pins."""
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import firmware
import record
import recording

DIST = Path("playground/dist/replays")


def words(entries):
    return [[a + k, w] for a, ws in recording.written(entries) for k, w in enumerate(ws) if a + k < 1024]


def main():
    files = sorted(recording.FOLDER.glob("*.rec"), key=lambda p: -p.stat().st_size)
    listed = re.findall(r"^\d+ \| (\w+) \| ", Path("docs/prereg/list.txt").read_text(), re.M)
    assert list(record.TESTS) == listed and {p.stem for p in files} == set(listed), "the list, record.TESTS and the files"
    assert not [t for t in record.TESTS.values() if "negative" in t], "a negative control is no exchange to show"
    jobs = min(4, os.cpu_count() or 1)          # each takes some hundred MB
    parts = [files[k::jobs] for k in range(jobs)]

    def node(part):
        return subprocess.run(["node", "playground/replay_run.mjs", *map(str, part)], check=True, capture_output=True,
                              text=True).stdout.splitlines()

    with ThreadPoolExecutor(jobs) as pool:
        runs = [json.loads(line) for lines in pool.map(node, parts) for line in lines]
    assert len(runs) == len(files)
    total = 0
    for run in runs:
        name = run["id"]
        entries, clocks = recording.unpack((recording.FOLDER / f"{name}.rec").read_bytes())
        unknown = [u for _, (*_v, u) in entries]
        assert not any(u & ~128 for u in unknown), f"{name}: an output other than MISO is unknown"
        assert run["masked"] == 0 or any(unknown), name
        assert run["compared"] == clocks - 1 and run["clocks"] == clocks, (name, run["clocks"], clocks)
        assert run["wrong"] == 0, f"{name}: {run['wrong']} clocks differ, the first is {run['first']}"
        assert run["words"] == words(entries), f"{name}: the page reads other SPI words"
        assert run["rows"], f"{name}: no pin moves"
        assert run["bent"] == [1, run["bent"][2], run["bent"][2]], (name, run["bent"])
        assert run["tried"][-1][1], f"{name}: no instruction matters, {run['tried']}"
        built = json.loads((DIST / f"{name}.json").read_text())
        assert built["programs"] == firmware.programs(name, entries)
        total += clocks - 1
    masked = sum(run["masked"] for run in runs)
    size = sum(p.stat().st_size for p in files)
    slow = max(runs, key=lambda run: run["seconds"])
    print(f"PASS {len(runs)} recorded chip tests: the compiled chip gives the recorded outputs on all {total} clocks, "
          f"{masked} of them without MISO · {size} bytes in all, the slowest ({slow['id']}, {slow['clocks']} clocks) {slow['seconds']:.1f} s")
    print(f"PASS a bent output bit is found at its clock in all {len(runs)}, and an instruction taken out shows in all {len(runs)}")


if __name__ == "__main__":
    main()
