"""The other side of the wire for targets.py: buses with a clock from outside.

A step holds its levels for at least `least` clocks. `drive` is (mask, levels): the wires it
drives. `look` is what the other side sees when the step begins, and with `hold` as long as it
lasts. `sent` is the word that the host has to get for the bits up to here."""
from dataclasses import dataclass


class Wrong(Exception):
    pass


def pads(outside, out, oe):
    """Who drives 0 wins, a wire that nobody drives is 1. `outside`: (mask, levels)."""
    mask, level = outside
    return (level | ~mask) & (out | ~oe) & 255


@dataclass
class Step:
    drive: tuple
    least: int
    to: tuple = ()
    look: tuple = None          # ('level', pin, level) or ('reply', pin, bit of the word, last?)
    hold: bool = False
    after: int = None           # time counts only while this wire is 1 (a stretched clock)
    sent: int = None


def marks(bits, places=None):
    """All zeros with a single one, and all ones with a single zero."""
    whole = (1 << bits) - 1
    places = range(bits) if places is None else places
    return [0] + [1 << i for i in places] + [whole] + [whole ^ 1 << i for i in places]


class Bus:
    path = None
    config = {}
    memory = {}
    words = (0,)                # what the host sends
    replies = False             # does the other side look at them?
    split = False               # inputs and outputs of the engine are different wires
    fast = ()                   # the names of the times that are asked for
    slow = {}                   # the others, in clocks

    def before(self, times):
        """What comes once, before the first frame."""
        return []

    def steps(self, times):
        """A list of Step. Step 0 is the beginning, .to are places in the list."""
        out = [self.idle(times)] + self.before(times)
        for k in range(len(out) - 1):
            out[k].to = (k + 1,)
        begin = []
        for frame in self.frames(times):
            begin.append(len(out))
            for k, s in enumerate(frame):
                s.to = (len(out) + 1,) if k < len(frame) - 1 else None
                out.append(s)
        again = 0 if out[0].to == () else None
        for s in out:
            if s.to is None or s.to == ():
                s.to = tuple(begin) if s.to == () or again is None else (0,)
        return out

    def wire(self, step, own):
        return step.drive[1] | ~step.drive[0] & 255 if self.split else pads(step.drive, *own)

    def check(self, step, own, replies):
        kind, pin, *what = step.look
        level = (own[0] | ~own[1] if self.split else pads(step.drive, *own)) >> pin & 1
        if kind == 'level':
            if level != what[0]:
                raise Wrong('has pin %d at %d' % (pin, level))
        elif not replies:
            raise Wrong('has no word ready for the next bit')
        elif level != replies[0] >> what[0] & 1:
            raise Wrong('does not have bit %d on the wire' % what[0])

    def clock(self, steps, wires, own):
        """One clock: the step goes on, or it is old enough and the next one begins."""
        at, age, due, replies = wires
        s = steps[at]
        if s.after is None or self.wire(s, own) >> s.after & 1:
            age = min(age + 1, s.least)
            if s.look and s.hold and (age > 1 or s.after is not None):
                self.check(s, own, replies)
        yield at, age, due, replies
        if age < s.least:
            return
        if s.look and s.look[0] == 'reply' and s.look[3]:
            replies = replies[1:]
        for n in s.to:
            t = steps[n]
            if t.look and t.after is None:
                self.check(t, own, replies)
            yield n, 0, due + (t.sent,) if t.sent is not None else due, replies


class SpiTarget(Bus):
    """Mode 0. SCK 0, MOSI 1, MISO 2, CS_N 3."""
    path = 'spi_target/spi_target.cham'
    config = dict(autopush=1, push_bits=8, pull_bits=8, in_base=1, out_base=2, in_right=0, out_right=0)
    fast = ('low', 'high')
    slow = dict(lead=80, gap=80)

    def __init__(self, count, sending):
        self.bits, self.replies = 8 * count, sending
        self.words = marks(8) if sending else (0,)

    def idle(self, t):
        return Step((0b1011, 0b1000), t['gap'])

    def frames(self, t):
        for word in marks(self.bits) if not self.replies else (0, (1 << self.bits) - 1):
            bits = [word >> i & 1 for i in reversed(range(self.bits))]
            f = [Step((0b1011, bits[0] << 1), t['lead'])]
            for i, b in enumerate(bits):
                last = i % 8 == 7
                f.append(Step((0b1011, b << 1 | 1), t['high'], look=('reply', 2, 7 - i % 8, last) if self.replies else None,
                              sent=word >> self.bits - 1 - i & 255 if last else None))
                f.append(Step((0b1011, (bits + [b])[i + 1] << 1), t['low'] if i < len(bits) - 1 else t['lead']))
            yield f


class I2cTarget(Bus):
    """Address 0x50. A write of two bytes, or a write of one and a read of two after a repeated
    START. SCL 0, SDA 1. The times that are not asked for are those of Fast-mode (UM10204)."""
    path = 'i2c_target/i2c_target.cham'
    config = dict(in_base=1, out_base=1, in_right=0, out_right=0, autopush=0, pull_bits=8)
    fast = ('low', 'high')
    slow = dict(hd_sta=36, su_sta=36, su_sto=36, buf=78)

    def __init__(self, reading):
        self.replies = reading
        self.words = marks(8) if reading else (0,)

    def idle(self, t):
        return Step((0, 0), t['buf'])

    @staticmethod
    def drive(scl, sda):
        mask = (not scl) | (not sda) << 1
        return mask, 0

    def bit(self, t, sda, look=None, sent=None):
        return [Step(self.drive(0, sda), t['low']),
                Step(self.drive(1, sda), t['high'], look=look, hold=bool(look), after=0, sent=sent)]

    def byte(self, t, value, sent):
        out = []
        for i in reversed(range(8)):
            out += self.bit(t, value >> i & 1, None, sent if i == 0 else None)
        return out + self.bit(t, 1, ('level', 1, 0))

    def stop(self, t):
        return [Step(self.drive(0, 0), t['low']), Step(self.drive(1, 0), t['su_sto'], after=0)]

    def frames(self, t):
        start = [Step(self.drive(1, 0), t['hd_sta'])]
        for d in marks(8):
            if not self.replies:
                for a, b in (d, 0), (0, d):
                    yield start_of(start) + self.byte(t, 0xA0, None) + self.byte(t, a, 0x100 | a) + self.byte(t, b, b) + self.stop(t)
        if self.replies:
            f = start_of(start) + self.byte(t, 0xA0, None) + self.byte(t, 0x35, 0x135)
            f += [Step(self.drive(0, 1), t['low']), Step(self.drive(1, 1), t['su_sta'], after=0), Step(self.drive(1, 0), t['hd_sta'])]
            f += self.byte(t, 0xA1, 0x200)
            for k in range(2):
                for i in reversed(range(8)):
                    f += self.bit(t, 1, ('reply', 1, i, i == 0))
                f += self.bit(t, k)
            yield f + self.stop(t)


def start_of(steps):
    from copy import copy
    return [copy(s) for s in steps]


class I2sTarget(Bus):
    """Words of 8 bits, left first, without an end. SCK 0, WS 1, SD in 2, SD out 0."""
    path = 'i2s/i2s_target.cham'
    config = dict(in_base=2, out_base=0, in_right=0, out_right=0, pull_bits=32, autopush=0)
    split = True
    fast = ('low', 'high')
    slow = dict(begin=100)

    def __init__(self, sending):
        self.replies = sending
        self.words = [w << 24 for w in marks(8)] if sending else (0,)

    def idle(self, t):
        return Step((7, 0b011), t['begin'])

    def before(self, t):
        return [Step((7, 0), t['begin']), Step((7, 1), t['begin'])]

    def frames(self, t):
        for word in marks(16) if not self.replies else (0, 0xFFFF):
            f = []
            for i in range(16):
                rest = (7 <= i < 15) << 1 | (word >> 15 - i & 1) << 2
                sent = None if i % 8 < 7 else word >> 8 if i == 7 else word & 255
                f += [Step((7, rest), t['low']),
                      Step((7, rest | 1), t['high'], look=('reply', 0, 31 - i % 8, i % 8 == 7) if self.replies else None, sent=sent)]
            yield f


class TdmTarget(Bus):
    """Frames of four words of 32 bits, without an end. BCLK 0, FS 1, DIN 2, DOUT 3."""
    path = 'tdm_audio/tdm_target.cham'
    config = dict(in_base=2, out_base=3, in_right=0, out_right=0, pull_bits=32, autopush=0)
    split = True
    fast = ('low', 'high')
    slow = dict(begin=100)

    def __init__(self, sending):
        self.replies = sending
        self.words = marks(32, (0, 1, 2, 31)) if sending else (0,)

    def idle(self, t):
        return Step((7, 0), t['begin'])

    def before(self, t):
        return [Step((7, 1), t['begin']), Step((7, 2), t['begin']), Step((7, 3), t['begin'])]

    def frames(self, t):
        for word in marks(128, (0, 1, 2, 31, 32, 127)) if not self.replies else (0, (1 << 128) - 1):
            f = []
            for i in range(128):
                rest = (i == 127) << 1 | (word >> 127 - i & 1) << 2
                sent = word >> 127 - i & 0xFFFFFFFF if i % 32 == 31 else None
                f += [Step((7, rest), t['low']),
                      Step((7, rest | 1), t['high'], look=('reply', 3, 31 - i % 32, i % 32 == 31) if self.replies else None, sent=sent)]
            yield f


class MicrowireRead(Bus):
    """READ of one word. SK 0, SI 1, SO 2, CS 3. The controller looks at SO as SK rises."""
    path = 'microwire/microwire_eeprom.cham'
    config = dict(in_base=1, out_base=2, in_right=0, out_right=0)
    memory = {'mem': [(0x8001 << a % 16 | a * 0x155) & 0xFFFF for a in range(64)]}
    fast = ('low', 'high')
    slow = dict(lead=60, gap=60)

    def idle(self, t):
        return Step((0b1011, 0), t['gap'])

    def frames(self, t):
        for a in (0, 1, 2, 4, 8, 16, 32, 21, 42, 63):
            bits = [1, 1, 0] + [a >> i & 1 for i in reversed(range(6))]
            word = self.memory['mem'][a]
            answer = [None] * 9 + [0] + [word >> i & 1 for i in reversed(range(16))]
            f = [Step((0b1011, 0b1010), t['lead'])]
            for i, seen in enumerate(answer):
                b = (bits + [0] * 20)[i] << 1 | 8
                f += [Step((0b1011, b | 1), t['high'], look=None if seen is None else ('level', 2, seen)),
                      Step((0b1011, (bits + [0] * 20)[i + 1] << 1 | 8), t['low'])]
            yield f


BUSES = {
    'spi_target, one byte in a selection, receives': SpiTarget(1, False),
    'spi_target, one byte in a selection, sends': SpiTarget(1, True),
    'spi_target, two bytes in a selection, receives': SpiTarget(2, False),
    'spi_target, two bytes in a selection, sends': SpiTarget(2, True),
    'i2c_target, written to': I2cTarget(False),
    'i2c_target, read from': I2cTarget(True),
    'i2s_target, receives': I2sTarget(False),
    'i2s_target, sends': I2sTarget(True),
    'tdm_target, receives': TdmTarget(False),
    'tdm_target, sends': TdmTarget(True),
    'microwire_eeprom, READ': MicrowireRead(),
}
