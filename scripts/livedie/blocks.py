"""Which block a net of the netlist belongs to.

A register keeps the block of the Hardcaml source that made it (names.py). The netlist still has the names of
most registers. The others were renamed by the synthesis; they are found by their values: their bit does the
same as one bit of the RTL, or its opposite, in every clock of several recordings (match.py).

A net between registers has no name. It goes to a block if everything it can reach, or everything that it
comes from, up to the next register, is in that block. Buffers and the wires of the clock are taken out first.
What is left belongs to no block, and gets no color of its own."""
import collections
import re

BLOCKS = ('none', 'engine0', 'engine1', 'engine2', 'engine3', 'ring0', 'ring1', 'ring2', 'ring3', 'pipeline',
          'lane0', 'lane1', 'crossbar', 'host', 'memory', 'clock')
CORE = {'ring0', 'ring1', 'ring2', 'ring3', 'pipeline'}
OWN = {f'engine{e}' for e in range(4)}


def aliases(verilog):
    """{(name, bit): (register, bit)} for names of src/chameleon.v that are only another name of register bits."""
    text = open(verilog).read()
    width = {m[2]: int(m[1] or 0) + 1 for m in re.finditer(r'\b(?:reg|wire|input|output) (?:\[(\d+):0\] )?(\w+);', text)}
    regs = set(re.findall(r'\breg (?:\[\d+:0\] )?(\w+);', text))
    source = {m[1]: m[2].strip() for m in re.finditer(r'\bassign (\w+) = ([^;]*);', text)}

    def bits(expression, depth=0):
        """The bits of a name, a slice or a concatenation, the lowest first, or None."""
        e = expression.strip()
        if m := re.fullmatch(r'(\w+)\[(\d+):(\d+)\]', e):
            all_ = bits(m[1], depth)
            return all_ and all_[int(m[3]):int(m[2]) + 1]
        if re.fullmatch(r'_?\w+', e) and e in width:
            if e in regs:
                return [(e, k) for k in range(width[e])]
            if e in source and depth < 40:
                return bits(source[e], depth + 1) or [None] * width[e]
            return [None] * width[e]
        if e.startswith('{') and e.endswith('}') and '{' not in e[1:]:
            parts = [bits(p, depth) for p in reversed(e[1:-1].split(','))]
            return None if any(p is None for p in parts) else [b for p in parts for b in p]
        return None
    out = {}
    for name in width:
        for k, b in enumerate(bits(name) or []):
            if b:
                out[name, k] = b
    return out


def split(net):
    m = re.fullmatch(r'(\w+)\[(\d+)\]', net)
    return (m[1], int(m[2])) if m else (net, 0)


def assign(chip, cells, registers, alias, matched):
    """({net: block}, {net: what it is}, {net: (register, bit)})."""
    nets, inst = chip['nets'], chip['cells']
    fan_in, fan_out, where = collections.defaultdict(list), {}, {}
    ends = {}                                              # net: blocks of the registers and macros it runs into
    for name, net in nets.items():
        ends[name] = []
        for i, pin in net['pins']:
            if (i, pin) == net['driver'] or i == 'PIN':
                continue
            ends[name].append((i, pin))
    drives = collections.defaultdict(list)
    for name, net in nets.items():
        drives[net['driver'][0]].append(name)
    is_reg = {i for i, v in inst.items() if 'dfrbpq' in v[0]}
    found = {}
    for i in is_reg:
        for q in drives[i]:
            found[q] = alias.get(split(q)) or matched.get(q)
    block, what = {}, {}
    for q, reg in found.items():
        name = registers.get(reg[0], [0, ''])[1] if reg else ''
        if name:
            b, text = name.split('__', 1)
            block[q], what[q] = b, text
    of_reg = {i: next((block[q] for q in drives[i] if q in block), 'none') for i in is_reg}
    sinks, sources = {}, {}

    def reach(name):
        stack = [(name, False)]
        while stack:
            n, done = stack.pop()
            if n in sinks and not done:
                continue
            nexts = [m for i, pin in ends[n] if i not in is_reg and i != 'sram' for m in drives[i]]
            if not done:
                sinks[n] = frozenset()
                stack.append((n, True))
                stack += [(m, False) for m in nexts if m not in sinks]
            else:
                s = {of_reg[i] for i, pin in ends[n] if i in is_reg and pin != 'RESET_B'}
                s |= {'memory' for i, pin in ends[n] if i == 'sram'}
                s |= {'crossbar' for i, pin in nets[n]['pins'] if i == 'PIN' and (i, pin) != nets[n]['driver']}
                sinks[n] = frozenset(s.union(*(sinks[m] for m in nexts)))
    inputs = collections.defaultdict(list)
    for name in nets:
        for i, pin in ends[name]:
            inputs[i].append(name)

    def origin(name):
        stack = [(name, False)]
        while stack:
            n, done = stack.pop()
            if n in sources and not done:
                continue
            i = nets[n]['driver'][0]
            if i in is_reg:
                sources[n] = frozenset({of_reg[i]})
            elif i == 'sram':
                sources[n] = frozenset({'memory'})
            elif i == 'pad':
                sources[n] = frozenset({'pad'})
            elif not done:
                sources[n] = frozenset()
                stack.append((n, True))
                stack += [(m, False) for m in inputs[i] if m not in sources]
            else:
                sources[n] = frozenset().union(*(sources[m] for m in inputs[i]))
    for name in nets:
        reach(name)
        origin(name)

    def one(group):
        g = set(group) - {'none'}
        if len(g) == 1:
            return next(iter(g))
        if g and g <= CORE | OWN and g & CORE:
            return 'pipeline'
        return None
    for name, net in nets.items():
        if 'clk' in name:
            block[name] = 'clock'
        elif net['driver'][0] == 'sram' or any(i == 'sram' for i, _ in ends[name]):
            block[name] = 'memory'
        elif name in ('rst_n', 'ena') or name not in block and sources[name] == {'pad'} and net['driver'][0] == 'pad':
            block[name] = 'crossbar' if name[:3] in ('ui_', 'uio') and name not in ('ui_in[5]', 'ui_in[6]', 'ui_in[7]') else 'host' if name[:2] == 'ui' else 'none'
        elif name not in block:
            b = one(sinks[name]) or one(sources[name] - {'pad'}) or 'none'
            if b in CORE and nets[name]['driver'][0] not in is_reg and b != one(sources[name]):
                b = 'pipeline'                             # the logic that makes the next state
            block[name] = b
    return block, what, found
