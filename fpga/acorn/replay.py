#!/usr/bin/env python3
"""Play recordings on one board, with the control before and after, and keep what the board said.

    replay.py NAME OUT.json PACK...

NAME is the board, as `ssh` knows it (ACORN_SSH holds the command, "ssh" if it is not set). The
packs come from record.py and stay compressed (.zst) on the way. The board runs `chamhost -`.

The control: 20 recordings of these packs, each with one output bit changed at a random place.
The board has to report each at that clock."""

import json
import os
import random
import re
import shlex
import struct
import subprocess
import sys

HOST = 'Uploads/chameleon/fpga/acorn/build/chamhost'
SSH = shlex.split(os.environ.get('ACORN_SSH', 'ssh'))
LINE = re.compile(r'(\S+) clocks (\d+) wrong (\d+) first (\d+) want (\w+) got (\w+) entries (\d+) stalls (\d+) s ([\d.]+)')


def unpacked(path):
    return subprocess.run(['zstd', '-dcq', path], stdout=subprocess.PIPE, check=True).stdout if path.endswith('.zst') else open(path, 'rb').read()


def recordings(path):
    """(name, entries) of each recording that its own bench passed."""
    data, at = unpacked(path), 0
    judged = json.load(open(re.sub(r'(\.zst)?$', '', path) + '.json'))
    while at < len(data):
        size, = struct.unpack_from('<H', data, at)
        name = data[at + 2:at + 2 + size].decode()
        n, = struct.unpack_from('<I', data, at + 2 + size)
        at += 6 + size
        if judged[name]['judge']:
            yield name, data[at:at + 9 * n]
        at += 9 * n


def pack(name, entries):
    return struct.pack('<H', len(name)) + name.encode() + struct.pack('<I', len(entries) // 9) + entries


def play(board, stream):
    run = subprocess.run([*SSH, board, 'zstd -dcq | ' + HOST + ' -'], stdout=subprocess.PIPE,
                         input=subprocess.run(['zstd', '-3qc'], input=stream, stdout=subprocess.PIPE, check=True).stdout)
    text = run.stdout.decode()
    rows = {}
    for name, *numbers, seconds in LINE.findall(text):
        clocks, wrong, first, want, got, entries, stalls = numbers
        rows[name] = dict(clocks=int(clocks), wrong=int(wrong), stalls=int(stalls), seconds=float(seconds))
        if int(wrong):
            rows[name].update(first=int(first), want=want, got=got)
    if not text.endswith('end\n'):
        print('%s: the run broke off' % board, file=sys.stderr)
    return rows


def plant(entries, r):
    """One output bit of one entry changed. Returns the clock where it starts."""
    n = len(entries) // 9
    k = r.randrange(n // 10, n)
    clock = sum(int.from_bytes(entries[9 * j + 5:9 * j + 9], 'little') >> 1 for j in range(k))
    bit = r.randrange(24)
    changed = bytearray(entries)
    changed[9 * k + bit // 8] ^= 1 << bit % 8
    length = int.from_bytes(entries[9 * k + 5:9 * k + 9], 'little') >> 1
    return bytes(changed), clock, length, bit


def control(board, chosen, r):
    planted, stream = {}, b''
    for name, entries in chosen:
        changed, clock, length, bit = plant(entries, r)
        planted[name] = (clock, length, bit)
        stream += pack(name, changed)
    said, rows = play(board, stream), []
    for name, (clock, length, bit) in planted.items():
        row = said.get(name, {})
        found = (row.get('first') == clock and row.get('wrong') == length
                 and int(row['want'], 16) ^ int(row['got'], 16) == 1 << bit)
        rows.append(dict(name=name, clock=clock, clocks=length, bit=bit, found=found))
    return rows


def main(board, out, *paths):
    r = random.Random('control ' + board)
    everything = [item for path in paths for item in recordings(path)]
    small = [item for item in everything if len(item[1]) < 9 * 60000]
    chosen = [r.sample(small, min(20, len(small))) for _ in range(2)]
    before = control(board, chosen[0], r)
    rows, stream, expected = {}, b'', {}
    for name, entries in everything:
        stream += pack(name, entries)
        expected[name] = sum(int.from_bytes(entries[j + 5:j + 9], 'little') >> 1 for j in range(0, len(entries), 9))
    rows = play(board, stream)
    after = control(board, chosen[1], r)
    for name, clocks in expected.items():
        row = rows.setdefault(name, dict(clocks=0, wrong=None))
        row['pass'] = row['clocks'] == clocks and row['wrong'] == 0
    caught = [sum(c['found'] for c in part) for part in (before, after)]
    result = dict(board=board, packs=[os.path.basename(p) for p in paths], control=dict(before=before, after=after), rows=rows)
    with open(out, 'w', newline='\n') as f:
        json.dump(result, f, separators=(',', ':'))
    bad = [n for n, row in rows.items() if not row['pass']]
    print('%s: %d of %d recordings, %d clocks, control %d + %d of %d + %d%s' % (
        board, len(rows) - len(bad), len(rows), sum(row['clocks'] for row in rows.values()), *caught, len(before), len(after),
        ', NOT: ' + ' '.join(bad[:12]) if bad else ''), flush=True)
    return bool(bad) or caught != [len(before), len(after)]


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
