#!/usr/bin/env python3
"""The second reader's tests on the frozen netlist. Reads a run of the workflow `second tests on the netlist` and
writes the result between two marks of docs/netlist-checks.md.

    python3 scripts/second_gates.py RUN [RUN...]   reads the jobs with gh, writes docs/evidence/second-gates.json and the page.
        A later run counts for a test that did not pass in an earlier one, and the page lists both
    python3 scripts/second_gates.py --check  the page fits the file, and the file has every test that exists now

A job is green only if every test in its name ran and passed, so the names of the green jobs are the list. For a
red job, the tests that its annotations name failed, and the others in it count as not shown."""
import json
import re
import subprocess
import sys
from pathlib import Path

import chip_modules

ROOT = Path(__file__).resolve().parent.parent
REPO = 'vignesh-nagarajan-vn/Chameleon-ASIC'
DATA, PAGE = ROOT / 'docs/evidence/second-gates.json', ROOT / 'docs/netlist-checks.md'
BEGIN, END = '<!-- second tests: begin, written by scripts/second_gates.py -->', '<!-- second tests: end -->'


def tests_of(part):
    module, _, names = part.partition('.')
    return [f'{module}.{n}' for n in names.split('+')]


def api(path):
    return json.loads(subprocess.run(['gh', 'api', path], capture_output=True, text=True, check=True).stdout)


def fetch(run):
    top = api(f'repos/{REPO}/actions/runs/{run}')
    jobs, page = [], 1
    while True:
        part = api(f'repos/{REPO}/actions/runs/{run}/jobs?per_page=100&page={page}')['jobs']
        jobs += part
        if len(part) < 100:
            break
        page += 1
    result, why = {}, {}
    for job in jobs:
        if '.' not in job['name']:
            continue
        good = job['conclusion'] == 'success'
        for test in tests_of(job['name']):
            result[test] = 'passed' if good else 'not shown'
        if not good:
            for note in api(f"repos/{REPO}/check-runs/{job['id']}/annotations"):
                test = f"{note.get('title')}.{note['message'].partition(':')[0]}"
                if test in result:
                    result[test], why[test] = 'failed', note['message'].partition(':')[2].strip()
    return {'run': run, 'attempt': top['run_attempt'], 'commit': top['head_sha'], 'status': top['status'], 'tests': dict(sorted(result.items())), 'why': why}


def join(runs):
    """The first run, and for each test that did not pass there what a later run says. Both stay in the file."""
    data = {'runs': [{k: r[k] for k in ('run', 'attempt', 'commit')} for r in runs], 'tests': dict(runs[0]['tests']), 'first': {}, 'why': {}}
    for r in runs:
        for test, state in r['tests'].items():
            if state != 'passed':
                data['first'].setdefault(test, [r['run'], state, r['why'].get(test, '')])
            if data['tests'].get(test) != 'passed':
                data['tests'][test] = state
    return data


def page(data):
    tests, modules = data['tests'], {t.split('.')[0] for t in data['tests']}
    passed, first = sum(v == 'passed' for v in tests.values()), data['first']
    link = lambda n: f'[run {n}](https://github.com/{REPO}/actions/runs/{n})'
    lines = [BEGIN, '', f'**The second reader\'s tests, without delays: {passed} of {len(tests)} pass** in CI',
             f'({link(data["runs"][0]["run"])}), from {len(modules)} modules',
             f'(`test_cross_*` and `test_blind_*`), on commit `{data["runs"][0]["commit"][:7]}`. The netlist is the frozen one, and',
             'its SHA-256 is compared first. A test counts only if it ran and passed there.', '']
    if first:
        lines += [f'{len(first)} did not pass at first. They ran once more, each alone' + (f' ({", ".join(link(r["run"]) for r in data["runs"][1:])})' if data['runs'][1:] else '') + ':', '',
                  '| Test | First | Why | Alone |', '| --- | --- | --- | --- |']
        lines += [f'| `{t}` | {state} | {why.replace("|", "/")} | {tests[t] if data["runs"][1:] else "not yet"} |' for t, (_, state, why) in sorted(first.items())] + ['']
    attempts = [r for r in data['runs'] if r['attempt'] > 1]
    lines += [f'Run {r["run"]} was started {r["attempt"]} times.' for r in attempts] + ([''] if attempts else [])
    return '\n'.join(lines + [END])


def main():
    if sys.argv[1] not in ('--check', '--write'):
        runs = [fetch(int(n)) for n in sys.argv[1:]]
        for r in runs:
            if r['status'] != 'completed':
                sys.exit(f'run {r["run"]} is {r["status"]}')
        DATA.write_text(json.dumps(join(runs), indent=1) + '\n')
    data, text = json.loads(DATA.read_text()), PAGE.read_text()
    now = {t for part in chip_modules.second() for t in tests_of(part)}
    for test in now - set(data['tests']):          # written after the runs, so the page says so
        data['tests'][test] = 'not run yet'
    if now != set(data['tests']):
        sys.exit(f'without a result: {sorted(now - set(data["tests"]))[:5]}, without a test: {sorted(set(data["tests"]) - now)[:5]}')
    new = re.sub(re.escape(BEGIN) + '.*?' + re.escape(END), lambda _: page(data), text, flags=re.S)
    if sys.argv[1] == '--check':
        sys.exit('docs/netlist-checks.md is stale' if new != text else 0)
    PAGE.write_text(new)
    print(page(data))


if __name__ == '__main__':
    main()
