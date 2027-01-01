"""The second way: does the data sheet allow this byte?

sheets/NAME.txt has the rules of one device, in this language. # starts a remark.

    device 0x30                     its address on the bus
    pointer 6:0                     only these bits of the byte after the address are the register
    words big                       registers of 16 bits, high byte first, each with its own number
    0x00 ENABLE, 7.6.1, reset 0x00  a register: number (or 0x10-0x2F), name, section of the data sheet
        7 LOG_EN any                bits, name, rule. any: every value is allowed
        4:2 GAIN 0..5 7             only these values
        1:0 - keep                  reserved: has to stay what it is, or go back to its reset value
    0x0C STATUS, 7.6.13, read-only
    0x00+1 CONTROL, 4.1             two bytes at 0x00 and 0x01, low byte first, one value
    0x09 PC, 7.6.10, needs 0x00[5:4]=0      allowed only if the other register has this value (A or B)
    0x0D RESET, 7.6.14, clears 0xFF         this value puts everything back to its reset value
    checksum 0x60 of 0x40-0x5F, 5.6         255 minus the sum of these bytes
    time bus-free 66 us, 8.11       between a STOP and the next START. Needs the recording of the wires

A register that is not in the file must not be written. What a register has is known from its reset
value, from reads and from writes. A rule whose register is not known says nothing.
"""

import re

import goodrun
from goodrun import Suspicion


def number(text):
    return int(text, 0)


def span(text):
    high, _, low = text.partition(':')
    return int(high), int(low or high)


class Register:
    def __init__(self, first, last, more, name, section, options):
        self.first, self.last, self.more, self.name, self.section = first, last, more, name, section
        self.read_only = 'read-only' in options
        self.reset = self.clears = None
        self.needs, self.fields = [], []
        for option in options:
            word, _, rest = option.partition(' ')
            if word == 'reset':
                self.reset = number(rest)
            elif word == 'clears':
                self.clears = number(rest)
            elif word == 'needs':
                self.needs.append([(number(a), *span(b), number(c)) for a, b, c in re.findall(r'(0x\w+)\[([\d:]+)\]=(\w+)', rest)])
            elif option != 'read-only':
                raise ValueError('what is "%s"?' % option)


class Sheet:
    def __init__(self, text):
        self.device, self.big, self.mask = None, False, 0xFF
        self.registers, self.sums, self.limits, self.title = [], [], [], ''
        for n, row in enumerate(text.splitlines(), 1):
            if n == 1:
                self.title = row.lstrip('# ')
            row = row.partition('#')[0].rstrip()
            if not row:
                continue
            try:
                self.row(row)
            except (ValueError, IndexError, TypeError) as problem:
                raise ValueError('line %d, "%s": %s' % (n, row.strip(), problem)) from None

    def row(self, row):
        words = row.split()
        if row[0].isspace():
            high, low = span(words[0])
            rule = ' '.join(words[2:])
            if rule not in ('any', 'keep'):
                rule = {v for part in words[2:] for a, _, b in [part.partition('..')] for v in range(number(a), number(b or a) + 1)}
                if not rule:
                    raise ValueError('no rule')
            self.registers[-1].fields.append((high, low, words[1], rule))
        elif words[0] == 'device':
            self.device = number(words[1])
        elif words[0] == 'pointer':
            high, low = span(words[1])
            self.mask = (2 << high) - (1 << low)
        elif words[:2] == ['words', 'big']:
            self.big = True
        elif words[0] == 'checksum':
            first, last = words[3].rstrip(',').split('-')
            self.sums.append((number(words[1]), number(first), number(last), words[4]))
        elif words[:2] == ['time', 'bus-free']:
            self.limits.append((float(words[2]), words[4]))
        else:
            head, section, *options = [part.strip() for part in row.split(',')]
            where, name = head.split(None, 1)
            first, _, last = where.partition('-')
            first, _, more = first.partition('+')
            self.registers.append(Register(number(first), number(last or first), number(more or '0') or int(self.big), name, section, options))

    def find(self, place):
        """(the register, which of its bytes)"""
        register, index = place
        for r in self.registers:
            if self.big and r.first <= register <= r.last:
                return r, index % 2
            if not self.big and r.first <= register + index <= r.last + r.more:
                return r, register + index - r.first if r.more else 0
        return None, 0

    def times(self, path):
        import busrules
        return [s for limit, section in self.limits for s in busrules.free(path, limit, 'The data sheet wants %g us, section %s.' % (limit, section))]


class Watch:
    def __init__(self, sheet):
        self.sheet, self.number, self.notes = sheet, 0, []
        self.now = {}
        self.clear()

    def clear(self):
        self.now = {}
        for r in self.sheet.registers:
            if r.reset is not None:
                for register in range(r.first, r.last + 1):
                    for k in range(r.more + 1):
                        self.now[self.cell(register, k)] = r.reset >> 8 * (r.more - k if self.sheet.big else k) & 0xFF

    def cell(self, register, k):
        return (register, k) if self.sheet.big else register + k

    def known(self, register, high, low):
        """These bits of a register, or None."""
        if not self.sheet.big:
            value = self.now.get(register + low // 8)
            return None if value is None else value >> low % 8 & (2 << high - low) - 1
        value = [self.now.get((register, k)) for k in (0, 1)]
        return None if None in value else (value[0] << 8 | value[1]) >> low & (2 << high - low) - 1

    def feed(self, event):
        self.number += 1
        device, read, register, index, value = event
        if device != self.sheet.device or register is None:
            return None
        register &= self.sheet.mask
        r, k = self.sheet.find((register, index))
        text = None if read else self.judge(r, k, register, index, value)
        place = self.cell(register, k) if self.sheet.big else register + index
        if not read and r and r.clears == value:
            self.clear()
        else:
            self.now[place] = value
        if text is None:
            return None
        return Suspicion(self.number, event, 'rule', text + (' %s, section %s.' % (r.name, r.section) if r else ''))

    def judge(self, r, k, register, index, value):
        if r is None:
            return 'the data sheet has no register 0x%02X.' % (register if self.sheet.big else register + index)
        if r.read_only:
            return 'this register is read-only.'
        for choices in r.needs:
            have = [self.known(a, high, low) for a, high, low, _ in choices]
            if None not in have and not any(h == want for h, (*_, want) in zip(have, choices)):
                return 'this is allowed only with ' + ' or '.join('0x%02X[%s]=%d' % (a, high if high == low else '%d:%d' % (high, low), w) for a, high, low, w in choices) + ', and it has %s.' % ', '.join(map(str, have))
        for place, first, last, section in self.sheet.sums:
            if not self.sheet.big and register + index == place:
                block = [self.now.get(n) for n in range(first, last + 1)]
                if None not in block and value != 255 - sum(block) & 0xFF:
                    return 'the checksum of the block is 0x%02X, section %s.' % (255 - sum(block) & 0xFF, section)
        shift = 8 * ((r.more - k) if self.sheet.big else k)         # this byte has the bits shift + 7 to shift
        before = self.now.get(self.cell(register, 0)) if k else None
        for high, low, name, rule in r.fields:
            if rule == 'any' or high < shift or low > shift + 7:
                continue
            mask = ((2 << high) - (1 << low)) >> shift & 0xFF
            if rule == 'keep':
                old, reset = self.now.get(self.cell(register, k) if self.sheet.big else register + index), r.reset
                allowed = [v for v in (old, None if reset is None else reset >> shift & 0xFF) if v is not None]
                if allowed and all((v ^ value) & mask for v in allowed):
                    return 'the reserved bits %d:%d have to stay 0x%02X.' % (high, low, allowed[0] & mask)
                continue
            # Values that fit to this byte, and to the one before it in the same message
            fit = [v for v in rule if (v << low >> shift & 0xFF) & mask == value & mask]
            if k and index and before is not None:
                other = 8 * r.more if self.sheet.big else 0
                wide = ((2 << high) - (1 << low)) >> other & 0xFF
                fit = [v for v in fit if (v << low >> other & 0xFF) & wide == before & wide]
            if not fit:
                return '%s cannot be 0x%X here.' % (name if name != '-' else 'bits %d:%d' % (high, low), (value & mask) << shift >> low)
        return None

    def end(self):
        return None
