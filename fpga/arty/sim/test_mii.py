"""The Arty build with a model of its PHY (sim.cpp), driven by the same programs as the board.

    fpga/arty/build.sh sim && python3 -m pytest -q fpga/arty/sim

scapy builds the requests and works out the checksums of the answers again. zlib checks the FCS."""

import os
import sys
import zlib

import pytest
from scapy.layers.inet import ICMP, IP
from scapy.layers.l2 import ARP, Ether

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pi'))
from arty import ANAR, BMCR, BMSR, ID1, ID2, MAC, PHYCR, Arty  # noqa: E402
from arty import IP as CHIP_IP  # noqa: E402

SIM = os.environ.get('ARTYHOST', os.path.expanduser('~/.cache/chameleon/arty/sim'))
PC_MAC, PC_IP = '02:00:00:00:00:01', '192.168.0.1'


def fcs(data):
    return zlib.crc32(data).to_bytes(4, 'little')


class Board(Arty):
    def __init__(self, change=None, **env):
        os.environ.update({name: str(value) for name, value in env.items()})
        super().__init__(SIM)
        for name in env:
            del os.environ[name]
        self.ask('phy 0')
        self.ask('run 2')
        self.ask('phy 1')
        self.station()
        self.ask('run 200')
        self.mdio_write(ANAR, 0x0041)
        self.mdio_write(BMCR, 0x1200)
        self.ask('run 200')
        assert self.mdio_read(BMSR) & 0x24 == 0x24
        self.pinger(change)

    def frame(self, data, pre=15, gap=24, check=None):
        data = bytes(data)
        data = data.ljust(60, b'\0')
        self.ask('frame %x %x %s' % (pre, gap, (data + (check or fcs(data))).hex()))

    def answers(self, us):
        """The frames that the PHY got, without their FCS, after US more."""
        self.ask('run %x' % us)
        frames = []
        for text in self.ask('got').split(';')[:-1]:
            at, preamble, data = text.split()
            data = bytes.fromhex(data)
            assert preamble == '15'
            assert fcs(data[:-4]) == data[-4:], 'FCS'
            frames.append(data[:-4])
        assert ' bad_times 0 ' in self.ask('state'), self.ask('state')
        return frames


@pytest.fixture(scope='module')
def board():
    """Loading takes most of the time, so tests with the same settings share a board."""
    made = {}

    def make(change=None, **env):
        key = repr((change, sorted(env.items())))
        if key not in made:
            made[key] = Board(change, **env)
        return made[key]
    yield make
    for b in made.values():
        b.close()


def request(size, **ip):
    data = bytes((7 * i + 1) & 255 for i in range(size))
    return Ether(bytes(Ether(src=PC_MAC, dst=MAC) / IP(**{'src': PC_IP, 'dst': CHIP_IP, 'flags': 'DF', **ip}) /
                       ICMP(id=0x1234, seq=size) / data))


def check_echo(req, got):
    size = 42 + len(req[ICMP].payload)
    assert len(got) == max(60, size) and not any(got[size:])
    rep = Ether(got[:size])
    assert (rep.dst, rep.src, rep.type) == (PC_MAC, MAC, 0x0800)
    assert (rep[IP].src, rep[IP].dst) == (CHIP_IP, PC_IP)
    assert (rep[ICMP].type, rep[ICMP].code, rep[ICMP].id, rep[ICMP].seq) == (0, 0, 0x1234, req[ICMP].seq)
    assert bytes(rep[ICMP].payload) == bytes(req[ICMP].payload)
    again = rep.copy()
    del again[IP].chksum, again[ICMP].chksum
    assert bytes(again) == got[:size], 'checksum'


def test_mdio(board):
    """The ID, a register written and read back, and an address where nobody answers."""
    b = board()
    assert (b.mdio_read(ID1), b.mdio_read(ID2)) == (0x2000, 0x5C90)
    old = b.mdio_read(PHYCR)
    b.mdio_write(PHYCR, old ^ 0x20)
    assert b.mdio_read(PHYCR) == old ^ 0x20
    assert b.mdio_read(ID1, phy=5) is None


@pytest.mark.parametrize('late', [100, 200, 300])
@pytest.mark.parametrize('ppm', [-150, 80])
def test_arp_and_echo(board, late, ppm):
    b = board(LATE=late, PPM=ppm)
    b.frame(Ether(src=PC_MAC, dst='ff:ff:ff:ff:ff:ff') / ARP(op=1, hwsrc=PC_MAC, psrc=PC_IP, pdst=CHIP_IP))
    got = b.answers(400)
    assert len(got) == 1 and len(got[0]) == 60
    arp = Ether(got[0])
    assert (arp.dst, arp.src, arp.type) == (PC_MAC, MAC, 0x0806)
    arp = arp[ARP]
    assert (arp.hwtype, arp.ptype, arp.hwlen, arp.plen, arp.op) == (1, 0x0800, 6, 4, 2)
    assert (arp.hwsrc, arp.psrc, arp.hwdst, arp.pdst) == (MAC, CHIP_IP, PC_MAC, PC_IP)
    for size in (0, 18, 19, 20, 21, 56):
        req = request(size)
        b.frame(req, pre=size % 16)     # a PHY may swallow a part of the preamble
        got = b.answers(400)
        assert len(got) == 1, f'{len(got)} answers to {size} bytes'
        check_echo(req, got[0])


@pytest.mark.parametrize('ppm', [-100, 100])
def test_large(board, ppm):
    b = board(PPM=ppm)
    for size in (700, 1469, 1470, 1471, 1472):
        req = request(size)
        b.frame(req)
        got = b.answers(5000)
        assert len(got) == 1, f'{len(got)} answers to {size} bytes'
        check_echo(req, got[0])


def test_checksum_wraps(board):
    b = board()
    raw = bytearray(bytes(request(200)))
    raw[42:44] = bytes(2)
    for _ in range(2):                  # first the checksum without the word, then a word that makes it 0xFFF8
        req = Ether(bytes(raw))
        del req[ICMP].chksum
        req = Ether(bytes(req))
        raw[42:44] = ((req[ICMP].chksum - 0xFFF8) % 0xFFFF).to_bytes(2, 'big')
    assert req[ICMP].chksum >= 0xFFF0
    b.frame(req)
    got = b.answers(1500)
    assert len(got) == 1
    check_echo(req, got[0])


def test_silent(board):
    """Nothing but a good request to our address gets an answer, and the next good one does."""
    b = board()
    before = b.counters()
    good = request(4)
    arp = Ether(src=PC_MAC, dst='ff:ff:ff:ff:ff:ff')
    for f in [request(4, dst='192.168.0.3'), request(4, dst='192.169.0.2'),
              request(4, flags=1), request(4, frag=185), request(4, proto=17),
              Ether(bytes(good).replace(b'\x45\x00', b'\x46\x00', 1)),
              Ether(src=PC_MAC, dst=MAC) / IP(src=PC_IP, dst=CHIP_IP) / ICMP(type=0),
              Ether(src=PC_MAC, dst=MAC, type=0x86DD) / (b'\x60' + bytes(50)),
              arp / ARP(op=1, hwsrc=PC_MAC, psrc=PC_IP, pdst='192.168.0.9'),
              arp / ARP(op=2, hwsrc=PC_MAC, psrc=PC_IP, pdst=CHIP_IP)]:
        b.frame(f)
        assert b.answers(200) == []
    b.frame(good, check=bytes(4))
    assert b.answers(400) == []
    b.frame(good)
    got = b.answers(400)
    assert len(got) == 1
    check_echo(good, got[0])
    c = {n: v - before[n] for n, v in b.counters().items()}
    assert (c['answers'], c['bad_fcs'], c['dropped']) == (1, 1, 0), c
    assert (c['frames in'], c['frames out']) == (12, 1), c


def test_planted_fault(board):
    """The control for the board: 9 is added to the ICMP checksum and not 8. The answer still leaves,
    with a good FCS, and only its checksum is wrong."""
    b = board(change={'grow': 0x80000009})
    b.frame(request(20))
    got = b.answers(400)
    assert len(got) == 1
    again = Ether(got[0])
    was = again[ICMP].chksum
    del again[ICMP].chksum
    assert was != Ether(bytes(again))[ICMP].chksum


def test_burst(board):
    """Requests at the shortest gap: each answer is whole. The program works out a checksum after a frame
    has come, so most of the requests behind it are lost. The next one after a pause is answered."""
    b = board()
    reqs = {n: request(n) for n in (400, 5, 0, 301, 18, 333, 64, 56, 57)}
    for r in reqs.values():
        b.frame(r)
    got = b.answers(6000)
    order = [int.from_bytes(g[40:42], 'big') for g in got]
    for n, g in zip(order, got):
        check_echo(reqs[n], g)
    assert order[0] == 400 and len(order) >= 2 and len(set(order)) == len(order)
    b.frame(request(33))
    got = b.answers(600)
    assert len(got) == 1
    check_echo(request(33), got[0])
