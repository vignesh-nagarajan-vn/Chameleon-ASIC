"""Results of the workflow `draw attack` (docs/draw/README.md section 5).

    python scripts/draw_attack.py --fetch   # read the runs, save attack.json, print
    python scripts/draw_attack.py           # print the saved results as a table

For each module the newest finished run counts: seeds 2 to 4 with an exact
partner clock, seed 5 with a partner 1 % slow and seed 6 with one 1 % fast.
Every earlier failure is kept in the list below the table.
"""
import json
import os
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


def table():
    runs = sorted(blind_score.load(SAVED).get('runs', {}).items(), key=lambda r: int(r[0]))
    newest, failures = {}, []
    for _, run in runs:
        for mod, kinds in run['results'].items():
            newest[mod] = (run, kinds)
            failures += [f"- `{mod}` {TITLES[KINDS.index(k)]}: {t} ([run]({run['url']}))"
                         for k, tests in sorted(kinds.items()) for t, r in tests.items()
                         if r != 'pass']
    lines = ['| Protocol | ' + ' | '.join(TITLES) + ' |', '|---' * (len(TITLES) + 1) + '|']
    for row in draw_score.drawn():
        mod = draw_score.module(row[1])
        if mod in newest:
            run, kinds = newest[mod]
            cells = [f"[{sum(r == 'pass' for r in t.values())} of {len(t)}]({run['url']})"
                     for t in (kinds.get(k, {}) for k in KINDS)]
            lines.append(f'| {row[1]} | ' + ' | '.join(cells) + ' |')
    return '\n'.join(lines + ['', 'Failures in any of these runs:', ''] + (failures or ['- none']))


if __name__ == '__main__':
    if '--fetch' in sys.argv:
        fetch()
    print(table())
