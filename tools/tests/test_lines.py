"""The random C programs of demos/wire-to-code/lines, and the truth about them.
No chip here: this checks what the chip's run is compared with."""

import os
import re
import shutil
import sys

import pytest

pytest.importorskip('sigrokdecode')     # the workflow `proofs` runs without it
LINES = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'demos', 'wire-to-code', 'lines')
sys.path.insert(0, LINES)
import lines  # noqa: E402
import randomc  # noqa: E402

DEMO = lines.DEMO
needs_gcc = pytest.mark.skipif(not shutil.which('gcc'), reason='no gcc')

# Written by hand, and so are the lines below it
APP = """\
#include "parts.h"
static void \x02(outer)(unsigned int at)
{
\tcalls++;
\tSTORE(at,
\t      7);
\ti2c_reg_write_byte\x01(bus, EEPROM, at,
\t\tgive\x01(3));
}

int main(void)
{
\ti2c_reg_write_byte\x01(bus, EEPROM, 0x1f, 1);
\tfor (int i = 0; i < 2; i++) {
\t\touter\x01(i);
\t}
\ti2c_burst_write\x01(bus, EEPROM, 0x1e,
\t\tblock, 3);
\tfinished\x01();
}
""".replace('\x02(outer)', 'outer\x02')
PARTS = """\
#include "parts.h"
unsigned int calls;
uint8_t block[3] = {4, 5, 6};
unsigned int give\x02(unsigned int n)
{
\ti2c_burst_read\x01(bus, SENSOR, n, block, 1);
\treturn block[0];
}
"""
HEADER = """\
#define EEPROM 0x50
#define SENSOR 0x48
#define STORE(at, value) i2c_reg_write_byte\x01(bus, EEPROM, at, value)
extern const struct device i2c0;
static const struct device *const bus = &i2c0;
extern uint8_t block[3];
unsigned int give\x03(unsigned int n);
void finished(void);
"""
BY_HAND = [
    ('w', 0x50001F, 1, ['main:app.c:13']),
    ('w', 0x500000, 7, ['main:app.c:15', 'outer:app.c:5']),
    ('r', 0x480300, 80, ['main:app.c:15', 'outer:app.c:8', 'give:parts.c:6']),
    ('w', 0x500000, 80, ['main:app.c:15', 'outer:app.c:7']),
    ('w', 0x500001, 7, ['main:app.c:15', 'outer:app.c:5']),
    ('r', 0x480300, 80, ['main:app.c:15', 'outer:app.c:8', 'give:parts.c:6']),
    ('w', 0x500001, 80, ['main:app.c:15', 'outer:app.c:7']),
    ('w', 0x50001E, 80, ['main:app.c:17']),
    ('w', 0x50001F, 5, ['main:app.c:17']),
    ('w', 0x500018, 6, ['main:app.c:17']),          # the page ends
]


@needs_gcc
def test_the_compiler_says_which_line(tmp_path, monkeypatch):
    monkeypatch.setattr(randomc, 'program', lambda seed: {'app.c': APP, 'parts.c': PARTS, 'parts.h': HEADER})
    found = lines.truth(str(tmp_path), 0)
    assert [(e['kind'], e['address'], e['value'], e['stack']) for e in found] == BY_HAND


def test_no_mark_moves_a_line():
    for seed in range(40):
        target, host = randomc.sources(seed, False), randomc.sources(seed, True)
        for name in target:
            assert not re.search('[\x00-\x08@]', target[name] + host[name])
            assert target[name].count('\n') == host[name].count('\n')
        assert target == randomc.sources(seed, False)


@needs_gcc
def test_a_program_is_not_trivial(tmp_path):
    name, entries = lines.draw(str(tmp_path), 1)
    assert lines.BYTES[0] <= len(entries) <= lines.BYTES[1]
    assert len({e['stack'][-1] for e in entries}) > 3
    assert (name, entries) == lines.draw(str(tmp_path), 1)


def test_a_wrong_answer_is_seen():
    true = dict(kind='w', address=5, value=6, calls=7, stack=['main:app.c:3', 'save:app.c:9'])
    zephyr = ['i2c_write:include/zephyr/drivers/i2c.h:1544']
    said = dict(true, stack=true['stack'] + zephyr, byte=1)
    assert lines.same(said, true)
    for wrong in dict(value=1), dict(address=1), dict(kind='r'), dict(calls=6), dict(stack=true['stack'][:1] + zephyr), \
            dict(stack=['main:app.c:3', 'save:app.c:10'] + zephyr):
        assert not lines.same({**said, **wrong}, true)
    # The line can be right although a caller is wrong
    said['stack'] = ['main:app.c:4', 'save:app.c:9'] + zephyr
    assert lines.same(said, true, stack=False) and not lines.same(said, true)
    said['stack'] = ['main:app.c:3', 'save:app.c:10'] + zephyr
    assert not lines.same(said, true, stack=False)


def test_the_numbers_we_quote_are_those_of_the_run():
    def read(*path):
        with open(os.path.join(DEMO, *path)) as f:
            return f.read()
    run, plain = read('lines', 'results.txt').split('again with --plain')
    row = re.compile(r'^seed (\d+) (-O\w): (\d+) of (\d+) lines, (\d+) stacks, (\d) of 2 stops', re.M)
    rows = [(int(s), level, *map(int, more)) for s, level, *more in row.findall(run)]
    assert sorted(r[0] for r in rows) == list(range(1, 101))
    right, of, stacks, stops = (sum(r[k] for r in rows) for k in (2, 3, 4, 5))
    assert '**%d of %d bytes traced to the right line**, in 100 programs' % (right, of) in read('README.md')
    assert '| **%d of %d** | **%d** |' % (right, of, stacks) in read('README.md')
    assert '%d of the 200 stops' % stops in read('README.md')
    for level in lines.LEVELS:
        some = [r for r in rows if r[1] == level]
        assert '| `%s` | %d | %d of %d | %d |' % (level, len(some), *(sum(r[k] for r in some) for k in (2, 3, 4))) in read('README.md')
    assert '%d of %d bytes</a>' % (right, of) in read('..', '..', 'playground', 'pages', 'real-bugs.html')
    again = [tuple(map(int, (s, *more[:3]))) for s, _, *more in row.findall(plain)]
    assert sorted(s for s, *_ in again) == sorted(r[0] for r in rows if r[4] < r[3])
    assert all(line == of == stack for _, line, of, stack in again)
