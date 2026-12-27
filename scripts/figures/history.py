"""Firmware history and the sealed list, for the write-up (F12). Run from the
repository root, in a clone with the freeze tags:

    python scripts/figures/history.py

timeline.svg: the commit that added each program after the first freeze, from
git. sealed.svg: the state of every protocol on the sealed list, as
scripts/blind_score.py judges it from the saved CI results."""
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[1])]
from art import Figure, BLUE, TEAL, AMBER  # noqa: E402
import blind_score  # noqa: E402
import chip_modules  # noqa: E402
import prereg  # noqa: E402

GREY = '#5b6b7b'


def git(*args):
    return subprocess.check_output([os.environ.get('FIGURES_GIT', 'git'), *args], text=True)


def stamp(iso):
    return datetime.fromisoformat(iso).astimezone(timezone.utc).strftime('%b %d  %H:%M')


def listed():
    with open(blind_score.LIST, 'rb') as f:
        return prereg.parse(f.read().decode('utf-8'))[1]


def timeline(sealed, drawn):
    fmt = '--format=%h %aI'
    marks = [(git('log', '-1', fmt, ref).strip(), text) for ref, text in (
        ('rtl-freeze', 'tag rtl-freeze: hardware frozen'),
        ('rtl-freeze-2', 'tag rtl-freeze-2: hardware frozen again, with ISA v1.4'))]
    opening = git('log', '--diff-filter=A', fmt, '--', 'docs/prereg/list.txt').strip()
    if opening:
        marks.append((opening, 'the sealed list is opened'))
    rows = [(*m.split(), text, True) for m, text in marks]
    out = git('log', '--reverse', '--diff-filter=A', fmt, '--name-only', 'rtl-freeze..HEAD', '--',
              'programs/*.cham')
    later, first = {}, {}           # one row for each of the two big groups
    for line in out.splitlines():
        if line.startswith('programs/'):
            folder, name = line.split('/')[1], Path(line).stem
            group = 'the sealed list' if folder in sealed else 'the public draw' if folder in drawn else None
            if group:
                later[group] = later.get(group, 0) + 1
                first.setdefault(group, commit)
            elif folder != '_template':
                old = [r for r in rows if r[0] == commit[0] and not r[3]]
                if old:
                    rows[rows.index(old[0])] = (*commit, old[0][2] + ', ' + name, False)
                else:
                    rows.append((*commit, name, False))
        elif line:
            commit = tuple(line.split())
    rows += [(*first[g], f'{n} programs for protocols of {g}, from here on', False) for g, n in later.items()]
    rows.sort(key=lambda r: datetime.fromisoformat(r[1]))
    fig = Figure('Firmware written after the freeze',
                 'The commit that added each program   /   UTC, December 2026   /   from git',
                 92 + 30 * len(rows))
    for i, (rev, when, text, mark) in enumerate(rows):
        y = 92 + 30 * i
        if i + 1 < len(rows):
            fig.box(32, y - 5, 2, 30, '#bdcad4')
        fig.box(27, y - 11, 12, 12, AMBER if mark else TEAL)
        fig.label(56, y, stamp(when), size=14)
        fig.label(176, y, rev, BLUE, 14)
        fig.label(256, y, text, AMBER if mark else '#172d46', 14, bold=True)
    fig.save('timeline')


STATES = {'passed': ('✓', TEAL, '#e3f6f1'), 'failed': ('✗', AMBER, '#fbeee6'),
          'unfinished': ('…', BLUE, '#edf4fb'), 'not started': ('', GREY, '#f1f3f5')}


def sealed_list(rows):
    with open(chip_modules.MAKEFILE) as f:
        registered = chip_modules.blind(f.read())
    ci, notes = blind_score.load(blind_score.CI), blind_score.load(blind_score.NOTES)
    frozen = blind_score.same_since(prereg.TAG, ['hw', 'src'])
    states = [blind_score.judge(r[1], blind_score.gather(r[1], ci, notes, registered, frozen))[0]
              for r in rows]
    count = {s: states.count(s) for s in STATES}
    deep = -(-len(rows) // 4)
    fig = Figure(f"Sealed list   /   {count['passed']} of {len(rows)} passed",
                 'In list order, down each column   /   judged by scripts/blind_score.py from CI runs',
                 122 + 30 * deep)
    for i, (row, state) in enumerate(zip(rows, states)):
        mark, color, fill = STATES[state]
        x, y = 24 + 189 * (i // deep), 78 + 30 * (i % deep)
        fig.box(x, y, 183, 25, fill)
        fig.box(x, y, 3, 25, color)
        fig.label(x + 28, y + 17, row[0], GREY, 12, 'end')
        fig.label(x + 36, y + 17, row[1], size=13)
        fig.label(x + 172, y + 18, mark, color, 15, 'middle', True)
    x = 24
    for state, (mark, color, _) in STATES.items():
        fig.label(x, 78 + 30 * deep + 22, f'{mark} {count[state]} {state}'.strip(), color, 14, bold=True)
        x += 150
    fig.save('sealed')


if __name__ == '__main__':
    rows = listed()
    order = Path('docs/draw/order.txt').read_text(encoding='utf-8').splitlines()
    timeline({r[1] for r in rows}, {r.split(' | ')[1] for r in order if r and r[0] != '#'})
    sealed_list(rows)
