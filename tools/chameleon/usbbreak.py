"""Host side of programs/usb_break: breakpoints on a live USB low-speed cable.

Transport-free, like host.py: the functions build (address, words) writes and
decode words. A breakpoint is four instructions in one of the program's slots.
"""

from . import asm, host

SLOTS = 4
HELD = 0x304
ENDPOINT = 0x303
REPORT = 0x320          # SYNC and PID, length, then one byte a word
BYTES = REPORT + 2
RESUME_FLAG = 1 << 1    # event flag 1 passes the report on
CODE_END = 0x300
BIT = 40                # clocks per bit at 60 MHz

# Engine of each program: the reset watcher starts first.
ENGINES = {'usb_break_reset': 1, 'usb_break_up': 0, 'usb_break_down': 2}


def lane_regs(lane):
    """One lane sends and receives: preset A is CRC-16, preset B is CRC-5."""
    regs = [(host.L_DIV, BIT * 256), (host.L_CRC_POLY, 0x80050000),
            (host.L_CRC_INIT, 0xFFFF0000), (host.L_CTRL, 0x610),
            (host.L_CRC_XOROUT, 0xFFFF0000), (host.L_SYNC, host.lane_sync(0x01, 8)),
            (host.L_CRC_RESIDUE, 0x800D0000)]
    regs += host.lane_crc_preset('b', 5, 5, 31, 31, residue=12)
    return [(host.lane_addr(lane, r), v) for r, v in regs]


def setup(programs, up=(0, 1), down=(2, 3)):
    """Every write from reset to running. `up` and `down` are the uio numbers
    of D- and D+ on the computer's and on the device's side."""
    out = []
    for p in programs:
        if p.base + len(p.words) > CODE_END:
            raise ValueError('code overlaps the state')
        out.append((p.base, p.words))
    for lane in (0, 1):
        out += [(a, [v]) for a, v in lane_regs(lane)]
    out.append((host.X_LANE_IN, [host.lane_input_selects(
        *[host.in_pin_uio(n) for n in tuple(up) + tuple(down)])]))
    for lane, (dm, dp) in enumerate((up, down)):
        oe = host.src_lane(lane)
        out.append((host.xbar_bidir_addr(dm), [host.route(oe, oe_src=oe)]))
        out.append((host.xbar_bidir_addr(dp), [host.route(host.src_lane(lane, n=True), oe_src=oe)]))
    # Spikes of up to 133 ns do not count. This sets the filters of all pins.
    out.append((host.X_FILTER_UI, list(host.filter_words(
        {host.in_pin_uio(n): 8 for n in tuple(up) + tuple(down)}))))
    by_name = {p.name: p for p in programs}
    for name, engine in ENGINES.items():
        cfg = host.cfg_words(by_name[name].config(), 0x100, in_right=False)
        out.append((host.engine_addr(engine, host.CFG0), cfg))
        out.append((host.engine_addr(engine, host.CONTROL), [host.CTRL_START]))
    out.append((host.global_addr(host.G_IRQ_MASK), [1 << ENGINES['usb_break_down']]))
    return out


def _words(text, base):
    return asm.assemble_one('.program slot\n' + text, base=base).words


def empty(down, slot):
    """The words of an unused slot. `down` is the program usb_break_down."""
    base = down.labels['slot%d' % slot]
    return base, _words('    jmp %d\n    nop\n    nop\n    nop\n' % (base + 4), base)


def breakpoint(down, slot, index, value, mask=0xFF):
    """Hold a report whose byte `index`, under `mask`, equals `value`."""
    base, hit = down.labels['slot%d' % slot], down.labels['hit']
    return base, _words('    ld x, [%d]\n    and x, %d\n    cmp x, %d\n    jmp z, %d\n'
                        % (BYTES + index, mask, value, hit), base)


def every_report(down, slot):
    base = down.labels['slot%d' % slot]
    return base, _words('    jmp %d\n    nop\n    nop\n    nop\n' % down.labels['hit'], base)


def writes(base, words):
    """The order that is safe while the program runs."""
    off = _words('    jmp %d\n' % (base + 4), base)
    return [(base, off), (base + 1, words[1:]), (base, words[:1])]


def release():
    """The writes that let a held report go on, after any edit."""
    return [(host.engine_addr(ENGINES['usb_break_down'], host.CONTROL), [host.CTRL_STICKY_CLEAR]),
            (host.global_addr(host.G_FLAGS_SET), [RESUME_FLAG])]
