"""A short stop. Until now the chip held the wire until GDB was in the process, a second or more, and the driver
had to be told to wait that long. Here the host finds the thread that waits for the wire and sends its process
SIGSTOP. Then the wire goes on at once. The thread is deep in the kernel, so the transfer ends as it should, and
the signal stops the process where the call returns, before its next instruction. Now GDB has all the time in the
world, and the bus belongs to the others."""

import asyncio
import ctypes
import os
import re
import signal
import time

import steps
import who

IN_DRIVER = 'i2c_dw_'
LIBC = ctypes.CDLL(None)


def text(path):
    try:
        with open(path, errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def threads():
    """All threads of this computer, the newest process first: a program that somebody debugs started late."""
    for pid in sorted((int(p) for p in os.listdir('/proc') if p.isdigit()), reverse=True):
        try:
            for tid in os.listdir('/proc/%d/task' % pid):
                yield pid, int(tid)
        except OSError:                         # it has just ended
            pass


def caught():
    """The one thread that the chip holds: it waits inside the driver of the controller, and it stays there.
    Another controller of this kind carries the camera, whose transfers are over in a millisecond."""
    for _ in range(20):
        for key in threads():
            path = '/proc/%d/task/%d/stack' % key
            stack = text(path)
            if IN_DRIVER in stack and all(IN_DRIVER in text(path) for _ in range(3) if not time.sleep(0.001)):
                return key, stack
    return None, ''


def functions(stack):
    """The kernel's functions, innermost first, without offsets."""
    return [m[1] for m in re.finditer(r'\] (\w[\w.]*)\+', stack)]


class Brief(who.Wire):
    """The chip on the wire as before. Only `monitor who` is another one."""

    async def __aenter__(self):
        await super().__aenter__()
        bus, self.stops, self.seen = self.bus, [], False       # seen: the debugger has looked, and does not trace
        usual, frozen, release, loop = bus.monitor, bus.stub.frozen, bus.release, asyncio.get_running_loop()
        at = [0]

        def note_frozen():
            at[0] = time.monotonic()
            frozen()

        def note_release():
            if bus.pending and bus.pending.shown:
                self.stops.append(round(time.monotonic() - at[0], 4))
            release()

        def monitor(command):
            if command != 'who':
                return usual(command)
            key, stack = caught() if bus.pending else (None, '')
            # The byte of this stop and the one before it in the trace. GDB had counted past the earlier stops
            self.byte = bus.pending, bus.history.event(bus.history.end - 1) if bus.history.end else None
            if not key:
                return 'no process is inside a transfer\n'
            pid, tid = key
            self.pid = pid
            self.kernel = functions(stack)
            name = who.state(pid, 'comm').strip()
            user = bool(who.state(pid, 'cmdline'))
            if user:
                # To this thread, not to the process. With a signal for the process Linux may pick another thread that
                # waits for the bus too, and then this one goes on to its next call before it stops
                assert LIBC.tgkill(pid, tid, signal.SIGSTOP) == 0
            self.seen = False
            loop.create_task(self.go_on(pid if user else None))
            if not user:
                return 'the kernel itself (%s), no process asked. Its functions: %s\n' % (name, ', '.join(self.kernel))
            return 'process %d (%s), thread %d. It stops behind this byte, and the bus goes on.\n' % (pid, name, tid)
        bus.monitor, bus.stub.frozen, bus.release = monitor, note_frozen, note_release
        return self

    async def go_on(self, pid):
        self.bus.stub.running = True
        self.bus.step(False)
        self.bus.release()
        if pid is None:
            return
        traced = lambda: not re.search(r'TracerPid:\t0\n', who.state(pid, 'status') or 'TracerPid:\t0\n')     # noqa: E731
        end = time.monotonic() + 30 * steps.SLOW
        while not traced() and not self.seen and time.monotonic() < end and os.path.exists('/proc/%d' % pid):
            await asyncio.sleep(0.005)
        while traced():                         # the debugger looks
            await asyncio.sleep(0.005)
        try:
            os.kill(pid, signal.SIGCONT)
        except ProcessLookupError:
            pass


def spread(numbers):
    """Least, middle, 99 of 100, most."""
    s = sorted(numbers)
    return [s[0], s[len(s) // 2], s[min(len(s) - 1, len(s) * 99 // 100)], s[-1]] if s else None
