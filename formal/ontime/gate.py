"""Says before loading which edges of a program can come late, who can cause it, and by when the host must answer.

    python3 formal/ontime/gate.py programs/uart_tx/uart_tx.cham
    python3 formal/ontime/gate.py my.cham --set div=32.5 out_base=2 --pads uo0=2 --rest 12 --allow device

It reads the file and its settings, follows every path, and prints a verdict. It loads nothing, and the chip
would take the program anyway. bringup/load.py asks it and then loads. Exit code: 0 on time, 1 something can be late that was not allowed, 2 open or an error.

An edge that can be late is an error unless it is allowed:
  --rest LINE...    lines at which no frame is running, so that a wait may be as long as it likes
  --allow WHO...    device, engine, lane, host, data, memory; or WHO@LINE for one line
For a program of this repository the settings are those of its chip test, and the waits that its protocol allows
(verdicts/, each with a source) need no flag. --strict leaves these out.
"""

import argparse
import os
import sys

import explorer
import library
import predict
from chameleon import asm
from timing import Timing

MHZ = 60
FRAME = 682         # clocks of an SPI frame that writes one word at 5 MHz (link.py)
RESET = {'div': 1.0, 'out_right': 1, 'in_right': 1, 'pull_bits': 32, 'push_bits': 32, 'autopull': 0, 'autopush': 0,
         'side_base': 0, 'out_base': 0, 'in_base': 0}
WHO = {'host': 'the host', 'device': 'the other device', 'engine': 'another engine', 'lane': 'the lane',
       'itself': 'its own pin', 'data': 'a time or a value from the data', 'memory': 'a word in memory'}


def us(clocks):
    return '%.3g us' % (clocks / MHZ)


def settings(p, a, key):
    """(setup, where it is from). Settings of the chip test, changed by what the command line says."""
    chosen = library.read('chosen.json')
    if key in chosen and not a.plain:
        s, source = dict(chosen[key]), chosen[key]['source']
        s['config'] = dict(s['config'])
    else:
        c = dict(RESET, entry=p.entry, wrap_bottom=p.wrap_bottom, wrap_top=p.wrap_top, side_count=p.side_count, div=256)
        s = {'base': p.base, 'config': c, 'filters': [0] * 8, 'input_from': ['device'] * 8,
             'pads': [{'pad': 'pin %d' % k, 'src': k, 'oe': k, 'od': False} for k in range(8)]}
        source = 'reset values of the chip'
    for item in a.set:
        k, v = item.split('=')
        if k not in s['config']:
            raise SystemExit('unknown setting ' + k)
        s['config'][k] = round(float(v) * 256) if k == 'div' else int(v, 0)
        source += ', ' + item
    if a.pads:
        s['pads'] = []
        for item in a.pads:
            pad, v = item.split('=')
            pin, *more = v.split(':')
            enable = next((x for x in more if x != 'od'), 'on' if pad.startswith('uo') and pad[2:].isdigit() else pin)
            s['pads'].append({'pad': pad, 'src': int(pin), 'oe': None if enable == 'on' else int(enable), 'od': 'od' in more})
    return s, source


def find(path, name):
    full = os.path.abspath(path)
    folder = os.path.join(os.path.abspath(library.ROOT), 'programs') + os.sep
    short = full[len(folder):].replace(os.sep, '/') if full.startswith(folder) else None
    programs = asm.assemble_file(full)
    hit = [p for p in programs if name in (None, p.name)]
    if len(hit) != 1:
        raise SystemExit('name one program: ' + ', '.join(p.name for p in programs))
    return hit[0], '%s#%s' % (short, hit[0].name) if short else None


def allowed(w, a, words):
    """Why this wait may be long, or None."""
    line = w['line']
    if line in a.rest:
        return 'no frame runs here (--rest)'
    left = [x for x in w['who'] if x not in a.allow and '%s@%d' % (x, line) not in a.allow]
    if not left or left == ['itself']:
        return 'allowed by the command line' if w['who'] != ['itself'] else 'its own pin'
    v = words.get(str(line))
    if left == ['host'] and v and v['verdict'] == 'allowed' and not a.strict:
        return 'the protocol allows it (%s)' % v['place']
    return None


def report(tm, a, words, lanes):
    """Prints the verdict and returns the waits that are not allowed."""
    line, bad, asked = tm.lines, [], set()
    feeds = tm.feeds(lanes)
    dead = {}
    for d in tm.deadlines():
        dead.setdefault(d['to'], []).append(d)
    for n, w in sorted(tm.waits.items()):
        w = dict(w, line=line[n])
        after = tm.after(n)
        loses = w['how'] in ('goes on without a word', 'drops the word')
        feed = n in feeds and w['who'] != ['lane']
        if not after and not loses and not feed and 'host' not in w['who']:
            continue
        why = allowed(w, a, words)
        bites = bool(after) or loses or feed
        mark = '  ok ' if why or not bites else 'LATE '
        if mark == 'LATE ':
            bad.append({'line': w['line'], 'text': tm.text(n), 'who': w['who'], 'how': w['how'] if loses else None,
                        'edges': sorted({line[int(e[:-1])] for e in after}), 'lane': feed})
            asked |= set(w['who'])
        print('%sline %d: %s   %s %s' % (mark, w['line'], tm.text(n), w['how'] if loses else 'waits for',
                                         '(the host is late)' if loses else ' and '.join(WHO[x] for x in w['who'])))
        if after:
            lines = sorted({line[int(e[:-1])] for e in after})
            lo = min(r[0] for r in after.values())
            print('       then edges at line%s %s%s, the first one %d clocks after the wait' % (
                's' if len(lines) > 1 else '', ', '.join(map(str, lines[:8])), ' ...' if len(lines) > 8 else '', lo))
        if feed:
            s = feeds[n]
            print('       then bits for a lane' + (': it runs empty if the wait takes more than %d clocks' % s if s is not None and s >= 0 else
                                                  ', which runs empty meanwhile'))
        if why:
            print('       ' + why)
        elif bites and tm.place(n) == 'rest':
            print('       the pads are at the levels of the first wait here. If no frame runs, say --rest %d' % w['line'])
        rows = dead.get(n, []) if 'host' in w['who'] else []
        for table, text in (('take1', 'the next word must be there %s (%d clocks) after the one before was taken'),
                            ('take2', 'with two words sent ahead: %s (%d clocks)'),
                            ('give2', 'a word must be read %s (%d clocks) after it came')):
            best = [d['clocks'] for d in rows if d['table'] == table]
            if best:
                m = min(best)
                print('       ' + text % (us(m), m) + (', shorter than one SPI frame' if m < FRAME else ''))
    if asked & {'device', 'engine', 'lane'}:
        print('If it is the purpose of the program to follow %s, say --allow %s' % (
            ' and '.join(WHO[x] for x in sorted(asked) if x != 'host'), ' '.join(x for x in sorted(asked) if x != 'host')))
    return bad


def reason(w, name):
    """What is wrong with one wait of report(), in a sentence."""
    start = 'Line %d of %s (%s) ' % (w['line'], name, w['text'])
    if w['how'] == 'drops the word':
        return start + 'throws a word away if the host reads late.'
    if w['how']:
        return start + 'goes on without a word if the host is late.'
    edges, more = ', '.join(map(str, w['edges'][:4])), ' and more' if len(w['edges']) > 4 else ''
    return start + 'waits for %s. If that takes too long, %s.' % (
        ' or '.join(WHO[x] for x in w['who']), ' and '.join(
            ['the pin edges at line%s %s%s come late' % ('s' if len(w['edges']) > 1 else '', edges, more)] * bool(edges)
            + ['a lane runs out of bits'] * w['lane']) or 'the program stands still')


def arguments(doc):
    """The command line. load.py adds to it."""
    ap = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file')
    ap.add_argument('--program', help='if the file has more than one')
    ap.add_argument('--set', nargs='+', default=[], metavar='NAME=VALUE', help='engine settings, such as div=32.5')
    ap.add_argument('--pads', nargs='+', metavar='PAD=PIN[:ENABLE|:on][:od]')
    ap.add_argument('--rest', nargs='+', type=int, default=[], metavar='LINE')
    ap.add_argument('--allow', nargs='+', default=[], metavar='WHO[@LINE]')
    ap.add_argument('--strict', action='store_true', help='do not use the verdicts of this repository')
    ap.add_argument('--plain', action='store_true', help='start from the reset values, not from the chip test')
    return ap


class Judged:
    """A program with its settings, and what the gate says. `code` is the exit code, `late` has the waits that
    nobody allowed, and `words` are the ones that were looked at, so the ones to load."""

    def __init__(self, a):
        self.code, self.late, self.why = 2, [], None
        p, self.key = find(a.file, a.program)
        setup, source = settings(p, a, self.key)
        self.setup = setup
        if p.base != setup['base']:
            p = library.program(self.key, setup['base'] - p.base)
        self.program, self.words = p, list(p.words)
        for at, w in setup.get('patched', {}).items():
            self.words[int(at, 0) - p.base] = w
        old = library.read('library.json').get(self.key, {})
        try:
            cert, ex, _ = explorer.certificate(self.key or p.name, self.words, p.base, library.config(setup), library.pads(setup),
                                               setup['filters'], shared=set(old.get('shared', ())))
        except explorer.Open as e:
            self.why = str(e)
            print('OPEN: not every path could be followed: %s' % e)
            return
        tm = Timing(cert, {p.base + i: n for i, n in enumerate(p.src_lines)}, setup['input_from'])
        print('%s: every path followed, %d states. DIV %g. Settings: %s' % (p.name, len(cert['states']), setup['config']['div'] / 256, source))
        self.late = report(tm, a, predict.verdicts().get(self.key, {}), setup.get('lanes'))
        if ex.widened:
            print('     some values were forgotten on the way, so the real times can be longer than the ones above')
        n = len(self.late)
        print('LATE: %d place%s can hold up an edge or lose a word, and nobody allowed it' % (n, '' if n == 1 else 's') if n
              else 'ON TIME: no edge can be late for a reason that was not allowed')
        self.code = 1 if n else 0


def main():
    try:
        return Judged(arguments(__doc__).parse_args()).code
    except (asm.AsmError, OSError) as e:
        print('ERROR: %s' % e)
        return 2


if __name__ == '__main__':
    sys.exit(main())
