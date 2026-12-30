"""programs/mdio/mdio_sta.cham, a program of the sealed list, talks to the real PHY of the board. Needs root,
artyhost, and the bitstream in the FPGA (load.sh).

    sudo python3 mdio.py IFACE [--out FILE]        what counts is in README.md"""

import argparse
import random
import sys
import time

from adapter import Adapter
from arty import ANAR, BMCR, BMSR, ID1, ID2, PHY, PHYSTS, Arty
from ping import fresh_phy, link10, say

ID = (0x2000, 0x5C90)            # DP83848J: TI's OUI, model 9. The last 4 bits are the revision
OFFERS = 0x05E0                  # the bits of ANAR that only say what is offered


def exam(board, adapter, out, seed):
    ok = {}
    got = board.mdio_read(ID1), board.mdio_read(ID2)
    ok['id'] = got[0] == ID[0] and got[1] & 0xFFF0 == ID[1]
    say(out, test='id', read=['%04x' % v for v in got], result='pass' if ok['id'] else 'FAIL')

    who = [phy for phy in range(32) for _ in range(3) if board.mdio_read(ID1, phy) is not None]
    ok['addresses'] = who == [PHY] * 3
    say(out, test='addresses', answered=who, result='pass' if ok['addresses'] else 'FAIL')

    rng, wrong = random.Random(seed), 0
    first = board.mdio_read(ANAR)
    for _ in range(100):         # what is written here has no effect until the next negotiation
        value = first & ~OFFERS | rng.getrandbits(16) & OFFERS
        board.mdio_write(ANAR, value)
        wrong += board.mdio_read(ANAR) != value
    ok['registers'] = wrong == 0
    say(out, test='registers', written=100, wrong=wrong, first='%04x' % first, result='pass' if not wrong else 'FAIL')

    board.mdio_write(BMCR, 0x0800)     # power down: the link has to go, for Linux too
    down = adapter.wait(False, 10)
    board.mdio_write(BMCR, 0x0000)
    up = link10(board, adapter)
    bmsr = board.mdio_read(BMSR)
    ok['link'] = down and up and adapter.link()[1] == '10Mb/s'
    say(out, test='link', linux_saw_it_go=down, linux_saw_it_come=up, linux_says=adapter.link(), bmsr='%04x' % bmsr,
        physts='%04x' % board.mdio_read(PHYSTS), result='pass' if ok['link'] else 'FAIL')
    say(out, passed=sum(ok.values()), of=len(ok))
    return all(ok.values())


def main():
    a = argparse.ArgumentParser()
    a.add_argument('iface')
    a.add_argument('--seed', default='rehearsal')
    a.add_argument('--out')
    a = a.parse_args()
    out = open(a.out, 'a') if a.out else None
    adapter = Adapter(a.iface)
    board = Arty()
    try:
        fresh_phy(board)
        board.station()
        say(out, time=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), seed=a.seed, mhz=board.mhz)
        return 0 if exam(board, adapter, out, a.seed) else 1
    finally:
        board.ask('ctrl 1')
        fresh_phy(board)
        board.close()
        adapter.close()


if __name__ == '__main__':
    sys.exit(main())
