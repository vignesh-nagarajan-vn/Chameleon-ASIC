"""The chip on the card, as a program on the Raspberry Pi sees it.

`chamhost` (host.c) moves the JTAG pins. This file talks to it in lines of text. The frames,
addresses and the assembler are the repository's own (tools/chameleon)."""

import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..', '..')
PROGRAMS = os.path.join(ROOT, 'programs')
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import asm, host  # noqa: E402

MHZ = int(os.environ.get('MHZ', 60))
WIRES = {14: 0, 15: 1, 3: 2, 4: 3}      # GPIO of the Pi: wire of the card
NOWHERE = 31


def ui(n):
    return 16 + n


def uio(n):
    return 8 + n


def uo(n):
    return n


class Acorn:
    def __init__(self, program=os.environ.get('CHAMHOST', os.path.join(HERE, '..', 'build', 'chamhost'))):
        self.p = subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        magic, status = self.ask('id').split()
        if magic != '43484131':
            raise RuntimeError('no Acorn build of the chip here: %s' % magic)
        self.words = 0
        self.clear()

    def ask(self, line):
        self.p.stdin.write(line + '\n')
        self.p.stdin.flush()
        answer = self.p.stdout.readline()
        if not answer:
            raise RuntimeError('chamhost stopped')
        return answer.strip()

    def close(self):
        self.p.stdin.close()
        self.p.wait()

    def clear(self):
        """Reset the chip, all wires released."""
        self.ask('limit 80000000')
        self.ask('ctrl 1')
        self.ask('map fffff')
        self.ask('tie 0')
        self.ask('level 80')
        self.ask('ctrl 0')
        self.next = 0
        assert self.read(host.global_addr(host.G_ID)) == [host.ID]

    def write(self, address, words):
        words = list(words)
        for at in range(0, len(words), 256):
            self.ask('w %x ' % (address + at) + ' '.join('%x' % w for w in words[at:at + 256]))

    def read(self, address, count=1):
        return [int(w, 16) for w in self.ask('r %x %x' % (address, count)).split()]

    def pins(self):
        return int(self.ask('pins'), 16)

    def wires(self, **gpio):
        """wires(gpio3=uio(0), ...): which pin of the chip each wire goes to."""
        word = 0xFFFFF
        for name, pin in gpio.items():
            at = 5 * WIRES[int(name[4:])]
            word = word & ~(31 << at) | pin << at
        self.ask('map %x' % word)

    def load(self, engine, path, div, outs=(), ins=(), open_drain=(), patch=(), room=0, **cfg):
        """Put programs/PATH behind the programs that are there, check it, route it. `outs` and
        `ins` are pins as uo(), uio() and ui() give them. `patch` replaces text of the program."""
        with open(os.path.join(PROGRAMS, path), encoding='utf-8') as f:
            text = f.read()
        for old, new in patch:
            assert old in text, old
            text = text.replace(old, new)
        prog = asm.assemble(text, self.next)[0]
        self.next += len(prog.words) + room
        self.write(prog.base, prog.words)
        assert self.read(prog.base, len(prog.words)) == [w & 0xFFFFFFFF for w in prog.words]
        for k, pin in enumerate(outs):
            if pin is None:
                continue
            src = host.src_engine(engine, k)
            if pin < 8:
                self.write(host.xbar_out_addr(pin), [host.route(src)])
            else:
                self.write(host.xbar_bidir_addr(pin - 8), [host.route(src, src, open_drain=pin in open_drain)])
        self.write(host.xbar_in_addr(engine),
                   [host.input_selects([p - 16 if p >= 16 else p - 8 + 5 for p in ins])])
        self.write(host.engine_addr(engine, host.CFG0), host.cfg_words(prog.config(), round(div * 256), **cfg))
        return prog

    def start(self, *engines):
        for e in engines:
            self.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])

    def level(self, engine):
        """Words in the TX and in the RX FIFO."""
        status = self.read(host.engine_addr(engine, host.FIFO_STATUS))[0]
        return status & 3, status >> 2 & 3

    def put(self, engine, words, timeout=10):
        end = time.time() + timeout
        for word in words:
            while self.level(engine)[0] == 2:
                if time.time() > end:
                    raise TimeoutError('the engine takes no word')
            self.write(host.engine_addr(engine, host.TX_FIFO), [word])

    def get(self, engine, count=1, timeout=10):
        end, words = time.time() + timeout, []
        while len(words) < count:
            n = self.level(engine)[1]
            if n:
                words += self.read(host.engine_addr(engine, host.RX_FIFO), min(n, count - len(words)))
            elif time.time() > end:
                raise TimeoutError('no word from the engine')
        return words

    def pc(self, engine):
        return self.read(host.engine_addr(engine, host.DEBUG0))[0]
