"""How fast may the lane send, before a program or its host is too late with the next bits?

A lane sends one symbol every LDIV clocks and takes them from a queue of 32. A program puts bits
into the queue. If the queue runs empty in the middle of a frame, the line idles there and the
frame is broken. What the lane sends does not change with its speed. So a frame at LDIV n has to
be the frame at LDIV 40, n / 40 as long. The golden model runs every length of a frame, from
every place in the lane's clock, with data that gives no stuffed bit: these only give more time.

    python -m chameleon.speed.lanes [--write | --check]

Two limits: one with a host that is never late, and one with the words of one SPI frame at
5 MHz, 384 clocks apart, as in the chip tests.
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor

from ..asm import assemble
from ..host import cfg_words, can_words, eth10_tx_lane_regs, lane_crc_preset, lane_ctrl
from .. import host
from ..model import FIFO_DEPTH, Model
from .check import HERE, ROOT

START, END = '<!-- lanes: written by lanes.py -->', '<!-- end of lanes -->'
ROWS, PAGE = HERE / 'lanes.json', HERE / 'README.md'
SPI_WORD = 384                  # 32 bits of 12 clocks
SLOW = 40                       # the LDIV that everything is compared with


def usb(data, shift=16):
    words = [0x80 | 0xC3 << 8 | len(data) - 1 << shift]
    data = data + [0] * (-len(data) % 4)
    return words + [int.from_bytes(bytes(data[k:k + 4]), 'little') for k in range(0, len(data), 4)]


CAN = [(host.L_CRC_POLY, 0x8B320000), (host.L_CRC_INIT, 0), (host.L_CRC_XOROUT, 0), (host.L_CTRL, 0x250F)]
USB = [(host.L_CTRL, lane_ctrl(16, stuff_n=6))] + lane_crc_preset('a', 16, 0x8005, 0xFFFF, 0xFFFF)
PULL = dict(autopull=True, pull_bits=32)
# program: (file, lane registers, engine, frames, the frame of the chip test)
PROGRAMS = {
    'can_tx': ('can/can_tx', CAN, PULL, [can_words(0x555, [0x55] * n) for n in range(1, 9)],
               can_words(0x123, [0x00, 0x0F, 0xF0, 0xA5, 0x80])),
    'usb_ls_tx': ('usb_ls/usb_ls_tx', USB, PULL, [usb([0x55] * n) for n in range(1, 9)],
                  usb([0x01, 0xFF, 0xFF, 0xFF, 0x80, 0x3C])),
    'usb_ls_packets': ('usb_ls/usb_ls_packets', USB, PULL, [usb([0x55] * n, 18) for n in range(1, 9)],
                       usb([0x80, 6, 0, 1, 0, 0, 0x40, 0], 18)),
    'eth10_tx': ('10base_t/eth10_tx', eth10_tx_lane_regs()[1:], {}, [[0]], [0]),
}


def send(name, words, ldiv, place=0, apart=0):
    """The wire: [(levels, clocks)], and what came too late: (program, pc of the last bits before
    the queue ran empty, pc of the next ones, ticks between the two), or None."""
    file, lane, config, *_ = PROGRAMS[name]
    text = (ROOT / 'programs' / (file + '.cham')).read_text(encoding='utf-8')
    prog = assemble(text)[0]
    m = Model()
    m.mem[prog.base:prog.base + len(prog.words)] = prog.words
    for reg, value in lane + [(host.L_DIV, ldiv << 8)]:
        m.lanes[0].write_cfg(reg, value)
    for addr, word in enumerate(cfg_words(prog.config(), 0x100, **config)):
        m.write_cfg_word(0, addr, word)
    m.start_before(0)
    first, todo, e, l = 60 * 4 + place, list(words), m.engines[0], m.lanes[0]
    line, last, empty, late, quiet, t = [], None, False, None, 0, 0
    while quiet < 40 * ldiv:
        if todo and t >= first + apart * (len(words) - len(todo)) and len(e.tx) + len(m._host_tx[0]) < FIFO_DEPTH:
            m.host_push(0, todo.pop(0))
        room, pc = l.tx_room, e.pc
        m.step()
        if l.tx_room < room - 1 and t >= first:
            if empty and not late:
                late = prog, last[1], pc, (t - last[0]) // 4
            last, empty = (t, pc), False
        now = l.tx_p, l.tx_n, l.tx_oe
        if t >= first:
            if line and line[-1][0] == now:
                line[-1][1] += 1
            else:
                line.append([now, 1])
            idle = l.tx_idle()
            empty |= idle and last is not None
            quiet = quiet + 1 if idle and last and not todo else 0
        t += 1
    return [tuple(x) for x in line[1:-1]], late


def good(name, words, ldiv, place=0, apart=0, slow=None):
    slow = slow or [(v, n / SLOW) for v, n in send(name, words, SLOW)[0]]
    return [(v, n / ldiv) for v, n in send(name, words, ldiv, place, apart)[0]] == slow


def limit(name, frames, apart):
    """The smallest LDIV at which every frame is whole, from every place. Then one that breaks."""
    slow = [[(v, n / SLOW) for v, n in send(name, f, SLOW)[0]] for f in frames]

    def breaks(ldiv, step=1):
        for place in range(0, max(4, ldiv), step):
            for f, s in zip(frames, slow):
                if not good(name, f, ldiv, place, apart, s):
                    return f, ldiv, place
    low, high = 1, 64                       # LDIV 2 is the smallest there is
    while high - low > 1:
        mid = (low + high) // 2
        low, high = (mid, high) if breaks(mid, 5) else (low, mid)
    while breaks(high):           # a place that the coarse steps missed
        high += 1
    return high, breaks(high - 1) if high > 2 else None


def source(prog, name, pc):
    n = prog.src_lines[pc - prog.base]
    text = (ROOT / 'programs' / (PROGRAMS[name][0] + '.cham')).read_text(encoding='utf-8').split('\n')
    return [n, text[n - 1].split(';')[0].strip()]


def row(args):
    name, which = args
    frames, test = PROGRAMS[name][3:]
    ldiv, broken = limit(name, [test] if which == 'test' else frames, 0 if which == 'free' else SPI_WORD)
    out = {'ldiv': ldiv, 'late': None}
    if broken:
        prog, before, after, ticks = send(name, *broken, 0 if which == 'free' else SPI_WORD)[1]
        out['late'] = source(prog, name, before), source(prog, name, after), ticks
    return out


def table(rows):
    out = ['| Program | Host never late | Too long between, one `LDIV` lower | Words by SPI, any frame | Words by SPI, the frame of the chip test |',
           '|---|---|---|---|---|']
    for name, r in rows.items():
        late = r['free']['late']
        spi = [str(r[k]['ldiv']) if k in r else 'needs no words' for k in ('spi', 'test')]
        out.append('| `%s` | %d | %s | %s | %s |' % (name, r['free']['ldiv'], '%d: `%s` and %d: `%s`, %d ticks' % (
            *late[0], *late[1], late[2]) if late else 'nothing: 2 is the smallest', *spi))
    return '\n'.join(out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--write', action='store_true')
    p.add_argument('--check', action='store_true')
    o = p.parse_args()
    jobs = [(n, w) for w in ('free', 'spi', 'test') for n in PROGRAMS if w == 'free' or len(PROGRAMS[n][3][0]) > 1]
    rows = {n: {} for n in PROGRAMS}
    with ProcessPoolExecutor() as pool:
        for (name, which), got in zip(jobs, pool.map(row, jobs)):
            rows[name][which] = json.loads(json.dumps(got))
    print(table(rows))
    page = PAGE.read_text(encoding='utf-8')
    new = page[:page.index(START) + len(START)] + '\n\n' + table(rows) + '\n\n' + page[page.index(END):]
    if o.write:
        PAGE.write_text(new, encoding='utf-8', newline='\n')
        ROWS.write_text(json.dumps(rows, indent=1) + '\n', encoding='utf-8', newline='\n')
    if o.check:
        return (page != new or json.loads(ROWS.read_text(encoding='utf-8')) != rows) and 'lanes.json or README.md is stale: run it with --write'


if __name__ == '__main__':
    sys.exit(main())
