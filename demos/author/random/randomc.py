"""Random C programs in which one function works a value out and another one sends it later.

    program(seed)       {file name: text}. The same seed gives the same program

The values go through globals, structures behind a pointer, a queue, arguments and
results, and leave in other functions: byte by byte, or as a block. values.h has the
macros. The text is the same for the microcontroller and for this computer.
"""

import random


class Program:
    def __init__(self, seed):
        self.r = random.Random('author %s' % seed)
        self.count, self.lines = 0, []
        self.tables, self.makers, self.givers, self.senders = [], [], [], []

    def name(self, *words):
        self.count += 1
        return '%s_%d' % (self.r.choice(words), self.count)

    def add(self, depth, text):
        self.lines += ['\t' * depth + line if line else '' for line in text.split('\n')]

    # A value from others ----------------------------------------------------------
    def number(self, scope, depth=2):
        r = self.r
        if depth == 0 or r.random() < .35:
            return 'V(%s)' % r.choice(scope)
        a, b = self.number(scope, depth - 1), self.number(scope, depth - 1)
        return r.choice(['(%s + %d)' % (a, r.randrange(1, 90)), '(%s + %s)' % (a, b), '(%s ^ 0x%02x)' % (a, r.randrange(1, 255)),
                         '(%s * %d)' % (a, r.randrange(3, 14)), '(%s >> %d)' % (a, r.randrange(1, 4)),
                         '(%s << %d)' % (a, r.randrange(1, 5)), '(%s | %s)' % (a, b), '(%s %% %d)' % (a, r.randrange(3, 99)),
                         '(%s - %s)' % (a, b), '(%s & 0x%02x)' % (a, r.randrange(3, 127))])

    def made(self, scope):
        """Always with one operation at least, so that the line makes something."""
        r = self.r
        kind = r.random()
        if kind < .12:
            return 'MAKE(0x%02x)' % r.randrange(1, 256)
        if kind < .27 and self.tables:
            return 'PICK(%s, V(%s) & 7)' % (r.choice(self.tables), r.choice(scope))
        if kind < .42 and self.givers:
            return '%s(%s)' % (r.choice(self.givers), r.choice(scope))
        while True:
            text = self.number(scope)
            if text[0] == '(':
                return 'MAKE%s' % text

    def condition(self, scope):
        return self.r.choice(['V(%s) & 1', '(V(%s) & 0xff) > 90', 'V(%s) %% 3 == 1', '!(V(%s) & 4)']) % self.r.choice(scope)

    def place(self, pointer):
        r = self.r
        return r.choice(['shadow[%d]' % r.randrange(8)] * 2 + [
            '%s->%s' % (pointer, r.choice(['level', 'mode', 'gain'])) if pointer else
            'parts[%d].%s' % (r.randrange(2), r.choice(['level', 'mode', 'gain']))] * 2 + ['queue[tail++ & 15]'])

    def work(self, depth, scope, pointer, budget=2):
        r = self.r
        kind = r.choice(['store'] * 5 + ['local'] * 2 + ['if', 'for', 'copy'])
        if kind == 'if' and budget:
            self.add(depth, 'if (%s) {' % self.condition(scope))
            self.work(depth + 1, scope, pointer, budget - 1)
            if r.random() < .6:
                self.add(depth, '} else {')
                self.work(depth + 1, scope, pointer, budget - 1)
            self.add(depth, '}')
        elif kind == 'for' and budget:
            first = r.randrange(6)
            self.add(depth, 'for (int i = %d; i < %d; i++) {' % (first, first + r.randrange(2, 4)))
            self.add(depth + 1, 'shadow[i & 7] = MAKE(%s + i);' % self.number(scope, 1))
            self.add(depth, '}')
        elif kind == 'copy':
            self.add(depth, '%s = %s;' % (self.place(pointer), r.choice(['shadow[%d]' % r.randrange(8), 'parts[%d].mode' % r.randrange(2)])))
        elif kind == 'local':
            self.add(depth, '%s = %s;' % (scope[-1], self.made(scope)))
        else:
            self.add(depth, '%s = %s;' % (self.place(pointer), self.made(scope)))

    def giver(self):
        name = self.name('scale', 'limit', 'encode')
        self.add(0, '\nstatic val %s(val in)\n{' % name)
        self.add(1, 'val out = %s;\n' % self.made(['in']))
        if self.r.random() < .5:
            self.add(1, 'if (%s) {' % self.condition(['in', 'out']))
            self.add(2, 'out = %s;' % self.made(['in', 'out']))
            self.add(1, '}')
        self.add(1, 'return out;')
        self.add(0, '}')
        self.givers.append(name)

    def maker(self):
        name, pointer = self.name('configure', 'plan', 'update', 'adjust'), self.r.random() < .5
        self.add(0, '\nstatic void %s(%sval a, val b)\n{' % (name, 'struct part *p, ' if pointer else ''))
        self.add(1, 'val c = %s;\n' % self.made(['a', 'b']))
        for _ in range(self.r.randrange(2, 5)):
            self.work(1, ['a', 'b', 'c'], 'p' if pointer else None)
        self.add(1, '%s = c;' % self.place('p' if pointer else None))
        self.add(0, '}')
        self.makers.append((name, pointer))

    def sender(self, kind):
        r, name = self.r, self.name('flush', 'apply', 'commit', 'write')
        base = r.randrange(0, 240)
        self.add(0, '\nstatic void %s(void)\n{' % name)
        if kind == 'shadow':
            self.add(1, 'for (int i = 0; i < 8; i++) {\n\tval at = MAKE(%d + i);\n\n\tSEND(at, shadow[i]);\n}' % base)
        elif kind == 'block':
            self.add(1, 'val at = MAKE(%d);\n\nfor (int i = 0; i < 8; i++) {\n\tPUT(i, shadow[i]);\n}\nSEND_BLOCK(at, 8);' % base)
        elif kind == 'parts':
            self.add(1, 'for (struct part *p = parts; p < parts + 2; p++) {\n\tval at = MAKE(%d + 4 * (p - parts));\n' % base)
            self.add(2, 'PUT(0, p->level);\nPUT(1, p->mode);\nPUT(2, p->gain);\nSEND_BLOCK(at, 3);')
            self.add(1, '}')
        else:
            self.add(1, 'while (head != tail) {\n\tval at = MAKE(%d);\n\n\tSEND(at, queue[head++ & 15]);\n}' % base)
        self.add(0, '}')
        self.senders.append(name)

    def build(self):
        r = self.r
        self.add(0, '#include "values.h"\n')
        for _ in range(r.randrange(1, 4)):
            name = self.name('steps', 'codes', 'gains')
            self.add(0, 'static const unsigned char %s[8] = {%s}; TABLE(%s)' % (
                name, ', '.join(str(r.randrange(1, 256)) for _ in range(8)), name))
            self.tables.append(name)
        numbers = lambda n: ', '.join('NUMBER(%d)' % r.randrange(1, 256) for _ in range(n))
        self.add(0, 'val shadow[8] = {%s};' % numbers(8))
        self.add(0, 'val queue[16];\nunsigned int head, tail;')
        self.add(0, 'struct part parts[2] = {{%s}, {%s}};' % (numbers(3), numbers(3)))
        for _ in range(r.randrange(1, 4)):
            self.giver()
        for _ in range(r.randrange(2, 5)):
            self.maker()
        kinds = ['shadow', 'block', 'parts', 'queue']
        r.shuffle(kinds)
        for kind in kinds[:r.randrange(2, 5)]:
            self.sender(kind)
        self.add(0, '\nint main(void)\n{\n\tval a = MAKE(%d), b = MAKE(%d);\n' % (r.randrange(256), r.randrange(256)))
        for _ in range(r.randrange(2, 5)):
            self.add(1, 'RECEIVE(%s, %s);' % (r.choice('ab'), r.choice('ab')))
            for _ in range(r.randrange(1, 4)):
                name, pointer = r.choice(self.makers)
                self.add(1, '%s(%s%s, %s);' % (name, '&parts[%d], ' % r.randrange(2) if pointer else '', r.choice('ab'), r.choice('ab')))
            self.add(1, '%s();' % r.choice(self.senders))
        for name in self.senders:
            self.add(1, '%s();' % name)
        self.add(1, 'finished();\nreturn 0;')
        self.add(0, '}')
        return '\n'.join(self.lines) + '\n'


def program(seed):
    return Program(seed).build()


if __name__ == '__main__':
    import sys
    print(program(sys.argv[1]), end='')
