"""Six programs on one controller at the same time, and the question is the same: who sent this byte?

Each seed makes six random C programs: one with three threads, one that forks twice, one whose transfers have
many messages, two that only read one register of the thermometer again and again, and a plain one. They all use
the same thermometer and the same four registers. So an address says nothing about the sender.

Each value on the bus is there only once: a writer counts, and the thermometer gives another number at each read.
Every program notes each transfer after it is over: process, thread, line, register, value. The chip stops at a
byte by a rule of the seed. Then the value says in the notes whose byte it was, and that is the truth."""

import asyncio
import json
import os
import random
import re
import shutil
import subprocess
import time

import brief
import pi
import steps
import who
from debug import gdb, until

HERE = os.path.dirname(os.path.abspath(__file__))
ROLES = 'threads', 'forks', 'messages', 'reader', 'reader', 'plain'
LEVELS = '-O0', '-Og', '-Os', '-O2'
STOPS = 10
LOOK = """python
import json, os
for t in gdb.selected_inferior().threads():
    if t.ptid[1] == int(os.environ['TID']):
        t.switch()
stack, frame = [], gdb.newest_frame()
while frame:
    at = frame.find_sal()
    stack.append([frame.name(), os.path.basename(at.symtab.filename) if at.symtab else None, at.line])
    frame = frame.older()
print('@@' + json.dumps(dict(tid=gdb.selected_thread().ptid[1], stack=stack)), flush=True)
end
"""


def parts(r, role, shared):
    if role == 'reader':
        return 'R(%d)' % shared
    count = r.choice((3, 3, 4)) if role == 'messages' else r.choice((1, 1, 1, 2))
    # One call to two devices does not work on this controller: the driver says EINVAL (i2c-designware-master.c)
    kinds = 'E' if r.random() < .15 else 'RW'
    return ', '.join('%s(%d)' % (r.choice(kinds), r.choice((shared, shared, 0, 1, 2, 3))) for _ in range(count))


def source(seed, slot):
    """The C program in this slot."""
    r, role, shared = random.Random('crowd %d %d' % (seed, slot)), ROLES[slot], random.Random('shared %d' % seed).randrange(4)
    out = ['#include "crowd.h"', '']

    def block(depth, later):
        """Some statements. Each call of the bus has a line of its own."""
        tab, rows = '\t' * depth, []
        for _ in range(r.randrange(1, 4)):
            what = r.random()
            if what < .45 or depth > 3:
                rows.append(tab + 'sum += XFER(%s);' % parts(r, role, shared))
            elif what < .6:
                name = 'k%d' % depth
                rows += [tab + 'for (int %s = 0; %s < %d; %s++) {' % (name, name, r.randrange(1, 4), name), *block(depth + 1, later), tab + '}']
            elif what < .8:
                rows += [tab + 'if (rnd(3) == %d) {' % r.randrange(3), *block(depth + 1, later), tab + '} else {', *block(depth + 1, later), tab + '}']
            elif later:
                rows.append(tab + 'sum += %s(way + %d);' % (r.choice(later), r.randrange(4)))
            else:
                rows += ['', tab + 'way ^= rnd(%d);' % r.randrange(2, 9)]
        return rows
    names = ['step_%d' % k for k in range(4)]
    for k in reversed(range(4)):
        out += ['%sint %s(int way)' % (r.choice(('static ', '')), names[k]), '{', '\tint sum = way;', '', *block(1, names[k + 1:]),
                '\tsum += XFER(%s);' % parts(r, role, shared), '\treturn sum;', '}', '']
    first = slot * 3
    if role == 'threads':
        out += ['static void *thread(void *number)', '{', '\tstart(%d + (long)number, (int (*[])(int)){ step_0, step_1, step_2 }[(long)number]);' % first,
                '\treturn 0;', '}', '', 'int main(void)', '{', '\tpthread_t id;', '', '\tpthread_create(&id, 0, thread, (void *)1L);',
                '\tpthread_create(&id, 0, thread, (void *)2L);', '\tthread((void *)0L);', '}']
    elif role == 'forks':
        out += ['int main(void)', '{', '\tint k = 0;', '', '\tif (!fork())', '\t\tk = 1;', '\telse if (!fork())', '\t\tk = 2;',
                '\treturn start(%d + k, (int (*[])(int)){ step_0, step_1, step_2 }[k]);' % first, '}']
    else:
        out += ['int main(void)', '{', '\treturn start(%d, step_0);' % first, '}']
    return '\n'.join(out) + '\n'


class Sensor(who.Sensor):
    """Each read gets a new number."""

    def __init__(self):
        super().__init__()
        self.count = 0

    def get(self):
        if not self.k & 1:
            self.count = self.count + 1 & 0xFFFF
            self.now = self.count >> 8, self.count & 0xFF
        self.k += 1
        return self.now[self.k - 1 & 1]


def build(seed):
    folder = os.path.join(pi.BUILD, 'crowd-%d' % seed)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    with open(folder + '/look.gdb', 'w') as f:
        f.write(LOOK)
    for slot in range(6):
        with open(folder + '/c%d.c' % slot, 'w') as f:
            f.write(source(seed, slot))
    jobs = [subprocess.Popen(['gcc', '-w', '-pthread', '-g', '-gno-statement-frontiers', LEVELS[(seed + slot) % 4], '-I' + HERE, '-o', 'c%d' % slot,
                              'c%d.c' % slot, os.path.join(HERE, 'crowd.c')], cwd=folder) for slot in range(6)]
    assert not any([j.wait() for j in jobs]), 'gcc'
    return folder


def notes(folder, pids=None):
    with open(folder + '/log') as f:
        return [row.split() for row in f if not row.startswith('error') and row.endswith('\n')]


async def one(wire, folder, r, number):
    """One stop. Returns what the debugger says and what the notes say."""
    register, behind, loop = r.randrange(4), r.randrange(16), asyncio.get_running_loop()
    outside = gdb(wire.port, ['awatch *(unsigned char *) 0x48%02x01' % register, 'ignore 1 %d' % behind, 'continue', 'monitor here', 'monitor who',
                              'python __import__("time").sleep(60)'])
    row, said = dict(stop=number, register=register, pid=False, tid=False, line=False), []
    try:
        async def read():
            while line := await loop.run_in_executor(None, outside.stdout.readline):
                said.append(line)
        asyncio.create_task(read())

        def there():
            if wire.pump.done():                # the loop that serves the chip broke off
                wire.pump.result()
            return re.search(r'process (\d+) \((.*)\), thread (\d+)|no process|the kernel itself', ''.join(said))
        await until(there)
        found = there()
        p, first = wire.byte
        # The first byte of the two is through already, and it is the last one in the trace of the chip
        read, number16 = p.read, first.value << 8 | p.value if (first.address, first.read) == (p.address - 1, p.read) else None
        row.update(kind='read' if read else 'write', value=number16, held=wire.stops[-1] if wire.stops else None)
        if not found[1]:
            raise RuntimeError(found[0])
        pid, tid = int(found[1]), int(found[3])
        inside = await loop.run_in_executor(None, lambda: subprocess.run(
            ['gdb-multiarch', '-nx', '-q', '-batch', '-p', str(pid), '-x', 'look.gdb'], cwd=folder, env=dict(os.environ, TID=str(tid)),
            capture_output=True, text=True, timeout=30))
        seen = re.search(r'@@(\{.*\})', inside.stdout)
        if not seen:
            raise RuntimeError('GDB: ' + (inside.stdout + inside.stderr)[-300:])
        seen = json.loads(seen[1])
        mine = next(([name, file, line] for name, file, line in seen['stack'] if file and re.fullmatch(r'c\d\.c', file)), None)
        row['said'] = dict(pid=pid, tid=tid, at=mine, looked_at=seen['tid'])
        want = [read and 'r' or 'w', str(register), str(number16)]
        truth = []
        await until(lambda: truth.extend(n for n in notes(folder) if n[3:6] == want) or truth, 15)
        pids = {p.pid: k for k, p in enumerate(wire.crowd)}
        true = dict(pid=int(truth[0][0]), tid=int(truth[0][1]), line=int(truth[0][2]), part=int(truth[0][6]), notes=len(truth))
        row['true'] = dict(true, role=ROLES[pids[true['pid']]] if true['pid'] in pids else 'forks')
        row['pid'] = pid == true['pid']
        row['tid'] = row['pid'] and tid == true['tid'] == seen['tid']
        row['line'] = bool(row['tid'] and mine and mine[2] == true['line'] and len(truth) == 1)
    except Exception as e:
        row['error'] = '%s: %s' % (type(e).__name__, e)
        row['text'] = ''.join(said)[-300:]
        if wire.pump.done():
            raise
    finally:
        outside.kill()
        outside.wait()
        await until(lambda: not wire.bus.stub.writer)
    print('   ' + json.dumps({k: v for k, v in row.items() if k not in ('said', 'true') or not row['line']}), flush=True)
    return row


async def seeds(numbers, say):
    """Each seed: six programs run, ten stops, the programs end."""
    folders = {s: build(s) for s in numbers}
    for seed in numbers:
        folder, r, rows = folders[seed], random.Random('stops %d' % seed), []
        async with brief.Brief() as wire:
            await steps.quiet(wire)             # the two thermometer programs of who.py are not needed here
            wire.sensor.registers = Sensor()
            env = dict(os.environ, BUS=who.DEVICE, LOG=folder + '/log', SEED=str(seed))
            open(folder + '/log', 'w').close()
            wire.crowd = [subprocess.Popen(['./c%d' % k], cwd=folder, env=env, start_new_session=True) for k in range(6)]
            began = time.time()
            try:
                for k in range(STOPS):
                    rows.append(await one(wire, folder, r, k))
                took = time.time() - began
                alive = sum(p.poll() is None for p in wire.crowd)
            finally:
                for p in wire.crowd:
                    for sig in 18, 9:
                        try:
                            os.killpg(p.pid, sig)
                        except ProcessLookupError:
                            pass
                for p in wire.crowd:
                    await asyncio.get_running_loop().run_in_executor(None, p.wait)
                await asyncio.get_running_loop().run_in_executor(None, steps.nobody)
        with open(folder + '/log') as f:
            log = f.readlines()
        say(dict(seed=seed, stops=len(rows), seconds=round(took, 1), alive=alive, transfers=len(log), errors=sum(x.startswith('error') for x in log),
                 **{k: sum(x[k] for x in rows) for k in ('pid', 'tid', 'line')}, rows=rows))
