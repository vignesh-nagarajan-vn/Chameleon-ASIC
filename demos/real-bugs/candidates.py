"""The mechanical part of the rule in list.md: which fixes in Zephyr's history
have to be read by a person at all.

    git clone --filter=blob:none --no-checkout https://github.com/zephyrproject-rtos/zephyr
    python3 demos/real-bugs/candidates.py ZEPHYR_CLONE [--diffs]
    python3 demos/real-bugs/candidates.py RIOT_CLONE --riot          for riot.md

Newest first, in the order of `git log` from UPTO. --diffs prints each commit in full.
"""

import re
import subprocess
import sys

UPTO = '475e36234317f55d8366e2942d2480e5bebf1ac1'       # Zephyr's main on 2026-12-27
SINCE = '2023-01-01T00:00:00Z'
FOLDERS = ['drivers/' + d for d in 'sensor rtc eeprom gpio led fuel_gauge adc dac'.split()]
MOST = 40                                               # lines added and removed in the .c file


def git(clone, *command, **more):
    return subprocess.run(['git', '-C', clone, *command], check=True, capture_output=True,
                          text=True, errors='replace', **more).stdout


def commits(clone):
    """(commit, subject, [(old blob, new blob, status, path)]) with "fix" in the subject."""
    text = git(clone, 'log', '--no-merges', '--since', SINCE, '--format=@%H %s', '--raw', '--no-renames',
               '--abbrev=40', '--full-diff', UPTO, '--', *FOLDERS)
    for block in re.split(r'^@', text, flags=re.M)[1:]:
        head, *rows = block.split('\n')
        commit, _, subject = head.partition(' ')
        if re.search('fix', subject, re.I):
            yield commit, subject, [parse(row) for row in rows if row.startswith(':')]


def parse(row):
    fields, path = row[1:].split('\t')
    _, _, old, new, status = fields.split()
    return old, new, status, path


def one_driver(files):
    """The one .c file outside the tests, or None. Headers, bindings and notes may change with it."""
    c = [f for f in files if f[3].endswith('.c') and not f[3].startswith(('tests/', 'samples/'))]
    if len(c) == 1 and c[0][2] == 'M' and c[0][3].startswith(tuple(d + '/' for d in FOLDERS)):
        return c[0]


def fetch(clone, blobs):
    """All of them at once. One at a time would take an hour."""
    have = git(clone, 'cat-file', '--batch-check', '--batch-all-objects', '--unordered').split()[::3]
    missing = sorted(set(blobs) - set(have))
    if missing:
        git(clone, '-c', 'fetch.negotiationAlgorithm=noop', 'fetch', '-q', 'origin', '--no-tags',
            '--no-write-fetch-head', '--recurse-submodules=no', '--filter=blob:none', '--stdin',
            input='\n'.join(missing) + '\n')


def candidates(clone):
    found = [(commit, subject, driver) for commit, subject, files in commits(clone)
             if (driver := one_driver(files))]
    fetch(clone, [blob for _, _, driver in found for blob in driver[:2]])
    for commit, subject, (old, new, _, path) in found:
        size = sum(map(int, git(clone, 'diff', '--numstat', old, new).split()[:2]))
        if size <= MOST and 'i2c' in git(clone, 'cat-file', 'blob', old):
            yield commit, subject, path, size


if __name__ == '__main__':
    clone = sys.argv[1]
    if '--riot' in sys.argv:
        UPTO, SINCE, FOLDERS = 'a7b03a00e71155571747de2b1cb6ff1e9cd9b4e8', '2010-01-01T00:00:00Z', ['drivers']
    for n, (commit, subject, path, size) in enumerate(candidates(clone), 1):
        date = git(clone, 'show', '-s', '--format=%cs', commit).strip()
        print('%3d %s %s %3d  %s  | %s' % (n, commit[:10], date, size, path, subject))
        if '--diffs' in sys.argv:
            print(git(clone, 'show', '--format=%b', commit, '--', path))
