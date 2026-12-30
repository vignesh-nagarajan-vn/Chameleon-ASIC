"""Linux configures nothing on the chip and pings it: the PHY of the board through MDIO, then ping over
the cable. Needs root, artyhost, and the bitstream in the FPGA (load.sh).

    sudo python3 ping.py IFACE [--seed WORD] [--sizes N] [--capture FILE] [--out FILE]

IFACE is the USB Ethernet adapter whose cable goes to the Arty. What counts is in README.md."""

import argparse
import json
import random
import sys
import time

from adapter import Adapter
from arty import ANAR, BMCR, BMSR, ID1, ID2, IP, PHYSTS, Arty

FD10 = 0x0041                    # ANAR: 10BASE-T full duplex and nothing else


def say(out, **what):
    print(json.dumps(what), flush=True)
    if out:
        out.write(json.dumps(what) + '\n')
        out.flush()


def fresh_phy(board, run=lambda us: time.sleep(us / 1e6)):
    """Reset, as after power on (the data sheet asks for 1 us low, and 3 us until MDIO works)."""
    board.ask('phy 0')
    run(1000)
    board.ask('phy 1')
    run(1000 if run.__name__ == 'idle' else 300000)


def link10(board, adapter, seconds=10):
    """Tell the PHY to offer 10 Mbit/s only, and to negotiate again."""
    board.mdio_write(ANAR, FD10)
    board.mdio_write(BMCR, 0x1200)
    end = time.time() + seconds
    while time.time() < end:
        if board.mdio_read(BMSR) & 0x24 == 0x24 and board.mdio_read(PHYSTS) & 3 == 3:
            return adapter.wait(True, seconds)
        time.sleep(0.05)
    return False


def pings(out, name, adapter, address, plan, **more):
    sent = got = 0
    for count, size, pattern in plan:
        s, g, text = adapter.ping(address, count, size, pattern, **more)
        sent += s
        got += g
        if s != g or '\n' in text:
            say(out, test=name, size=size, sent=s, received=g, ping=text)
    say(out, test=name, address=address, sent=sent, received=got)
    return sent, got


def exam(board, adapter, out, seed, sizes, scale=1, **more):
    """The run of README.md, "What counts". The PHY is up at 10 Mbit/s."""
    rng = random.Random('arty ' + seed)
    board.pinger()
    before = board.counters()
    chosen = [(1, size, rng.randbytes(16).hex()) for size in rng.sample(range(1473), sizes)]
    results = [pings(out, 'sizes', adapter, IP, chosen, **more),
               pings(out, 'small', adapter, IP, [(1000 // scale, 56, rng.randbytes(16).hex())], **more),
               pings(out, 'largest', adapter, IP, [(500 // scale, 1472, rng.randbytes(16).hex())], **more)]
    say(out, counters={n: v - before[n] for n, v in board.counters().items()})
    sent, got = (sum(r[k] for r in results) for k in (0, 1))
    nobody = pings(out, 'nobody lives there', adapter, '192.168.0.3', [(5, 56, '')], **more)
    fault = planted(board, adapter, out, **more)
    good = pings(out, 'after the fault', adapter, IP, [(5, 56, '')], **more)
    passed = sent == got and nobody[1] == 0 and fault and good[0] == good[1]
    say(out, sent=sent, received=got, controls=nobody[1] == 0 and fault and good[0] == good[1],
        result='pass' if passed else 'FAIL')
    return passed


def planted(board, adapter, out, **more):
    """The same program, but it adds 9 to the ICMP checksum and not 8. Its answers have to leave the chip,
    and Linux has to throw all of them away. Then the right program again."""
    board.next -= board.pinger_words
    adapter.run('ip', 'neigh', 'flush', 'all')
    board.pinger(change={'grow': 0x80000009})
    before = board.counters()
    sent, got = pings(out, 'planted fault', adapter, IP, [(5, 56, '')], **more)
    left = board.counters()['frames out'] - before['frames out']
    say(out, test='planted fault', frames_from_the_chip=left)
    board.next -= board.pinger_words
    board.pinger()
    return got == 0 and left >= sent       # one more is the answer to ARP


def main():
    a = argparse.ArgumentParser()
    a.add_argument('iface')
    a.add_argument('--seed', default='rehearsal')
    a.add_argument('--sizes', type=int, default=20)
    a.add_argument('--scale', type=int, default=10, help='divides the 1000 small and the 500 largest pings')
    a.add_argument('--capture')
    a.add_argument('--out')
    a = a.parse_args()
    out = open(a.out, 'a') if a.out else None
    adapter = Adapter(a.iface)
    board = Arty()
    try:
        fresh_phy(board)
        board.station()
        say(out, time=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), seed=a.seed, mhz=board.mhz,
            id='%04x %04x' % (board.mdio_read(ID1), board.mdio_read(ID2)))
        if not link10(board, adapter):
            say(out, link=adapter.link(), bmsr='%04x' % board.mdio_read(BMSR), result='FAIL')
            return 1
        rx, tx = board.clocks()
        say(out, link=adapter.link(), rx_clk_mhz=round(rx, 4), tx_clk_mhz=round(tx, 4))
        if a.capture:
            adapter.capture(a.capture)
        return 0 if exam(board, adapter, out, a.seed, a.sizes, a.scale) else 1
    finally:
        board.ask('ctrl 1')
        fresh_phy(board)         # its registers are as after power on
        board.close()
        adapter.close()


if __name__ == '__main__':
    sys.exit(main())
