"""The host's part of the ping demo, as a list of SPI writes: the two
programs, the lane registers, the pin routes and the start of two engines."""

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

from chameleon import asm, host  # noqa: E402

ANSWER, SEND = 1, 0           # engines; lanes 1 and 0


def writes():
    """[(address, words)] and the labels of ping_answer."""
    folder = os.path.join(ROOT, 'programs', 'ping')
    answer = asm.assemble_file(os.path.join(folder, 'ping_answer.cham'), 0)[0]
    send = asm.assemble_file(os.path.join(folder, 'ping_send.cham'), len(answer.words))[0]
    assert send.base + len(send.words) <= 0x27F
    out = [(0, answer.words + send.words)]
    out += [(host.lane_addr(1, r), [v]) for r, v in host.eth10_rx_lane_regs()]
    out += [(host.lane_addr(0, r), [v]) for r, v in host.eth10_tx_lane_regs()]
    out += [(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))]),
            (host.xbar_in_addr(ANSWER), [host.input_selects([host.in_pin_ui(0)])]),
            (host.xbar_out_addr(0), [host.route(host.src_lane(0))]),
            (host.xbar_out_addr(1), [host.route(host.src_lane(0, n=True))])]
    for e, prog in ((ANSWER, answer), (SEND, send)):
        out += [(host.engine_addr(e, host.CFG0), host.cfg_words(prog.config(), 0x100)),
                (host.engine_addr(e, host.CONTROL), [host.CTRL_START])]
    return out, answer.labels


if __name__ == '__main__':
    todo, labels = writes()
    for addr, words in todo:
        print('write', '%x' % addr, *('%x' % w for w in words))
    for name in ('answers', 'bad_fcs', 'dropped'):
        print('read', name, '%x' % labels[name])
