"""Writes the result of README.md from linux.json and reload.json. --check fails if the page is stale."""

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
BEGIN, END = '<!-- written by page.py -->\n', '<!-- end -->'


def table():
    runs = [(title, json.loads((HERE / name).read_text())) for title, name in (('First run', 'linux-first.json'), ('Second run', 'linux.json')) if (HERE / name).exists()]
    control = json.loads((HERE / 'reload.json').read_text())

    def row(text, value):
        return '| %s | %s |' % (text, ' | '.join(value(r) for _, r in runs))
    rows = ['| Linux, with its own driver | %s |' % ' | '.join(title for title, _ in runs), '|---' * (len(runs) + 1) + '|',
            row('The engine got another program', lambda r: '**%s times**' % f"{r['swaps']:,}"),
            row('Temperatures as they have to be', lambda r: '**%d of %d**' % (r['readings_right'], r['readings'])),
            row('Limits that arrived as written', lambda r: '**%d of %d**' % (r['limits_right'], r['limits'])),
            row('Errors in the kernel log', lambda r: str(r['errors'])),
            row('Places where the old program was stopped', lambda r: '%d of 34' % len(r['places'])),
            row('SCL was held, in microseconds', lambda r: '%d to %d' % (r['held'][0] // 60, r['held'][2] // 60)),
            '', 'The control, where the new program is simply started: wrong or stuck in **%d of %d** trials. The kernel is `%s`.' % (
                control['bad'], control['trials'], runs[-1][1]['linux']),
            '', 'How often the old program was stopped before each bit, in the %s:' % runs[-1][0].lower(), '',
            '| Before bit | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |', '|---|---|---|---|---|---|---|---|---|']
    places = {(kind, bit): n for kind, bit, n in runs[-1][1]['places']}
    for kind, text in (('address', 'an address'), ('register', 'a register number'), ('data', 'a byte to the device'), ('data to the controller', 'a byte to the controller')):
        rows.append('| of %s | %s |' % (text, ' | '.join(str(places.get((kind, bit), 0)) for bit in range(7, -1, -1))))
    return rows + ['', '%d times it was at the ACK of the chip or the device, and %d times at the ACK of the controller.' % (
        places.get(('ACK', None), 0), places.get(('ACK of the controller', None), 0))]


def main():
    page = HERE / 'README.md'
    text = page.read_text()
    head, rest = text.split(BEGIN)
    new = head + BEGIN + '\n' + '\n'.join(table()) + '\n\n' + END + rest.split(END)[1]
    if '--check' in sys.argv:
        sys.exit(new != text and 'demos/live-swap/README.md is stale: run page.py')
    page.write_text(new)


if __name__ == '__main__':
    main()
