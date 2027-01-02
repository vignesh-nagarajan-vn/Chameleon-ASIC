"""Random Python scripts for smbus2, as people write them: functions, a class, loops, comprehensions, lambdas,
generators, a callback, calls inside arguments and over several lines. The same seed gives the same script.
Each ends by itself. They know nothing of the debugger and note nothing."""

import random

HEAD = '''#!/usr/bin/env python3
from functools import partial

from smbus2 import SMBus, i2c_msg

EEPROM, SENSOR = 0x50, 0x48
'''


class Script:
    def __init__(self, seed):
        self.r, self.out, self.functions, self.count = random.Random('python %d' % seed), [], [], 0

    def name(self, *words):
        self.count += 1
        return '%s_%d' % (self.r.choice(words), self.count)

    def page(self, n):
        """A place in the EEPROM from which n bytes stay inside its page of 8."""
        at = self.r.randrange(32) * 8 + self.r.randrange(9 - n)
        return at

    def value(self, names):
        r = self.r
        a = r.choice(names) if names and r.random() < .6 else str(r.randrange(256))
        return '%s & 255' % a if a.isdigit() is False and r.random() < .5 else '(%s * %d + %d) & 255' % (a, r.randrange(1, 9), r.randrange(99))

    def read(self, names):
        """An expression that reads and gives a number."""
        r = self.r
        return r.choice((
            lambda: 'bus.read_byte_data(EEPROM, 0x%02x)' % r.randrange(256),
            lambda: 'bus.read_byte_data(EEPROM, %s)' % self.value(names),
            lambda: 'bus.read_word_data(SENSOR, %d)' % r.randrange(1, 4),
            lambda: 'sum(bus.read_i2c_block_data(EEPROM, 0x%02x, %d))' % (r.randrange(240), r.randrange(1, 9)),
            lambda: 'bus.read_i2c_block_data(SENSOR, %d, 2)[0]' % r.randrange(1, 4),
            lambda: 'bus.read_byte(EEPROM)',
        ))()

    def write(self, names):
        """One or more lines that write."""
        r, n = self.r, self.r.randrange(1, 6)
        return r.choice((
            lambda: ['bus.write_byte_data(EEPROM, 0x%02x, %s)' % (r.randrange(256), self.value(names))],
            lambda: ['bus.write_word_data(SENSOR, %d, %s)' % (r.randrange(2, 4), self.value(names))],
            lambda: ['bus.write_byte_data(EEPROM, 0x%02x, %s & 255)' % (r.randrange(256), self.read(names))],
            lambda: ['bus.write_i2c_block_data(EEPROM, 0x%02x, [%s])' % (self.page(n), ', '.join(self.value(names) for _ in range(n)))],
            lambda: ['bus.write_i2c_block_data(', '    EEPROM,', '    0x%02x,' % self.page(n), '    [%s],' % ', '.join(self.value(names) for _ in range(n)), ')'],
            lambda: ['bus.write_byte(EEPROM, 0x%02x)' % r.randrange(200)],
            lambda: ['bus.i2c_rdwr(i2c_msg.write(EEPROM, [0x%02x, %s]))' % (r.randrange(256), self.value(names))],
            lambda: ['out = i2c_msg.write(EEPROM, [0x%02x])' % r.randrange(200), 'back = i2c_msg.read(EEPROM, %d)' % n, 'bus.i2c_rdwr(out, back)'],
        ))()

    def block(self, names, depth=0):
        r, rows = self.r, []
        for _ in range(r.randrange(1, 4)):
            p = r.random()
            if p < .25:
                v = self.name('x', 'level', 'state')
                rows.append('%s = %s' % (v, self.read(names)))
                names = names + [v]
            elif p < .5 or depth > 2:
                rows += self.write(names)
            elif p < .6:
                v = self.name('k', 'n')
                rows += ['for %s in range(%d):' % (v, r.randrange(1, 4)), *('    ' + x for x in self.block(names + [v], depth + 1))]
            elif p < .7:
                rows += ['if %s %% 2:' % self.read(names), *('    ' + x for x in self.block(names, depth + 1)),
                         'else:', *('    ' + x for x in self.block(names, depth + 1))]
            elif p < .76:
                v = self.name('row')
                rows.append('%s = [bus.read_byte_data(EEPROM, k + %d) for k in range(%d)]' % (v, r.randrange(200), r.randrange(1, 4)))
                rows.append('%s = sum(%s)' % (v, v))
                names = names + [v]
            elif p < .82:
                rows += ['try:', *('    ' + x for x in self.write(names)), 'finally:', *('    ' + x for x in self.write(names))]
            elif p < .88:
                rows.append('twice(lambda: bus.write_byte_data(EEPROM, 0x%02x, %s))' % (r.randrange(256), self.value(names)))
            elif p < .92:
                rows.append('twice(partial(bus.write_byte_data, EEPROM, 0x%02x, %s))' % (r.randrange(256), self.value(names)))
            elif p < .95:
                rows += ['for value in readings(%d):' % r.randrange(1, 4), '    bus.write_byte_data(EEPROM, 0x%02x, value)' % r.randrange(256)]
            elif self.functions:
                rows.append('%s(%s)' % (r.choice(self.functions), self.value(names)))
            else:
                rows += self.write(names)
        return rows

    def text(self):
        r = self.r
        out = [HEAD, 'bus = SMBus(BUS)', '', '', 'def twice(work):', '    work()', '    work()', '', '',
               'def readings(count):', '    for k in range(count):', '        yield bus.read_byte_data(EEPROM, k)', '', '']
        for _ in range(r.randrange(2, 5)):
            name = self.name('save', 'update', 'check', 'refresh', 'log')
            out += ['def %s(a):' % name, *('    ' + x for x in self.block(['a'])), '', '']
            self.functions.append(name)
        device = self.name('Device')
        out += ['class %s:' % device, '    def __init__(self, scale):', '        self.scale = scale', '', '    def sync(self, a):',
                *('        ' + x for x in self.block(['a', 'self.scale'])), '', '', 'def main():', '    device = %s(%d)' % (device, r.randrange(9)),
                '    device.sync(3)', *('    ' + x for x in self.block([])), *('    %s(%d)' % (f, r.randrange(256)) for f in self.functions),
                '', '', "if __name__ == '__main__':", '    main()', '    bus.close()', '']
        return '\n'.join(out)


def script(seed, bus):
    return Script(seed).text().replace('SMBus(BUS)', 'SMBus(%d)' % bus)


if __name__ == '__main__':
    import sys
    print(script(int(sys.argv[1]), 3))
