"""Which registers and data words of a program are dead at each address.

A value is dead if every way on writes it before anything reads it. The search
(engine.hpp) turns dead values into unknown ones. So a mistake here cannot hide a
fault: a value that is read after all is read as unknown, and both outcomes are
explored.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import isa  # noqa: E402

BITS = {'x': 1, 'y': 2, 'isr': 4, 'osr': 8, 'z': 16, 'c': 32, 't': 64}


def _effects(d, data):
    """(read, written) of one decoded instruction, as sets of names."""
    name = d['name']
    if name in ('jmp', 'call', 'ret'):
        c = d['cond']
        reads = ({'x'} if c in (1, 2) else {'y'} if c in (3, 4) else {'x', 'y'} if c == 5
                 else {'z'} if c in (10, 11) else {'c'} if c in (12, 13)
                 else {'t'} if c in (14, 15) else set())
        return reads, set()
    if name == 'wait':
        return ({'x'} if d['src'] in (2, 5) else set()), ({'t'} if d['tmo_en'] else set())
    if name == 'set':
        return set(), {None, 'x', 'y'} & {[None, None, 'x', 'y'][d['dst']]} - {None}
    if name == 'out':
        dst = {2: 'x', 3: 'y'}.get(d['dst'])
        return {'osr'}, {dst} if dst else set()
    if name == 'in':
        src = {1: 'x', 2: 'y', 6: 'osr'}.get(d['src'])
        return {'isr'} | ({src} if src else set()), set()
    if name == 'mov':
        src = {1: 'x', 2: 'y', 4: 'isr', 5: 'osr'}.get(d['src'])
        dst = {2: 'x', 3: 'y', 4: 'isr', 5: 'osr'}.get(d['dst'])
        return {src} if src else set(), {dst} if dst else set()
    if name == 'push':
        return {'isr'}, {'isr'}
    if name in ('ld', 'st'):
        regs = [{'x'}, {'y'}, {'x', 'y'}, {'osr'}, {'isr'}][d['reg']]
        base = [set(), {'x'}, {'y'}][d['base']]
        word = {d['off']} if not d['base'] else set(data) if name == 'ld' else set()
        return (base | word, regs) if name == 'ld' else (base | regs, word)
    if name in isa.ALU_OPS:
        dst = 'y' if d['dst'] else 'x'
        reads = {dst} | ({'y' if d['imm'] & 1 else 'x'} if d['src_kind'] else set())
        flags = {'z'} | ({'c'} if name in ('add', 'sub', 'cmp') else set())
        return reads, flags | (set() if name == 'cmp' else {dst})
    return set(), set()


def graph(words, entry, data):
    """(code, follow, effects) of every address that can run: the decoded words, the
    addresses that can come next, and what each reads and writes. A return may go
    behind any call."""
    code, todo, returns = {}, [entry], set()
    while todo:
        a = todo.pop()
        if a in code or a in data:
            continue
        d = code[a] = isa.decode(words.get(a, 0))
        if d['name'] in ('jmp', 'call'):
            todo.append(d['addr'])
        if d['name'] == 'call':
            returns.add(a + 1)
        todo.append(a + 1)
    follow = {}
    for a, d in code.items():
        on = set() if d['name'] in ('jmp', 'ret') and d['cond'] == 0 else {a + 1}
        if d['name'] in ('jmp', 'call'):
            on = {d['addr']} if d['cond'] == 0 else on | {d['addr']}
        if d['name'] == 'ret':
            on |= returns
        follow[a] = on
    return code, follow, {a: _effects(d, data) for a, d in code.items()}


def dead(words, entry, data):
    """{address: names that are dead there}, for every address that can run."""
    code, follow, effects = graph(words, entry, data)
    live = {a: set() for a in code}
    changed = True
    while changed:
        changed = False
        for a in code:
            after = set().union(*(live.get(b, set()) for b in follow[a]))
            reads, writes = effects[a]
            now = reads | (after - writes)
            if now != live[a]:
                live[a], changed = now, True
    return {a: (set(BITS) | set(data)) - live[a] for a in code}
