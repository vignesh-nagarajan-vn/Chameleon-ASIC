"""Random C programs that use Zephyr's I2C calls in many ways: loops, branches,
recursion, macros, function pointers, calls inside arguments, calls over several
lines, two source files and a header.

    program(seed)    {file name: text}. The same seed gives the same program

The text has marks in it. `for_target` takes them out: that is the C program.
`for_host` turns each into the place where it stands, so that a normal run on
this computer can say who called whom (host.h). No mark moves a line.
"""

import random
import re

CALL, ENTER = '\x01', '\x02'            # before a "(" of a call; of a definition

STYLE = """\
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>
#include "parts.h"
"""


def for_target(text):
    return text.replace(CALL, '').replace(ENTER, '')


def for_host(text):
    text = text.replace(CALL + '()', '(HERE)').replace(CALL + '(', '(HERE, ')
    text = text.replace('finished(void)', 'finished(struct where)')
    return re.sub(ENTER + r'\((.*)\)\n\{', r'(struct where from_, \1)\n{ ENTER(from_);', text)


class File:
    def __init__(self, text=''):
        self.lines = text.split('\n')[:-1]

    def add(self, depth, text):
        self.lines += ['\t' * depth + line if line else '' for line in text.split('\n')]

    def __str__(self):
        return '\n'.join(self.lines) + '\n'


class Program:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.functions = []             # (name, number of parameters, returns)
        self.count = 0                  # of names

    def name(self, *words):
        self.count += 1
        return '%s_%d' % (self.r.choice(words), self.count)

    # Expressions: unsigned, so nothing overflows and nothing is negative --------
    def value(self, scope, depth=2):
        r = self.r
        if depth == 0 or r.random() < .3:
            return r.choice(scope + [str(r.randrange(256)), '0x%02x' % r.randrange(256)])
        a, b = self.value(scope, depth - 1), self.value(scope, depth - 1)
        return r.choice(['(%s + %s)' % (a, b), '(%s ^ %s)' % (a, b), '(%s * %d)' % (a, r.randrange(3, 17)),
                         '(%s >> %d)' % (a, r.randrange(1, 4)), '(%s %% %d)' % (a, r.randrange(2, 90)),
                         '(%s & 0x%02x)' % (a, r.randrange(1, 256)), '(calls + %s)' % a])

    def condition(self, scope):
        r = self.r
        return r.choice(['%s & 1', '%s & 4', '%s %% 3 == 1', '(%s & 0xff) > 100', '!(%s & 2)']) % self.value(scope, 1)

    def split(self, call, depth):
        """The arguments over several lines, now and then."""
        if self.r.random() < .75 or call.count('\n'):
            return call
        parts, level, last = [], 0, 0
        for k, c in enumerate(call):
            level += (c in '({') - (c in ')}')
            if c == ',' and level == 1 and self.r.random() < .6:
                parts.append(call[last:k + 1])
                last = k + 2
        return '\n\t\t'.join(parts + [call[last:]])

    # Statements ---------------------------------------------------------------
    def two(self, scope):
        """Where, and what. Sometimes the second one is a call that uses the bus
        first. C does not say which argument comes first, so then the other one
        is a number."""
        giving = [f for f in self.functions if f[2]]
        if giving and self.r.random() < .15:
            return str(self.r.randrange(256)), self.call(self.r.choice(giving), scope)
        return self.value(scope), self.value(scope)

    def call(self, function, scope):
        name, parameters, _ = function
        return '%s%s(%s)' % (name, CALL, ', '.join(self.value(scope, 1) for _ in range(parameters)))

    def io(self, out, depth, scope):
        r = self.r
        n = r.choice([1, 1, 2, 2, 3, 4, 5, 8, 11])
        few = min(n, 4)
        (at, value), sensor = self.two(scope), r.choice(['ALARM', 'HYSTERESIS'])
        kind = r.choice(['burst write'] * 3 + ['byte write'] * 3 + ['macro'] * 2 + [
            'burst read', 'burst read', 'byte read', 'byte read', 'write', 'write read', 'two calls',
            'messages', 'update', 'sensor write', 'sensor read', 'sensor config', 'two on a line'])
        out.add(depth, r.choice(['calls++;', 'calls += 1;', 'calls++;    /* count it */']))
        if kind in ('burst write', 'write', 'messages'):
            first = 1 if kind == 'write' else 0
            i = self.name('i', 'k')
            if r.random() < .5:
                out.add(depth, 'for (unsigned int %s = 0; %s < %d; %s++) {' % (i, i, n + first, i))
                out.add(depth + 1, 'block[%s] = %s;' % (i, self.value(scope + [i])))
                out.add(depth, '}')
            else:
                for k in range(r.randrange(1, 3)):
                    out.add(depth, 'block[%d] = %s;' % (r.randrange(n + first), self.value(scope)))
        call = {
            'burst write': 'i2c_burst_write@(bus, EEPROM, %s, block, %d)' % (at, n),
            'write': 'i2c_write@(bus, block, %d, EEPROM)' % (n + 1),
            'byte write': 'i2c_reg_write_byte@(bus, EEPROM, %s, %s)' % (at, value),
            'burst read': 'i2c_burst_read@(bus, EEPROM, %s, block, %d)' % (at, few),
            'byte read': 'i2c_reg_read_byte@(bus, EEPROM, %s, &block[%d])' % (at, r.randrange(12)),
            'write read': 'i2c_write_read@(bus, EEPROM, &block[%d], 1, block, %d)' % (r.randrange(12), few),
            'update': 'i2c_reg_update_byte@(bus, EEPROM, %s, 0x%02x, %s)' % (
                at, r.randrange(1, 256), value),
            'sensor write': 'i2c_burst_write@(bus, SENSOR, %s, block, 2)' % sensor,
            'sensor read': 'i2c_burst_read@(bus, SENSOR, %s, block, 2)' % r.choice(['TEMPERATURE', sensor]),
            'sensor config': 'i2c_reg_write_byte@(bus, SENSOR, CONFIG, %s)' % value,
            'macro': r.choice(['STORE(%s, %s)', 'FETCH(%s, %s & 7)', 'STORE_TWICE(%s, %s)']) % (
                at, self.value(scope)),
        }.get(kind)
        if kind == 'two calls':
            out.add(depth, 'i2c_write@(bus, &block[%d], 1, EEPROM);'.replace('@', CALL) % r.randrange(12))
            call = 'i2c_read@(bus, block, %d, EEPROM)' % few
        elif kind == 'two on a line':
            call = 'i2c_reg_read_byte@(bus, EEPROM, %s, block); i2c_reg_write_byte@(bus, EEPROM, %s, block[0])' % (
                at, self.value(scope))
        elif kind == 'messages':
            out.add(depth, 'pointer = %s;' % at)
            out.add(depth, 'messages[0] = (struct i2c_msg) { .buf = &pointer, .len = 1, .flags = I2C_MSG_WRITE };')
            read = r.random() < .5
            out.add(depth, 'messages[1] = (struct i2c_msg) {\n\t.buf = block, .len = %d,\n\t.flags = %s\n};' % (
                few, 'I2C_MSG_RESTART | I2C_MSG_READ | I2C_MSG_STOP' if read else 'I2C_MSG_WRITE | I2C_MSG_STOP'))
            call = 'i2c_transfer@(bus, messages, 2, EEPROM)'
        call = call.replace('@', CALL)
        if ';' not in call and not call.isupper() and kind != 'macro':
            call = self.split(call, depth)
            form = r.random()
            if form < .15:
                return out.add(depth, 'if (%s) {\n\tcalls += 100;\n}' % call)
            if form < .3:
                return out.add(depth, 'failed |= %s;' % call)
        out.add(depth, call + ';')

    def statement(self, out, depth, scope, budget, loop):
        r = self.r
        kind = r.choice(['io'] * 6 + ['call'] * 4 + ['for', 'for', 'if', 'if', 'switch', 'while', 'set', 'set',
                                                    'gap', 'pointer', 'skip'])
        if budget <= 0 and kind in ('for', 'if', 'switch', 'while'):
            kind = 'io'
        if kind == 'io':
            self.io(out, depth, scope)
        elif kind == 'call' and self.functions:
            f = r.choice(self.functions)
            call = self.split(self.call(f, scope), depth)
            out.add(depth, ('a = %s;' if f[2] else '%s;') % call)
        elif kind == 'pointer' and self.tables:
            out.add(depth, '%s[%s & 1]%s(%s);' % (r.choice(self.tables), self.value(scope, 1), CALL, self.value(scope, 1)))
        elif kind == 'for':
            i = self.name('i', 'j', 'row')
            out.add(depth, 'for (unsigned int %s = 0; %s < %d; %s++) {' % (i, i, r.randrange(1, 4), i))
            self.block(out, depth + 1, scope + [i], budget - 1, True)
            out.add(depth, '}')
        elif kind == 'while':
            n = self.name('left', 'n')
            out.add(depth, 'unsigned int %s = %d;\n' % (n, r.randrange(1, 4)))
            head, foot = r.choice([('while (%s--) {' % n, '}'), ('do {', '} while (--%s);' % n)])
            out.add(depth, head)
            self.block(out, depth + 1, scope + [n], budget - 1, False)
            out.add(depth, foot)
        elif kind == 'if':
            out.add(depth, 'if (%s) {' % self.condition(scope))
            self.block(out, depth + 1, scope, budget - 1, loop)
            if r.random() < .5:
                out.add(depth, '} else {')
                self.block(out, depth + 1, scope, budget - 1, loop)
            out.add(depth, '}')
        elif kind == 'switch':
            out.add(depth, 'switch (%s %% 3) {' % self.value(scope, 1))
            for label in 'case 0:', 'case 1:', 'default:':
                out.add(depth, label)
                self.block(out, depth + 1, scope, budget - 1, False)
                if label != 'default:' and r.random() < .8:
                    out.add(depth + 1, 'break;')
                elif label != 'default:':
                    out.add(depth + 1, '__fallthrough;')
            out.add(depth, '}')
        elif kind == 'set':
            out.add(depth, r.choice(['a = %s;', 'a += %s;', 'block[a %% sizeof(block)] = %s;']) % self.value(scope))
        elif kind == 'skip' and loop:
            out.add(depth, 'if (%s) {\n\t%s;\n}' % (self.condition(scope), r.choice(['continue', 'break'])))
        else:
            out.add(depth, r.choice(['', '/* nothing here */', '\n/* and on\n   it goes */']))

    def block(self, out, depth, scope, budget, loop):
        for _ in range(self.r.choice([1, 1, 2, 2, 3])):
            self.statement(out, depth, scope, budget, loop)

    def function(self, out, exported=False):
        r = self.r
        name = self.name('save', 'load', 'check', 'sync', 'report', 'refresh', 'copy', 'apply')
        gives, again = r.random() < .4, r.random() < .15
        names = r.sample(['at', 'level', 'mode', 'start', 'mask'], r.randrange(1, 4))
        out.add(0, '\n%s%s %s%s(%s)\n{' % (
            '' if exported else r.choice(['static ', 'static ', 'static inline ']),
            'unsigned int' if gives else 'void', name, ENTER, ', '.join('unsigned int ' + n for n in names)))
        out.add(1, 'unsigned int a = %s;\n' % self.value(names))
        if again:               # `at` counts down in a function that calls itself
            out.add(1, 'unsigned int deep = %s & 3;\n' % names[0])
        for _ in range(r.randrange(1, 4)):
            self.statement(out, 1, names + ['a'], 2, False)
        if again:
            out.add(1, 'if (deep) {')
            out.add(2, '%s%s(%s);' % (name, CALL, ', '.join(['deep - 1'] + ['a'] * (len(names) - 1))))
            out.add(1, '}')
            if r.random() < .5:
                self.io(out, 1, names + ['a'])
        if gives:
            out.add(1, 'return %s;' % self.value(['a'] + names))
        out.add(0, '}')
        self.functions.append((name, len(names), gives))
        if exported:
            self.header.add(0, '%s %s%s;' % ('unsigned int' if gives else 'void', name,
                            '\x03(' + ', '.join('unsigned int ' + n for n in names) + ')'))

    def build(self):
        r = self.r
        self.tables = []
        self.header = File(
            '#ifndef PARTS_H\n#define PARTS_H\n\n'
            '#define SENSOR      0x48\n#define EEPROM      0x50\n'
            '#define TEMPERATURE 0\n#define CONFIG      1\n#define HYSTERESIS  2\n#define ALARM       3\n\n'
            'extern const struct device i2c0;\nstatic const struct device *const bus = &i2c0;\n\n'
            'extern unsigned int calls, failed;\nextern uint8_t block[12], pointer;\n'
            'extern struct i2c_msg messages[2];\n\n'
            '#define STORE(at, value) i2c_reg_write_byte@(bus, EEPROM, at, value)\n'
            '#define FETCH(at, n) \\\n\ti2c_burst_read@(bus, EEPROM, at, &block[n], 2)\n'
            '#define STORE_TWICE(at, value) do { \\\n\t\tSTORE(at, value); \\\n'
            '\t\tSTORE((at) + 1, (value) ^ 0xff); \\\n\t} while (0)\n\n'
            'static inline void clear%s(unsigned int at)\n{\n\tcalls++;\n\t%s\n}\n\n'.replace('@', CALL)
            % (ENTER, 'i2c_reg_write_byte%s(bus, EEPROM, at, 0);' % CALL))
        self.functions.append(('clear', 1, False))
        parts, app = File(STYLE), File(STYLE)
        parts.add(0, '\nunsigned int calls, failed;\nuint8_t block[12] = {%s}, pointer;\nstruct i2c_msg messages[2];'
                  % ', '.join(str(r.randrange(256)) for _ in range(12)))
        for _ in range(r.randrange(1, 4)):
            self.function(parts, exported=True)
        for _ in range(r.randrange(2, 6)):
            self.function(app)
            one = [f[0] for f in self.functions if f[1] == 1 and not f[2]]
            if len(one) > 1 and len(self.tables) < 2:
                table = self.name('table')
                app.add(0, '\nstatic void (*const %s[])\x03(unsigned int at) = {\n\t%s\n};' % (
                    table, ', '.join(r.sample(one, 2))))
                self.tables.append(table)
        app.add(0, '\nint main(void)\n{\n\tunsigned int a = %d;\n' % r.randrange(256))
        for _ in range(r.randrange(3, 7)):
            self.statement(app, 1, ['a'], 2, False)
        self.io(app, 1, ['a'])
        app.add(1, 'finished' + CALL + '();\nreturn 0;')
        app.add(0, '}')
        self.header.add(0, 'void finished(void);\n\n#endif')
        return {'app.c': str(app), 'parts.c': str(parts), 'parts.h': str(self.header)}


def program(seed):
    return Program(seed).build()


def sources(seed, host):
    """The files to compile. A declaration needs its own mark on the host."""
    def one(text):
        text = text.replace('\x03(', '(struct where from_, ' if host else '(')
        return for_host(text) if host else for_target(text)
    return {name: one(text) for name, text in program(seed).items()}


if __name__ == '__main__':
    import sys
    for file, text in sources(int(sys.argv[1]), len(sys.argv) > 2).items():
        print('=== %s\n%s' % (file, text))
