"""Records what a program sends on SPI or UART, with the chip only listening.

    python3 demos/author/random/listen.py HARNESS spi|uart PROGRAM.elf FOLDER

The chip gets programs/spi_target or programs/uart_rx. It drives no wire. The select line of
spi_target is held low inside of the chip's pin table, because the board has two wires.
Writes heard.json: {"bus": ..., "bytes": [...]}, which rewind.py takes as a recording.
"""

import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from record import CROSS, QUIET, board_bench  # noqa: E402
import subprocess                           # noqa: E402

from chameleon import asm, host             # noqa: E402

Board, ROOT = board_bench.bench.Board, board_bench.ROOT
BIT, HALF = 520, 180                        # clocks: UART at 115,385 baud, and half a clock of SPI at 167 kHz
CLOCK, DATA, NOTHING = host.in_pin_uio(0), host.in_pin_uio(1), host.in_pin_uio(4)   # uio[4] is tied low


def record(harness, kind, elf, folder):
    folder = pathlib.Path(folder)
    binary = folder / 'program.bin'
    subprocess.run([CROSS + 'objcopy', '-O', 'binary', str(elf), str(binary)], check=True)
    os.environ['DEVICE'] = 'author'
    board = Board(str(harness), str(folder / 'lines.txt'), '0')
    name = {'spi': 'spi_target', 'uart': 'uart_rx'}[kind]
    program = asm.assemble_file(os.path.join(ROOT, 'programs', name, name + '.cham'))[0]
    board.write(program.base, program.words)
    board.write(host.xbar_in_addr(0), [host.input_selects([CLOCK, DATA, None, NOTHING])])
    setup = (dict(div=0x100, autopush=True, push_bits=8, in_base=1, in_right=False, out_right=False, pull_bits=8, out_base=2)
             if kind == 'spi' else dict(div=BIT * 16, autopush=True, push_bits=32, in_base=0, in_right=True))
    board.write(host.engine_addr(0, host.CFG0), host.cfg_words(program.config(), setup.pop('div'), **setup))
    board.call('l %s' % binary)
    board.call('i 30000')                   # the program waits 60,000 clocks with the wires at rest
    board.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
    heard, last = [], board.clock
    while board.clock - last < QUIET // 6:
        board.call('i 300')
        level = board.read(host.engine_addr(0, host.FIFO_STATUS))[0] >> 2 & 3
        if level:
            heard += board.read(host.engine_addr(0, host.RX_FIFO), level)
            last = board.clock
    board.sim.stdin.close()
    board.sim.wait()
    if any(word > 0xFF for word in heard):
        raise RuntimeError('a byte without a stop bit')
    found = dict(bus=kind, bytes=heard, bit=BIT)
    (folder / 'heard.json').write_text(json.dumps(found))
    return found


if __name__ == '__main__':
    print('%d bytes' % len(record(*sys.argv[1:5])['bytes']))
