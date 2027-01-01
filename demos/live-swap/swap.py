"""Another program for an engine, in the middle of a byte that it passes on.

programs/i2c_break sits in an I2C bus. Here the host gives its engine another program while a
controller talks to a device through it, and no bit is lost. I2C lets a target hold SCL low, and
the program does that anyway. So the old program stops at the next bit, with SCL low. The new one
goes on at the same bit.

  1. The new program is already in a free part of the memory. The old one runs.
  2. The host changes one instruction at each of four places where the program is about to
     let SCL go. There the engine now waits for the host, and the controller waits for SCL.
  3. The host stops the engine and reads from it where it is: the place, the bit counter, and the
     bits so far. The device, the register and so on are in the program's words.
  4. A few instructions bring this back in the new program, and it lets SCL go.

    Swap(chip, old, new).begin()    step 2. `chip.irq` rises when the engine waits
    Swap.finish()                   steps 3 and 4
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools'))
from chameleon import asm, host  # noqa: E402

WORDS = 'phase', 'addr', 'ptr', 'owner', 'reg', 'pos', 'index', 'byte', 'key'      # they lie one after the other
ONES = 0xFFFF               # Y after the last round of a loop: it has 16 bits
ROOM = 24


def words(text, base):
    return asm.assemble_one('.program part\n' + text, base=base).words


def places(program):
    """{name: (address of the instruction, the first instruction of its parking place)}"""
    at, all_words = program.labels, program.words
    loop = next(a for a in range(at['rxbit'], at['address']) if all_words[a - program.base] == words('    jmp y--, %d\n' % at['rxbit'], a)[0])
    return {'first': (at['rxbyte'] + 2, 'nop'), 'bit': (loop, None), 'pulse': (at['pulse'], 'nop'), 'answer': (at['rdstart'] + 1, 'nop')}


def calls(program):
    """Where `pulse` returns to: after the ACK that the chip gives, after a bit to the controller, and
    after the controller's ACK."""
    a, b, c = (program.base + n + 1 for n, w in enumerate(program.words) if w == words('    call %d\n' % program.labels['pulse'], 0)[0])
    return a, b, c


class Swap:
    def __init__(self, chip, old, new, park, resume, engine=0):
        """`park` and `resume` are free words of the memory, ROOM each."""
        self.chip, self.old, self.new, self.park, self.resume, self.engine = chip, old, new, park, resume, engine
        self.places = places(old)

    def register(self, number):
        return host.engine_addr(self.engine, number)

    def begin(self, order=None):
        """The engine stops at the next of the four places that it comes to. In any order: until the last
        word is written, it may pass one that is not changed yet."""
        parked, text = {}, ''
        for name in self.places:
            parked[name] = self.park + 3 * len(parked)
            text += '    set pindirs, 1, 1\n    evt irq 1\n    wait 1 flag 7\n'       # no one sets this flag
        self.parked = parked
        self.chip.write(self.park, words(text, self.park))
        for name in order or self.places:
            address = self.places[name][0]
            jump = '    jmp y--, %d\n' if name == 'bit' else '    jmp %d\n'
            self.chip.write(address, words(jump % parked[name], address))

    def finish(self):
        """The engine waits, SCL is low. Returns (place, bit)."""
        chip, old, new = self.chip, self.old, self.new
        chip.write(self.register(host.CONTROL), [host.CTRL_STOP])
        pc, _, y, osr, isr = chip.read(self.register(host.DEBUG0), 5)
        place = {address + 2: name for name, address in self.parked.items()}[pc]
        state = chip.read(old.labels['phase'], len(WORDS))
        chip.write(new.labels['phase'], state)
        ack, bit, last = calls(new)
        back = ack if state[0] else last if y == ONES else bit
        go = {'first': '    jmp %d\n' % (new.labels['rxbyte']), 'bit': '    set pindirs, 1, 0\n    jmp %d\n' % new.labels['rxbit'],
              'pulse': '    call %d\n    jmp %d\n' % (new.labels['pulse'], back), 'answer': '    jmp %d\n' % (new.labels['rdstart'] + 1)}[place]
        text = '    ld x, [%d]\n    mov tmo, x\n    ld isr, [%d]\n    ld osr, [%d]\n    ld y, [%d]\n' % (
            new.labels['halfbit'], self.resume + 12, self.resume + 13, self.resume + 14) + go
        code = words(text, self.resume)
        chip.write(self.resume, code + [0] * (12 - len(code)) + [isr, osr, y])
        chip.write(self.register(host.CFG0), [self.resume])
        chip.write(self.register(host.CONTROL), [host.CTRL_STICKY_CLEAR])
        chip.write(self.register(host.CONTROL), [host.CTRL_START])
        for address, _ in self.places.values():     # the old one is whole again for the next time
            chip.write(address, [old.words[address - old.base]])
        reading = state[0] == 0 and place in ('pulse', 'answer')
        if place in ('first', 'bit'):
            return ('address', 'register', 'data')[state[0]], 7 if place == 'first' else y
        if place == 'answer' or back != bit:
            return ('ACK of the controller' if reading and place == 'pulse' else 'ACK'), None
        return 'data to the controller', y
