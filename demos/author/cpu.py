"""A RISC-V processor in Python that remembers where every value came from.

It runs the same program as the microcontroller, RV32IMAC with the counters and
without interrupts. It is slow, and nothing here has to be fast: the bus of the second run
waits for it. For each instruction it keeps

    pc, value        where it was, and what it made
    deps             which earlier instructions made what it used
    address          of a load or a store
    frame            the call that it belongs to

rewind.py walks back through these. Written from the RISC-V manuals, and compared
with the processor of the demo (Hazard3) by the recordings: the second run has to
send the same bytes.
"""

RAM = 1 << 20
START = -1                          # "made" by nobody: the memory as the program was loaded
M = 0xFFFFFFFF


class Stop(Exception):
    """The second run cannot go on, with the reason."""


def sx(value, bits):
    return (value & (1 << bits) - 1) - ((value & 1 << bits - 1) << 1)


def decode(w, pc):
    """(operation, rd, rs1, rs2, immediate, length) of the instruction at pc."""
    if w & 3 != 3:
        return short(w & 0xFFFF)
    op, rd, f3, a, b, f7 = w & 127, w >> 7 & 31, w >> 12 & 7, w >> 15 & 31, w >> 20 & 31, w >> 25
    i = sx(w >> 20, 12)
    if op == 0x37:
        return 'li', rd, 0, 0, w & 0xFFFFF000, 4
    if op == 0x17:
        return 'auipc', rd, 0, 0, w & 0xFFFFF000, 4
    if op == 0x6F:
        return 'jal', rd, 0, 0, sx((w >> 31) << 20 | (w >> 12 & 255) << 12 | (w >> 20 & 1) << 11 | (w >> 21 & 1023) << 1, 21), 4
    if op == 0x67:
        return 'jalr', rd, a, 0, i, 4
    if op == 0x63:
        name = {0: 'beq', 1: 'bne', 4: 'blt', 5: 'bge', 6: 'bltu', 7: 'bgeu'}.get(f3)
        return name, 0, a, b, sx((w >> 31) << 12 | (w >> 7 & 1) << 11 | (w >> 25 & 63) << 5 | (w >> 8 & 15) << 1, 13), 4
    if op == 0x03:
        return {0: 'lb', 1: 'lh', 2: 'lw', 4: 'lbu', 5: 'lhu'}.get(f3), rd, a, 0, i, 4
    if op == 0x23:
        return {0: 'sb', 1: 'sh', 2: 'sw'}.get(f3), 0, a, b, sx(f7 << 5 | rd, 12), 4
    if op == 0x13:
        if f3 == 1 or f3 == 5:
            return ('slli' if f3 == 1 else 'srai' if f7 == 32 else 'srli'), rd, a, 0, b, 4
        return {0: 'addi', 2: 'slti', 3: 'sltiu', 4: 'xori', 6: 'ori', 7: 'andi'}[f3], rd, a, 0, i & M, 4
    if op == 0x33:
        if f7 == 1:
            return ('mul', 'mulh', 'mulhsu', 'mulhu', 'div', 'divu', 'rem', 'remu')[f3], rd, a, b, 0, 4
        if f7 == 32:
            return {0: 'sub', 5: 'sra'}.get(f3), rd, a, b, 0, 4
        return ('add', 'sll', 'slt', 'sltu', 'xor', 'srl', 'or', 'and')[f3], rd, a, b, 0, 4
    if op == 0x0F:
        return 'nop', 0, 0, 0, 0, 4
    if op == 0x73:
        if f3 == 0:
            return ('ecall', 'ebreak')[w >> 20 & 1] if w >> 21 == 0 else 'nop', 0, 0, 0, 0, 4
        return 'csr', rd, 0 if f3 & 4 else a, 0, w >> 20, 4
    if op == 0x2F:
        name = {2: 'lr', 3: 'sc', 1: 'swap', 0: 'amoadd', 4: 'amoxor', 12: 'amoand', 8: 'amoor'}.get(f7 >> 2)
        return name, rd, a, b, 0, 4
    return None, 0, 0, 0, 0, 4


def short(w):
    """A compressed instruction, as the long one that it stands for."""
    q, f3, rd, r2 = w & 3, w >> 13, w >> 7 & 31, w >> 2 & 31
    a, b = 8 + (w >> 7 & 7), 8 + (w >> 2 & 7)
    i6 = sx((w >> 12 & 1) << 5 | r2, 6)
    word = (w >> 10 & 7) << 3 | (w >> 6 & 1) << 2 | (w >> 5 & 1) << 6
    if q == 0:
        if f3 == 0 and w:
            return 'addi', b, 2, 0, (w >> 7 & 15) << 6 | (w >> 11 & 3) << 4 | (w >> 5 & 1) << 3 | (w >> 6 & 1) << 2, 2
        if f3 == 2:
            return 'lw', b, a, 0, word, 2
        if f3 == 6:
            return 'sw', 0, a, b, word, 2
    elif q == 1:
        jump = sx((w >> 12 & 1) << 11 | (w >> 8 & 1) << 10 | (w >> 9 & 3) << 8 | (w >> 6 & 1) << 7
                  | (w >> 7 & 1) << 6 | (w >> 2 & 1) << 5 | (w >> 11 & 1) << 4 | (w >> 3 & 7) << 1, 12)
        if f3 == 0:
            return 'addi', rd, rd, 0, i6 & M, 2
        if f3 in (1, 5):
            return 'jal', f3 == 1, 0, 0, jump, 2
        if f3 == 2:
            return 'li', rd, 0, 0, i6 & M, 2
        if f3 == 3 and rd == 2:
            return 'addi', 2, 2, 0, sx((w >> 12 & 1) << 9 | (w >> 3 & 3) << 7 | (w >> 5 & 1) << 6 | (w >> 2 & 1) << 5
                                       | (w >> 6 & 1) << 4, 10) & M, 2
        if f3 == 3:
            return 'li', rd, 0, 0, i6 << 12 & M, 2
        if f3 == 4:
            kind = w >> 10 & 3
            if kind < 3:
                return ('srli', 'srai', 'andi')[kind], a, a, 0, i6 & (M if kind == 2 else 31), 2
            if not w >> 12 & 1:
                return ('sub', 'xor', 'or', 'and')[w >> 5 & 3], a, a, b, 0, 2
        if f3 >= 6:
            return ('beq', 'bne')[f3 - 6], 0, a, 0, sx((w >> 12 & 1) << 8 | (w >> 5 & 3) << 6 | (w >> 2 & 1) << 5
                                                      | (w >> 10 & 3) << 3 | (w >> 3 & 3) << 1, 9), 2
    elif q == 2:
        if f3 == 0:
            return 'slli', rd, rd, 0, r2, 2
        if f3 == 2:
            return 'lw', rd, 2, 0, (w >> 12 & 1) << 5 | (w >> 4 & 7) << 2 | (w >> 2 & 3) << 6, 2
        if f3 == 6:
            return 'sw', 0, 2, r2, (w >> 9 & 15) << 2 | (w >> 7 & 3) << 6, 2
        if f3 == 4 and not w >> 12 & 1:
            return ('add', rd, 0, r2, 0, 2) if r2 else ('jalr', 0, rd, 0, 0, 2)
        if f3 == 4 and (rd or r2):
            return ('add', rd, rd, r2, 0, 2) if r2 else ('jalr', 1, rd, 0, 0, 2)
    return None, 0, 0, 0, 0, 2


def divide(a, b, rest, signed):
    if signed:
        a, b = sx(a, 32), sx(b, 32)
    if b == 0:
        return a if rest else M
    whole = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
    return a - b * whole if rest else whole


MATH = {
    'add': lambda a, b: a + b, 'sub': lambda a, b: a - b, 'xor': lambda a, b: a ^ b, 'or': lambda a, b: a | b,
    'and': lambda a, b: a & b, 'sll': lambda a, b: a << (b & 31), 'srl': lambda a, b: a >> (b & 31),
    'sra': lambda a, b: sx(a, 32) >> (b & 31), 'slt': lambda a, b: sx(a, 32) < sx(b, 32), 'sltu': lambda a, b: a < b,
    'mul': lambda a, b: a * b, 'mulh': lambda a, b: sx(a, 32) * sx(b, 32) >> 32, 'mulhu': lambda a, b: a * b >> 32,
    'mulhsu': lambda a, b: sx(a, 32) * b >> 32, 'div': lambda a, b: divide(a, b, False, True),
    'divu': lambda a, b: divide(a, b, False, False), 'rem': lambda a, b: divide(a, b, True, True),
    'remu': lambda a, b: divide(a, b, True, False)}
WITH_NUMBER = {'addi': 'add', 'slti': 'slt', 'sltiu': 'sltu', 'xori': 'xor', 'ori': 'or', 'andi': 'and',
               'slli': 'sll', 'srli': 'srl', 'srai': 'sra'}
BRANCH = {'beq': lambda a, b: a == b, 'bne': lambda a, b: a != b, 'blt': lambda a, b: sx(a, 32) < sx(b, 32),
          'bge': lambda a, b: sx(a, 32) >= sx(b, 32), 'bltu': lambda a, b: a < b, 'bgeu': lambda a, b: a >= b}
LOAD = {'lb': (1, True), 'lh': (2, True), 'lw': (4, False), 'lbu': (1, False), 'lhu': (2, False), 'lr': (4, False)}
STORE = {'sb': 1, 'sh': 2, 'sw': 4, 'sc': 4}
AMO = {'swap': lambda a, b: b, 'amoadd': MATH['add'], 'amoxor': MATH['xor'], 'amoand': MATH['and'], 'amoor': MATH['or']}


class Frame:
    """One call of one function."""
    __slots__ = 'parent', 'call', 'entry', 'back', 'sp'

    def __init__(self, parent, call, entry, back, sp):
        self.parent, self.call, self.entry, self.back, self.sp = parent, call, entry, back, sp


class Cpu:
    """`device` is everything outside of the memory: load(cpu, address, size) and
    store(cpu, address, value, size)."""

    def __init__(self, image, device, limit=20_000_000):
        self.memory = bytearray(RAM)
        for address, data in image:
            self.memory[address:address + len(data)] = data
        self.device, self.limit = device, limit
        self.r, self.made = [0] * 32, [START] * 32      # the registers, and who made them
        self.stored = {}                                # address: the instruction that wrote this byte
        self.pc, self.cycles = 0, 0
        self.pause = getattr(device, 'pause', None)           # a bus may know when nothing is missed
        self.pcs, self.values, self.deps, self.where, self.frames = [], [], [], [], []
        self.code = {}
        self.inputs = {}                                # instruction: what the device said it is

    @property
    def now(self):
        return len(self.pcs) - 1

    def run(self, until=()):
        """Until the pc is one of `until`, or the device raises."""
        r, made, memory, stored, code = self.r, self.made, self.memory, self.stored, self.code
        pcs, values, deps, where, frames = self.pcs, self.values, self.deps, self.where, self.frames
        pc, frame = self.pc, Frame(None, None, self.pc, None, 0)
        while pc not in until:
            n = len(pcs)
            if n >= self.limit:
                raise Stop('the program ran for %d instructions and did not end' % n)
            it = code.get(pc)
            if it is None:
                if not 0 <= pc < RAM - 4:
                    raise Stop('the program jumped to 0x%x' % pc)
                it = code[pc] = decode(int.from_bytes(memory[pc:pc + 4], 'little'), pc)
            op, rd, a, b, number, length = it
            following, value, used, address = pc + length, None, (), None
            pcs.append(pc)
            frames.append(frame)
            if op in WITH_NUMBER:
                value, used = MATH[WITH_NUMBER[op]](r[a], number) & M, (made[a],)
            elif op in MATH:
                value, used = MATH[op](r[a], r[b]) & M, (made[a], made[b])
            elif op in LOAD:
                size, signed = LOAD[op]
                address = r[a] + number & M
                if address < RAM:
                    value = int.from_bytes(memory[address:address + size], 'little')
                    used = (made[a], *[stored.get(address + k, START) for k in range(size)])
                else:
                    value, used = self.device.load(self, address, size), (made[a],)
                if signed:
                    value = sx(value, 8 * size) & M
            elif op in BRANCH:
                value, used = BRANCH[op](r[a], r[b]), (made[a], made[b])
                if value:
                    following = pc + number
            elif op in STORE:
                size, address = STORE[op], r[a] + number & M
                value, used = r[b] & (1 << 8 * size) - 1, (made[a], made[b])
                if address < RAM:
                    memory[address:address + size] = value.to_bytes(size, 'little')
                    for k in range(size):
                        stored[address + k] = n
                else:
                    values.append(value)
                    deps.append(used)
                    where.append(address)
                    self.device.store(self, address, value, size)
                    values.pop(), deps.pop(), where.pop()
            elif op == 'li':
                value = number
            elif op == 'auipc':
                value = pc + number & M
            elif op == 'jal':
                value, following = following, pc + number
                if rd == 1:
                    frame = Frame(frame, n, following, value, r[2])
            elif op == 'jalr':
                value, following, used = following, r[a] + number & M & ~1, (made[a],)
                if rd == 1:
                    frame = Frame(frame, n, following, value, r[2])
                elif rd == 0 and a == 1:
                    up = frame                  # also out of calls that ended with a jump
                    while up.parent and up.back != following:
                        up = up.parent
                    frame = up.parent or frame
            elif op == 'csr':
                value = self.csr(number)
                if rd == 0:
                    value = None
            elif op in AMO:
                address = r[a]
                value = int.from_bytes(memory[address:address + 4], 'little')
                used = (made[a], *[stored.get(address + k, START) for k in range(4)], made[b])
                memory[address:address + 4] = (AMO[op](value, r[b]) & M).to_bytes(4, 'little')
                for k in range(4):
                    stored[address + k] = n
            elif op != 'nop':
                raise Stop('the program stopped itself at 0x%x (%s)' % (pc, op or 'not an instruction'))
            values.append(value)
            deps.append(used)
            where.append(address)
            if rd:
                r[rd], made[rd] = (0 if op == 'sc' else value), n
            pc = following
        self.pc = pc

    def csr(self, number):
        """Only time passes. Each look at the clock costs a while, so that loops
        which wait for it are short."""
        if number & 0xFFF in (0xB00, 0xC00, 0xC01):
            self.cycles += self.pause() if self.pause else 40
            return len(self.pcs) + self.cycles & M
        return 0
