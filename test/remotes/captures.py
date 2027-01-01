"""The collection: which files are drawn, what is in them, and what IRMP reads from it.

Nothing of the collection is in this repository. fetch() gets it at one commit."""

import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
URL = 'https://github.com/Lucaslhm/Flipper-IRDB'
COMMIT = '677dcea60a8bcfb4071062bbb6bf518768505628'
FOLDER = os.environ.get('IRDB', os.path.join(HERE, 'build', 'Flipper-IRDB'))
DRAWN = 100
QUIET = 30e3            # us: a longer pause is cut down to this, for both readers
IDLE = 120e3            # us of an idle line after the last edge, for both readers


def fetch():
    if not os.path.isdir(os.path.join(FOLDER, '.git')):
        for command in (['init', '-q', FOLDER], ['-C', FOLDER, 'fetch', '-q', '--depth', '1', URL, COMMIT],
                        ['-C', FOLDER, 'checkout', '-q', 'FETCH_HEAD']):
            subprocess.run(['git', *command], check=True)
    at = subprocess.run(['git', '-C', FOLDER, 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip()
    if at != COMMIT:
        raise SystemExit('%s is at %s, not at %s' % (FOLDER, at, COMMIT))


def read(path):
    with open(os.path.join(FOLDER, path), 'rb') as f:
        return f.read()


def raws(path):
    """[(number of the button in the file, name, [us, ...])] of the raw captures: mark, space, mark, ..."""
    out, name, kind, n = [], None, None, -1
    for line in read(path).decode('utf-8', 'replace').splitlines():
        key, _, value = line.partition(':')
        key, value = key.strip(), value.strip()
        if key == 'name':
            name, kind, n = value, None, n + 1
        elif key == 'type':
            kind = value
        elif key == 'data' and kind == 'raw':
            out.append((n, name, [int(v) for v in re.findall(r'\d+', value)]))
    return out


def usable(us):
    """A capture that has an edge to play: no time is 0, and there is at least one mark."""
    return bool(us) and all(t > 0 for t in us)


def every():
    """All files outside _Converted_ with a raw capture, sorted by name."""
    out = []
    for folder, _, names in os.walk(FOLDER):
        for name in names:
            path = os.path.relpath(os.path.join(folder, name), FOLDER).replace(os.sep, '/')
            if name.endswith('.ir') and not path.startswith('_Converted_/') and raws(path):
                out.append(path)
    return sorted(out)


def order(paths):
    """The draw: the files by the SHA-256 of the commit, a space and the name. The first 100 are drawn."""
    return sorted(paths, key=lambda p: hashlib.sha256((COMMIT + ' ' + p).encode()).digest())


def edges(us):
    """The line of an infrared receiver module: [(level, us)], from the first mark on. Idle is 1, a mark is 0."""
    out = []
    for k, t in enumerate(us):
        out.append((k & 1, min(t, QUIET) if k & 1 else t))
    if not out[-1][0]:
        out.append((1, 0))
    out[-1] = (1, IDLE)
    return out


READER = r'''
import ctypes, json, sys
sys.path.insert(0, sys.argv[2])
from decoders.ir_irmp import irmp_library as binding
ctypes.CDLL(sys.argv[1], ctypes.RTLD_GLOBAL)
binding.IrmpLibrary._library_filename = lambda self: sys.argv[1]
irmp = binding.IrmpLibrary()
rate = irmp.get_sample_rate()
pulses, out = json.load(sys.stdin), []
with irmp:
    irmp.reset_state()
    at, n = 0, 0
    for level, us in [(1, 20000)] + pulses:
        at += us
        while n < at * rate / 1e6:
            n += 1
            if irmp._lib.irmp_add_one_sample(level) and irmp._lib.irmp_get_result_data(ctypes.byref(irmp._data)):
                d = irmp.get_result_data()
                out.append([d['proto_name'], d['address'], d['command'], d['repeat']])
print(json.dumps(out))
'''


def irmp(pulses, library=[]):
    """What IRMP reads: [(protocol, address, command, repeat)]. In a process of its own, because it keeps a state."""
    import json
    if not library:
        import decoders
        library += [subprocess.run([os.path.join(ROOT, 'scripts', 'irmp.sh')], check=True, capture_output=True, text=True).stdout.strip(),
                    os.path.dirname(os.path.dirname(decoders.__file__ or list(decoders.__path__)[0] + '/x'))]
    p = subprocess.run([sys.executable, '-c', READER, *library], input=json.dumps(pulses), capture_output=True, text=True)
    if p.returncode:
        return [('no answer: ' + (p.stderr.strip().splitlines() or ['signal %d' % -p.returncode])[-1][:80], 0, 0, False)]
    return [tuple(x) for x in json.loads(p.stdout)]
