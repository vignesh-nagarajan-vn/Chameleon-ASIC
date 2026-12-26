#!/usr/bin/env python3
"""The engine block with its registers as ports, for the proof in formal/isa.

    python3 formal/isa/open_block.py formal/build/engine_block.v OUT.v

Hardcaml gives internal registers names like _1234. This script finds each
register by the structure around it, starting from ports, and adds one output
port per register or group of registers. Nothing else changes, and hw/ is not
touched.

A wrong match cannot make the proof pass: the ports only feed the invariant,
and an invariant about the wrong register fails. The script also stops if a
search does not give exactly the expected registers.
"""

import re
import sys


class Netlist:
    def __init__(self, text):
        self.text = text
        self.width = {}
        for m in re.finditer(
                r'^    (?:reg|wire|input|output)\s+(?:\[(\d+):0\] )?(\w+);',
                text, re.M):
            self.width[m[2]] = int(m[1] or 0) + 1
        self.expr = {m[1]: re.sub(r'\s+', ' ', m[2]) for m in re.finditer(
            r'^    assign (\w+) = (.*?);', text, re.M | re.S)}
        self.mux = {}                      # name: (select, arms)
        for m in re.finditer(r'always @\* begin\s+case \((\w+)\)(.*?)endcase',
                             text, re.S):
            arms = re.findall(r'(\w+) <= (\w+);', m[2])
            self.mux[arms[0][0]] = (m[1], [a[1] for a in arms])
        self.reg = {}                      # name: (next, enable or None)
        for m in re.finditer(
                r'always @\(posedge \w+ or posedge \w+\) begin\s+'
                r'if \(\w+\)\s+(\w+) <= \w+;\s+else\s+'
                r'(?:if \((\w+)\)\s+)?(\w+) <= (\w+);', text):
            assert m[1] == m[3]
            self.reg[m[1]] = (m[4], m[2])

    def look(self, name):
        """Follow plain aliases to a register, a port or an expression."""
        while name in self.expr and re.fullmatch(r'\w+', self.expr[name]):
            name = self.expr[name]
        return name

    def e(self, name):
        return self.expr.get(self.look(name), '')

    def ternary(self, name):
        m = re.fullmatch(r'(\w+) \? (\w+) : (\w+)', self.e(name))
        return tuple(self.look(g) for g in m.groups()) if m else None

    def parts(self, name):
        """The operands of nested concatenations, constants left out."""
        name = self.look(name)
        m = re.fullmatch(r'\{ (.*) \}', self.expr.get(name, ''))
        if not m:
            const = re.fullmatch(r"\d+'b[01]+", self.expr.get(name, ''))
            return [] if const else [name]
        return [p for part in m[1].split(', ') for p in self.parts(part)]

    def binary(self, name, op):
        m = re.fullmatch(r'(\w+) %s (\w+)' % re.escape(op), self.e(name))
        return tuple(self.look(g) for g in m.groups()) if m else None

    def const(self, name):
        m = re.fullmatch(r"\d+'b([01]+)", self.e(name))
        return int(m[1], 2) if m else None

    def slice(self, name):
        """(port, hi, lo) if the net is a slice of an input."""
        m = re.fullmatch(r'(\w+)\[(\d+)(?::(\d+))?\]', self.e(name))
        if not m:
            return None
        return self.look(m[1]), int(m[2]), int(m[3] or m[2])


def one(items, what):
    items = sorted(set(items))
    assert len(items) == 1, '%s: %s' % (what, items)
    return items[0]


def find(n):
    """The registers, as {port: [register, ...]}, least significant first."""
    r = {}
    next_of = {k: n.look(v[0]) for k, v in n.reg.items()}
    slot = n.look('trace_engine')
    r['slot'] = [slot]

    # --- the ring of contexts: stage 0 from the debug word ------------------
    _, dbg = n.mux[n.look('slot_dbg')]
    pc, x, y, osr, isr = (one(n.parts(a), 'debug') for a in dbg[:5])
    irq, ovf, sp, isr_bits, osr_bits, lsel, t, c, z, stalled, state = \
        n.parts(dbg[5])
    tmo = one(n.parts(dbg[6]), 'tmo')
    code, delay = n.parts(dbg[7])
    assert pc == n.look('trace_pc')
    stage0 = dict(pc=pc, x=x, y=y, osr=osr, isr=isr, sp=sp, isr_bits=isr_bits,
                  osr_bits=osr_bits, lsel=lsel, t=t, c=c, z=z,
                  stalled=stalled, state=state, tmo=tmo, delay=delay)
    for field, q in stage0.items():
        chain = [q]
        while len(chain) < 4:
            chain.append(next_of[chain[-1]])
            assert chain[-1] in n.reg, field
        r[field] = chain
    r['irq'] = [n.look(a) for a in n.mux[irq][1]]
    r['ovf'] = [n.look(a) for a in n.mux[ovf][1]]
    r['code'] = [n.look(a) for a in n.mux[code][1]]

    # The other fields: chains of four, told apart by width and by use.
    after = {}                             # register: the ones it moves into
    for q, d in next_of.items():
        if d in n.reg and n.reg[q][1] is None:
            after.setdefault(d, []).append(q)

    def back_chain(q3):
        chain = [q3]
        while len(chain) < 4 and len(after.get(chain[0], [])) == 1:
            chain.insert(0, after[chain[0]][0])
        return chain
    known = {q for v in r.values() for q in v}
    plain = [back_chain(q) for q in n.reg
             if q not in known and next_of[q] not in n.reg]
    plain = [ch for ch in plain if len(ch) == 4]
    r['prev'] = one([tuple(ch) for ch in plain if n.width[ch[0]] == 8], 'prev')
    r['acc'] = one([tuple(ch) for ch in plain if n.width[ch[0]] == 24], 'acc')
    r['mop'] = one([tuple(ch) for ch in plain if n.width[ch[0]] == 20], 'mop')

    # The memory port names stage 2 of the access: address, value, valid.
    _, _, fetch = n.ternary('pmem_addr')
    macc2, maddr2, pc2 = n.ternary(fetch)
    assert pc2 == r['pc'][2]
    due, value, _ = n.ternary('pmem_din')
    assert due == macc2
    tcnt2, wcnt2 = n.parts(value)
    r['maddr'] = one([tuple(ch) for ch in plain if ch[2] == maddr2], 'maddr')

    def loaded(q2):
        """Stage 0 takes an LD word here, so its input is a mux."""
        q1 = one(after[q2], 'stage 1')
        q0 = one([q for q, d in next_of.items()
                  if (n.ternary(d) or [0, 0, 0])[2] == q1
                  and n.reg[q][1] is None and q != q1], 'stage 0')
        return [q0, q1, q2, next_of[q2]]
    r['tcnt'], r['wcnt'] = loaded(tcnt2), loaded(wcnt2)
    r['macc'] = [one(after[macc2], 'macc'), macc2, next_of[macc2]]

    # The return stack: RET reads stk1 when two entries are used.
    tens = {ch[0]: tuple(ch) for ch in plain
            if n.width[ch[0]] == 10 and tuple(ch) != r['maddr']}
    assert len(tens) == 2
    top = one([n.ternary(k)[1:] for k in n.expr if n.ternary(k)
               and set(n.ternary(k)[1:]) == set(tens)], 'stack')
    r['stk1'], r['stk0'] = tens[top[0]], tens[top[1]]

    # --- the decoded word -----------------------------------------------------
    word = one([k for k in n.expr if n.ternary(k)
                and n.ternary(k)[2] == 'pmem_dout'
                and r['mop'][1] in n.parts(n.ternary(k)[1])
                and n.width[k] == 32], 'word')
    r['ldst'] = one([tuple(ch) for ch in plain
                     if ch[1] == n.ternary(word)[0]], 'ldst')
    r['d_instr'] = [one([q for q, d in next_of.items() if d == n.look(word)],
                        'instr')]
    known = {q for v in r.values() for q in v}
    left = [q for q in n.reg if q not in known and n.reg[q][1] is None]
    r['cycles'] = [n.look('cycles')]
    r['flags'] = [n.look('flags')]
    known |= {r['cycles'][0], r['flags'][0]}
    wide = [q for q in left if n.width[q] == 32 and q not in known]
    r['d_mask'] = [one([q for q in wide if n.e(next_of[q]).startswith('~')],
                       'mask')]
    r['d_op'] = [one([q for q in wide if q != r['d_mask'][0]], 'op')]
    six = [q for q in left if n.width[q] == 6]
    r['d_comp'] = [one([q for q in six if n.binary(next_of[q], '-')], 'comp')]
    r['d_n'] = [one([q for q in six if q != r['d_comp'][0]], 'n')]

    # --- the ring of config registers ---------------------------------------
    # A stage takes a slice of cfg_data or the stage behind it.
    fields = {(0, 9): 'entry', (1, 9): 'wbot', (1, 25): 'wtop', (2, 23): 'div',
              (3, 0): 'out_right', (3, 1): 'in_right', (3, 2): 'autopull',
              (3, 3): 'autopush', (3, 5): 'pull_bits', (3, 7): 'push_bits',
              (3, 10): 'side_base', (3, 13): 'side_count',
              (3, 18): 'out_base', (3, 22): 'in_base'}
    for q in n.reg:
        mux = n.ternary(n.reg[q][0])
        cut = mux and n.slice(mux[1])
        if not cut or cut[0] != 'cfg_data':
            continue
        here, addr = n.binary(mux[0], '&')
        # here = cfg_we & (cfg_engine == slot + p + 1); addr: cfg_addr == k
        k = [n.const(s) for s in n.binary(addr, '==')]
        k = one([v for v in k if v is not None], 'addr')
        p = None
        for side in n.binary(here, '&'):
            for s in n.binary(side, '==') or ():
                if s == slot:
                    p = 3
                elif n.binary(s, '+') and slot in n.binary(s, '+'):
                    p = one([n.const(v) for v in n.binary(s, '+')
                             if n.const(v) is not None], 'stage') - 1
        r.setdefault('g_' + fields[k, cut[1]], {})[p] = q
    for name in fields.values():
        ring = r['g_' + name]
        assert sorted(ring) == [0, 1, 2, 3], name
        r['g_' + name] = [ring[p] for p in range(4)]
        for p in range(4):
            assert n.ternary(n.reg[ring[p]][0])[2] == ring[(p + 1) % 4]

    # --- waiting commands -----------------------------------------------------
    for cmd in ('start', 'stop', 'resume'):
        found = {}
        for q in n.reg:
            both = n.binary(n.reg[q][0], '|')
            cut = both and n.slice(both[1])
            if cut and cut[0] == cmd:
                found[cut[1]] = q
        r['c' + cmd] = [found[e] for e in range(4)]

    # --- FIFOs ----------------------------------------------------------------
    for side in ('tx', 'rx'):
        r[side + '_n'] = [n.look('%s_level%d' % (side, e)) for e in range(4)]
    heads = [k for k in n.expr if n.look(k) == k and n.ternary(k)
             and n.width[k] == 32
             and all(q in n.reg and n.reg[q][1] for q in n.ternary(k)[1:])
             and n.ternary(k)[0] in n.reg]
    assert len(heads) == 8

    def cone(name, seen):
        """The registers in the logic behind a net."""
        name = n.look(name)
        if name in seen:
            return seen
        seen.add(name)
        if name not in n.reg:
            for v in re.findall(r'\b_\d+\b', n.expr.get(name, '')):
                cone(v, seen)
        return seen
    for head in heads:
        rd, m1, m0 = n.ternary(head)
        push = n.look(n.binary(n.reg[m0][1], '&')[0])
        level = one([q for q in cone(push, set())
                     if q in r['tx_n'] + r['rx_n'] and is_full(n, push, q)],
                    'level')
        side = 'tx' if level in r['tx_n'] else 'rx'
        e = r[side + '_n'].index(level)
        picks = [n.binary(v, '==') for v in n.binary(n.reg[m0][1], '&')]
        wr = one([q for v in picks if v for q in v if q in n.reg], 'wr')
        for name, q in (('m0', m0), ('m1', m1), ('rd', rd), ('wr', wr)):
            r.setdefault('%s_%s' % (side, name), {})[e] = q
    for side in ('tx', 'rx'):
        for name in ('m0', 'm1', 'rd', 'wr'):
            r['%s_%s' % (side, name)] = [r['%s_%s' % (side, name)][e]
                                         for e in range(4)]

    # What is left: the reserved-encoding bit and the pin registers.
    r['pins'] = [n.look('pins_out%d' % e) for e in range(4)]
    r['oes'] = [n.look('pins_oe%d' % e) for e in range(4)]
    known = {q for v in r.values() for q in v}
    rest = [q for q in n.reg if q not in known]
    # Stage 0 of macc always loads 0, but it goes back into the ring.
    zero = one([q for q in rest if n.const(n.reg[q][0]) == 0], 'macc 0')
    r['macc'] = [zero] + r['macc']
    rest.remove(zero)
    r['d_illegal'] = [one(rest, 'illegal')]
    return r


def is_full(n, push, level):
    """push = request & ~(level == 2), so level belongs to this FIFO."""
    for v in n.binary(push, '&'):
        m = re.fullmatch(r'~ (\w+)', n.e(v))
        eq = m and n.binary(m[1], '==')
        if eq and level in eq and 2 in [n.const(s) for s in eq]:
            return True
    return False


def open_block(text, like=None):
    """The text with the ports added. With like, the registers are found in
    that text instead: a copy with one planted fault has the same names."""
    n = Netlist(like or text)
    regs = find(n)
    names, decls, body = [], [], []
    for name, group in sorted(regs.items()):
        w = n.width[group[0]]
        assert all(n.width[q] == w for q in group), name
        names.append('    r_%s,' % name)
        decls.append('    output [%d:0] r_%s;' % (w * len(group) - 1, name))
        body.append('    assign r_%s = { %s };'
                    % (name, ', '.join(reversed(group))))
    head = 'module chameleon_engine_block (\n'
    assert text.count(head) == 1
    out = text.replace(head, head + '\n'.join(names) + '\n')
    out = out.replace('\n);\n', '\n);\n' + '\n'.join(decls) + '\n', 1)
    at = out.rindex('\nendmodule')
    return out[:at] + '\n' + '\n'.join(body) + out[at:], regs, n


def main():
    text = open(sys.argv[1]).read()
    out, regs, n = open_block(text)
    open(sys.argv[2], 'w').write(out)
    found = {q for v in regs.values() for q in v}
    total = sum(n.width[q] for q in n.reg)
    assert found == set(n.reg), 'registers without a name'
    print('%d registers named, all %d bits' % (len(found), total))


if __name__ == '__main__':
    main()
