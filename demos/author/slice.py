"""Backwards through a run of cpu.py: which instructions made these bits?

`operands` is the heart of it. It says for one instruction which bits of its
inputs matter for some bits of its result. An AND with 0x0F passes four bits on
and makes the others itself. Where both inputs of an OR are 0, both could have
set the bit, so both matter.
"""

from bisect import bisect_left, bisect_right

from cpu import BRANCH, LOAD, MATH, START, STORE, WITH_NUMBER, M, decode


def below(mask):
    """A sum gets its bits from the same place and from all places below."""
    return (1 << mask.bit_length()) - 1


class Slice:
    def __init__(self, image, cpu):
        self.image, self.cpu = image, cpu
        self.control_of, self.branches, self.written = {}, {}, {}
        for n, pc in enumerate(cpu.pcs):
            if cpu.code[pc][0] in BRANCH or cpu.code[pc][0] == 'jalr' and cpu.code[pc][1] == 0 and cpu.code[pc][2] != 1:
                self.branches.setdefault(id(cpu.frames[n]), []).append(n)
        self.followers = {}                 # a shift to the left: what the next user of its value does
        for n, pc in enumerate(cpu.pcs):
            code = cpu.code[pc]
            if code[0] in ('srli', 'srai') and cpu.deps[n][0] != START:
                self.followers[cpu.deps[n][0]] = code[0], code[4]
        self.after = {}                     # where a jump through a register went
        for n in range(len(cpu.pcs) - 1):
            op = cpu.code[cpu.pcs[n]]
            if op[0] == 'jalr' and op[1] == 0 and op[2] != 1:
                self.after.setdefault(cpu.pcs[n], set()).add(cpu.pcs[n + 1])

    def op(self, n):
        return self.cpu.code[self.cpu.pcs[n]]

    def operands(self, n, mask, strict=False):
        """[(instruction or START, its bits, role)], role: value, address, or the offset into the program's first memory."""
        cpu = self.cpu
        op, rd, a, b, number, _ = self.op(n)
        deps = cpu.deps[n]
        if op in LOAD:
            size, signed = LOAD[op]
            if len(deps) == 1:
                return [(deps[0], M, 'address')]
            if signed and mask >> 8 * size - 1:
                mask |= 1 << 8 * size - 1
            found, address = {}, cpu.where[n]
            for k in range(size):
                bits, maker = mask >> 8 * k & 0xFF, deps[1 + k]
                if bits:
                    place = address + k - (cpu.where[maker] if maker != START else address)
                    found[maker] = found.get(maker, 0) | bits << 8 * place
            return [(maker, bits, 'value' if maker != START else 'first') for maker, bits in found.items()] + [
                (deps[0], M, 'address')]
        if op in STORE:
            return [(deps[1], mask, 'value'), (deps[0], M, 'address')]
        if op in WITH_NUMBER:
            math, second, fixed = WITH_NUMBER[op], number, True
            sources = [deps[0]] if a else []
        elif op in MATH:
            math, second, fixed = op, None, False
            sources = list(deps)
        elif op in BRANCH:
            sign = op in ('blt', 'bge') and not b       # "is it negative" asks for one bit
            return [(d, 1 << 31 if sign else M, 'value') for d, r in zip(deps, (a, b)) if r]
        elif op == 'jalr':
            return [(deps[0], M, 'value')]
        else:
            return []
        value = [cpu.values[d] if d != START and cpu.values[d] is not None else 0 for d in sources]
        if fixed:
            x, y = (value or [0])[0], second
        else:
            x, y = value
        both = 0 if strict or fixed else M
        known = [0, 0]                  # a place that is always 0 on one side belongs to the other side
        if math == 'or' and not strict and not fixed and START not in sources:
            known = [self.zeros(d) for d in sources]
            for one, two in ((0, 1), (1, 0)):       # high << 8 | low: the high byte is the one that was shifted there
                op_, _, _, _, far, _ = self.op(sources[one])
                if op_ == 'slli' and far >= 8 and not value[two] >> far:
                    known[two] |= M & ~((1 << far) - 1)
        if math == 'and':
            masks = mask & (y | both & ~x & ~y), mask & (x | both & ~x & ~y)
        elif math == 'or':
            masks = mask & (~y | both & x & y) & ~known[0], mask & (~x | both & x & y) & ~known[1]
        elif math == 'xor':
            masks = mask, mask
        elif math == 'sll':
            masks = mask >> (y & 31), M
        elif math in ('srl', 'sra'):
            masks = mask << (y & 31) & M, M
            if math == 'sra' and mask << (y & 31) >> 32:
                masks = masks[0] | 1 << 31, M
        elif math in ('add', 'sub', 'mul'):
            masks = (mask, mask) if not fixed and 0 in (a, b) or fixed and not number else (below(mask),) * 2
        else:
            sign = math == 'slt' and (fixed and not number or not fixed and not b)
            masks = 1 << 31 if sign else M, M
        registers = (a,) if fixed else (a, b)
        if strict:                      # above a byte there is nothing that could have been the bit
            masks = [m & ~self.zeros(d) for d, m in zip(sources, masks)]
        return [(d, m & M, 'value') for d, m, r in zip(sources, masks, registers) if r and m & M]

    def zeros(self, n, depth=4):
        """The bits of a value that are 0 whatever the program computed: above a byte that was loaded, below a shift."""
        if n == START or not depth:
            return 0
        op, _, _, _, number, _ = self.op(n)
        if op == 'addi' and self.op(n)[2] == 0:
            return M & ~number
        if op in ('lbu', 'lhu'):
            return M & ~(0xFF if op == 'lbu' else 0xFFFF)
        if op == 'add' and 0 in self.op(n)[2:4]:
            return self.zeros(max(self.cpu.deps[n]), depth - 1)
        if op == 'slli':
            return (self.zeros(self.cpu.deps[n][0], depth - 1) << number | (1 << number) - 1) & M
        if op == 'srli':
            return self.zeros(self.cpu.deps[n][0], depth - 1) >> number | M & ~(M >> number)
        if op == 'andi':
            return self.zeros(self.cpu.deps[n][0], depth - 1) | M & ~number
        if op == 'or':
            return self.zeros(self.cpu.deps[n][0], depth - 1) & self.zeros(self.cpu.deps[n][1], depth - 1)
        return 0

    def copies(self, n, mask, operands):
        """Does the instruction only hand these bits on? A move, a load, a store, and what a compiler
        adds to make a number a byte or a half word. Anything that the program itself asked for
        counts as computing, also if the value stays the same."""
        op, rd, a, b, number, _ = self.op(n)
        if op in LOAD or op in STORE:
            return True
        values = [o for o in operands if o[2] == 'value']
        if len(values) != 1 or values[0][0] == START:
            return False
        source, same = values[0][0], not (self.cpu.values[values[0][0]] ^ self.cpu.values[n]) & mask
        if op == 'add':
            return 0 in (a, b)
        if op == 'addi':
            return number == 0
        if op == 'andi':
            return number in (0xFF, 0xFFFF) and same
        if op in ('srli', 'srai', 'slli'):      # two shifts there and back cut a number to its size
            before = self.op(source)[0], self.op(source)[4]
            there = self.cpu.deps[source][0] if before[0] in ('slli',) else START
            if op != 'slli':
                return before == ('slli', number) and there != START and not (
                    self.cpu.values[there] ^ self.cpu.values[n]) & mask
            after = self.followers.get(n)
            return after in (('srli', number), ('srai', number))
        return False

    # Conditions ----------------------------------------------------------------
    def decides(self, n):
        """The branch that let instruction n run, inside of its own function, or None."""
        pc, frame = self.cpu.pcs[n], self.cpu.frames[n]
        wanted = self.depends(pc)
        if not wanted:
            return None
        rows = self.branches.get(id(frame), [])
        for k in range(bisect_left(rows, n) - 1, -1, -1):
            if self.cpu.pcs[rows[k]] in wanted:
                return rows[k]
        return None

    def skipped(self, n):
        """Branches that could have put something else into a register that instruction n uses,
        and did not: in `x = 1; if (c) x = 2;` the condition has a part in the 1 as well."""
        op, rd, a, b = self.op(n)[:4]
        frame, out, known = self.cpu.frames[n], [], {}
        rows = self.branches.get(id(frame), [])
        if not rows:
            return out
        for register, maker in zip((a,) if op in LOAD or op in WITH_NUMBER else (a, b), self.cpu.deps[n]):
            if not register or op in STORE and register == a and register != b:
                continue
            k = bisect_left(rows, n) - 1
            for k in range(k, max(k - 400, -1), -1):
                if rows[k] <= maker:
                    break
                pc = self.cpu.pcs[rows[k]]
                if pc not in known:
                    known[pc] = self.writes(pc)
                if register in known[pc] and rows[k] not in out:
                    out.append(rows[k])
        return out

    def writes(self, branch):
        """The registers that are written where this branch decides."""
        self.depends(branch)
        return self.written.get(branch, ())

    def depends(self, pc):
        """The branches that decide whether pc is reached (control dependence)."""
        k = bisect_right(self.image.functions, (pc, 1 << 32, '')) - 1
        if k < 0:
            return ()
        start, size, _ = self.image.functions[k]
        if not start <= pc < start + size:
            return ()
        if start not in self.control_of:
            self.control_of[start] = self.analyse(start, start + size)
        return self.control_of[start].get(pc, ())

    def analyse(self, start, end):
        code, pc, memory = {}, start, self.cpu.memory
        while pc < end:
            code[pc] = self.cpu.code.get(pc) or decode(int.from_bytes(memory[pc:pc + 4], 'little'), pc)
            pc += code[pc][5]
        order = sorted(code)
        number = {pc: k for k, pc in enumerate(order)}
        out = len(order)
        following = []
        for pc in order:
            op, rd, a, _, offset, length = code[pc]
            if op in BRANCH:
                to = [pc + length, pc + offset]
            elif op == 'jal' and rd == 0:
                to = [pc + offset]
            elif op == 'jalr' and rd == 0:
                to = list(self.after.get(pc, [])) if a != 1 else []
            elif op is None:
                to = []
            else:
                to = [pc + length]
            following.append([number.get(t, out) for t in to] or [out])
        everything = (1 << out + 1) - 1
        behind = [everything] * out + [1 << out]        # who is always reached from here
        changed = True
        while changed:
            changed = False
            for k in range(out - 1, -1, -1):
                new = everything
                for t in following[k]:
                    new &= behind[t]
                new |= 1 << k
                if new != behind[k]:
                    behind[k], changed = new, True
        found = {}
        for k, pc in enumerate(order):
            if len(set(following[k])) > 1:
                union = 0
                for t in following[k]:
                    union |= behind[t]
                for j in range(out):
                    if union >> j & 1 and (not behind[k] >> j & 1 or j == k):
                        found.setdefault(order[j], set()).add(pc)
                        if code[order[j]][1] and code[order[j]][0] not in BRANCH:
                            self.written.setdefault(pc, set()).add(code[order[j]][1])
        return found

    # From the wire to the value -------------------------------------------------
    def byte_of(self, stores, bit=2, last_first=False, limit=4000):
        """The instruction that has the whole byte. `stores` are the eight writes to the pins
        at which the clock rose. In the value that was written, `bit` is the data line.
        The first bit on the wire has to depend on exactly bit 7 of the instruction's value, and so
        on (on exactly bit 0 if the last bit goes first)."""
        common, begin = None, min(stores)
        for k, n in enumerate(reversed(stores) if last_first else stores):
            want, todo, seen, exact = 1 << 7 - k, [(n, bit)], set(), set()
            while todo and len(seen) < limit:
                n, mask = todo.pop(0)
                if (n, mask) in seen:
                    continue
                seen.add((n, mask))
                if mask == want and self.cpu.values[n] is not None and self.op(n)[0] not in BRANCH:
                    exact.add(n)
                todo += [(d, m) for d, m, role in self.operands(n, mask, strict=True) if role == 'value' and d != START]
                todo += [(branch, M) for branch in [self.decides(n), *self.skipped(n)]
                         if branch is not None and branch > begin - 2000]
            common = exact if common is None else common & exact
        return max(common) if common else None
