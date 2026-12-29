"""The chip learns invented protocols from a real wire. Runs on the Raspberry Pi of the card, as root.

    sudo python3 learn.py KEY FIRST LAST [--out FILE]

docs/learning/README.md is the exam, and its code is used as it is: tools/chameleon/learn has the
learner, the traffic, and what counts as learned. Here is only the wire. There the inventor and the
chip met in one simulation. Here the inventor is the Raspberry Pi, with the clock of the Pi:
wave.c plays its edges on one wire and records what the chip says on another."""

import argparse
import concurrent.futures
import json
import os
import random
import signal
import subprocess
import sys
import time

import acorn
from acorn import Acorn, ui, uo
from chameleon import asm, host
from chameleon.learn import bench as exam, traffic
from chameleon.protogen import bench, draw, sheet as sheets

HERE = os.path.dirname(os.path.abspath(__file__))
SEND, HEAR = 14, 15                         # GPIO of the Pi: to ui[0], from uo[0]
TICK = 60e6 * 5e-9                          # clocks of the chip in a tick of the Pi's I/O chip
ENGINE, FULL = 2, 1003                      # record.cham stops after 1,003 or 1,004 edges
FILTER = 4                                  # clocks: one of the boards has spikes on its wires

# The host sits behind a JTAG port and is slower than the simulated one. So the line rests longer
# between two pairs of frames, and the recorder stops by itself when its memory is full.
REST = .15                                  # seconds
traffic.talk.__defaults__ = (round(60e6 * REST), ())
bench.PAUSE = round(60e6 * .02)


def shortest(edges):
    return min(b[0] - a[0] for a, b in zip(edges[1:], edges[2:]))


def prepare(board):
    board.clear()
    board.write(host.X_FILTER_UI, host.filter_words({ui(0) - 16: FILTER})[:1])


class PiFault(RuntimeError):
    """The Pi did not play what it was told to. The job is done again, and that is counted."""


def quick(board, address, count=1):
    return [int(w, 16) for w in board.ask('q %x %x' % (address, count)).split()]


class Player:
    """One run of wave.c: `edges` [(clock, level)] of the 60 MHz clock, for `clocks` clocks."""

    later = 0                               # ticks: another start, so that another place meets the end of a buffer

    def __init__(self, edges, clocks, chip):
        clocks += self.later * TICK
        self.edges = [(round(c / TICK) + self.later, level) for c, level in edges[1:]]
        self.div = max(6, min(200, int(chip / TICK / 40)))
        self.seconds, self.begun = clocks / 60e6, None
        self.p = subprocess.Popen(
            [os.path.join(HERE, '..', 'build', 'wave'), str(SEND), str(HEAR), str(edges[0][1]), str(self.div),
             str(int(clocks / TICK / self.div))], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.p.stdin.write('%d\n' % len(self.edges) + ''.join('%d %d\n' % e for e in self.edges))
        self.p.stdin.flush()
        self.expect('ready')

    def expect(self, word):
        line = self.p.stdout.readline().strip()
        if line != word:
            self.p.kill()
            raise PiFault('wave says %r and not %s' % (line, word))

    def go(self):
        self.p.stdin.write('\n')
        self.p.stdin.flush()
        self.expect('go')
        self.begun = time.time()

    def passed(self):
        return (time.time() - self.begun) * 60e6 if self.begun else 0

    def end(self):
        """What the other wire did, [(clock, level)], if the Pi's own wire did what it should."""
        lines = [list(map(int, line.split())) for line in self.p.communicate()[0].split('\n') if line]
        if self.p.returncode or len(lines) != 2:
            raise PiFault('wave ended with %s' % self.p.returncode)
        own, times = lines[0][1:], [t for t, _ in self.edges]
        off = [(k, (b - a) - (d - c)) for k, (a, b, c, d) in enumerate(zip(own, own[1:], times, times[1:]))
               if abs((b - a) - (d - c)) > (2 * self.div if d - c < 200000 else 20 * self.div + 6000)]
        if len(own) != len(times) or off:
            raise PiFault('the wire of the Pi has %d edges of %d, wrong %s, div %d' % (len(own), len(times), off[:6], self.div))
        level, out = lines[1][0], [(0, lines[1][0])]
        for t in lines[1][1:]:
            level ^= 1
            out.append(((t - self.later) * TICK, level))
        return out


def listen(board, edges):
    """What the learner gets, in place of chameleon.learn.record.record: the chip runs record.cham,
    and the host reads the times of the edges back. A take is (when it began, the level then, the
    times, if the memory was full). The host starts the chip again when the memory is full or
    the line rests for long, and not in the short gap between two frames: Linux is too slow for that."""
    with open(os.path.join(HERE, 'learn', 'record.cham')) as f:
        program = asm.assemble_one(f.read())
    level, stamps = program.labels['level'], program.labels['stamps']
    control, count = host.engine_addr(ENGINE, host.CONTROL), host.engine_addr(ENGINE, host.DEBUG0 + 1)
    prepare(board)
    player = Player(edges, edges[-1][0] + 60e6 * .1, shortest(edges))
    board.wires(gpio14=ui(0))
    board.write(0, program.words)
    assert board.read(0, len(program.words)) == [w & 0xFFFFFFFF for w in program.words]
    board.write(host.engine_addr(ENGINE, host.CFG0), host.cfg_words(program.config(), 0x100))
    board.write(control, [host.CTRL_START])
    player.go()
    takes = []
    while player.passed() < edges[-1][0] + 60e6 * .08:
        n = quick(board, count)[0]
        if not n:
            continue
        since = time.time()
        while n < FULL and time.time() - since < REST * .4:
            seen = quick(board, count)[0]
            if seen != n:
                n, since = seen, time.time()
        idle, begun = quick(board, level, 2)
        takes.append((begun, idle & 1, quick(board, stamps, n), n >= FULL))
        board.write(control, [host.CTRL_START])
    player.end()
    return takes


class Speaker:
    """The chip as chameleon.learn.bench sees it (the class Chip of protogen/bench.py)."""

    def __init__(self, board):
        self.board = board

    def job(self, build, edges, frames, most, rest):
        b, fifo = self.board, lambda e, reg: host.engine_addr(e, reg)
        prepare(b)
        player = Player(edges, most + 60e6 * .05, shortest(edges))
        b.wires(gpio14=ui(0), gpio15=uo(0))
        for address, words in build.writes:
            b.write(address, words)
        assert b.read(0, len(build.words))[:build.code] == [w & 0xFFFFFFFF for w in build.words[:build.code]]
        player.go()
        received, begun, sent, quiet = [], 0, 0, 0
        while player.passed() < most and player.passed() - quiet < rest + 60e6 * .01:
            if b.level(1)[1]:
                quiet = player.passed()
                word = b.read(fifo(1, host.RX_FIFO))[0]
                first, end = word & 0xFFFF, word >> 16
                received.append(quick(b, first, end - first) if 0 < end - first <= 64 else [])
            if b.level(0)[1]:
                b.read(fifo(0, host.RX_FIFO))
                sent += 1
            if begun == sent and begun < len(frames):
                words = frames[begun]
                begun += 1
                b.write(build.txin, words)
                b.write(fifo(0, host.TX_FIFO), [len(words) - build.users])
            if player.passed() < edges[-1][0] or sent < len(frames):
                quiet = player.passed()
        return received, player.end(), [round(player.passed()), sent]


def patiently(job):
    """(what the job returns, how often it was done again because of the Pi)."""
    for attempt in range(4):
        Player.later = attempt * 2300000    # 11.5 ms
        try:
            return job(), attempt
        except PiFault as e:
            got = dict(result='wrong', why='the Pi: %s' % e)
        except Exception as e:                      # a crash is no pass
            return dict(result='wrong', why='crash: %s: %s' % (type(e).__name__, e)), attempt
    return got, attempt


def study(key, index, takes):
    """The learner, on a core of its own while the wire is busy with the next protocol. It gets the
    recording and nothing else: `truth` and `seed` go to the two functions that make the
    traffic in a simulation, and here the traffic is over."""
    exam.record.record = lambda recorded, _: recorded
    began = time.time()
    try:
        row, mine = exam.learned(takes, draw.draw(key, index)[0], '%s/%d/learn' % (key, index))
    except Exception as e:
        row, mine = dict(result='wrong', why='crash: %s: %s' % (type(e).__name__, e)), None
    return row, mine, round(time.time() - began, 1)


def examine(board, key, index, row, mine, other):
    """The rest of chameleon.learn.bench.one. The first 10 of every 50 also get its controls: things
    that have to fail. other: a learned sheet of another protocol."""
    truth, seed = draw.draw(key, index)[0], '%s/%d/learn' % (key, index)
    got, again = patiently(lambda: exam.exam(Speaker(board), truth, mine, seed))
    row.update(got, sheet=mine, again=row['again'] + again)
    if row['result'] == 'learned':
        row['inverted'] = exam.damaged(truth, row, random.Random(seed + '/inverted'))
        row['check'] = any(f['type'] in sheets.CHECKS for f in truth['fields'])
        if (index - 1) % 50 < 10 and other:
            row['control'], _ = patiently(lambda: exam.control(Speaker(board), truth, mine, other, seed))
    row.pop('spoken', None)


def main():
    a = argparse.ArgumentParser()
    a.add_argument('key')
    a.add_argument('first', type=int)
    a.add_argument('last', type=int)
    a.add_argument('--out')
    o = a.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))       # so that the wires are let go
    pool = concurrent.futures.ProcessPoolExecutor(3)
    pool.submit(int).result()                       # its processes begin before the board is open
    board, rows, busy, last = Acorn(), [], {}, None
    waiting = list(range(o.first, o.last + 1))

    def done(row):
        rows.append(row)
        if o.out:
            with open(o.out, 'a') as f:
                f.write(json.dumps(row) + '\n')
        print(json.dumps({k: row[k] for k in ('index', 'code', 'chip_rate', 'result', 'why', 'speaks', 'listens', 'edges',
                                              'frames', 'control', 'again', 'learner') if k in row}), flush=True)
    try:
        while waiting or busy:
            for job in [j for j in busy if j.done()]:
                row = busy.pop(job)
                more, mine, row['learner'] = job.result()
                row.update(more)
                if mine:
                    examine(board, o.key, row['index'], row, mine, last)
                    last = mine if row['result'] == 'learned' else last
                done(row)
            if waiting and len(busy) < 6:
                index = waiting.pop(0)
                truth, seed = draw.draw(o.key, index)[0], '%s/%d/learn' % (o.key, index)
                row = dict(index=index, code=truth['code']['name'], chip_rate=truth['chip_rate'])
                takes, row['again'] = patiently(lambda: listen(board, traffic.traffic(truth, seed)[1]))
                if isinstance(takes, dict):
                    done(dict(row, **takes))
                else:
                    busy[pool.submit(study, o.key, index, takes)] = row
            elif busy:
                concurrent.futures.wait(busy, return_when=concurrent.futures.FIRST_COMPLETED)
    finally:
        try:
            board.clear()
        except (RuntimeError, OSError):         # timeout(1) stops chamhost too
            board = Acorn()
        board.close()
        for pin, pull in (SEND, 'pn'), (HEAR, 'pu'):
            subprocess.run(['pinctrl', 'set', str(pin), 'a4', pull])
        for p in list(pool._processes.values()):
            p.kill()
    print({k: sum(r['result'] == k for r in rows) for k in ('learned', 'gave up', 'wrong', 'refused')})


if __name__ == '__main__':
    main()
