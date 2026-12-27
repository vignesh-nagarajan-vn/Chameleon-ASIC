"""The virtual board as a serial port, so that mpremote and a terminal can use it.

    python3 board/serial_port.py [options of run.mjs]     prints the name of the port

The port is a pseudo-terminal. Behind it runs node board/run.mjs. In another terminal:

    mpremote connect /dev/pts/7 fs cp tools/chameleon/host.py :chameleon_host.py
    mpremote connect /dev/pts/7 repl
"""
import os
import re
import select
import signal
import subprocess
import sys
import threading
import time
import tty

HERE = os.path.dirname(os.path.abspath(__file__))


class Port:
    """The board with a port. Everything it sent is in .log"""

    def __init__(self, *options):
        self.log = b''
        self.near, far = os.openpty()
        tty.setraw(far)
        self.far = far                                   # kept open, or the port ends with its first user
        self.name = os.ttyname(far)
        self.node = subprocess.Popen(['node', os.path.join(HERE, 'run.mjs'), *options],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.thread = threading.Thread(target=self._carry, daemon=True)
        self.listening = False                           # does a program have the port open?
        self.thread.start()

    def _carry(self):
        out = self.node.stdout.fileno()
        while True:
            for fd in select.select([out, self.near], [], [])[0]:
                try:
                    data = os.read(fd, 4096)
                except OSError:
                    data = b''
                if fd == out:
                    if not data:
                        return
                    self.log += data
                    if self.listening:
                        os.write(self.near, data)
                elif data:
                    self.type(data)

    def type(self, text):
        self.node.stdin.write(text.encode() if isinstance(text, str) else text)
        self.node.stdin.flush()

    def wait(self, pattern, seconds=120, start=0):
        """The text from start up to the end of the pattern."""
        end = time.time() + seconds
        while time.time() < end:
            found = re.compile(pattern.encode(), re.S).search(self.log, start)
            if found:
                return self.log[start:found.end()].decode(errors='replace')
            if self.node.poll() is not None:
                raise RuntimeError('the board ended: %s' % self.log[-2000:])
            time.sleep(.02)
        raise TimeoutError('no %r in %r' % (pattern, self.log[max(start, len(self.log) - 3000):].decode(errors='replace')))

    def enter(self, source, seconds=120, prompt=r'>>> $'):
        """Type a block of code as a person does, in one paste. Returns what it printed."""
        start = len(self.log)
        self.type('\x05')                                # paste mode, for blocks with their indents
        self.wait(r'=== $', start=start)
        self.type(source.replace('\n', '\r'))
        self.type('\x04')
        self.wait(r'\n=== .*?' + prompt, seconds, start)
        text = self.log[start:].decode(errors='replace').replace('\r', '')
        return re.sub(r'\n>>> $', '\n', text.split('\n=== ')[-1].partition('\n')[2])

    def mpremote(self, *command, seconds=120):
        """The real mpremote on the port, from the root of the repository."""
        self.listening = True
        try:
            r = subprocess.run([sys.executable, '-m', 'mpremote', 'connect', self.name, *command],
                               cwd=os.path.dirname(HERE), capture_output=True, text=True, timeout=seconds)
        finally:
            self.listening = False
        if r.returncode:
            raise RuntimeError('mpremote %s: %s%s' % (command, r.stdout, r.stderr))
        return r.stdout

    def close(self):
        if self.node.poll() is None:
            self.node.send_signal(signal.SIGTERM)
        self.node.wait(30)


def main():
    port = Port(*sys.argv[1:])
    port.listening = True
    print(port.name, flush=True)
    try:
        port.node.wait()
    except KeyboardInterrupt:
        port.close()


if __name__ == '__main__':
    main()
