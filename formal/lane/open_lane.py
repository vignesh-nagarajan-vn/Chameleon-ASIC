"""Adds outputs to the generated lane that show its registers, for stream_help.sv.

    python3 open_lane.py lane.v lane_open.v [BUG]

The generated Verilog names its registers by number. The table says which one is which.
A wrong entry cannot make a false proof: the helpers are proved with the rest, so they
fail if they talk about another register. If hw/src/lane.ml changes, the numbers move,
and the table has to be made again: name the registers in a copy of lane.ml, generate it,
and compare the two files line by line."""
import re
import sys

REGISTERS = {
    # sending
    'mode': 96, 'line': 171, 'ldiv': 347, 'ctrl': 198, 'ctrl_b': 206, 'sync': 612,
    'poly_a': 858, 'poly_b': 864, 'init_a': 837, 'init_b': 843, 'xorout_a': 225, 'xorout_b': 231,
    'q': 489, 'ql0': 160, 'ql1': 156, 'qs': 709, 'qf': 497, 'qfp': 505, 'qcnt': 149, 'acc': 102,
    'half': 112, 'sec_p': 692, 'stuff_pend': 121, 'run_last': 552, 'run_cnt': 703, 'nrzi': 557,
    'crc_tx': 493, 'feed_on': 740, 'emit_pend': 133, 'emit_pos': 136, 'emit_stuff': 706,
    'emitting': 125, 'emit_left': 920, 'emit_idx': 514, 'rst_next': 943, 'rst_preset': 934,
    'tx_sel': 502, 'out_p': 185,
    # receiving
    'prev': 327, 'ph': 338, 'nrzi_prev': 427, 'mh_have': 371, 'mh_first': 376, 'sr': 604,
    'sr_valid': 621, 'armed': 382, 'synced': 385, 'dlast': 401, 'dcnt': 395, 'stuff_err': 586,
    'crc_rx': 219, 'rx_sel': 191, 'buf': 290, 'bcnt': 410,
}


# Planted bugs, for the tasks that have to fail: a register and what it takes in place of
# `D`, its right next value. Each could be a real slip, and some need a certain setting.
BUGS = {
    # The receiver's bit clock drops the fraction of LDIV, so it drifts from the sender.
    'fraction': ('ph', "D & 24'hFFFF00"),
    # The NRZI decoder keeps the line level only once it is synced: the first bit is wrong.
    'level': ('nrzi_prev', 'synced ? D : nrzi_prev'),
    # The Manchester decoder forgets the first half when its half-bit period ends.
    'half': ('mh_have', "D && !(mh_have && ph[23:8] == 16'd0)"),
    # The NRZI coder does not keep the level that a stuff bit left on the line.
    'stuff_level': ('nrzi', 'stuff_pend ? nrzi : D'),
    # The destuffer forgets that a stuff bit ends the run.
    'stuff_last': ('dlast', "dcnt == ctrl[11:8] && !dlast ? 1'b0 : D"),
    # The destuffer does not count a stuff bit as the first of the next run.
    'stuff_count': ('dcnt', "dcnt == ctrl[11:8] && D == 4'd1 ? 4'd0 : D"),
    # No stuff bit after the last bit of the queue, also when a CRC follows.
    'stuff_end': ('stuff_pend', "D && qcnt > 6'd1"),
    # One CRC bit too many.
    'crc_length': ('emit_left', 'emitting ? D : D + 5\'d1'),
    # The CRC register is gone after an emit, as before fix B-02. The next emit is wrong.
    'crc_twice': ('crc_tx', "!feed_on && !emitting && !emit_pend ? 32'd0 : D"),
    # The CRC drops the lowest bit of the polynomial: wrong for width 32 only.
    'crc_32': ('crc_rx', "D & ~32'd1"),
    # `crc reset` works only when the queue is empty.
    'reset_mark': ('qf', "D & 32'd1"),
}


def main(source, target, bug=None):
    with open(source, encoding='utf-8') as f:
        text = f.read()
    ports, lines = [], []
    for name, number in REGISTERS.items():
        width = re.search(r'^ +reg (\[\d+:0\] )?_%d;$' % number, text, re.M)
        if not width:
            sys.exit('no register _%d in %s: the lane has changed' % (number, source))
        ports.append('R_' + name)
        lines.append('    output %sR_%s;\n    assign R_%s = _%d;' % (width.group(1) or '', name, name, number))
    if bug:
        name, value = BUGS[bug]
        value = re.sub(r"\b[a-z][a-z_]+\b", lambda m: '_%d' % REGISTERS[m.group()], value)
        _, old = re.finditer(r'(?<=_%d <= )_\d+(?=;)' % REGISTERS[name], text)    # reset, next
        text = text[:old.start()] + value.replace('D', old.group()) + text[old.end():]
    head, body = text.split(');\n', 1)
    with open(target, 'w', encoding='utf-8') as f:
        f.write(head.rstrip() + ',\n    ' + ',\n    '.join(ports) + '\n);\n' + '\n'.join(lines) + '\n' + body)


if __name__ == '__main__':
    main(*sys.argv[1:])
