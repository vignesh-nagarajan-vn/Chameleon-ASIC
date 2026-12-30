"""The files that the page loads: the routes of the layout, and for each scene the nets that switched, clock
by clock. playground/die.mjs reads them. Both are gzip.

die.bin      a length, a JSON head of that length, then the columns named in it, in order
  block      for each net, one byte: which block it belongs to (head.blocks)
  count      for each net, how many pieces of wire
  start      for each net, x and y of its driver, as steps from the net before
  piece      for each piece, one byte: direction (0 right, 1 left, 2 up, 3 down), 4 * layer, and 16 if it does not
             go on from the piece before
  back       for each piece with 16: how many pieces back its beginning is (one more than the count: the driver)
  run        for each piece, its length
Places are in steps of the routing grid, 0.24 um in x and 0.21 um in y. 1% of the points lie off the grid and
move by at most half a step.

SCENE.bin    the same shape
  many, at   for each clock, how many nets differ from four clocks before (in the set of nets that switched),
             and which, as steps
  pin_many, pin   for each clock, the pins of the scene that changed. They are the ones of the recording."""
import gzip
import json
import struct

GRID = (240, 210)
LAYERS = ('Metal2', 'Metal3', 'Metal4')


def varint(out, v):
    while v > 127:
        out.append(v & 127 | 128)
        v >>= 7
    out.append(v)


def signed(out, v):
    varint(out, v * 2 if v >= 0 else -v * 2 - 1)


def write(path, head, columns):
    head['columns'] = [[name, len(data)] for name, data in columns.items()]
    text = json.dumps(head, separators=(',', ':')).encode()
    raw = struct.pack('<I', len(text)) + text + b''.join(columns.values())
    path.write_bytes(gzip.compress(raw, 9, mtime=0))
    return path.stat().st_size


def on_grid(x, y):
    return (2 * x + GRID[0]) // (2 * GRID[0]), (2 * y + GRID[1]) // (2 * GRID[1])


def die(path, chip, order, block_of, blocks, **more):
    """`order` is the list of nets, and the place of a net in it is its number in every scene."""
    col = {k: bytearray() for k in ('block', 'count', 'start', 'piece', 'back', 'run')}
    px = py = 0
    for name in order:
        net = chip['nets'][name]
        at = on_grid(*map(int, net['wires'][0][1:3] if net['wires'] else net['at']))
        ends, pieces = {at: -1}, []
        for layer, x0, y0, x1, y1 in net['wires']:
            a, b = on_grid(x0, y0), on_grid(x1, y1)
            if a[0] != b[0] and a[1] != b[1]:
                raise SystemExit(f'{name}: a piece of wire is not straight')
            if b in ends:
                continue
            if a not in ends:                              # a net in two parts, or a point that moved: go there
                ends[a] = None
            pieces.append((LAYERS.index(layer), a, b))
            ends[b] = len(pieces) - 1
        col['block'].append(blocks.index(block_of[name]))
        out, last = [], at
        for k, (layer, a, b) in enumerate(pieces):
            parent = next((j for j in range(k - 1, -1, -1) if pieces[j][2] == a), -1 if a == at else None)
            if parent is None:                             # the jump is written as a piece of layer 3
                out += [(3, last, (a[0], last[1])), (3, (a[0], last[1]), a)]
            out.append((layer, a, b))
            last = b
        spots = [at]
        varint(col['count'], len(out))
        for k, (layer, a, b) in enumerate(out):
            back = next(j for j in range(len(spots)) if spots[-1 - j] == a)
            way = (0 if b[0] >= a[0] else 1) if a[1] == b[1] else 2 if b[1] > a[1] else 3
            col['piece'].append(way + 4 * layer + (16 if back else 0))
            if back:
                varint(col['back'], back)
            varint(col['run'], abs(b[0] - a[0]) + abs(b[1] - a[1]))
            spots.append(b)
        signed(col['start'], at[0] - px)
        signed(col['start'], at[1] - py)
        px, py = at
    head = {'size': [round(chip['die'][k] / GRID[k], 2) for k in (0, 1)], 'grid': [g / 1000 for g in GRID],
            'nets': len(order), 'blocks': blocks, **more}
    return write(path, head, col)


def names(path, chip, order, what):
    """One line for each net, in the order of die.bin: its name, the cell and pin that drive it, how many pins it
    goes to, and what it is, if it comes out of a register."""
    lines = []
    for name in order:
        net = chip['nets'][name]
        inst, pin = net['driver']
        cell = 'pad' if inst == 'pad' else 'memory' if inst == 'sram' else chip['cells'][inst][0].replace('sg13cmos5l_', '')
        lines.append(f"{name}\t{cell}\t{pin}\t{len(net['pins']) - 1}\t{what.get(name, '')}")
    path.write_bytes(gzip.compress('\n'.join(lines).encode(), 9, mtime=0))
    return path.stat().st_size


def scene(path, order, lit, clocks, moves, **more):
    """lit: {clock: nets that switched}. moves: {clock: [index of the pin, ...] that changed}."""
    number = {n: k for k, n in enumerate(order)}
    col = {k: bytearray() for k in ('many', 'at', 'pin_many', 'pin')}
    before = [set() for _ in range(4)]
    for k, clock in enumerate(clocks):
        now = {number[n] for n in lit.get(clock, ()) if n in number}
        change = sorted(now ^ before[k & 3])
        before[k & 3] = now
        varint(col['many'], len(change))
        last = 0
        for c in change:
            varint(col['at'], c - last)
            last = c
        varint(col['pin_many'], len(moves.get(clock, ())))
        col['pin'].extend(moves.get(clock, ()))
    return write(path, {'clocks': len(clocks), **more}, col)
