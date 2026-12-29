"""The self-test of bringup/selftest, unchanged, on the card. The bus below stands in for the
demo board: it sets and reads the pins of the chip through JTAG."""

import asyncio
import importlib.util
import os
import sys

from acorn import ROOT, Acorn
from chameleon import host


def module(name, *path):
    """A file of bringup/. One of them has the name of the package chameleon."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'bringup', *path))
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


test = module('bringup_selftest', 'selftest', 'selftest.py')
driver = module('bringup_driver', 'micropython', 'chameleon.py')


class Bus:
    def __init__(self, board):
        self.board, self.ui, self.uio = board, 0, 0

    def _set(self):
        self.board.ask('level %x' % (self.uio << 8 | 0x80 | self.ui))

    async def inputs(self, value):
        self.ui = value & 31
        self._set()

    async def drive(self, mask, value):
        self.uio = value & mask
        self._set()

    def outputs(self):
        return self.board.pins() >> 8 & 0xFF

    def bidir(self):
        return self.board.pins() >> 16 & 0xFF

    async def xfer(self, frame):
        frame = bytes(frame)
        address = int.from_bytes(frame[1:3], 'big')
        if frame[0] == host.CMD_WRITE:
            data = frame[3:]
            self.board.write(address, [int.from_bytes(data[k:k + 4], 'big') for k in range(0, len(data) // 4 * 4, 4)])
            return bytes(len(frame))
        count = (len(frame) - 4) // 4
        words = self.board.read(address, count)
        return bytes(4) + b''.join(w.to_bytes(4, 'big') for w in words)


if __name__ == '__main__':
    board = Acorn()
    passed = asyncio.run(test.run(driver.Chameleon(Bus(board))))
    print('SELF-TEST', 'PASS' if passed else 'FAIL')
    board.close()
    sys.exit(not passed)
