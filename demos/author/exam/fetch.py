"""The drivers before and after each fix, from the public repositories of the three projects.

    python3 fetch.py BUILD_FOLDER [NAME...]  into BUILD_FOLDER/src/NAME/{before,after}
    python3 fetch.py --lock ZEPHYR NUTTX ESP_IDF_LIB    three clones. Writes files.lock again

files.lock names each file with its commit and its SHA-256, and the loading and checking is
../../real-bugs/fetch.py. Zephyr and NuttX are Apache-2.0. The drivers of esp-idf-lib
are BSD or MIT. No file of them is in this repository.
"""

import hashlib
import pathlib
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from first import fetch as first  # noqa: E402  the first exam's

LOCK = HERE / 'files.lock'
REPOSITORY = {'zephyr': first.REPOSITORY['zephyr'], 'nuttx': 'apache/nuttx', 'esp-idf-lib': 'UncleRus/esp-idf-lib'}
# Folders that many drivers share, and the files in them that belong to all
SHARED = {**first.SHARED, 'drivers/adc': ['adc_context.h'],
          'drivers/sensors': [], 'drivers/ioexpander': []}
# The headers of NuttX that its drivers include, and the three I2C calls under them
NUTTX = ['include/nuttx/i2c/i2c_master.h', 'drivers/i2c/i2c_read.c', 'drivers/i2c/i2c_write.c',
         'drivers/i2c/i2c_writeread.c']
HEADERS = {
    'nx_lis2mdl': ['include/nuttx/sensors/' + f for f in ('lis2mdl.h', 'sensor.h', 'ioctl.h')] + ['include/nuttx/uorb.h'],
    'nx_mcp23x17': ['drivers/ioexpander/mcp23x17.h', 'include/nuttx/ioexpander/mcp23x17.h',
                    'include/nuttx/ioexpander/ioexpander.h'],
    'nx_tca64xx': ['drivers/ioexpander/tca64xx.h', 'include/nuttx/ioexpander/tca64xx.h',
                   'include/nuttx/ioexpander/ioexpander.h'],
    'nx_mpu60x0': ['include/nuttx/sensors/mpu60x0.h'],
}


def bugs(project=None):
    rows = tomllib.loads((HERE / 'bugs.toml').read_text())['bug']
    return [bug for bug in rows if project in (None, bug['project'])]


def own(path, bug):
    """Is this file the driver's own? Where drivers share a folder, only its one file is."""
    folder = bug['file'].rpartition('/')[0]
    return path == bug['file'] if folder in SHARED else path.startswith(folder + '/')


def lock(clones):
    rows = []
    for bug in bugs():
        def git(*command):
            return subprocess.run(['git', '-C', clones[list(REPOSITORY).index(bug['project'])], *command],
                                  check=True, capture_output=True).stdout
        folder, _, name = bug['file'].rpartition('/')
        for side, revision in ('before', bug['commit'] + '^'), ('after', bug['commit']):
            commit = git('rev-parse', revision).decode().strip()
            files = git('ls-tree', '-r', '--name-only', commit, folder + '/').decode().split()
            wanted = [folder + '/' + f for f in [name, *SHARED[folder]]] if folder in SHARED else \
                [f for f in files if f.endswith(('.c', '.h')) and 'emul' not in f]
            if bug['project'] == 'nuttx':
                wanted += HEADERS[bug['name']] + NUTTX
            for path in wanted:
                digest = hashlib.sha256(git('show', '%s:%s' % (commit, path))).hexdigest()
                rows.append(' '.join([bug['name'], side, commit, digest, path]))
    LOCK.write_text('\n'.join(rows) + '\n')


def main(build, names):
    rows = [row for row in LOCK.read_text().splitlines() if not names or row.split()[0] in names]
    repositories = {bug['name']: REPOSITORY[bug['project']] for bug in bugs()}
    with ThreadPoolExecutor(4) as pool:
        print('fetch.py: %d files, as in files.lock' % len(
            list(pool.map(first.get, [(row, pathlib.Path(build), repositories) for row in rows]))))


if __name__ == '__main__':
    lock(sys.argv[2:]) if sys.argv[1] == '--lock' else main(sys.argv[1], sys.argv[2:])
