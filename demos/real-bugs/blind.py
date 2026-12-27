#!/usr/bin/env python3
"""The blind readers: an AI gets the symptom of a bug and the tool, and names a line.

    python3 blind.py FOLDER     the folders the readers got: a task and gdb.sh for each bug
    python3 blind.py --write    scores the answers of blind.toml, and writes the table of blind.md
    python3 blind.py --check    fails if that table is stale

An answer is right if the fix changes this very line of the file before the fix.
Nothing less counts. The same goes for the control, a reader with the source and no tool. The lines of the fix come from results.json."""
import json
import pathlib
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
PAGE = HERE / 'blind.md'
START, END = '<!-- table: blind.py --write -->\n', '\n<!-- end of table -->'
GDB = '''#!/bin/bash
[ -f "$1" ] || { echo "gdb.sh COMMANDS_FILE"; exit 1; }
cp "$1" "$(dirname "$0")/session-$(date +%%s).gdb"
PORT=%d python3 %s/run.py --gdb "$(realpath "$1")" %s 2>&1 | grep -v "^warning\\|^Loading\\|^Transfer"
'''


def readers():
    return tomllib.loads((HERE / 'blind.toml').read_text())


def task(reader):
    text = PAGE.read_text().split('````text\n')[1].split('\n````')[0]
    for word, value in (('BASE', '%08x' % (0xC0000000 + (reader['device'] << 16))), ('SYMPTOM', reader['symptom']), ('SHEET', reader['sheet'])):
        assert word in text
        text = text.replace(word, value)
    return text + '\n'


def right(reader, results, key='answer'):
    path, _, line = reader[key].rpartition(':')
    return int(line) in results[reader['name']]['fixed'].get(path, [[]])[0]


def table(found, results):
    rows = ['| Bug | What the reader was told | Sessions | The line it named | Changed by the fix? | The control, by reading alone | Changed by the fix? |', '|---|---|---|---|---|---|---|']
    for r in found:
        rows.append('| `%s` | %s | %d | %s | **%s** | %s | **%s** |' % (
            r['name'], r['symptom'], r['sessions'], r['answer'].split('/')[-1], 'Yes' if right(r, results) else 'No',
            r['reading'].split('/')[-1], 'Yes' if right(r, results, 'reading') else 'No'))
    hits, control = (sum(right(r, results, key) for r in found) for key in ('answer', 'reading'))
    return '\n'.join([*rows, '', 'With the tool, **%d of %d** named a line that the fix changes. By reading alone, **%d of %d**.' % (
        hits, len(found), control, len(found))])


def main(arguments):
    found, results = readers()['reader'], json.loads((HERE / 'results.json').read_text())
    if arguments and arguments[0] in ('--write', '--check'):
        text = PAGE.read_text()
        head, _, rest = text.partition(START)
        _, end, tail = rest.partition(END)
        assert end, 'blind.md has no place for the table'
        fresh = head + START + table(found, results) + END + tail
        if arguments[0] == '--write':
            PAGE.write_text(fresh)
        elif fresh != text:
            print('blind.py: the table of blind.md is STALE. Run blind.py --write')
            return 1
        return 0
    if len(arguments) != 1:
        sys.exit(__doc__)
    for n, reader in enumerate(found):
        folder = pathlib.Path(arguments[0]).resolve() / reader['name']
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'README.md').write_text(task(reader))
        (folder / 'gdb.sh').write_text(GDB % (9700 + 10 * n, HERE, reader['name']))
        (folder / 'gdb.sh').chmod(0o755)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
