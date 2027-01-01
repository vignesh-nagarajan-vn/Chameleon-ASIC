"""Writes the tables of README.md from the saved results. Nobody types a number.

    python3 demos/live-repair/page.py            write
    python3 demos/live-repair/page.py --check    fail if the page is stale
"""

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent


def saved(name):
    return json.loads((HERE / name).read_text())


def products():
    rows = ['| | Bugs | The place of the bug is right | Every setting as with the repaired driver | Every byte on the bus as well |', '|---|---|---|---|---|']
    for title, name in (('New bugs, by the rule', 'new'), ('The bugs I made it with, no exam', 'old')):
        some = saved('products-%s.json' % name)
        rows.append('| %s | %d | **%d of %d** | **%d** | %d |' % (title, len(some), sum(r['place'] for r in some), len(some),
                                                                sum(r['settings'] for r in some), sum(r['bytes'] for r in some)))
    new = saved('products-new.json')
    rest = [r for r in new if not r['settings']]
    return rows + [
        '', 'Of the %d new bugs whose settings are not all right:' % len(rest), '',
        '- In %d the repaired driver sends the byte to another register (%s). A value can be changed in the wire, and a byte cannot be sent somewhere else.' % (
            sum(r['other_place'] for r in rest), ', '.join('`%s`' % r['name'] for r in rest if r['other_place'])),
        '- In %d another place is wrong as well, so one repair is not enough (%s).' % (
            sum(not r['other_place'] for r in rest), ', '.join('`%s`' % r['name'] for r in rest if not r['other_place'])),
        '', 'In %d of the %d the device is left with the same values even without a repair, so PLACE and SETTINGS say nothing there (%s).' % (
            sum(not r['bug_shows'] for r in new), len(new), ', '.join('`%s`' % r['name'] for r in new if not r['bug_shows']))]


def linux():
    d = saved('linux.json')
    rows = ['| | Reads | Linux prints the true temperature | 64 degrees too high | Errors in the kernel log |', '|---|---|---|---|---|']
    for title, kind in (('With the repair', 'repair'), ('Without', 'nothing')):
        r = d[kind]
        rows.append('| %s | %s | **%s** | %s | %d |' % (title, f"{r['reads']:,}", f"{r['right']:,}", f"{r['lied']:,}", r['errors']))
    return rows + ['', 'The kernel is `%s`. The temperatures had %d different values.' % (d['repair']['linux'], d['repair']['different'])]


def main():
    page, text = HERE / 'README.md', (HERE / 'README.md').read_text()
    for name, rows in (('products', products()), ('linux', linux())):
        begin, end = '<!-- %s: written by page.py -->\n' % name, '<!-- end of %s -->' % name
        head, rest = text.split(begin)
        text = head + begin + '\n' + '\n'.join(rows) + '\n\n' + end + rest.split(end)[1]
    if '--check' in sys.argv:
        sys.exit(text != page.read_text() and 'demos/live-repair/README.md is stale: run page.py')
    page.write_text(text)


if __name__ == '__main__':
    main()
