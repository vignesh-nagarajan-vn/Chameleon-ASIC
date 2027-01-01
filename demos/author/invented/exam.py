"""A protocol that a random number invented, learned from the wire, and then the line of C behind a byte.

    python3 demos/author/invented/exam.py [--key TEXT] [--first N] [--count 10] [--jobs 2] [--save FILE]

For each protocol:

  1. tools/chameleon/protogen/draw.py draws a data sheet. Protocols are left out if the payload is not
     made of bytes, if a processor at 60 MHz cannot move the pin that fast by hand, or if the learner does
     not learn it. All of them are counted.
  2. The chip hears the inventor's device, and the learner writes a data sheet from that
     (tools/chameleon/learn). Nobody else gets the inventor's one, but for the sender in step 3.
  3. A random C program (../random/randomc.py) computes values and sends them in this protocol, on the
     simulated microcontroller. Its sender (driver.c) was made from the inventor's data sheet.
  4. The chip records the edges, with a program that knows no protocol (learn/record.cham).
  5. invented.py gets the edges, the learned data sheet and the ELF file. For each value: is the
     first step that makes a value the line that the compiler notes?

The control: one chip of one frame is another one in the recording. Then there has to be no answer.
"""

import argparse
import concurrent.futures
import importlib.util
import json
import os
import pathlib
import random
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
AUTHOR = HERE.parent
sys.path[:0] = [str(HERE), str(AUTHOR / 'random'), str(AUTHOR), str(AUTHOR.parents[1] / 'tools')]
import listen                       # noqa: E402
import invented                     # noqa: E402
from chameleon import asm, host     # noqa: E402
from chameleon.learn import bench as school, record  # noqa: E402
from chameleon.protogen import draw as inventor, sheet as sheets, wire as sheet_wire  # noqa: E402

where = importlib.util.spec_from_file_location('random_exam', AUTHOR / 'random' / 'exam.py')
programs = importlib.util.module_from_spec(where)
where.loader.exec_module(programs)

B, CROSS = programs.B, programs.CROSS
FASTEST = 300_000                   # chips per second: 200 clocks for each
ENGINE = 2


def shape(sheet):
    """(units of payload in a frame, which of them has the value)"""
    p = sheets.payload(sheet)
    n = p['max'] if p['fixed'] else min(2, p['max'])
    return n, min(1, n - 1)


def rest(sheet):
    """Clocks: a line that is still for longer is between two messages"""
    return round(60e6 / sheet['chip_rate'] * max(sheet['gap'], sheets.max_run(sheet) + 1))


def header(sheet):
    code, stuff, wrap, white = sheet['code'], sheet['stuff'], sheet['wrap'], sheet['whiten']
    n, at = shape(sheet)
    kinds = ['const', 'user', 'length', 'payload', 'crc', 'sum', 'xor']
    chars = lambda s: '{%s}' % (', '.join(s) or '0')    # noqa: E731
    fields = ',\n\t'.join('{%s, %d, %d, %du, %du, %du, %d}' % (
        f['type'].upper(), f['bits'], f['order'] == 'lsb', f.get('value', f.get('add', f.get('init', 0))), f.get('poly', 0),
        f.get('xorout', 0), f.get('start', 0)) for f in sheet['fields'])
    return '\n'.join([
        'enum { %s };' % ', '.join(k.upper() for k in kinds),
        'struct word { unsigned char length, next, chips[14]; };',
        'struct field { int type, bits, lsb; unsigned int init, poly, xorout; int start; };',
        '#define CODE_BITS %d' % code['bits'], '#define START_STATE %d' % sheets.start_state(sheet), '#define HEAD_BIT %d' % sheets.head_bit(sheet),
        '#define STUFF_N %d' % (stuff['n'] if stuff else 0), '#define STUFF_KIND %d' % (['zeros', 'ones', 'both'].index(stuff['kind']) if stuff else 0),
        '#define WRAP_BEFORE_N %d' % len(wrap['before'] if wrap else ''), '#define WRAP_AFTER_N %d' % len(wrap['after'] if wrap else ''),
        '#define PARITY %d' % ([None, 'odd', 'even'].index(wrap['parity']) if wrap else 0),
        '#define WHITEN_BITS %d' % (white['width'] if white else 0), '#define WHITEN_POLY %du' % (white['poly'] if white else 0),
        '#define WHITEN_SEED %du' % (white['seed'] if white else 0), '#define WHITEN_MASK %du' % ((1 << white['width']) - 1 if white else 0),
        '#define HEAD_N %d' % len(sheet['head']), '#define FIELDS %d' % len(sheet['fields']), '#define IDLE %d' % sheet['idle'],
        '#define CHIP %d' % round(60e6 / sheet['chip_rate']), '#define LENGTH_HERE %d' % n, '#define AT %d' % at,
        '#define REST %d' % rest(sheet),
        'static const unsigned char head_chips[] = %s;' % chars(sheet['head']),
        'static const unsigned char wrap_before[] = %s, wrap_after[] = %s;' % (chars(wrap['before'] if wrap else ''), chars(wrap['after'] if wrap else '')),
        'static const struct word table[%d][%d] = {' % (len(code['table']), 1 << code['bits']),
        *('\t{%s},' % ', '.join('{%d, %d, %s}' % (len(c), after, chars(c)) for c, after in row) for row in code['table']), '};',
        'static const struct field fields[] = {\n\t%s};' % fields, 'static unsigned int first_unit[FIELDS];', ''])


def build(folder, level, out):
    programs.call(folder, CROSS + 'gcc', '-march=rv32imc_zicsr', '-mabi=ilp32', level, '-g', '-gno-statement-frontiers', '-w', '-ffreestanding',
                  '-nostdlib', '-fno-builtin', '-I', folder, '-I', AUTHOR / 'random', '-DLISTEN', '-T', AUTHOR.parent / 'wrong-bytes/link.ld',
                  '-Wl,--no-warn-rwx-segments', '-Wl,--wrap=main', AUTHOR.parent / 'wire-to-code/fw/start.S', 'app.c',
                  AUTHOR / 'random/end.c', HERE / 'driver.c', HERE / 'memory.c', '-lgcc', '-o', out)


def hear(harness, elf, folder, rest):
    """The edges of the wire as the chip stamped them: [(clock, level)], with the level before first.
    `rest`: a line that is still for longer, in clocks, is between two messages."""
    binary = folder / 'program.bin'
    subprocess.run([CROSS + 'objcopy', '-O', 'binary', str(elf), str(binary)], check=True)
    os.environ['DEVICE'] = 'author'
    board = listen.Board(str(harness), str(folder / 'lines.txt'), '0')
    program = asm.assemble_file(os.path.join(os.path.dirname(record.__file__), 'record.cham'))[0]
    level, stamps = program.labels['level'], program.labels['stamps']
    control, count = host.engine_addr(ENGINE, host.CONTROL), host.engine_addr(ENGINE, host.DEBUG0 + 1)
    board.write(program.base, program.words)
    board.write(host.xbar_in_addr(ENGINE), [host.input_selects([listen.CLOCK, None, None, None])])
    board.write(host.engine_addr(ENGINE, host.CFG0), host.cfg_words(program.config(), 0x100))
    board.call('l %s' % binary)
    board.call('i 20000')                   # the program waits 60,000 clocks with the wire at rest
    board.write(control, [host.CTRL_START])
    edges, now, moved = None, 0, 0
    while not now and board.clock < 3_000_000 or board.clock - moved < 3 * rest + 600_000:     # a long time without an edge is the end
        board.call('i 8000')
        was, now = now, board.read(count)[0]
        if now != was:
            moved = board.clock
        elif now > 300 and board.clock - moved > 1.5 * rest:        # between two messages there is time to empty the memory
            edges = take(board, edges, level, stamps, now)
            board.write(control, [host.CTRL_STOP])
            board.write(control, [host.CTRL_START])
            now, moved = 0, board.clock
    edges = take(board, edges, level, stamps, now)
    board.sim.stdin.close()
    board.sim.wait()
    return edges


def take(board, edges, level, stamps, count):
    first = board.read(level)[0] & 1
    edges = edges or [(0, first)]
    words = []
    while len(words) < count:
        words += board.read(stamps + len(words), min(64, count - len(words)))
    return edges + [(w, first ^ ~k & 1) for k, w in enumerate(words)]


def one(task):
    key, index = task
    row = dict(key=key, index=index)
    truth, _ = inventor.draw(key, index)
    if sheets.payload(truth)['bits'] != 8:
        return dict(row, out='its payload is not made of bytes')
    if truth['chip_rate'] > FASTEST:
        return dict(row, out='too fast for a pin that is moved by hand')
    recorder = record.Wire(school.simulators()[0])
    _, mine = school.learned(recorder, truth, '%s/%d' % (key, index))
    recorder.close()
    if mine is None or sheets.payload(mine)['bits'] != 8:
        return dict(row, out='not learned' if mine is None else 'learned with another width of the payload')
    began, seed, level = time.time(), 5000 + index, programs.LEVELS[index % 4]
    folder = B / 'invented' / ('%s-%d' % (key.replace(' ', '-'), index))
    folder.mkdir(parents=True, exist_ok=True)
    name, true = drawn(folder, '%s %d' % (key, index))
    (folder / 'sheet.h').write_text(header(truth))
    (folder / 'learned.json').write_text(json.dumps(mine))
    build(folder, level, 'program.elf')
    build(folder, '-O0', 'second.elf')
    edges = hear(B / 'obj/Vw2c_top', folder / 'program.elf', folder, rest(truth))
    (folder / 'edges.json').write_text(json.dumps(edges))
    n, at = shape(truth)
    row.update(seed=seed, level=level, code=truth['code']['name'], rate=truth['chip_rate'], text=sheets.text(truth), values=len(true), right=0, unknown=0, wrong=[], why=None,
               edges=len(edges) - 1)
    frames = [text for text, _ in invented.chips(edges, mine)]
    row['sent_right'] = [f.strip(str(truth['idle'])) for f in frames] == [sheet_wire.send(truth, [0] * sum(
        f['type'] == 'user' for f in truth['fields']), [value if k == at else register if k == 0 else 0 for k in range(n)]).strip(str(truth['idle']))
        for register, value, *_ in true]
    again = invented.Rewind(str(folder / 'second.elf'), edges, mine)
    units = [k for k, unit in enumerate(again.bus.units) if unit[1] == at]
    for k, (register, value, line, sender) in enumerate(true):
        try:
            if again.problem or k >= len(units):
                raise invented.rewind.Unknown(again.problem or 'not in the second run')
            first = next((step for step in again.chain(units[k]) if step.makes), None)
        except invented.rewind.Unknown as reason:
            row['unknown'] += 1
            row['why'] = str(reason)
            continue
        if first and (first.file, first.line) == ('app.c', line):
            row['right'] += 1
        else:
            row['wrong'].append([k, line, str(first)])
    r = random.Random('control %s %d' % (key, index))
    k = r.randrange(len(frames))            # the control
    p = r.randrange(20, len(frames[k]) - 14)
    row['noticed'] = compare(again, k, frames[k][:p] + '10'[int(frames[k][p])] + frames[k][p + 1:])
    row['seconds'] = round(time.time() - began, 1)
    return row


def compare(again, k, other):
    """The second run against a recording in which frame k is another one."""
    bus = again.bus
    was, bus.expected = bus.expected, bus.expected[:k] + [other] + bus.expected[k + 1:]
    bus.units, bus.sent = [], []
    try:
        bus.finish()
    except invented.Stop as problem:
        return 'message %d ' % (k + 1) in str(problem)
    finally:
        bus.expected = was
    return False


def drawn(folder, seed):
    for again in range(1000):
        name = '%s.%d' % (seed, again)
        rows = programs.truth(folder, programs.randomc.program(name), '-DLISTEN')
        if 20 <= len(rows) <= 60:
            return name, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--key', default='dev')
    parser.add_argument('--first', type=int, default=0)
    parser.add_argument('--count', type=int, default=10, help='how many protocols take the exam')
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--save')
    o = parser.parse_args()
    school.simulators()
    rows, index = [], o.first
    with concurrent.futures.ProcessPoolExecutor(o.jobs) as pool:
        while sum('out' not in r for r in rows) < o.count:
            for row in pool.map(one, [(o.key, index + k) for k in range(o.jobs)]):
                rows.append(row)
                print('%d: %s' % (row['index'], row.get('out') or '%s, %d chips/s, %s: %d of %d right, %d unknown, sent right %s, control %s, %.0f s %s' % (
                    row['code'], row['rate'], row['level'], row['right'], row['values'], row['unknown'], row['sent_right'], row['noticed'], row['seconds'],
                    row['why'] or '')), flush=True)
            index += o.jobs
    while sum('out' not in r for r in rows) > o.count:      # the last one was one too many
        rows.pop()
    done = [r for r in rows if 'out' not in r]
    print('%d protocols: %d of %d values have the right line, %d "I do not know", the control %d of %d. Left out: %d' % (
        len(done), sum(r['right'] for r in done), sum(r['values'] for r in done), sum(r['unknown'] for r in done),
        sum(r['noticed'] for r in done), len(done), len(rows) - len(done)))
    if o.save:
        pathlib.Path(o.save).write_text(json.dumps(rows, indent=1) + '\n')


if __name__ == '__main__':
    main()
