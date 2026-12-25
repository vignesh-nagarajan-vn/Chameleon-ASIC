"""The simulated board as the chip's host sees it: harness.cpp in a process of
its own, spoken to in lines of text (the commands are listed there)."""

import os
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import host  # noqa: E402


def log(text):
    print('bench: ' + text, flush=True)


class Board:
    def __init__(self, harness, wave, *arguments):
        # In a session of its own, so that Ctrl-C reaches GDB only (play.py)
        self.sim = subprocess.Popen([harness, wave, *arguments], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True, start_new_session=True)
        self.clock = self.irq = self.busy = 0
        assert self.read(host.global_addr(host.G_ID)) == [host.ID]

    def call(self, command):
        self.sim.stdin.write(command + '\n')
        self.sim.stdin.flush()
        line = self.sim.stdout.readline()
        if not line:
            raise RuntimeError('the harness stopped')
        clock, irq, busy, answer = line.rstrip('\n').split(' ', 3)
        self.clock, self.irq, self.busy = int(clock), int(irq), int(busy)
        return answer

    def write(self, address, words):
        self.call('s ' + bytes(host.write_frame(address, words)).hex())

    def read(self, address, count=1):
        return host.parse_read(bytes.fromhex(
            self.call('s ' + bytes(host.read_frame(address, count)).hex())), count)
