"""Small checks of the second run and of the way back through it. No board is needed.

    python3 -m pytest demos/author/test_rewind.py
"""

import pathlib
import shutil
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rewind   # noqa: E402
import wire     # noqa: E402

CC = 'riscv64-unknown-elf-gcc'
pytestmark = pytest.mark.skipif(not shutil.which(CC), reason='no RISC-V compiler')

START = '''#line 1 "target.c"
__asm__(".section .init\\n.globl _start\\n_start: la sp, 0x8000\\n jal main\\n.globl finished\\nfinished: j finished\\n.text");
#define PINS (*(volatile unsigned int *)0x40000000)
static void pins(int scl, int sda) { PINS = !scl | !sda << 1; }
static void out(int bit) { pins(0, bit); pins(1, bit); pins(0, bit); }
static void start(void) { pins(1, 1); pins(1, 0); pins(0, 0); }
static void stop(void) { pins(0, 0); pins(1, 0); pins(1, 1); }
static void byte(unsigned char b) { for (int k = 0; k < 8; k++) { out(b >> 7); b <<= 1; } out(1); }
static void send(int reg, int v) { start(); byte(0x50 << 1); byte(reg); byte(v); stop(); }
static int get(int reg)
{
	int v = 0;
	start(); byte(0x50 << 1); byte(reg); start(); byte(0x50 << 1 | 1);
	for (int k = 0; k < 8; k++) { pins(0, 1); pins(1, 1); v = v << 1 | (PINS >> 1 & 1); }
	out(1); stop();
	return v;
}
#line 1 "program.c"
'''


def build(folder, text, level='-O1'):
    (folder / 'app.c').write_text(START + text)
    (folder / 'link.ld').write_text('SECTIONS { . = 0; .text : { *(.init) *(.text*) *(.rodata*) } '
                                    '.data : { *(.data*) *(.sdata*) *(.bss*) *(.sbss*) *(COMMON) } }')
    subprocess.run([CC, '-march=rv32imac_zicsr', '-mabi=ilp32', level, '-g', '-gno-statement-frontiers', '-nostdlib', '-ffreestanding', '-T', 'link.ld',
                    '-Wl,--no-warn-rwx-segments', '-Wl,--build-id=none', 'app.c', '-lgcc', '-o', 'app.elf'],
                   cwd=folder, check=True)
    return str(folder / 'app.elf')


def line(text, mark):
    return next(n for n, row in enumerate(text.split('\n'), 1) if mark in row)


def first(chain):
    return next(step for step in chain if step.makes)


W, R = (0x50, False), (0x50, True)


@pytest.mark.parametrize('level', ['-O0', '-O1', '-Os', '-O2'])
def test_the_line_that_computed_it(tmp_path, level):
    text = '''volatile int given = 5;
struct { int a, b; } kept;
__attribute__((noinline)) void plan(void)
{
	kept.b = given * 3 + 1;    /* here */
}
__attribute__((noinline)) void later(void) { send(7, kept.b); }
int main(void) { plan(); later(); return 0; }
'''
    run = rewind.Rewind(build(tmp_path, text, level), [(*W, 7, 0, 16)])
    assert run.problem is None
    chain = run.chain(run.bus.numbers[0])
    assert (first(chain).file, first(chain).line) == ('program.c', line(text, 'here'))


def test_a_table_and_the_row_of_it(tmp_path):
    text = '''volatile int which = 2;
const unsigned char codes[4] = {1, 2, 0x44, 8};   /* table */
int main(void)
{
	int row = which + 1 - 1;
	send(1, codes[row]);
	return 0;
}
'''
    run = rewind.Rewind(build(tmp_path, text), [(*W, 1, 0, 0x44)])
    step = first(run.chain(run.bus.numbers[0]))
    assert (step.kind, step.line) == ('table', line(text, '/* table */')) and 'codes, byte 2' in step.more


def test_only_the_wrong_bits_are_followed(tmp_path):
    text = '''volatile int one = 1, two = 2;
int main(void)
{
	int low = one * 5;                /* low */
	int high = two * 3;               /* high */
	send(1, low | high << 4);
	return 0;
}
'''
    run = rewind.Rewind(build(tmp_path, text, '-O0'), [(*W, 1, 0, 0x65)])
    lines = [s.line for s in run.chain(run.bus.numbers[0], right=0x64)]
    assert line(text, '/* low */') in lines and line(text, '/* high */') not in lines
    lines = [s.line for s in run.chain(run.bus.numbers[0], right=0x25)]
    assert line(text, '/* high */') in lines and line(text, '/* low */') not in lines


def test_a_byte_that_came_from_the_bus(tmp_path):
    text = '''int main(void)
{
	int old = get(3);
	send(3, old | 0x80);              /* sent */
	return 0;
}
'''
    elf = build(tmp_path, text)
    run = rewind.Rewind(elf, [(*R, 3, 0, 0x21), (*W, 3, 0, 0xA1)])
    assert run.problem is None
    assert run.chain(run.bus.numbers[1])[0].line == line(text, '/* sent */')
    assert 'byte' in rewind.Rewind(elf, [(*R, 3, 0, 0x22), (*W, 3, 0, 0xA1)]).problem


def test_another_byte_is_no_answer(tmp_path):
    elf = build(tmp_path, 'int main(void) { send(1, 2); send(3, 4); return 0; }\n')
    run = rewind.Rewind(elf, [(*W, 1, 0, 2), (*W, 3, 0, 5)])
    assert 'written 0x04' in run.problem and 'written 0x05' in run.problem
    with pytest.raises(rewind.Unknown):
        run.chain(run.bus.numbers[0])
    assert 'the recording has more' in rewind.Rewind(elf, [(*W, 1, 0, 2), (*W, 3, 0, 4), (*W, 5, 0, 6)]).problem


def test_the_wires_and_the_trace_give_the_same(tmp_path):
    """A full recording also has the addresses and the acknowledges."""
    items = [('S',), ('W', 0xA0, True), ('W', 1, True), ('W', 2, True), ('P',)]
    elf = build(tmp_path, 'int main(void) { send(1, 2); return 0; }\n')
    run = rewind.Rewind(elf, items, bus=wire.Recorded(items))
    assert run.problem is None and [row[5] for row in run.bytes()] == [2]


def test_the_register_number_has_an_author_too(tmp_path):
    text = '''const unsigned char registers[3] = {1, 9, 4};   /* table */
volatile int pin = 1;
int main(void)
{
	send(registers[pin], 2);
	return 0;
}
'''
    run = rewind.Rewind(build(tmp_path, text), [(*W, 9, 0, 2)])
    step = first(run.chain(run.pointer(run.bus.numbers[0]), right=4))
    assert (step.kind, step.line) == ('table', line(text, '/* table */'))


@pytest.mark.parametrize('level', ['-O0', '-O2'])
def test_a_wire_that_asks_for_the_top_bit_with_a_sign(tmp_path, level):
    """SPI by hand asks "is it negative" for each bit. The first run on SPI found no byte because of that."""
    text = '''#undef PINS
#define PINS (*(volatile unsigned int *) 0x40000000)
volatile int pin = 9;
int main(void)
{
	unsigned char b = pin * 5;              /* computed */
	for (int k = 0; k < 8; k++) {
		unsigned int low = b & 0x80 ? 0 : 2;
		PINS = low | 1;
		PINS = low;
		b <<= 1;
	}
	return 0;
}
'''
    run = rewind.Rewind(build(tmp_path, text, level), rewind.wire.Clocked([45]))
    assert run.problem is None
    assert any(step.line == line(text, '/* computed */') for step in run.chain(0))
