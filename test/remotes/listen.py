"""One capture, played on an input pin of the chip. The five infrared receivers of programs/ listen.

It is the Verilator model of test/realrate/board.py. Four receivers run at the same time, each on an engine, and the
fifth runs alone in a second pass with the same signal. All read the same pin. The programs are as they are in the
repository, with the settings of their READMEs. To save time everything runs SPEED times faster: the signal, and the
receivers by their clock dividers. One clock of the chip is then 0.8 us of the signal."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'realrate')]
from board import Board, ui  # noqa: E402
from chameleon import host  # noqa: E402

LEFT = dict(in_right=False)
TIMING = 'timing error'
SPEED = 50


# What a receiver says, as IRMP says it: (protocol, address, command), or None for a repeat code, or TIMING.

def nec(words):
    for w in words:
        status = w >> 24
        if status == 1:
            yield None
        elif status == 0x80:
            yield 'inverted command wrong'
        else:
            yield TIMING if status else ('NEC', w & 0xFFFF, w >> 16 & 255)


def rc5(words):
    for w in words:             # IRMP's bit 6 of the command is the inverted field bit, as here. It gives no toggle bit
        yield TIMING if w >> 15 & 1 else ('RC5', w >> 6 & 31, w & 63 | (~w >> 6 & 64))


def rc6(words):
    for data, info in zip(words[::2], words[1::2]):
        mode, count = info >> 1 & 7, info >> 8 & 63
        if info >> 15 & 1:
            yield TIMING
        elif mode == 0:
            yield 'RC6', data >> 8, data & 255
        elif count == 32:       # IRMP leaves out the top bit of each half: a fixed one, and the toggle bit of this mode
            yield 'RC6A', data >> 16 & 0x7FFF, data & 0x7FFF
        else:
            yield 'RC6 with mode %d and %d bits' % (mode, count), 0, data


def sirc(words):
    for w in words:             # IRMP: 12 to 15 bits are the command, five more the address, and how many more than 12
        count = w >> 24 & 31
        yield TIMING if w >> 31 else ('SIRCS', count - 12 << 8 | (w >> 15 & 31), w & 0x7FFF)


def samsung(words):
    for w in words:
        status = w >> 28
        if status == 8:
            yield 'inverted command wrong'
        else:
            yield TIMING if status else ('SAMSUNG', w & 0xFFFF, (w >> 16 & 15) << 8 | w >> 20 & 255)


PASSES = [[('ir_nec/nec_rx.cham', 562.5 / 16, {}, nec), ('ir_rc5/rc5_rx.cham', 889 / 16, LEFT, rc5),
           ('ir_rc6/ir_rc6_rx.cham', 444.4 / 8, LEFT, rc6), ('ir_sirc/ir_sirc_rx.cham', 600 / 16, {}, sirc)],
          [('ir_irmp/samsung_rx.cham', 25, {}, samsung)]]


def chip(pulses, speed=SPEED, poll_us=500):
    """[what each receiver said, in order] for a line of (level, us). The host reads the FIFOs every half millisecond."""
    out = []
    for programs in PASSES:
        with Board() as b:
            b.drive(ui(0), 1)
            b.wait_us(5)
            at = 0
            for e, (path, tick, cfg, _) in enumerate(programs):
                at += len(b.load(e, path, tick / speed, base=at, ins=[ui(0)], **cfg).words)
            b.start(*range(len(programs)))
            begin = b.us() + 5000 / speed
            b.play(ui(0), [(level, us / speed) for level, us in pulses], at=begin)
            end, got = begin + sum(us for _, us in pulses) / speed, [[] for _ in programs]
            while b.us() < end:
                for e, words in enumerate(got):
                    for _ in range(b.levels(e)[1]):
                        words += b.read(host.engine_addr(e, host.RX_FIFO))
                b.wait_us(poll_us / speed)
        out += [list(read(words)) for (_, _, _, read), words in zip(programs, got)]
    return out
