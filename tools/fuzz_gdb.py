#!/usr/bin/env python3
"""Random sessions at the GDB prompt of demos/breakpoints/play.sh.

    python3 tools/fuzz_gdb.py                     # 20 sessions, seeds 1 to 20
    python3 tools/fuzz_gdb.py --seed 500 -n 100 -j 4
    python3 tools/fuzz_gdb.py --seed 512 -n 1 -v  # one session, with its transcript
    python3 tools/fuzz_gdb.py --play FILE         # a command file, checked the same way
    python3 tools/fuzz_gdb.py --no-false          # no watchpoints that GDB passes over by itself
    python3 tools/fuzz_gdb.py --twice             # some Ctrl-C come twice, 20 ms apart

A real GDB in a pseudo-terminal gets random commands: watchpoints, edits, steps,
runs, Ctrl-C, the reverse commands, detach and reconnect. Then the recording of
the four bus wires is decoded here, by a decoder that shares no code with the
demo, and everything GDB and `monitor` said is compared with it:

  hang       every command comes back to the prompt; a run does after one Ctrl-C
             (a lost Ctrl-C is counted as `ctrl-c`, and the session goes on)
  crash      no Python traceback, no lost connection, no internal error of GDB
  wire       a byte that was not edited is the same on both sides of the chip; an
             edited one arrives as edited, and only that one
  history    `monitor here`, `trace` and `history` say what was on the wires
  value      `print` shows the last byte at the address up to that moment
  past       in the past the live bus stands still, and an edit is refused
  position   steps and runs stop at the byte they should, in both directions
  detach     after a detach the bus runs on

Needs what play.sh needs (its Python environment active), and Linux. Exit code 0 if all rules held. The files of
a session are in demos/breakpoints/build/fuzz/SEED:
commands.txt (for --play), transcript.txt, lines.txt.
A Ctrl-C lands at a random moment, so a session does not repeat exactly.
In a command file: `^C`, `~N` (wait N seconds), `CMD &^C N` (Ctrl-C after N s),
`CMD &^C^C N` (twice).
"""

import argparse
import concurrent.futures
import os
import pty
import random
import re
import select
import shutil
import signal
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(ROOT, 'demos', 'breakpoints')
PROMPT = b'(gdb) '
ADDRESSES = [0x480000, 0x480001, 0x500020, 0x480300, 0x480301, 0x50001E, 0x50001F, 0x500021, 0x700000]
BAD = ('Traceback', 'internal-error', 'Remote connection closed', 'emote communication error',
       'Fatal signal', 'Ignoring packet error', 'eply contains invalid', 'emote failure',
       'eply is too long', 'target disconnected', 'Disconnected from target')


class Gdb:
    """play.sh in a pseudo-terminal."""

    def __init__(self, folder):
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        built = os.path.join(DEMO, 'build', 'obj')
        if os.path.isdir(built):
            shutil.copytree(built, folder + '/obj', copy_function=shutil.copy2)
        master, slave = pty.openpty()
        import termios
        mode = termios.tcgetattr(slave)
        mode[3] &= ~termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, mode)
        self.child = subprocess.Popen(
            ['bash', DEMO + '/play.sh', '-ex', 'set pagination off', '-ex', 'set width 0'],
            stdin=slave, stdout=slave, stderr=slave, env=dict(os.environ, OUT=folder, TERM='dumb'),
            start_new_session=True, preexec_fn=lambda: __import__('fcntl').ioctl(0, termios.TIOCSCTTY, 0))
        os.close(slave)
        self.tty, self.folder = master, folder

    def read(self, limit):
        """The output up to the next prompt, or what came by then and None."""
        text, end = b'', time.time() + limit
        while time.time() < end:
            if select.select([self.tty], [], [], .05)[0]:
                try:
                    text += os.read(self.tty, 65536)
                except OSError:
                    return text.decode('latin1').replace('\r', ''), 'end'
            elif text.endswith(b'(y or n) '):   # stop debugging? No. Delete, quit? Yes.
                self.type('n' if b'not responding' in text[-200:] else 'y')
                text += b'\n'
            elif text.endswith(PROMPT):
                return text[:-len(PROMPT)].decode('latin1').replace('\r', ''), 'prompt'
        return text.decode('latin1').replace('\r', ''), None

    def type(self, line):
        os.write(self.tty, line.encode() + b'\n')

    def ctrl_c(self):
        os.write(self.tty, b'\x03')

    def close(self):
        """Quit as a person does. True if it ended by itself."""
        try:
            self.type('quit')
            self.read(8)
            self.child.wait(8)
            return True
        except (OSError, subprocess.TimeoutExpired):
            os.killpg(self.child.pid, signal.SIGKILL)
            for line in subprocess.run(['pgrep', '-f', self.folder + '/'], capture_output=True,
                                       text=True).stdout.split():
                if int(line) != os.getpid():
                    os.kill(int(line), signal.SIGKILL)
            self.child.wait()
            return False
        finally:
            os.close(self.tty)


# The wires -------------------------------------------------------------------
def decode(path, scl, sda):
    """Every data byte on one bus: (address byte, pointer, index, value)."""
    out, state, bits, first, address, pointer, index = [], None, [], True, 0, {}, 0
    before = (1, 1)
    for line in open(path):
        parts = line.split()
        if len(parts) != 2:
            break                               # cut off at the end
        value = int(parts[1])
        now = (value >> scl & 1, value >> sda & 1)
        if before[0] and now[0] and before[1] != now[1]:
            state, bits, first = ('address', [], True) if not now[1] else (None, [], True)
            index = 0
        elif state and now[0] and not before[0]:
            bits.append(now[1])
            if len(bits) == 9:
                byte = int(''.join(map(str, bits[:8])), 2)
                if state == 'address':
                    address, state = byte, 'data' if not bits[8] else None
                elif not address & 1 and first:
                    pointer[address >> 1], first = byte, False
                else:
                    out.append((address, pointer.get(address >> 1), index, byte))
                    index += 1
                bits = []
        before = now
    return out


def place(address, pointer, index):
    device = address >> 1
    if device == 0x50:                          # counts its pointer up
        return device << 16 | (pointer + index) & 0xFF
    return device << 16 | pointer << 8 | index


class Byte:
    def __init__(self, up, down):
        self.read = bool((up or down)[0] & 1)
        self.at = place(*(up or down)[:3])
        came, passed = (down, up) if self.read else (up, down)
        self.came = came and came[3]
        self.passed = passed and passed[3]


# A session --------------------------------------------------------------------
HERE = re.compile(r'(on the live bus|in the past), byte (\d+) of (\d+): (read|write) 0x([0-9a-f]+), (\d+)'
                  r'(?: \(GDB changed it, (\d+) came\))?')


class Session:
    def __init__(self, seed, folder, false=True, twice=False, commands=None):
        self.random = random.Random(seed)
        self.folder, self.false, self.twice, self.commands = folder, false, twice, commands
        self.typed, self.log, self.faults, self.seen = [], [], [], []
        self.watches = {}                       # number: (kind, address, size, condition)
        self.count = 0
        self.edits, self.runs = {}, 0
        self.unseen = None                      # a byte that came while GDB showed none
        self.where = None                       # (past, n, m)

    def fault(self, rule, text):
        self.faults.append((rule, text))
        self.log.append('!!! %s: %s' % (rule, text))

    def ask(self, line, after=None, limit=6, twice=False):
        """Type a command; press Ctrl-C after a while if it is still running."""
        self.typed.append(line + (' &^C%s %.2f' % ('^C' * twice, after) if after is not None else ''))
        self.gdb.type(line)
        text, how = self.gdb.read(after if after is not None else limit)
        presses = 0
        while how is None and presses < 25:
            if after is None and not presses:
                self.fault('hang', '%s: no prompt after %d s' % (line, limit))
            self.gdb.ctrl_c()
            if twice and not presses:
                time.sleep(.02)
                self.gdb.ctrl_c()
            presses += 1
            more, how = self.gdb.read(1.5)
            text += more
        if presses:
            self.runs += 1
        if how == 'prompt' and presses > 1:
            self.fault('ctrl-c', '%s: %d were needed' % (line, presses))
        self.log.append('(gdb) %s%s\n%s' % (line, '   ^C x %d' % presses if presses else '', text.strip()))
        for word in BAD:
            if word in text:
                self.fault('crash', '%s: %s' % (line, word))
        if 'Disconnected from target' in text:
            raise EOFError('the session is lost')
        if how == 'end':
            raise EOFError('GDB ended after %s' % line)
        if how is None:
            self.fault('hang', '%s: 25 Ctrl-C did not stop it' % line)
            raise EOFError('stuck')
        return text

    def here(self):
        found = HERE.search(self.ask('monitor here'))
        if not found:
            self.where = None
            return None
        place_, n, m, way, at, value, came = found.groups()
        self.where = (place_ == 'in the past', int(n), int(m))
        self.seen.append(('byte', int(n), way == 'read', int(at, 16), int(value),
                          int(came) if came else None))
        return self.where

    def move(self, line, after=None, twice=False):
        before, watches = self.where, dict(self.watches)
        text = self.ask(line, after, twice=twice)
        pc = None
        now = self.here()
        if now:
            pc = int(re.search(r'0x[0-9a-f]+', self.ask('print/x $pc')).group(), 16)
        self.seen.append(('move', line, before, now, watches, text, pc))
        # From the past, `continue` ends at the byte that waits on the live bus. `stepi N` goes on.
        still = line[:7] == 'reverse' or before and before[0] and (line == 'continue' or now and now[0])
        if before and now and still and before[2] != now[2]:
            self.fault('past', '%s: the live bus went from byte %d to %d' % (line, before[2], now[2]))

    @staticmethod
    def slots(watches):
        return sum(size * (2 if kind == 'awatch' else 1) for kind, _, size, _ in watches.values())

    def step(self):
        r, dice = self.random, self.random.random()
        address = r.choice(ADDRESSES)
        if self.slots(self.watches) > 3 and r.random() < .6:
            dice = .2                           # too many: mostly delete one
        if dice < .14:
            kind, size = r.choice(['rwatch', 'watch', 'awatch', 'rwatch']), r.choice([1, 1, 1, 1, 2, 4])
            condition = ''
            if self.false and r.random() < .4:
                condition = ' if *(unsigned char *) %#x %s' % (address, r.choice(['> 200', '== 21', '!= 80']))
            text = self.ask('%s *(unsigned %s *) %#x%s' % (kind, {1: 'char', 2: 'short', 4: 'int'}[size],
                                                           address, condition))
            found = re.search(r'atchpoint (\d+)', text)
            if found:
                self.watches[int(found.group(1))] = (kind, address, size, condition)
        elif dice < .22 and self.watches:
            number = r.choice(list(self.watches) + [0])
            self.ask('delete %d' % number if number else 'delete')
            self.watches = {k: v for k, v in self.watches.items() if number and k != number}
        elif dice < .38:
            self.move('continue', r.uniform(.05, 1.2), self.twice and r.random() < .2)
        elif dice < .50:
            self.move(r.choice(['stepi', 'stepi', 'stepi %d' % r.randint(2, 9)]), 4)
        elif dice < .62:
            self.move(r.choice(['reverse-stepi', 'reverse-stepi', 'reverse-stepi %d' % r.randint(2, 9)]))
        elif dice < .72:
            self.move('reverse-continue')
        elif dice < .84:
            self.edit(address)
        elif dice < .90:
            text = self.ask('print/u *(unsigned char *) %#x' % address)
            found = re.search(r'= (\d+)', text)
            self.seen.append(('value', self.where, address, int(found.group(1)) if found else None,
                              dict(self.edits)))
        elif dice < .93:
            self.history(address)
        elif dice < .95:
            self.trace()
        elif dice < .97:
            self.gdb.ctrl_c()
            self.typed.append('^C')
            self.gdb.read(1)
            self.log.append('^C at the prompt')
        else:
            self.leave()

    def edit(self, address):
        r = self.random
        now = self.here()
        byte = [s for s in self.seen if s[0] == 'byte'][-1] if now else None
        if now and r.random() < .8:
            address = byte[3]
        value = r.choice([r.randrange(256), 21, 80, 91, 255, 0])
        text = self.ask('set var *(unsigned char *) %#x = %d' % (address, value))
        right = now and not now[0] and address == byte[3]
        if right and 'annot' in text:
            self.fault('edit', 'refused at the byte in flight: ' + text.strip())
        elif not right and 'annot access' not in text:
            self.fault('past' if now and now[0] else 'edit', 'taken for a byte that is not in flight')
        elif right:
            self.edits[now[2]] = value
            self.here()

    def history(self, address):
        text = self.ask('monitor history %#x' % address)
        lines = re.findall(r'byte (\d+)(, on the live bus)?: (read|write) 0x([0-9a-f]+), (\d+)'
                           r'(?: \(GDB changed it, (\d+) came\))?', text)
        for n, _, way, at, value, came in lines:
            self.seen.append(('byte', int(n), way == 'read', int(at, 16), int(value), int(came) if came else None))
        self.seen.append(('all', self.where, address, [int(x[0]) for x in lines]))

    def trace(self):
        text = self.ask('monitor trace')
        self.seen.append(('trace', self.where,
                          [(way == 'read', int(at, 16), int(value)) for way, at, value in
                           re.findall(r'^(read|write)\s+0x([0-9a-f]+)\s+0x[0-9a-f]+\s+(\d+)', text, re.M)]))

    def leave(self):
        """Detach, see the bus run, connect again."""
        self.ask('detach')
        log = self.folder + '/play.log'
        size, end = os.path.getsize(log), time.time() + 4
        while time.time() < end and os.path.getsize(log) < size + 200:
            time.sleep(.05)
        if os.path.getsize(log) < size + 200:
            self.fault('detach', 'the bus did not go on')
        self.where = None
        self.ask('target remote 127.0.0.1:%s' % self.port, limit=10)
        self.here()

    def replay(self, line):
        after, twice = None, ' &^C^C ' in line
        line = line.replace(' &^C^C ', ' &^C ')
        if line == '^C':
            self.gdb.ctrl_c()
            self.gdb.read(1)
            return
        if line[0] == '~':
            time.sleep(float(line[1:]))
            return
        if ' &^C ' in line:
            line, after = line.split(' &^C ')
        kind = line.split()[0]
        if kind in ('continue', 'stepi', 'reverse-stepi', 'reverse-continue'):
            self.move(line, after and float(after), twice)
        elif line.startswith('target remote'):
            self.ask('target remote 127.0.0.1:%s' % self.port, limit=10)
            self.here()
        elif line.startswith('set var *(unsigned char *) '):
            now = self.here()
            text = self.ask(line)
            if now and not now[0] and 'annot' not in text:
                self.edits[now[2]] = int(line.split('=')[1]) & 255
        elif kind != 'monitor' or 'here' not in line:
            text = self.ask(line)
            found = re.search(r'atchpoint (\d+)', text)
            match = re.match(r'(r?a?watch) \*\(unsigned (\w+) \*\) (\w+)(.*)', line)
            if found and match:
                self.watches[int(found.group(1))] = (match[1], int(match[3], 16),
                                                     {'char': 1, 'short': 2, 'int': 4}[match[2]], match[4])
            elif kind in ('condition', 'ignore'):
                number = int(line.split()[1])
                if number in self.watches:
                    self.watches[number] = self.watches[number][:3] + (line,)
            elif kind == 'delete':
                gone = [int(x) for x in line.split()[1:]] or list(self.watches)
                self.watches = {k: v for k, v in self.watches.items() if k not in gone}

    def run(self, length):
        self.gdb = Gdb(self.folder)
        try:
            text, how = self.gdb.read(60)
            if how != 'prompt':
                self.fault('crash', 'play.sh did not start: ' + text[-300:])
                raise EOFError
            self.log.append(text[text.find('The target'):])
            self.port = re.search(r'127\.0\.0\.1:(\d+)', text).group(1)
            self.here()
            if self.commands is not None:
                for line in self.commands:
                    self.replay(line)
            else:
                for _ in range(length):
                    self.step()
            self.trace()
            for address in ADDRESSES:
                self.history(address)
        except EOFError as error:
            self.log.append(str(error))
        except Exception as error:
            self.fault('script', repr(error))
        if not self.gdb.close() and not any(f[0] == 'hang' for f in self.faults):
            self.fault('hang', 'quit did not end the session')
        log = open(self.folder + '/play.log', errors='replace').read()
        if 'Traceback' in log:
            self.fault('crash', 'traceback: ' + log[log.find('Traceback'):].strip().splitlines()[-1])
        self.check()
        with open(self.folder + '/commands.txt', 'w') as f:
            f.write('\n'.join(c for c in self.typed if c not in ('monitor here', 'print/x $pc')) + '\n')
        with open(self.folder + '/transcript.txt', 'w') as f:
            f.write('\n'.join(self.log) + '\n')
        shutil.rmtree(self.folder + '/obj', ignore_errors=True)
        return self

    # What was said against what was on the wires --------------------------------
    def check(self):
        path = self.folder + '/lines.txt'
        up, down = decode(path, 0, 1), decode(path, 2, 3)
        both = min(len(up), len(down))
        self.bytes = [None] + [Byte(up[i] if i < len(up) else None, down[i] if i < len(down) else None)
                               for i in range(max(len(up), len(down)))]
        for n in range(1, both + 1):
            b = self.bytes[n]
            want = self.edits.get(n, b.came)
            if b.passed != want:
                self.fault('wire', 'byte %d at %#x: %d came, %s arrived instead of %d'
                           % (n, b.at, b.came, b.passed, want))
        for item in self.seen:
            getattr(self, 'check_' + item[0])(*item[1:])

    def known(self, n):
        return n < len(self.bytes) and self.bytes[n].came is not None

    def check_byte(self, n, read, at, value, came):
        if self.known(n):
            b = self.bytes[n]
            if (read, at) != (b.read, b.at):
                self.fault('history', 'byte %d is a %s at %#x, not %#x' % (n, 'read' if b.read else 'write', b.at, at))
            elif (came if came is not None else value) != b.came:
                self.fault('history', 'byte %d: %d came, not %s' % (n, b.came, came or value))

    def check_all(self, where, address, numbers):
        if where and all(self.known(n) for n in range(1, where[2] + 1)):
            want = [n for n in range(1, where[2] + 1) if self.bytes[n].at == address]
            if numbers not in (want[-32:], want[-33:]):     # 32, and the one on the live bus
                self.fault('history', 'of %#x at byte %d: %s, not %s' % (address, where[1], numbers, want[-32:]))

    def check_trace(self, where, lines):
        if not where or not all(self.known(n) for n in range(1, where[1] + 1)):
            return
        want = [(b.read, b.at, b.passed) for b in self.bytes[1:where[1] + 1]]
        if lines != want[-16:] and lines != want[:-1][-16:]:
            if where[0] or None not in [w[2] for w in want[-17:]]:
                self.fault('history', 'trace at byte %d is not what passed' % where[1])

    def check_value(self, where, address, value, edits):
        if not where or not all(self.known(n) for n in range(1, where[1] + 1)):
            return
        past, n, _ = where

        def at(k):
            for b, i in ((self.bytes[i], i) for i in range(k, 0, -1)):
                if b.at == address:
                    return edits.get(i, b.came)
        good = {at(n)}
        if past and not self.bytes[n].read or past and n < len(self.bytes) - 1 and not self.bytes[n + 1].read:
            good.add(at(n - 1))                 # that write may be taken back
        if value not in good:
            self.fault('value', '%#x at byte %d is %s, not %s' % (address, n, value, good))

    def check_move(self, line, before, now, watches, text, pc):
        if not before or not now or not all(self.known(n) for n in range(1, max(before[1], now[1]) + 1)):
            return
        if pc == 0 and before[1:] == now[1:]:
            return                              # halted between bytes; GDB has not looked since
        if pc == 0 and 'SIGINT' in text:
            self.unseen = now[1]                # the same, and a byte came before `monitor here`
            return
        if before[1] == now[1] == self.unseen and line.startswith('stepi'):
            return                              # GDB sees that byte now
        if pc != self.bytes[now[1]].at:
            self.fault('position', '%s: $pc is %#x at byte %d, which is at %#x' % (line, pc, now[1], self.bytes[now[1]].at))
        if 'Could not insert' in text:
            slots = self.slots(watches)
            if slots <= 3:
                self.fault('position', '%s: refused with %d slots in use' % (line, slots))
            if now[1:] != before[1:]:
                self.fault('position', '%s: refused, and the bus moved' % line)
            return
        (past, n, m), back = before, line.startswith('reverse')
        simple = ('rwatch', 'awatch') if line == 'continue' else ('rwatch',)
        if any(w[0] not in simple or w[3] for w in watches.values()):
            return                              # GDB passes over some stops: no simple rule
        words = line.split()
        left = 10 ** 9 if 'continue' in line else int(words[1]) if len(words) > 1 else 1

        def hit(k):
            b = self.bytes[k]
            return any(a <= b.at < a + size and (b.read or kind == 'awatch')
                       for kind, a, size, _ in watches.values())
        if words[0].endswith('continue') and now[1] == n and not self.bytes[n].read and hit(n):
            return                              # it takes this write back, or does it again
        k = n
        while left and (k > 1 if back else k < now[1] if not past or k >= m else True):
            k += -1 if back else 1
            left -= 1
            if hit(k) or not back and past and k == m and 'continue' in line:
                break
        stopped = 'SIGINT' in text
        if k != now[1] or not back and left and not stopped and not hit(k) and not (past and k == m):
            self.fault('position', '%s from byte %d of %d: at %d, expected %d' % (line, n, m, now[1], k))


def one(job):
    seed, options, commands = job
    folder = os.path.join(options.out, str(seed) if commands is None else os.path.basename(seed) + '.d')
    return seed, Session(seed, folder, not options.no_false, options.twice, commands).run(options.length)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('-n', type=int, default=20, help='sessions')
    parser.add_argument('-j', type=int, default=os.cpu_count())
    parser.add_argument('--length', type=int, default=40, help='steps in a session')
    parser.add_argument('--no-false', action='store_true')
    parser.add_argument('--twice', action='store_true')
    parser.add_argument('--play', nargs='+', metavar='FILE')
    parser.add_argument('--out', default=DEMO + '/build/fuzz')
    parser.add_argument('-v', action='store_true')
    options = parser.parse_args()
    options.out = os.path.abspath(options.out)
    if not os.path.isdir(DEMO + '/build/obj'):
        subprocess.run(['bash', DEMO + '/play.sh', '-batch'], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, check=True)
    jobs = [(s, options, None) for s in range(options.seed, options.seed + options.n)]
    if options.play:
        jobs = [(f, options, [c for c in open(f).read().splitlines() if c.strip() and c[0] != '#'])
                for f in options.play]
    total, sessions, commands, runs, moved = {}, 0, 0, 0, 0
    with concurrent.futures.ThreadPoolExecutor(options.j) as pool:
        for seed, s in pool.map(one, jobs):
            sessions, commands, runs = sessions + 1, commands + len(s.typed), runs + s.runs
            moved += len(getattr(s, 'bytes', [])) - 1
            if options.v:
                print('\n'.join(s.log))
            for rule, text in s.faults:
                total[rule] = total.get(rule, 0) + 1
                print('%s: %-8s %s' % (seed, rule, text), flush=True)
    print('%d sessions, %d commands, %d runs ended by Ctrl-C, %d bytes on the wires. Faults: %s'
          % (sessions, commands, runs, moved, total or 'none'))
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main())
