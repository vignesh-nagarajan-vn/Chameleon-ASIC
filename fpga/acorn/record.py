#!/usr/bin/env python3
"""Records all pins of the chip in simulation, for the replay on an FPGA (README.md).

    record.py random FIRST LAST OUT     the random protocols that passed (docs/random-protocols)
    record.py recordings OUT            signals of real devices (test/recordings). SHARD=0/4 takes a quarter
    record.py tests OUT MODULE...       modules of chip tests of test/, in Icarus
    record.py list FILE...              what is in a file

Every run is judged as always, by the bench that it comes from. OUT gets the recordings, and OUT.json
says for each one whether the judge passed it, how many clocks it has and how many changes of the pins.

A host that waits for the chip asks for the level of a FIFO again and again. That changes nothing in the
chip, but would be most of the recording. So a run is made twice. The first time is the normal one.
The second time does the same at the same clocks, but leaves those questions out, and is recorded.
The benches themselves are not changed: this file adds a few lines to a copy of their C++.
JOBS sets how many simulations run at a time."""
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
# make cannot work under a path with a space, so a link to this folder is used as it was typed
TEST = os.path.join(os.environ['PWD'] if os.path.exists(os.path.join(os.environ.get('PWD', ''), 'src', 'chameleon.v'))
                    else ROOT, 'test')
BUILD = os.environ.get('RECORD_BUILD') or os.path.join(os.path.expanduser('~'), '.cache', 'chameleon', 'record')
TOP = 'tt_um_vignesh_nagarajan_vn_chameleon'
JOBS = int(os.environ.get('JOBS', os.cpu_count() or 1))
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'test', 'recordings'), os.path.join(ROOT, 'test', 'realrate')]


def compiled(source, name, *changes):
    """A bench with lines added, as a program."""
    text = open(source).read()
    for old, new in (('#include "verilated.h"', '#include "verilated.h"\n#include "trace.h"\nstatic PinTrace pins;'),
                     *changes):
        assert text.count(old) == 1, (source, old)
        text = text.replace(old, new)
    out = os.path.join(BUILD, name)
    os.makedirs(out, exist_ok=True)
    exe, cpp = os.path.join(out, 'V' + TOP), os.path.join(out, name + '.cpp')
    parts = [os.path.join(ROOT, 'src', 'chameleon.v'), os.path.join(ROOT, 'demos', 'jtag-gdb', 'rtl', 'sram_macro.v'),
             os.path.join(HERE, 'trace.h')]
    if os.path.exists(exe) and open(cpp).read() == text and all(os.path.getmtime(p) < os.path.getmtime(exe) for p in parts):
        return exe
    open(cpp, 'w').write(text)
    open(os.path.join(out, 'trace.h'), 'w').write(open(parts[2]).read())
    subprocess.run(['verilator', '--cc', '--exe', '--build', '-j', '4', '-O3', '--x-assign', 'fast', '--x-initial', 'fast',
                    '-Wno-fatal', '-Wno-lint', '-Wno-style', '-Wno-TIMESCALEMOD', '-Wno-MULTIDRIVEN', '--top-module', TOP,
                    '-Mdir', out, '-CFLAGS', '-O3', *parts[:2], cpp], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return exe


def bench_exe():
    return compiled(
        os.path.join(ROOT, 'tools', 'chameleon', 'protogen', 'bench.cpp'), 'bench',
        ('  top->clk = 0;\n  top->eval();\n', '  top->clk = 0;\n  top->eval();\n  pins.sample(top);\n'),
        ('static Words read(int address, int count) {\n', '''static FILE *statuses = getenv("PIN_STATUS") ? fopen(getenv("PIN_STATUS"), getenv("PIN_TRACE") ? "r" : "w") : nullptr;
static Words read_(int address, int count);
static Words read(int address, int count) {
  bool status = (address & 0xff3f) == 0x1022 && count == 1;
  if (status && getenv("PIN_TRACE")) {
    unsigned v;
    if (fscanf(statuses, "%u", &v) != 1) abort();
    run(792);
    return {v};
  }
  Words w = read_(address, count);
  if (status) fprintf(statuses, "%u\\n", w[0]);
  return w;
}
static Words read_(int address, int count) {
'''))


def harness_exe():
    return compiled(os.path.join(ROOT, 'test', 'realrate', 'harness.cpp'), 'harness',
                    ('  top->clk = 0;\n  top->eval();\n', '  top->clk = 0;\n  top->eval();\n  pins.sample(top);\n'))


def entries(path):
    """[(name, entries, clocks)] of a file."""
    result = []
    with open(path, 'rb') as f:
        while head := f.read(2):
            name = f.read(struct.unpack('<H', head)[0]).decode()
            n, = struct.unpack('<I', f.read(4))
            data = f.read(9 * n)
            assert len(data) == 9 * n
            result.append((name, n, sum((int.from_bytes(data[k:k + 9], 'little') >> 41) for k in range(0, len(data), 9))))
    return result


def random_one(index):
    from chameleon.protogen import bench, draw
    key = json.load(open(os.path.join(ROOT, 'docs', 'random-protocols', 'results.json')))['about']['key']
    sheet, _ = draw.draw(key, index)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'random-%04d' % index)
        rows = []
        os.environ['PIN_STATUS'] = path + '.status'
        for trace in (False, True):
            os.environ.pop('PIN_TRACE', None)
            if trace:
                os.environ['PIN_TRACE'] = path
            chip = bench.Chip(bench_exe())
            rows.append(bench.trial(chip, sheet, '%s/%d/values' % (key, index)))
            chip.p.stdin.close()
            chip.p.wait()
        assert rows[0] == rows[1], (index, rows)
        return [(open(path, 'rb').read(), rows[0]['result'] == 'pass')]


def recording_one(job):
    import board
    protocol, name = job
    import run
    boards = []
    init, ask, close = board.Board.__init__, board.Board.ask, board.Board.close

    def new_init(self, *a, **k):
        self.lines = []
        boards.append(self)
        self.log = tempfile.TemporaryFile('w+')
        init(self, *a, **k)

    def new_ask(self, line):
        # A question for the level of a FIFO becomes the same number of idle clocks.
        status = re.match(r's 02(10[0-9a-f]{2})', line)
        self.log.write('i 792\n' if status and int(status[1], 16) & 0x3f == 0x22 else line + '\n')
        return ask(self, line)
    board.Board.__init__, board.Board.ask = new_init, new_ask
    try:
        lines, chip, sigrok = run.RUNS[protocol][0](name)
    finally:
        board.Board.__init__, board.Board.ask = init, ask
    known = json.load(open(run.RESULTS))[protocol].get(name)
    errors = sum(x in ('error', 'bad CRC') for x in chip)
    good = bool(known) and known[3] == len(chip) - errors and known[4] == errors
    result = []
    for n, b in enumerate(boards):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'recording-%s-%s%s' % (protocol, re.sub(r'[^\w.]+', '_', name), '-%d' % n if n else ''))
            b.log.seek(0)
            subprocess.run([harness_exe(), os.path.join(tmp, 'wave')], stdin=b.log, stdout=subprocess.DEVNULL,
                           env=dict(os.environ, PIN_TRACE=path), check=True)
            result.append((open(path, 'rb').read(), good))
    return result


def text_to_pack(path, name):
    """The lines of sim/pins.v. The clocks before the first reset are left out: nothing is known there.
    An output that the simulation does not know (x) is written as 0, which is what the board, with
    its memory cleared, has to give too. An input that is not known would make the recording bad.
    If the simulator stops between two statements of pins.v, the last line is there twice."""
    data, n, begun, unknown, lost = bytearray(), 0, False, 0, 0
    lines = open(path).read().splitlines()
    if len(lines) > 1 and lines[-1] == lines[-2]:
        lines.pop()
    for line in lines:
        length, bits = line.split()
        if not begun and (bits[0] != '0' or 'x' in bits.lower() or 'z' in bits.lower()):
            continue
        begun = True
        if set(bits) - set('01'):
            unknown += int(length)
            lost += int(length) * bool(set(bits[:17]) - set('01'))
            bits = re.sub('[^01]', '0', bits)
        data += (int(length) << 41 | int(bits, 2)).to_bytes(9, 'little')
        n += 1
    return struct.pack('<H', len(name)) + name.encode() + struct.pack('<I', n) + data, unknown, lost


def icarus_env():
    # test/Makefile uses the variable PWD, and adds to COMPILE_ARGS
    return dict(os.environ, PWD=TEST,
                COMPILE_ARGS='-g2012 -s pins ' + os.path.join('..', 'fpga', 'acorn', 'sim', 'pins.v'))


def tests_one(module):
    with tempfile.TemporaryDirectory() as tmp:
        pins, xml = os.path.join(tmp, 'pins.txt'), os.path.join(tmp, 'results.xml')
        run = subprocess.run(
            ['make', '-s', 'FST=-none', 'SIM_BUILD=' + os.path.join(BUILD, 'icarus'), 'COCOTB_TEST_MODULES=' + module,
             'COCOTB_RESULTS_FILE=' + xml, 'PLUSARGS=+pins=' + pins], cwd=TEST, capture_output=True, text=True,
            env=icarus_env())
        text = open(xml).read() if os.path.exists(xml) else ''
        cases = len(re.findall('<testcase', text))
        good = cases > 0 and not re.search('<(failure|error)', text)
        if not good:
            print(run.stdout[-2000:], run.stderr[-2000:])
        pack, unknown, lost = text_to_pack(pins, 'test-' + module)
        if unknown:
            print('%s: %d clocks with unknown pins' % (module, unknown))
        return [(pack, good and not lost, dict(tests=cases, skipped=len(re.findall('<skipped', text)), unknown=unknown))]


def collect(work, jobs, out):
    rows, bad = {}, 0
    with ProcessPoolExecutor(JOBS) as pool, open(out, 'wb') as f:
        waiting = {pool.submit(work, j): j for j in jobs}
        for done in as_completed(waiting):
            for pack, good, *more in done.result():
                size, = struct.unpack('<H', pack[:2])
                name = pack[2:2 + size].decode()
                n, = struct.unpack('<I', pack[2 + size:6 + size])
                body = pack[6 + size:]
                clocks = sum(int.from_bytes(body[k:k + 9], 'little') >> 41 for k in range(0, len(body), 9))
                rows[name] = dict(judge=bool(good), clocks=clocks, entries=n, **(more[0] if more else {}))
                bad += not good
                if good:
                    f.write(pack)
                print('%-60s %s %d clocks, %d changes' % (name, 'pass' if good else 'FAIL', clocks, n), flush=True)
    with open(out + '.json', 'w') as f:
        json.dump(dict(sorted(rows.items())), f, indent=0)
    print('%d recordings, %d of them not passed by their judge, %d clocks, %.0f MB' % (
        len(rows), bad, sum(r['clocks'] for r in rows.values()), os.path.getsize(out) / 1e6))


def main():
    kind, *args = sys.argv[1:] or ['']
    if kind == 'random':
        first, last, out = int(args[0]), int(args[1]), args[2]
        rows = json.load(open(os.path.join(ROOT, 'docs', 'random-protocols', 'results.json')))['rows']
        bench_exe()
        collect(random_one, [r['index'] for r in rows if r['result'] == 'pass' and first <= r['index'] <= last], out)
    elif kind == 'recordings':
        import board
        import run
        board.build()
        harness_exe()
        part, of = map(int, os.environ.get('SHARD', '0/1').split('/'))
        known = json.load(open(run.RESULTS))
        jobs = [(p, n) for p in run.RUNS for n in run.files(p) if n in known.get(p, {})]
        if len(args) > 1:
            jobs = [j for j in jobs if any(a in j[0] + '/' + j[1] for a in args[1:])]
        collect(recording_one, jobs[part::of], args[0])
    elif kind == 'tests':
        subprocess.run(['make', '-s', 'FST=-none', 'SIM_BUILD=' + os.path.join(BUILD, 'icarus'),
                        os.path.join(BUILD, 'icarus', 'sim.vvp')], cwd=TEST, check=True, env=icarus_env())
        collect(tests_one, args[1:], args[0])
    elif kind == 'list':
        for path in args:
            for row in entries(path):
                print('%-60s %d changes, %d clocks' % row)
    else:
        print(__doc__)
        return 2


if __name__ == '__main__':
    sys.exit(main())
