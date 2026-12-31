"""Random protocols (docs/random-protocols): the draw, the judge and the compiler,
without the chip. The workflow `random protocols` runs them on the RTL."""
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

from chameleon.protogen import bench, compiler, draw, sheet as sheets, wire

NUMBERS = range(1, 121)


def drawn(n):
    return draw.draw('test', n)[0]


def runs(line):
    return line.replace('01', '0 1').replace('10', '1 0').split()


def test_draw_is_repeatable():
    assert drawn(7) == drawn(7) != drawn(8)
    assert {drawn(n)['code']['name'] for n in NUMBERS} >= {
        'nrz', 'nrzi', 'manchester', 'biphase', 'miller', 'pulse', 'machine'}


@pytest.mark.parametrize('n', NUMBERS)
def test_judge_reads_what_it_sends(n):
    """Also: no run without an edge is longer than the sheet promises, and no single
    damaged bit gets past a CRC or a parity bit."""
    s, rng = drawn(n), random.Random(n)
    idle = str(s['idle'])
    parity = s['wrap'] and s['wrap']['parity']
    strong = parity or any(f['type'] == 'crc' for f in s['fields'])
    for _ in range(4):
        user, payload = bench.values(s, rng)
        chips = wire.send(s, user, payload)
        *got, used = wire.receive(s, idle * 20 + chips + idle * 20)
        assert got == [user, payload]
        assert 0 <= 20 + len(chips) - used <= bool(s['stuff'])      # a last stuff bit stays unread
        assert max(map(len, runs(idle + chips))) <= sheets.max_run(s) == 10
        flip = rng.randrange(len(payload)), rng.randrange(sheets.payload(s)['bits'])
        bad = wire.send(s, user, payload, flip)
        assert bad != chips
        if strong:
            with pytest.raises(wire.Bad):
                wire.receive(s, idle * 20 + bad + idle * 400)


def test_crc_is_the_usual_one():
    """The check values of the CRC catalogue for the bytes '123456789'."""
    def check(width, poly, init, order, xorout):
        bits = ''.join(wire.wire_order(b, 8, order) for b in b'123456789')
        value = wire.crc(dict(bits=width, poly=poly, init=init, xorout=xorout), bits)
        return value if order == 'msb' else int(format(value, '0%db' % width)[::-1], 2)
    assert check(16, 0x1021, 0xFFFF, 'msb', 0) == 0x29B1
    assert check(8, 0x07, 0, 'msb', 0) == 0xF4
    assert check(32, 0x04C11DB7, 0xFFFFFFFF, 'lsb', 0xFFFFFFFF) == 0xCBF43926
    assert check(5, 0x05, 0x1F, 'lsb', 0x1F) == 0x19


def test_compiler_fits_or_says_why():
    refused = 0
    for n in NUMBERS:
        try:
            b = compiler.build(drawn(n))
            assert b.code < len(b.words) <= 1024
        except compiler.DoesNotFit as e:
            refused += 1
            assert str(e).split(':')[0] in ('speed', 'memory', 'gap')
    assert refused <= len(NUMBERS) // 8


def test_judge_of_the_wire_can_say_no():
    s, rng = drawn(3), random.Random(3)
    chip, idle = bench.CLOCK / s['chip_rate'], s['idle']
    frame = bench.values(s, rng)

    def edges(chips, stretch=1.):
        out, level = [(0, idle)], idle
        for i, c in enumerate(chips + str(idle)):
            if int(c) != level:
                level = int(c)
                out.append((round(1000 + i * chip * stretch), level))
        return out
    good = wire.send(s, *frame)
    assert bench.judge_sent(s, edges(good), [frame]) is None
    assert bench.judge_sent(s, edges(good), [frame, frame]) == 'a frame is missing'
    assert bench.judge_sent(s, edges(good, 1.01), [frame])
    bad = wire.send(s, frame[0], frame[1], (0, 0))
    assert bench.judge_sent(s, edges(bad), [frame])


def test_sigrok_reads_the_known_ones():
    """The judge's frames for ten protocols that exist, without the compiler."""
    pytest.importorskip('sigrokdecode')
    from chameleon.protogen import known
    for name in known.ALL:
        assert known.test_wire(name, random.Random(name)) is None, name


def test_the_thousand_are_the_ones_of_the_beacon():
    """The page of results is what the results say, and the website uses the same number."""
    root = Path(__file__).resolve().parents[2]
    folder = root / 'docs/random-protocols'
    subprocess.run([sys.executable, str(folder / 'round.py'), '--check'], check=True)
    key = json.loads((folder / 'beacon.json').read_text())['randomness']
    assert f"THOUSAND = '{key}'" in (root / 'playground/web/invent.js').read_text()
    rows = json.loads((folder / 'results.json').read_text())['rows']
    good, bad, no = (sum(r['result'] == kind for r in rows) for kind in ('pass', 'fail', 'refused'))
    assert f'{good} run, {bad} fail and {no} are too fast' in (root / 'playground/pages/invent-a-protocol.html').read_text()
    assert f'{no} of 1,000 protocols were too fast' in (root / 'playground/web/invent.js').read_text()


def test_example_for_readers():
    path = Path(__file__).resolve().parents[2] / 'docs/random-protocols/example.json'
    compiler.build(sheets.check(json.loads(path.read_text())))
