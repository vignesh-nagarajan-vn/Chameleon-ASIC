"""Loads one program into the chip on a Tiny Tapeout demo board, if the timing gate agrees.

    python3 bringup/load.py programs/uart_tx/uart_tx.cham
    python3 bringup/load.py my.cham --set div=32.5 --pads uio0=0 --inputs uio0 uio1 --allow device@12
    python3 bringup/load.py my.cham --allow-late --out loaded.py      # write the board's script, load nothing

First it asks formal/ontime/gate.py which pin edges can come late and who can cause it. If nobody allowed
one of them, it says why and loads nothing. The chip itself cannot refuse a program: it runs what it gets.
So this protects only whoever loads with this command.

What is loaded is what the gate looked at: the same words, settings and pins. They come from the program's chip
test, for a clock of 60 MHz, or from the command line. The files of step 1 in bringup/README.md must be on the
board. The chip is reset first, so one program runs at a time. Afterwards `mpremote resume repl` has `chip`, for
`asyncio.run(chip.push(0, [0x55]))`.

Exit code: 0 loaded, 1 refused because an edge can be late, 2 an error, or refused because the gate could not
follow every path. --allow-late loads in both cases of a refusal.
"""

import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'formal', 'ontime'), os.path.join(ROOT, 'tools')]

import gate  # noqa: E402
from chameleon import asm, host  # noqa: E402

PADS = ['ui%d' % n for n in range(5)] + ['uio%d' % n for n in range(8)]      # in the order of their input codes


def pad(name, kinds):
    found = re.fullmatch('(%s)([0-7])' % kinds, name)
    if not found or name in ('uo6', 'uo7', 'ui5', 'ui6', 'ui7'):
        raise SystemExit('no such pin for a program: ' + name)
    return found[1], int(found[2])


def writes(setup, engine, a):
    """[(address, words)] for the pins, filters and lanes of this setup."""
    out, x = [], setup.get('xbar')
    for p in setup['pads'] if a.pads or not x else ():
        name = p['pad'].replace('pin ', 'uio')          # a program without --pads: its eight pins are uio0 to uio7
        kind, n = pad(name, 'uo|uio')
        source = host.src_engine(engine, p['src'])
        enable = host.SRC_CONST1 if p['oe'] is None else host.src_engine(engine, p['oe'])
        out.append((host.xbar_out_addr(n), [host.route(source)]) if kind == 'uo' else
                   (host.xbar_bidir_addr(n), [host.route(source, enable, open_drain=p['od'])]))
    if x:
        if not a.pads:
            out += [(host.xbar_out_addr(n), [x['XO%d' % n]]) for n in range(6)]
            out += [(host.xbar_bidir_addr(n), [x['XB%d' % n]]) for n in range(8)]
        out += [(host.X_FILTER_UI, [x['XF_UI'], x['XF_UIO']]), (host.X_LANE_IN, [x['XL']])]
        out += [(host.lane_addr(int(n), 0), words) for n, words in setup['lanes'].items() if words]
    for name in a.inputs or ():
        pad(name, 'ui|uio')
    if a.inputs or not x:
        out.append((host.xbar_in_addr(engine), [host.input_selects([PADS.index(n) for n in a.inputs or PADS[5:]])]))
    else:
        out.append((host.xbar_in_addr(engine), [x['XI%d' % engine]]))
    return out


def script(judged, engine, a):
    """What the board runs: step 2 of bringup/README.md, then the program."""
    with open(os.path.join(ROOT, 'bringup', 'README.md'), encoding='utf-8') as f:
        step = re.search(r'\n## 2\. .*?```python\n(.*?)```', f.read(), re.S)[1]
    step = '\n'.join(line for line in step.splitlines() if 'selftest.run' not in line)
    step = step.replace(', selftest', '').replace('10_000_000', '60_000_000')
    assert 'selftest' not in step and '60_000_000' in step and 'chip = ' in step, 'bringup/README.md has changed'
    c = judged.setup['config']
    cfg = host.cfg_words(c, c['div'], **{k: c[k] for k in ('out_right', 'in_right', 'autopull', 'autopush', 'pull_bits', 'push_bits',
                                                          'side_base', 'out_base', 'in_base')})
    p = judged.program
    return f'''# Written by bringup/load.py: {os.path.basename(a.file)}, program {p.name}, on engine {engine}
try:
    tt
except NameError:
    from ttboard.demoboard import DemoBoard
    tt = DemoBoard()
{step}

async def load():
    await chip.identify()
    await chip.load({[w & 0xFFFFFFFF for w in judged.words]}, {p.base})
    for address, words in {writes(judged.setup, engine, a)}:
        await chip.write(address, words)
    await chip.configure({engine}, {cfg})
    await chip.start({engine})

asyncio.run(load())
print("{p.name} runs on engine {engine}")
'''


def main():
    ap = gate.arguments(__doc__)
    ap.add_argument('--inputs', nargs='+', metavar='PAD', help='what the input pins 0, 1, ... of the engine read, such as ui0 uio3')
    ap.add_argument('--engine', type=int, choices=range(4), help='0, or the one of the chip test')
    ap.add_argument('--allow-late', action='store_true', help='load it whatever the gate says')
    ap.add_argument('--out', metavar='FILE', help="write the board's script there, and do not touch a board")
    a = ap.parse_args()
    name = os.path.basename(a.file)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            judged = gate.Judged(a)
        setup = judged.setup
        engine = setup.get('engine', 0) if a.engine is None else a.engine
        if engine != setup.get('engine', engine) and not a.pads:
            raise SystemExit('its chip test uses engine %d. For another one say which pins: --pads and --inputs' % setup['engine'])
        text = script(judged, engine, a)
    except (asm.AsmError, OSError, ValueError, SystemExit) as e:
        print('NOT LOADED. %s' % e)
        return 2
    late = judged.late
    if judged.code:
        print('ALLOWED by --allow-late.' if a.allow_late else 'NOT LOADED.', end=' ')
        if judged.code == 2:
            print('The timing gate could not follow every path of %s: %s' % (name, judged.why))
        else:
            print(gate.reason(late[0], name))
            if late[1:]:
                print('The same kind of thing at line%s %s.' % ('s' if late[2:] else '', ', '.join(str(w['line']) for w in late[1:])))
        if not a.allow_late:
            one = ' '.join('%s@%d' % (x, w['line']) for w in late for x in w['who'] if x != 'itself')
            print('If that is fine, add %s--allow-late. Every wait and its deadline: python3 formal/ontime/gate.py %s' % (
                '--allow %s, or ' % one if one else '', a.file))
            print('The chip cannot refuse a program. It would run this one too.')
            return judged.code
    else:
        print('ON TIME. No pin edge of %s can be late for a reason that was not allowed.' % name)
    if setup.get('with'):
        print('Its chip test runs it together with %s. This loads only this one.' % ', '.join(k.split('#')[0] for k in setup['with'].values()))
    if setup.get('memory'):
        print('Its chip test also writes data to the memory: words at %s. This does not.' % ', '.join(sorted(setup['memory'], key=int)[:4]))
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(text)
        return 0
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'loaded.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        try:
            return 2 if subprocess.run(['mpremote', 'resume', 'run', path]).returncode else 0
        except FileNotFoundError:
            print('mpremote is not installed: python -m pip install mpremote')
            return 2


if __name__ == '__main__':
    sys.exit(main())
