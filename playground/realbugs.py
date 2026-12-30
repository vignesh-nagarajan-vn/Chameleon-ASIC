"""The bugs that others made and repaired, for the first picture of the website.

    python3 playground/realbugs.py BUILD     after demos/real-bugs/run.sh and export.py

Takes the recordings that demos/real-bugs/export.py wrote, and the drivers from
its BUILD folder, and writes playground/web/bug-NAME.json. It adds the whole
functions of the call stack, so that a visitor can guess, and leaves out what the
page does not show. SAW is the only text written by hand here, from the message of
each fix. test_code.mjs compares the result with demos/real-bugs/web.
"""

import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAW = {
    'lp5562': ('LED chip', 'An LED should go off. It lights up at full brightness.'),
    '2smpb_02e': ('sensor', 'A pressure sensor should average 16 samples for each reading. It takes only one.'),
    'pcf8563': ('clock', 'A clock is set to the year 2026. The chip should get the digits 26.'),
}
PAUSE = 4                           # a message before the wrong one may have this many bytes
LONGEST = 34                        # lines of one function, around the line in question


def function(rows, line):
    """(first line, text) of the function around a line. Zephyr's style: it ends at a
    brace in the first column, and the head comes after an empty line."""
    end = next(n for n in range(line, len(rows)) if rows[n].startswith('}')) + 1
    start = next(n for n in range(line - 1, -1, -1) if rows[n].startswith('{'))
    while start and rows[start - 1].strip() and not rows[start - 1].startswith(('}', '#', ' */')):
        start -= 1
    if end - start > LONGEST:       # a long one: the lines around it, but its line not always in the middle
        start = max(start, line - LONGEST * 3 // 5)
        end = min(end, start + LONGEST)
    return start + 1, '\n'.join(rows[start:end])


def short(run):
    """The recording without the message before, if that one is long."""
    first = next(k for k, part in enumerate(run['parts']) if part[2] == 'stop')
    data = sum(part[2] == 'data' for part in run['parts'][:first])
    if data >= run['at'] or data <= PAUSE:
        return {key: run[key] for key in ('edges', 'parts', 'at', 'held')}
    a = run['parts'][first][1]
    return dict(edges=[[0, run['edges'][a][1]]] + run['edges'][a + 1:], at=run['at'] - data, held=run['held'],
                parts=[[p[0] - a, p[1] - a, *p[2:]] for p in run['parts'][first + 1:]])


def page(name, build):
    bug = json.loads((ROOT / 'demos/real-bugs/web' / (name + '.json')).read_text(encoding='utf-8'))
    device, saw = SAW[name]
    place, = bug['runs']['bug']['places']
    rows = (build / 'src' / name / 'before' / bug['file']).read_text(encoding='utf-8').split('\n')
    pieces = {function(rows, frame[2]) for frame in place['stack'] if frame[1] == bug['file']}
    subject = subprocess.run(['gh', 'api', 'repos/zephyrproject-rtos/zephyr/commits/' + bug['fix']['commit'], '--jq', '.commit.message'],
                             capture_output=True, text=True, check=True, encoding='utf-8').stdout.split('\n')[0]
    inner = next(frame for frame in place['stack'] if frame[3] == 'driver')
    return dict(
        {key: bug[key] for key in ('recorded', 'zephyr', 'driver', 'file', 'line', 'register', 'right', 'wrong',
                                   'score', 'best', 'up', 'license', 'authors')},
        ours=subprocess.run(['git', 'log', '-1', '--format=%H', '--', 'demos/real-bugs/board.c'], capture_output=True, text=True, check=True).stdout.strip(),
        saw=saw, index=bug['index'], device=dict(address=bug['device'], name=device),
        pieces=[dict(first=first, source=source) for first, source in sorted(pieces)],
        stack=[frame[:4] for frame in place['stack']],
        variables={k: re.sub(r"^(\d+) '.*'$", r'\1', re.sub(r'\s+', ' ', v)) for k, v in inner[4].items()},
        fix=dict(url=bug['fix']['url'], subject=subject, diff=bug['fix']['diff']),
        runs={side: short(run) for side, run in bug['runs'].items()})


def main(build):
    for name in SAW:
        out = ROOT / 'playground/web' / f'bug-{name}.json'
        with open(out, 'w', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps(page(name, pathlib.Path(build)), separators=(',', ':'), ensure_ascii=False) + '\n')
        print(out.name, out.stat().st_size, 'bytes')


if __name__ == '__main__':
    main(sys.argv[1]) if len(sys.argv) == 2 else sys.exit(__doc__)
