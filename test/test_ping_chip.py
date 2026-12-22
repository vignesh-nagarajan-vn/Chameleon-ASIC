"""Ping through the chip pins: programs/ping answers ARP and ICMP echo over
10BASE-T with no host. scapy builds each request and judges each answer: the
kernel's rules for a reply are the same (RFC 792, RFC 826).

The sender is eth10_partner.py and the decoder is the one of
test_eth10_chip.py; both are written from IEEE 802.3."""

import os

import cocotb
from cocotb.triggers import ClockCycles, Timer
from scapy.layers.inet import ICMP, IP
from scapy.layers.l2 import ARP, Ether

from test import reset, CLOCK_PS, GATES, ROOT
from chameleon import asm, host
import eth10_partner as partner
from test_eth10_chip import fcs_ok, frames, record
from test_eth10_rx_chip import NS

ANSWER, SEND = 1, 0           # engines; lanes 1 and 0
CHIP_MAC, CHIP_IP = '02:00:00:43:48:4d', '192.168.0.2'
PC_MAC, PC_IP = '02:00:00:00:00:01', '192.168.0.1'


def load(name, base):
    return asm.assemble_file(os.path.join(ROOT, 'programs', 'ping', name), base)[0]


class Line:
    def __init__(self, spi):
        self.spi, self.out, self.ppm = spi, [], 80

    async def send(self, frame, fcs=None):
        """One frame to the chip, padded, with its FCS."""
        data = partner.with_fcs(bytes(frame))
        if fcs is not None:
            data = data[:-4] + fcs
        now = 0.0
        for at, level in partner.frame_edges(data, ppm=self.ppm):
            await Timer(round((at - now) * NS * 1000), 'ps')
            now = at
            self.spi._pin(0, level)

    def answers(self):
        got = frames(self.out)
        assert all(fcs_ok(d) for _, _, d in got)
        self.out.clear()
        return [d[:-4] for _, _, d in got]


async def start(dut):
    spi = await reset(dut)
    answer = load('ping_answer.cham', 0)
    send = load('ping_send.cham', len(answer.words))
    assert send.base + len(send.words) <= 0x27F
    await spi.write(0, answer.words + send.words)
    for reg, value in host.eth10_rx_lane_regs():
        await spi.write(host.lane_addr(1, reg), [value])
    for reg, value in host.eth10_tx_lane_regs():
        await spi.write(host.lane_addr(0, reg), [value])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane1_p=host.in_pin_ui(0))])
    await spi.write(host.xbar_in_addr(ANSWER), [host.input_selects([host.in_pin_ui(0)])])
    await spi.write(host.xbar_out_addr(0), [host.route(host.src_lane(0))])
    await spi.write(host.xbar_out_addr(1), [host.route(host.src_lane(0, n=True))])
    for e, prog in ((ANSWER, answer), (SEND, send)):
        await spi.write(host.engine_addr(e, host.CFG0), host.cfg_words(prog.config(), 0x100))
        await spi.write(host.engine_addr(e, host.CONTROL), [host.CTRL_START])
    line = Line(spi)
    record(dut, line.out)
    await ClockCycles(dut.clk, 200)
    return spi, answer, line


def request(size, **ip):
    data = bytes((7 * i + 1) & 255 for i in range(size))
    return Ether(bytes(Ether(src=PC_MAC, dst=CHIP_MAC) /
                       IP(**{'src': PC_IP, 'dst': CHIP_IP, 'flags': 'DF', **ip}) /
                       ICMP(id=0x1234, seq=size) / data))


def check_echo(req, got):
    size = 42 + len(req[ICMP].payload)
    assert len(got) == max(60, size) and not any(got[size:])
    got = got[:size]                 # without the padding
    rep = Ether(got)
    assert (rep.dst, rep.src, rep.type) == (PC_MAC, CHIP_MAC, 0x0800)
    assert (rep[IP].src, rep[IP].dst) == (CHIP_IP, PC_IP)
    icmp = rep[ICMP]
    assert (icmp.type, icmp.code, icmp.id, icmp.seq) == (0, 0, 0x1234, req[ICMP].seq)
    assert bytes(icmp.payload) == bytes(req[ICMP].payload)
    # scapy fills in a checksum that is missing: it must find the same ones.
    again = rep.copy()
    del again[IP].chksum, again[ICMP].chksum
    assert bytes(again) == got, 'checksum'


@cocotb.test()
async def chip_ping_arp_and_echo(dut, ppm=80):
    """ARP first, as a PC does, then pings of every remainder modulo 4."""
    _, _, line = await start(dut)
    line.ppm = ppm
    await line.send(Ether(src=PC_MAC, dst='ff:ff:ff:ff:ff:ff') /
                    ARP(op=1, hwsrc=PC_MAC, psrc=PC_IP, pdst=CHIP_IP))
    await Timer(80, 'us')
    got = line.answers()
    assert len(got) == 1 and len(got[0]) == 60
    arp = Ether(got[0])
    assert (arp.dst, arp.src, arp.type) == (PC_MAC, CHIP_MAC, 0x0806)
    arp = arp[ARP]
    assert (arp.hwtype, arp.ptype, arp.hwlen, arp.plen, arp.op) == (1, 0x0800, 6, 4, 2)
    assert (arp.hwsrc, arp.psrc) == (CHIP_MAC, CHIP_IP)
    assert (arp.hwdst, arp.pdst) == (PC_MAC, PC_IP)
    for size in (0, 18, 19, 20, 21, 56):
        req = request(size)
        await line.send(req)
        await Timer(100, 'us')
        got = line.answers()
        assert len(got) == 1, f'{len(got)} answers to {size} bytes'
        check_echo(req, got[0])


@cocotb.test(skip=GATES)
async def chip_ping_largest(dut):
    """1472 bytes of data, a full 1518-byte frame. The checksum of the
    second request is close to the wrap of the ones' complement sum."""
    _, _, line = await start(dut)
    for n in range(2):
        req = request(1472)
        if n:
            for word in range(0x10000):     # choose data for the checksum
                raw = bytearray(bytes(req))
                raw[42:44] = word.to_bytes(2, 'big')
                req = Ether(bytes(raw))
                del req[ICMP].chksum
                req = Ether(bytes(req))
                if req[ICMP].chksum >= 0xF800:
                    break
            assert req[ICMP].chksum >= 0xF800
        await line.send(req)
        await Timer(1300, 'us')
        got = line.answers()
        assert len(got) == 1
        check_echo(req, got[0])


@cocotb.test()
async def chip_ping_negative(dut):
    """Nothing but a good request to our address gets an answer, and the
    chip answers the next good one."""
    spi, prog, line = await start(dut)
    good = request(4)
    arp = Ether(src=PC_MAC, dst='ff:ff:ff:ff:ff:ff')
    silent = [request(4, dst='192.168.0.3'), request(4, dst='192.169.0.2'),
              request(4, flags=1), request(4, frag=185), request(4, proto=17),
              Ether(bytes(good).replace(b'\x45\x00', b'\x46\x00', 1)),
              Ether(src=PC_MAC, dst=CHIP_MAC) / IP(src=PC_IP, dst=CHIP_IP) / ICMP(type=0),
              Ether(src=PC_MAC, dst=CHIP_MAC, type=0x86DD) / (b'\x60' + bytes(50)),
              arp / ARP(op=1, hwsrc=PC_MAC, psrc=PC_IP, pdst='192.168.0.9'),
              arp / ARP(op=2, hwsrc=PC_MAC, psrc=PC_IP, pdst=CHIP_IP)]
    for f in silent:
        await line.send(f)
        await Timer(15, 'us')
    await line.send(good, fcs=bytes(4))
    await Timer(100, 'us')
    assert line.answers() == []
    await line.send(good)
    await Timer(100, 'us')
    got = line.answers()
    assert len(got) == 1
    check_echo(good, got[0])
    counters = [(await spi.read(prog.labels[n]))[0] for n in ('answers', 'bad_fcs', 'dropped')]
    assert counters == [1, 1, 0], counters


async def burst(dut, sizes, other=()):
    """Requests 9.6 us apart, the shortest gap: each one arrives in the
    buffer while the answer before it is still being sent from there.
    After the requests in `other` comes one for another address. Returns the
    answers in order as indexes into `sizes`, and the dropped count."""
    spi, prog, line = await start(dut)
    reqs = [request(n) for n in sizes]
    for n, req in enumerate(reqs):
        for f in [req] + ([request(90, dst='192.168.0.3')] if n in other else []):
            await line.send(f)
            await Timer(9600, 'ns')
    await Timer(400, 'us')
    ends = [(a, b) for a, b, _ in frames(line.out)]
    gaps = [(b[0] - a[1]) * CLOCK_PS / 1000 for a, b in zip(ends, ends[1:])]
    assert min(gaps) >= 9600, f'gap of {min(gaps):.0f} ns between answers'
    order = []
    for got in line.answers():
        n = sizes.index(int.from_bytes(got[40:42], 'big'))     # seq is the size
        check_echo(reqs[n], got)
        order.append(n)
    assert order == sorted(set(order)), order
    answers, dropped = [(await spi.read(prog.labels[k]))[0] for k in ('answers', 'dropped')]
    assert answers == len(order)
    dut._log.info(f'answered {order} of {len(sizes)}, {dropped} dropped, '
                  f'gaps {min(gaps):.0f} to {max(gaps):.0f} ns')
    return order, dropped


@cocotb.test(skip=GATES)
async def chip_ping_back_to_back(dut):
    """A line full of requests of about one size: none is lost."""
    order, dropped = await burst(dut, [64, 65, 66, 67, 68, 69, 70, 71, 72, 73])
    assert (len(order), dropped) == (10, 0)


@cocotb.test(skip=GATES)
async def chip_ping_mixed_burst(dut):
    """Short requests behind a long one arrive faster than answers can
    leave. Some are lost, but each answer is whole and each loss counted."""
    sizes = [400, 5, 0, 301, 18, 333, 64, 56, 57]
    order, dropped = await burst(dut, sizes, other=(3, 7))
    assert order[0] == 0 and len(order) >= 6
    assert 0 <= len(order) + dropped - len(sizes) <= 2     # the other two may count


@cocotb.test(skip=GATES)
async def chip_ping_closest_follower(dut):
    """The smallest lead of the reader over the writer. A long answer is
    leaving and a short one waits. A third request comes at the moment the
    sender takes the short one. A little too early, it must be dropped. As
    soon as it is accepted, it is written close behind the reader, and both
    answers must still be whole."""
    spi, prog, line = await start(dut)
    dropped = 0
    outcome = []
    for gap in (87_400, 87_500, 87_700):
        reqs = [request(120), request(3), request(200)]
        for req, wait in zip(reqs, (9600, gap, 420_000)):
            await line.send(req)
            await Timer(wait, 'ns')
        got = line.answers()
        now = (await spi.read(prog.labels['dropped']))[0]
        taken = now == dropped
        dropped = now
        assert len(got) == 2 + taken, (gap, len(got))
        for req, rep in zip(reqs, got):
            check_echo(req, rep)
        outcome.append(taken)
        dut._log.info(f'gap {gap} ns: {"answered" if taken else "dropped"}')
    assert outcome == [False, True, True]
