"""The mechanical part of the rule in list.md: which fixes a person has to read.

    git clone --filter=blob:none --no-checkout https://github.com/zephyrproject-rtos/zephyr
    git clone --filter=blob:none --no-checkout https://github.com/apache/nuttx
    git clone --filter=blob:none --no-checkout https://github.com/UncleRus/esp-idf-lib

    python3 demos/author/exam/candidates.py zephyr|nuttx|esp-idf-lib CLONE [--diffs]

The search is ../../real-bugs/candidates.py, and for Zephyr nothing of it is changed.
For the other two only the folders, the last commit and the first year differ.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / 'real-bugs'))
import candidates as first  # noqa: E402  the search of the first exam

START = {'zephyr': 122}                                 # the first exam read up to 121
OTHER = {
    'nuttx': ('7c0ce817d094c5057778864a26f546ae947c19a4',      # main on 2027-01-01
              ['drivers/' + d for d in 'sensors timers eeprom ioexpander leds power analog'.split()]),
    'esp-idf-lib': ('90374c67c5c6411553b35354e09ba75d917dddd3', ['components']),       # main on 2027-01-01
}


def main(project, clone, *options):
    if project in OTHER:
        first.UPTO, first.FOLDERS = OTHER[project]
        first.SINCE = '2010-01-01T00:00:00Z'            # as in riot.md
        one, first.one_driver = first.one_driver, lambda files: one(
            [f for f in files if not f[3].startswith('examples/')])
    for n, (commit, subject, path, size) in enumerate(first.candidates(clone), 1):
        if n < START.get(project, 1):
            continue
        date = first.git(clone, 'show', '-s', '--format=%cs', commit).strip()
        print('%3d %s %s %3d  %s  | %s' % (n, commit[:10], date, size, path, subject))
        if '--diffs' in options:
            print(first.git(clone, 'show', '--format=%b', commit, '--', path))


if __name__ == '__main__':
    main(*sys.argv[1:])
