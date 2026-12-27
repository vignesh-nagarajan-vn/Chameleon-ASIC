"""The pins of a chip made of gates, from Python. What is done to them is written down for cover.cpp."""
import os
import struct
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAM = os.path.join(HERE, '..', 'build', 'gates')


class Pins:
    def __init__(self, circuit, power=1, stuck=None):
        more = ['stuck', *map(str, stuck)] if stuck else []
        self.sim = subprocess.Popen([PROGRAM, circuit, *more], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.out = self.call(0, power)[1]
        self.records, self.answers, self.clocks = [], [], 0
        self.ui, self.uio, self.rst = 128, 0xFF, 0      # uio: what the outside puts on a free pad

    def call(self, a, b):
        self.sim.stdin.write(struct.pack('<II', a, b))
        self.sim.stdin.flush()
        return struct.unpack('<III', self.sim.stdout.read(12))

    def pads(self):
        out, oe = self.out >> 8 & 255, self.out >> 16 & 255
        return out & oe | self.uio & ~oe & 255

    def run(self, clocks, look=0):
        """Clocks with the pins as they are. look: which of uo_out | pads << 8 somebody reads then."""
        self.records.append((clocks, self.ui | self.uio << 8 | self.rst << 16, look))
        self.clocks += clocks
        while clocks:
            ran, self.out, _ = self.call(clocks, self.ui | self.pads() << 8 | self.rst << 16)
            clocks -= ran
        value = (self.out & 255 | self.pads() << 8) & look
        if look:
            self.answers.append(value)
        return value

    def reset(self):
        self.ui, self.uio, self.rst = 128, 0xFF, 0
        self.run(20)
        self.rst = 1
        self.run(20)

    def save(self, path):
        with open(path, 'wb') as f:
            for r in self.records:
                f.write(struct.pack('<III', *r))

    def close(self):
        self.sim.stdin.close()
        self.sim.wait()


class Demoboard:
    """As much of the board's software as bringup/ uses. A write to a port takes `step` clocks."""

    def __init__(self, pins, step=6):
        self.pins, self.step, self.mask = pins, step, 0
        board = self

        class Port:
            def __init__(self, read=None, write=None):
                self.read, self.write = read, write

            @property
            def value(self):
                return self.read()

            @value.setter
            def value(self, v):
                self.write(v)
                board.pins.run(board.step)

        def ui(v):
            pins.ui = v

        def uio(v):
            pins.uio = v & self.mask | ~self.mask & 255

        def oe(v):
            self.mask = v
            pins.uio |= ~v & 255
        self.ui_in, self.uio_in, self.uio_oe_pico = Port(write=ui), Port(write=uio), Port(write=oe)
        self.uo_out = Port(read=lambda: pins.run(0, 255))
        self.uio_out = Port(read=lambda: pins.run(0, 0xFF00) >> 8)
