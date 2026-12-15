"""sim.py CLI: assembles, runs and writes a VCD that decodes back to UART."""

import os

from chameleon import sim

from test_uart_tx import UART, decode_8n1


def read_vcd(path):
    """Minimal VCD reader: {name: [(time, value), ...]}, timescale."""
    ids, changes, t = {}, {}, 0
    scale = None
    with open(path) as f:
        text = f.read()
    head, _, body = text.partition('$enddefinitions $end')
    for line in head.split('\n'):
        tok = line.split()
        if tok[:1] == ['$var']:
            ids[tok[3]] = tok[4]
            changes[tok[4]] = []
        if tok[:1] == ['$timescale']:
            scale = ' '.join(tok[1:-1])
    for line in body.split('\n'):
        line = line.strip()
        if not line:
            continue
        if line[0] == '#':
            t = int(line[1:])
        elif line[0] == 'b':
            v, i = line[1:].split()
            changes[ids[i]].append((t, int(v, 2)))
        else:
            changes[ids[line[1:]]].append((t, int(line[0])))
    return changes, scale


def sample(chg, period, clocks):
    out, k, v = [], 0, None
    for c in range(clocks):
        while k < len(chg) and chg[k][0] <= c * period:
            v = chg[k][1]
            k += 1
        out.append(v)
    return out


def test_cli_writes_decodable_vcd(tmp_path, capsys):
    vcd = os.path.join(str(tmp_path), 'uart.vcd')
    data = [0x48, 0x69, 0x00, 0xFF]
    clocks = 6 * 10 * 32 + 64
    rc = sim.main([UART, '--clocks', str(clocks), '--set', 'div=0x400',
                   '--set', 'pull_bits=8', '--tx',
                   ','.join(hex(b) for b in data), '--vcd', vcd])
    assert rc == 0
    assert 'uart_tx' in capsys.readouterr().out
    chg, scale = read_vcd(vcd)
    assert scale == '1 ps'
    period = 16667
    tx = sample(chg['e0_pin0'], period, clocks)
    assert decode_8n1(tx, 32.0) == data
    assert chg['e0_pc'][0] == (0, 0)
