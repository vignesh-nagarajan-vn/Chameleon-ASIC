"""Results of the workflow `draw attack` (docs/draw/README.md section 5).

    python scripts/draw_attack.py --fetch   # read the runs, save attack.json, print
    python scripts/draw_attack.py           # print the saved results as a table

For each module the newest finished run counts: seeds 2 to 4 with an exact
partner clock, seed 5 with a partner 1 % slow and seed 6 with one 1 % fast.
Every earlier failure is kept in the list below the table.
"""
import json
import os
import re
import subprocess
import sys

import blind_score
import draw_score
import evidence

SAVED = os.path.join(draw_score.DRAW, 'attack.json')
KINDS = ('2.0', '3.0', '4.0', '5.0.01', '6.-0.01')
TITLES = ('seed 2', 'seed 3', 'seed 4', 'seed 5, partner 1 % slow', 'seed 6, partner 1 % fast')


def fetch():
    out = blind_score.load(SAVED) or {'runs': {}}
    path = f'repos/{evidence.REPO}/actions/workflows/draw_attack.yaml/runs?per_page=100'
    for run in json.loads(evidence.gh(path))['workflow_runs']:
        # A cancelled run has only some of its results. docs/draw/README.md section 8 names the one there is.
        if run['status'] != 'completed' or run['conclusion'] == 'cancelled' or str(run['id']) in out['runs']:
            continue
        got = {}
        listing = json.loads(evidence.gh(
            f"repos/{evidence.REPO}/actions/runs/{run['id']}/artifacts?per_page=100"))
        for item in listing['artifacts']:
            z = evidence.artifact(run['id'], item['name'])
            for name in z.namelist() if z else []:
                mod, _, kind = name[len('attack-'):-len('.xml')].partition('.')
                tests = {t: r for c in blind_score.cases(z.read(name)).values()
                         for t, r in c.items()}
                got.setdefault(mod, {})[kind] = tests
        out['runs'][str(run['id'])] = dict(evidence.head(run), results=got)
    with open(SAVED, 'w', newline='\n') as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write('\n')


def code(sha, path):
    """The words of a program without its comments, as they were in a commit."""
    text = subprocess.run(['git', 'show', f'{sha}:{path}'], cwd=blind_score.ROOT, capture_output=True, text=True).stdout
    return [line for line in (re.sub(r';.*', '', x).split() for x in text.splitlines()) if line]


def outdated(mod, sha):
    """Programs whose code changed after this run."""
    return [p for p in draw_score.closure(mod)[1] if code(sha, p) != code('HEAD', p)]


def table():
    runs = sorted(blind_score.load(SAVED).get('runs', {}).items(), key=lambda r: int(r[0]))
    newest, failures = {}, []
    for _, run in runs:
        for mod, kinds in run['results'].items():
            newest[mod] = (run, kinds)
            failures += [f"- `{mod}` {TITLES[KINDS.index(k)]}: {t} ([run]({run['url']}))"
                         for k, tests in sorted(kinds.items()) for t, r in tests.items()
                         if r != 'pass']
    old = {}
    lines = ['| Protocol | ' + ' | '.join(TITLES) + ' |', '|---' * (len(TITLES) + 1) + '|']
    for row in draw_score.drawn():
        mod = draw_score.module(row[1])
        if mod in newest:
            run, kinds = newest[mod]
            if outdated(mod, run['sha']):
                old[row[1]] = outdated(mod, run['sha'])
            cells = [f"[{sum(r == 'pass' for r in t.values())} of {len(t)}]({run['url']})"
                     for t in (kinds.get(k, {}) for k in KINDS)]
            lines.append(f'| {row[1]} | ' + ' | '.join(cells) + ' |')
    note = [f'The code of {len(old)} of these protocols changed after their newest run here:', '',
            *(f"- `{k}`: {', '.join(p[len('programs/'):] for p in v)}" for k, v in old.items())] if old else \
        ['No program has changed its code since its newest run here.']
    lines += ['', *note]
    return '\n'.join(lines + ['', 'Failures in any of these runs:', ''] + (failures or ['- none']))


if __name__ == '__main__':
    if '--fetch' in sys.argv:
        fetch()
    print(table())
