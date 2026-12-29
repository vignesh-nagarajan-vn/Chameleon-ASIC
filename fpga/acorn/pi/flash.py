"""The chip reads the flash memory of the card, which is a real part of Spansion's S25FL family.

    python3 flash.py DUMP.bin [OUT.json]

It needs the build with that memory on pins of the chip (`build.sh synth flash`). DUMP.bin is
the start of the memory as openFPGALoader read it. The chip runs programs/spi_controller/spi_stream.cham
as it is. SCK is uo[4], MOSI uo[5], CS_N uio[4], MISO ui[4]. Nothing here writes, and the FPGA stops
any command that is not a read (top.v)."""

import json
import os
import random
import sys
import time

from acorn import Acorn, ui, uio, uo
from chameleon import host

SPEEDS = {5: '1 MHz', 1: '5 MHz'}         # divider of the engine: rate of SCK
READS = 100


class Memory:
    def __init__(self, board, div):
        self.board = board
        board.clear()
        board.load(0, 'spi_controller/spi_stream.cham', div, outs=(uo(4), uo(5), None, uio(4)), ins=(ui(0), ui(0), ui(4)),
                   out_right=False, in_right=False, side_base=0, out_base=1, in_base=2, autopush=True, push_bits=8)
        board.start(0)
        time.sleep(0.01)
        board.ask('flash 1')
        self.transfer([0x05, 0])            # the FPGA swallows the first clocks after its start (UG470)

    def transfer(self, sent):
        """One selection of the memory: a byte comes back for each byte sent."""
        words = [(len(sent) - 1) << 16] + [b << 24 for b in sent]
        got, end = [], time.time() + 5 + len(sent) / 200
        while len(got) < len(sent):
            assert time.time() < end, 'the memory took too long'
            waiting, here = self.board.level(0)
            if here:
                got += [w & 0xFF for w in self.board.read(host.engine_addr(0, host.RX_FIFO), here)]
            if waiting < 2 and words:
                self.board.write(host.engine_addr(0, host.TX_FIFO), [words.pop(0)])
        return bytes(got)

    def id(self, n=3):
        return self.transfer([0x9F] + [0] * n)[1:]

    def parameters(self, n=16):             # SFDP: three bytes of address and one that does not count
        return self.transfer([0x5A, 0, 0, 0, 0] + [0] * n)[5:]

    def read(self, address, n):
        return self.transfer([0x03, *address.to_bytes(3, 'big')] + [0] * n)[4:]

    def stopped(self):
        """How often the guard stopped a command, and the last command."""
        word = int(self.board.ask('g 1c'), 16)
        assert word >> 24 == 0xF1, 'this build has no flash memory on its pins'
        return word >> 16 & 0xFF, word >> 8 & 0xFF


def main(dump, out=None):
    want = open(dump, 'rb').read()
    r, board, rows = random.Random(os.environ.get('SEED', '20270118')), Acorn(), []
    for div, speed in SPEEDS.items():
        memory, began = Memory(board, div), time.time()
        first, table = memory.id(), memory.parameters()
        right = total = 0
        wrong = []
        for _ in range(READS):
            n = r.randrange(1, 129)
            at = r.randrange(len(want) - n)
            got = memory.read(at, n)
            right += got == want[at:at + n]
            total += n
            if got != want[at:at + n]:
                wrong.append([at, got.hex(), want[at:at + n].hex()])
        good = right == READS and memory.stopped()[0] == 0
        rows.append(dict(test='flash of the card', speed=speed, id=first.hex(), sfdp=table.hex(), reads=READS, right=right, bytes=total,
                         distinct=len(set(want)), wrong=wrong[:3], seconds=round(time.time() - began, 1), result='pass' if good else 'FAIL'))
        print(json.dumps(rows[-1]), flush=True)
    board.ask('flash 0')
    board.clear()
    board.close()
    if out:
        with open(out, 'w') as f:
            f.writelines(json.dumps(row) + '\n' for row in rows)
    return any(row['result'] != 'pass' for row in rows)


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
