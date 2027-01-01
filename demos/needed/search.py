"""The public bugs that README.md says have to be read, newest first.

    python3 demos/needed/search.py zephyr|nuttx|riot|esp-idf-lib CLONE [--diffs]

The search for one changed driver is ../real-bugs/candidates.py. The words, the folders
and the number are the ones of README.md.
"""

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'real-bugs'))
import candidates as first  # noqa: E402

WORDS = re.compile(r'\b(stale|races?|racy|shared buffers?|overwrit(e|es|ing|ten)|clobber(s|ed|ing)?|out of sync|'
                   r'init(iali[sz]ation)? order|re-?entran(t|cy)|shadow(s|ed)?|cached)\b', re.I)
MOST = 15
UPTO = {
    'zephyr': '475e36234317f55d8366e2942d2480e5bebf1ac1',
    'nuttx': '7c0ce817d094c5057778864a26f546ae947c19a4',
    'riot': 'a7b03a00e71155571747de2b1cb6ff1e9cd9b4e8',
    'esp-idf-lib': '90374c67c5c6411553b35354e09ba75d917dddd3',
}


def commits(clone):
    """As in candidates.py, but by the words above in the whole message, not by "fix" in the subject."""
    text = first.git(clone, 'log', '--no-merges', '--since', '2010-01-01T00:00:00Z', '--format=@@@%H %s%n%b%n@@files',
                     '--raw', '--no-renames', '--abbrev=40', '--full-diff', first.UPTO, '--', *first.FOLDERS)
    for block in text.split('@@@')[1:]:
        message, _, rows = block.partition('\n@@files')
        commit, _, message = message.partition(' ')
        if WORDS.search(message):
            yield commit, message.split('\n')[0], [first.parse(row) for row in rows.split('\n') if row.startswith(':')]


def main(project, clone, *options):
    first.UPTO, first.FOLDERS = UPTO[project], ['components' if project == 'esp-idf-lib' else 'drivers']
    first.commits = commits
    for n, (commit, subject, path, size) in enumerate(first.candidates(clone), 1):
        if n > MOST:
            break
        print('%2d %s %s %3d  %s  | %s' % (n, commit[:10], first.git(clone, 'show', '-s', '--format=%cs', commit).strip(),
                                           size, path, subject))
        if '--diffs' in options:
            print(first.git(clone, 'show', '--format=%b', commit, '--', path))


if __name__ == '__main__':
    main(*sys.argv[1:])
