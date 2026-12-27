"""The drivers before and after each fix, from the public repositories of Zephyr and RIOT.

    python3 fetch.py BUILD_FOLDER [NAME...]  into BUILD_FOLDER/src/NAME/{before,after}
    python3 fetch.py --lock ZEPHYR_CLONE RIOT_CLONE     writes files.lock again

files.lock names each file with its commit and its SHA-256. A file with another
checksum stops the build. Zephyr is Apache-2.0 and RIOT is LGPL-2.1. No file of them
is in this repository.
"""

import hashlib
import pathlib
import subprocess
import sys
import time
import tomllib
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
LOCK = HERE / 'files.lock'
URL = 'https://raw.githubusercontent.com/%s/%s/%s'
REPOSITORY = {'zephyr': 'zephyrproject-rtos/zephyr', 'riot': 'RIOT-OS/RIOT'}
SHARED = {'drivers/rtc': ['rtc_utils.c', 'rtc_utils.h'], 'drivers/gpio': [], 'drivers/led': []}


def bugs(project=None):
    """Every bug of the two lists, or of one project."""
    rows = [dict(bug, project=name) for name, file in (('zephyr', 'bugs.toml'), ('riot', 'riot.toml'))
            for bug in tomllib.loads((HERE / file).read_text())['bug']]
    return [bug for bug in rows if project in (None, bug['project'])]


def own(path, bug):
    """Is this file the driver's own? Where drivers share a folder, only its one file is."""
    folder = bug['file'].rpartition('/')[0]
    return path == bug['file'] if folder in SHARED else path.startswith(folder + '/')


def lock(clones):
    def git(*command):
        return subprocess.run(['git', '-C', clone, *command], check=True, capture_output=True).stdout
    rows = []
    for bug in bugs():
        clone = clones[bug['project'] == 'riot']
        folder, _, name = bug['file'].rpartition('/')
        for side, revision in ('before', bug['commit'] + '^'), ('after', bug['commit']):
            commit = git('rev-parse', revision).decode().strip()
            files = git('ls-tree', '-r', '--name-only', commit, folder + '/').decode().split()
            wanted = [folder + '/' + f for f in [name, *SHARED[folder]]] if folder in SHARED else \
                [f for f in files if f.endswith(('.c', '.h')) and 'emul' not in f]
            if bug['project'] == 'riot':        # the driver's public header
                wanted.append('drivers/include/%s.h' % bug['name'])
            for path in wanted:
                digest = hashlib.sha256(git('show', '%s:%s' % (commit, path))).hexdigest()
                rows.append(' '.join([bug['name'], side, commit, digest, path]))
    LOCK.write_text('\n'.join(rows) + '\n')


def get(task):
    row, build, repositories = task
    name, side, commit, digest, path = row.split()
    place = build / 'src' / name / side / path
    if not place.exists() or hashlib.sha256(place.read_bytes()).hexdigest() != digest:
        for wait in 2, 8, 30, 60, 60, None:
            try:
                with urllib.request.urlopen(URL % (repositories[name], commit, path), timeout=60) as answer:
                    data = answer.read()
                break
            except OSError:
                if wait is None:
                    raise
                time.sleep(wait)
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit('fetch.py: %s at %s has another checksum' % (path, commit[:10]))
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes(data)
    return place


def main(build, names):
    rows = [row for row in LOCK.read_text().splitlines() if not names or row.split()[0] in names]
    repositories = {bug['name']: REPOSITORY[bug['project']] for bug in bugs()}
    with ThreadPoolExecutor(4) as pool:
        print('fetch.py: %d files, as in files.lock' % len(
            list(pool.map(get, [(row, pathlib.Path(build), repositories) for row in rows]))))


if __name__ == '__main__':
    lock(sys.argv[2:]) if sys.argv[1] == '--lock' else main(sys.argv[1], sys.argv[2:])
