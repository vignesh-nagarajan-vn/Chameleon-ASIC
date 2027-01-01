"""Writes the result of README.md from linux.json and reload.json. --check fails if the page is stale."""

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
BEGIN, END = '<!-- written by page.py -->\n', '<!-- end -->'


def table():
    if not (HERE / 'linux.json').exists():
        return ['Not run yet.']
    r, control = json.loads((HERE / 'linux.json').read_text()), json.loads((HERE / 'reload.json').read_text())
    places = {(kind, bit): n for kind, bit, n in r['places']}
    rows = ['| Linux, with its own driver | |', '|---|---|',
            '| The engine got another program | **%s times** |' % f"{r['swaps']:,}",
            '| Temperatures as they have to be | **%d of %d** |' % (r['readings_right'], r['readings']),
            '| Limits that arrived as written | **%d of %d** |' % (r['limits_right'], r['limits']),
            '| Errors in the kernel log (`%s`) | %d |' % (r['linux'], r['errors']),
            '| SCL was held, in microseconds | %d to %d, half of the times up to %d |' % tuple(c // 60 for c in (r['held'][0], r['held'][2], r['held'][1])),
            '| Control: the new program is simply started | wrong or stuck in **%d of %d** trials |' % (control['bad'], control['trials']),
            '', 'The old program was stopped at %d of the 34 places:' % len(places), '',
            '| Before bit | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |', '|---|---|---|---|---|---|---|---|---|']
    for kind in ('address', 'register', 'data', 'data to the controller'):
        rows.append('| of %s | %s |' % ({'address': 'an address', 'register': 'a register number', 'data': 'a byte to the device'}.get(kind, 'a byte to the controller'),
                                        ' | '.join(str(places.get((kind, bit), 0)) for bit in range(7, -1, -1))))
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
