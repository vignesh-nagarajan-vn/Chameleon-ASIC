"""A netlist of the chip as a list of truth tables, flip-flops and memories for sim.cpp.

    python3 board/gates/compile.py NETLIST.v OUT [LIBERTY]

NETLIST is fpga/build/netlist.v (cells of an ECP5) or the routed netlist of the chip (cells
of the foundry, whose functions are read from their LIBERTY file). Yosys only reads the
file. What each cell does is written here, and test_gates.mjs compares the result with the
RTL. Nothing is optimized: every cell of the netlist is there, under its own name.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

TOPS = ('chameleon_ulx3s', 'tt_um_vignesh_nagarajan_vn_chameleon')


def parse(path):
    with tempfile.TemporaryDirectory() as folder:
        out = os.path.join(folder, 'n.json')
        subprocess.run(['yosys', '-q', '-p', 'read_verilog %s; write_json %s' % (path, out)], check=True,
                       stderr=subprocess.DEVNULL)
        with open(out) as f:
            modules = json.load(f)['modules']
    return next((t, modules[t]) for t in TOPS if t in modules)


def functions(path):
    """{cell: (inputs, {output: function})} and the flip-flops, from a liberty file."""
    with open(path) as f:
        text = f.read()
    gates, flops = {}, set()
    for cell in re.split(r'\n\s*cell\s*\(', text)[1:]:
        name = cell[:cell.index(')')].strip('" ')
        if re.search(r'\bff\s*\(', cell):
            flops.add(name)
            continue
        if re.search(r'\b(latch|statetable)\s*\(', cell):
            continue                            # none in the chip: main() stops if there is one
        out, ins = {}, []
        for pin in re.split(r'\n\s*pin\s*\(', cell)[1:]:
            p = pin[:pin.index(')')].strip('" ')
            if re.search(r'direction\s*:\s*"?input', pin):
                ins.append(p)
            else:
                f = re.search(r'\n\s*function\s*:\s*"([^"]*)"', pin)
                if f:
                    out[p] = f[1]
        gates[name] = ins, out
    return gates, flops


def table(function, ins):
    """The truth table of a liberty function: bit i is the value for the inputs i."""
    code = re.sub(r"([\w\)]+)'", r'(~\1)', function)
    code = code.replace('!', '~').replace('*', '&').replace('+', '|')
    return sum((eval(code, {}, {p: i >> n & 1 for n, p in enumerate(ins)}) & 1) << i for i in range(1 << len(ins)))


class Circuit:
    def __init__(self):
        self.lines, self.count, self.fake = [], 0, 0

    def new(self):
        self.fake += 1
        return 'n%d' % self.fake

    def gate(self, truth, out, ins, name=''):
        self.lines.append(('gate', out, truth, ins, name))

    def flop(self, q, d, clk, name, ce=None, sr=None, low=0, value=0, wait=0):
        """wait: the reset waits for a clock. low: it is active at 0."""
        self.lines.append(('flop', q, d, clk, ce, sr, low, value, wait, name))


LUT_XOR = 0b0110


def ecp5(c, name, kind, p, b):
    bit = lambda n: b[n][0]
    if kind == 'LUT4':
        c.gate(int(p['INIT'], 2), bit('Z'), [bit(x) for x in 'ABCD'], name)
    elif kind == 'CCU2C':                       # two tables with a carry through them
        carry = bit('CIN')
        for h in '01':
            ins, init, own = [bit(x + h) for x in 'ABCD'], int(p['INIT' + h], 2), p['INJECT1_' + h] == 'YES'
            t, last = c.new(), h == '1'
            c.gate(init, t, ins, name)
            c.gate(0b10 if own else LUT_XOR, bit('S' + h), [t] if own else [t, carry], name)
            low = c.new()
            c.gate(0 if own else init & 15, low, ins[:2], name)
            up = bit('COUT') if last else c.new()
            c.gate(sum((((i >> 2 & 1) if i & 1 else (i >> 1 & 1)) << i) for i in range(8)), up, [t, low, carry], name)
            carry = up
    elif kind == 'TRELLIS_FF':
        assert p['CLKMUX'] == 'CLK' and p['LSRMUX'] == 'LSR' and p['GSR'] == 'DISABLED'
        ce = bit('CE') if p['CEMUX'] != '1' else None
        if p['CEMUX'] == 'INV':
            ce = c.new()
            c.gate(0b01, ce, [bit('CE')], name)
        c.flop(bit('Q'), bit('DI'), bit('CLK'), name, ce, bit('LSR'), 0, p['REGSET'] == 'SET', p.get('SRMODE') != 'ASYNC')
    elif kind == 'EHXPLLL':                     # the clock itself, not 60 MHz made from 25
        c.gate(0b10, bit('CLKOP'), [bit('CLKI')], name)
        c.gate(1, bit('LOCK'), [], name)
    elif kind == 'DP16KD':                      # port A as in fpga/sim/cells.v
        assert (p['REGMODE_A'], p['WRITEMODE_A'], int(p['DATA_WIDTH_A'], 2)) == ('NOREG', 'NORMAL', 18)
        assert bit('CEB') == '0' and all(set(v) == {'0'} for k, v in p.items() if k.startswith('INITVAL'))
        each = lambda s, n: [bit(s + str(i)) for i in range(n)]
        c.lines.append(('block', bit('CLKA'), [bit('CEA'), bit('WEA'), bit('ADA0'), bit('ADA1')] + each('ADA', 14)[4:] +
                        each('DIA', 18), each('DOA', 18), name))
    elif kind == '$_TBUF_':                     # c.pads: what the design drives onto a pad
        c.pads[bit('Y')] = bit('A'), bit('E')
    else:
        raise SystemExit('unknown cell ' + kind)


def foundry(c, name, kind, b, library):
    gates, flops = library
    bit = lambda n: b[n][0]
    if kind in gates:
        ins, outs = gates[kind]
        for o, f in outs.items():
            if o in b and b[o]:
                c.gate(table(f, ins), bit(o), [bit(i) for i in ins], name)
    elif kind in flops:
        assert re.fullmatch(r'sg13cmos5l_dfrbpq_[12]', kind), kind
        c.flop(bit('Q'), bit('D'), bit('CLK'), name, None, bit('RESET_B'), 1, 0)
    elif kind == 'RM_IHPSG13_1P_1024x32_c2_bm_bist':
        c.lines.append(('macro', bit('A_CLK'), b['A_MEN'] + b['A_WEN'] + b['A_REN'] + b['A_ADDR'] + b['A_DIN'] + b['A_BM'] +
                        b['A_BIST_EN'], b['A_DOUT'], name))
    elif re.search('_(fill|decap|antennanp|tap)', kind):
        pass
    else:
        raise SystemExit('unknown cell ' + kind)


def main(source, target, liberty=None):
    top, module = parse(source)
    c, ports = Circuit(), {n: p['bits'] for n, p in module['ports'].items()}
    c.pads = {}
    library = liberty and functions(liberty)
    for name, cell in module['cells'].items():
        kind = cell['type'].lstrip('\\')
        if liberty:
            foundry(c, name, kind, cell['connections'], library)
        else:
            # Yosys writes the string "1" as "1 ", so that it is not a number
            ecp5(c, name, kind, {k: v.rstrip() for k, v in cell['parameters'].items()}, cell['connections'])
    if top == TOPS[0]:                          # a pad is one wire, and the board says what is on it
        names = {'ui_in': ports['ui'], 'uio_in': ports['uio'], 'uo_out': ports['uo'],
                 'rst_n': ports['btn'], 'clk': ports['clk_25mhz']}
        names['uio_out'], names['uio_oe'] = map(list, zip(*(c.pads[y] for y in ports['uio'])))
    else:
        names = {n: ports[n] for n in ('ui_in', 'uio_in', 'uo_out', 'uio_out', 'uio_oe', 'rst_n', 'clk')}
        names['ena'] = ports['ena']

    # The clock tree is taken out: every flip-flop gets the list of cells its clock comes through
    driver = {g[1]: g for g in c.lines if g[0] == 'gate'}
    clocks, tree = {}, set()

    def clock_path(net):
        if net not in clocks:
            if net == names['clk'][0]:
                clocks[net] = []
            else:
                g = driver[net]
                assert len(g[3]) == 1 and g[2] == 0b10, 'not a plain buffer in the clock: %s' % (g,)
                clocks[net] = clock_path(g[3][0]) + [net]
                tree.add(net)
        return clocks[net]

    number = {}

    def n(net):
        if net in ('x', 'z', None):
            net = '0'
        return number.setdefault(net, len(number))
    n('0'), n('1')
    out = []
    for g in c.lines:
        if g[0] == 'flop':
            path = clock_path(g[3])
            out.append('flop %d %d %d %d %d %d %d  %d %s' % (n(g[1]), n(g[2]), -1 if g[4] is None else n(g[4]), -1 if g[5] is None else n(g[5]),
                       g[6], g[7], g[8], len(path), ' '.join(str(n(x)) for x in path)))
        elif g[0] in ('block', 'macro'):
            path = clock_path(g[1])
            out.append('%s %s  %s  %d %s' % (g[0], ' '.join(str(n(x)) for x in g[2]), ' '.join(str(n(x)) for x in g[3]),
                                             len(path), ' '.join(str(n(x)) for x in path)))
    for g in c.lines:
        if g[0] == 'gate' and g[1] not in tree:
            out.append('gate %x %d %d %s' % (g[2], n(g[1]), len(g[3]), ' '.join(str(n(x)) for x in g[3])))
    head = ['%s %s' % (k, ' '.join(str(n(x)) for x in v)) for k, v in names.items() if k != 'clk']
    called = {}
    for name, w in module['netnames'].items():
        for i, x in enumerate(w['bits']):
            if x in number and (x not in called or w['hide_name'] < called[x][0]):
                called[x] = w['hide_name'], name + ('[%d]' % i if len(w['bits']) > 1 else '')
    with open(target, 'w') as f:
        f.write('nets %d\n%s\nend\n%s\n' % (len(number), '\n'.join(head), '\n'.join(out)))
    with open(target + '.names', 'w') as f:     # a net, whether it is in the clock tree, its name
        for g in c.lines:
            if g[0] in ('gate', 'flop') and g[1] in called:
                f.write('%d %d %s %s\n' % (number[g[1]], g[1] in tree, g[-1], called[g[1]][1]))
    kinds = {k: sum(g[0] == k for g in c.lines) for k in ('gate', 'flop', 'block', 'macro')}
    print('%s: %d nets, %s, %d cells in the clock tree' % (top, len(number), ', '.join('%d %ss' % (v, k) for k, v in kinds.items() if v), len(tree)))


if __name__ == '__main__':
    main(*sys.argv[1:])
