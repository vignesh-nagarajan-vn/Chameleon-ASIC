"""Draw capture and replay (F13) from the waveform of its chip test.

    PYTHONPATH=tools python3 scripts/figures/replay.py tb.vcd

tb.vcd is the dump of test_capture_replay_chip (docs/images/README.md). Both
lines are pins of the chip, one sample per falling clock edge, each decoded by
sigrok on its own and drawn from its first start bit."""
import sys

from chameleon import oracle
from art import Figure, BLUE, TEAL

HZ, BAUD, SHOWN = 60e6, 1_000_000, 5


def pins(path):
    """(ui_in[0], uo_out[0]) at every falling edge of clk."""
    code, now = {}, {'ui_in': 1, 'uo_out': 1}
    with open(path, 'rb') as f:
        for raw in f:
            if raw.startswith(b'$scope module user_project'):
                break
            if raw.startswith(b'$var'):
                _, _, _, c, name, *_ = raw.split()
                code[name.decode()] = c
        watch = {code[n]: n for n in now}
        fall = b'0' + code['clk'] + b'\n'
        for raw in f:
            if raw == fall:
                yield now['ui_in'], now['uo_out']
            elif raw[:1] == b'b':
                value, c = raw[1:].split()
                if c in watch:
                    now[watch[c]] = int(value[-1:] == b'1')


def frames(line):
    """The decoded bytes from the first start bit on, and its position."""
    start = line.index(0, line.index(1))
    lead = start - 60
    out = oracle.decode('uart', line[lead:], HZ, {'tx': 0}, {'baudrate': BAUD})
    got = [(a - 60, b - 60, d[2]) for a, b, d in out if d[0] == 'FRAME']
    assert all(ok for _, _, (_, ok) in got[:9])
    return start, [(a, b, v) for a, b, (v, _) in got]


ui, uo = (list(t) for t in zip(*pins(sys.argv[1])))
rows = []
for name, line in (('ui_in[0]', ui), ('uo_out[0]', uo)):
    start, got = frames(line)
    assert bytes(v for _, _, v in got[:9]) == b'Chameleon', got[:9]
    rows.append((name, line, start, got[:SHOWN]))
later = (rows[1][2] - rows[0][2]) * 1e6 / HZ

end = rows[0][3][-1][1] + 60
scale = 676 / (end + 60)
x = lambda i: round(90 + (i + 60) * scale, 2)
fig = Figure('Capture and replay   /   UART at 1 Mbaud',
             'chip_capture_replay   /   sigrok uart on each line   /   µs from the first start bit',
             304)
notes = ('RECORDED', 'from a device'), ('REPLAYED', f'{later:.0f} µs later')
for r, (name, line, start, got) in enumerate(rows):
    top = 78 + 92 * r
    for j, (a, b, v) in enumerate(got):
        color = (BLUE, TEAL)[j % 2]
        fig.box(x(a), top, x(b) - x(a), 74, ('#edf4fb', '#e3f6f1')[j % 2])
        fig.box(x(a), top, x(b) - x(a), 3, color)
        fig.label((x(a) + x(b)) / 2, top + 22, f"0x{v:02X}  '{chr(v)}'", color, 15, 'middle', True)
    fig.label(8, top + 22, notes[r][0], size=12, bold=True)
    fig.label(8, top + 40, name, size=12)
    fig.label(8, top + 58, notes[r][1], '#46596d', 11)
    path, prev = [], None
    for i in range(-60, end + 1):
        bit = line[start + i]
        if bit != prev:
            y = top + 36 + 27 * (1 - bit)
            path.append(f'M{x(i)} {y}' if prev is None else f'H{x(i)}V{y}')
            prev = bit
    fig.line(''.join(path) + f'H{x(end)}')
base = 254
fig.line(f'M90 {base}h676', '#91a0af', 1)
for k in range(0, end, 600):
    fig.line(f'M{x(k)} {base}v6', '#91a0af', 1)
    fig.label(x(k), base + 24, f'{k * 1e6 / HZ:.0f}', size=13, anchor='middle')
fig.save('trace-replay')
print(f'replay starts {later:.1f} us after the recording')
