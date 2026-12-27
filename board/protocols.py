#!/usr/bin/env python3
"""Protocols that MicroPython can load on the virtual board, and a reader for each.

    python3 board/protocols.py OUT [NAME...]     files OUT/NAME.mjs, for the page and for run.mjs --reader

NAME is ir_nec, lin and so on (tools/chameleon/protogen/known.py), or a number from 1 to 1000
(docs/random-protocols). Without a name it makes all 1,010. A file has the script for the
board, with the compiled program in it, and a circuit of judge/ that reads this one protocol,
as JavaScript (readers.ml). Only the pins of the program are changed: it sends on uio[0] and
listens there too.
"""
import base64
import concurrent.futures
import json
import os
import random
import re
import subprocess
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(ROOT, 'judge'), os.path.join(ROOT, 'tools')]
import sheets as export  # noqa: E402
try:
    import sigrokdecode  # noqa: F401
except ImportError:                     # known.py asks sigrok to read wires. Here only its sheets matter.
    sys.modules['chameleon.oracle'] = types.ModuleType('chameleon.oracle')
from chameleon import host  # noqa: E402
from chameleon.protogen import compiler, draw, known, sheet as sheets  # noqa: E402
if not hasattr(sys.modules['chameleon.oracle'], 'decode'):
    del sys.modules['chameleon.oracle']

READERS = os.path.join(HERE, 'build', 'readers')
KNOWN = dict(ir_nec='NEC infrared remote', ir_sirc='Sony SIRC infrared remote', ir_rc5='RC-5 infrared remote',
             dali='DALI lighting', dsi='DSI lighting', lin='LIN, cars', dmx512='DMX512, stage lights',
             sbus_futaba='S.Bus, model aircraft', cec='HDMI CEC', qi='Qi wireless charging')
FRAMES = 3


def beacon():
    with open(os.path.join(ROOT, 'docs', 'random-protocols', 'beacon.json'), encoding='utf-8') as f:
        return json.load(f)['randomness']


def sheet_of(name, key):
    """(title, sheet, a function that draws values for a frame)"""
    if name in KNOWN:
        sheet, values, _, _ = known.ALL[name]()
        return KNOWN[name], dict(sheet, chip_rate=sheet['chip_rate']), values

    def values(rng):
        p = sheets.payload(sheet)
        n = p['max'] if p['fixed'] else rng.randint(1, min(p['max'], 8))
        return [rng.randrange(1 << f['bits']) for f in sheet['fields'] if f['type'] == 'user'], \
            [rng.randrange(1 << p['bits']) for _ in range(n)]
    sheet = draw.draw(key, int(name))[0]
    return 'Invented protocol ' + name, sheet, values


def pins(build):
    """The host's writes, with uio[0] in place of uo[0] and ui[0]."""
    route, listen = host.xbar_out_addr(0), host.X_LANE_IN
    out, changed = [], 0
    for address, words in build.writes:
        if address == route:
            address, words = host.xbar_bidir_addr(0), [host.route(words[0], host.SRC_CONST1)]
            changed += 1
        elif address == listen:
            words = [host.lane_input_selects(lane1_p=host.in_pin_uio(0))]
            changed += 1
        out.append((address, words))
    assert changed == 2, 'the compiler routes its pins in another way'
    return out


def script(title, sheet, build, frames):
    with open(os.path.join(HERE, 'examples', 'protocol.py'), encoding='utf-8') as f:
        text = f.read()

    def packed(words):
        return base64.b64encode(b''.join(w.to_bytes(4, 'big') for w in words)).decode()
    writes = pins(build)
    (zero, program), rest = writes[0], writes[1:]
    assert zero == 0
    lines = [packed(program[i:i + 18]) for i in range(0, len(program), 18)]
    data = 'PROGRAM = (\n%s)\n' % ''.join('    "%s",\n' % line for line in lines)
    data += 'SETUP = (%s)\n' % ',\n         '.join(
        '(0x%04x, (%s,))' % (a, ', '.join('0x%x' % w for w in words)) for a, words in rest)
    data += 'FRAMES = (%s,)\n' % ',\n          '.join('(%s,)' % ', '.join(map(str, f)) for f in frames)
    data += 'VALUES, USERS = %d, %d\n' % (build.txin, build.users)
    head, tail = re.split(r'^PROGRAM = .*?^VALUES, USERS = [^\n]*\n', text, flags=re.M | re.S)
    return head.replace('TITLE', '%s, %s chips a second' % (title, format(round(sheet['chip_rate']), ',d'))) + data + tail


def one(job):
    name, key = job
    title, sheet, values = sheet_of(name, key)
    out = dict(name=name, title=title, sheet=sheets.text(dict(sheet, chip_rate=round(sheet['chip_rate'])), title),
               rate=sheet['chip_rate'])
    try:
        build = compiler.build(sheet)
    except compiler.DoesNotFit as e:
        return dict(out, refused=str(e)), None
    rng = random.Random('board/' + name)
    frames = [sheets.host_words(sheet, *values(rng)) for _ in range(FRAMES)]
    named = name if name in KNOWN else 'p' + name
    # The circuit reads a value of the sheet at a time, in the order of the wire: so do the words.
    return dict(out, frames=frames, code=script(title, sheet, build, frames), words=len(build.words)), \
        export.sexp(dict(sheet, chip_rate=round(sheet['chip_rate'])), named)


def main(out, *names):
    names, key = names or list(KNOWN) + [str(n) for n in range(1, 1001)], beacon()
    os.makedirs(out, exist_ok=True)
    with concurrent.futures.ProcessPoolExecutor() as pool:
        made = list(pool.map(one, [(n, key) for n in names], chunksize=4))
    text = subprocess.run([READERS], input=''.join(s + '\n' for _, s in made if s), capture_output=True, text=True, check=True).stdout
    circuits = dict(re.findall(r'^READERS\["(\w+)"\]=(.*?^\S*for\(;count>0.*?)$', text, re.M | re.S))
    size = 0
    for about, sheet in made:
        name = about['name']
        body = '// Generated by board/protocols.py. Do not edit.\nexport const about=%s;\n' % json.dumps(about)
        if sheet:
            body += 'export const reader=%s\n' % circuits[name if name in KNOWN else 'p' + name]
        with open(os.path.join(out, name + '.mjs'), 'w', encoding='utf-8') as f:
            size += f.write(body)
    refused = sum('refused' in a for a, _ in made)
    print('%s: %d protocols with a script and a reader, %d refused, %.1f MB' % (out, len(made) - refused, refused, size / 1e6))


if __name__ == '__main__':
    main(*sys.argv[1:])
