"""Writes the result of README.md from linux.json. --check fails if the page is stale."""

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
BEGIN, END = '<!-- written by page.py -->\n', '<!-- end -->'
WORDS = (('right', 'The value of the sensor'), ('kept', 'The chip answers with a kept value'), ('wrong', 'A wrong value'), ('an error', 'An error'),
         ('cut', 'The sensor dies in this transfer: any value'), ('cut, an error', 'The sensor dies in this transfer: an error'),
         ('nothing to keep', 'The sensor was dead before two values had passed'))


def table():
    if not (HERE / 'linux.json').exists():
        return ['Not run yet.']
    d = json.loads((HERE / 'linux.json').read_text())
    a, b = d['standin'], d['nothing']
    rows = ['| What Linux gets | Reads, with the stand-in | Writes, with the stand-in | Reads, without | Writes, without |', '|---|---|---|---|---|']
    for word, text in WORDS:
        rows.append('| %s | %s |' % (text, ' | '.join('' if word in ('wrong', 'nothing to keep') and kind == 'writes' else str(r[kind].get(word, 0))
                                                     for r in (a, b) for kind in ('reads', 'writes'))))
    return rows + ['', 'The sensor died %d times in the first run and %d times in the second. An error takes Linux less time than an answer, so the two runs differ. The kernel is `%s`.' % (
        a['deaths'], b['deaths'], a['linux'])]


def main():
    page = HERE / 'README.md'
    text = page.read_text()
    head, rest = text.split(BEGIN)
    new = head + BEGIN + '\n' + '\n'.join(table()) + '\n\n' + END + rest.split(END)[1]
    if '--check' in sys.argv:
        sys.exit(new != text and 'demos/live-standin/README.md is stale: run page.py')
    page.write_text(new)


if __name__ == '__main__':
    main()
