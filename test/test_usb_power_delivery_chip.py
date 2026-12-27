"""USB Power Delivery on one CC line through the Tiny Tapeout pins (sealed
list #34). The chip's port program plays the sink and then the source against
a separate port partner in Python. Most traffic runs at four times
300 kbit/s; one message runs at the real rate."""

import os
import random
import zlib

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from test import reset, ROOT, oracle, CLOCK_HZ
from chameleon import asm, host

SIGROK_ID = 'usb_power_delivery'
PROGRAM = os.path.join(ROOT, 'programs', 'usb_power_delivery', 'usb_pd.cham')
NOMINAL = 100                  # clocks in half a bit at 300 kbit/s
FAST = 25                      # and at four times that
MESSAGES = 0x380               # host's transmit buffers

# 4b5b: data symbols 0 to F, then the K codes. Bit 0 goes first.
SYMBOLS = [0b11110, 0b01001, 0b10100, 0b10101, 0b01010, 0b01011, 0b01110, 0b01111,
           0b10010, 0b10011, 0b10110, 0b10111, 0b11010, 0b11011, 0b11100, 0b11101]
S1, S2, S3, R1, R2, EOP = 0b11000, 0b10001, 0b00110, 0b00111, 0b11001, 0b01101
CODES = {S1: 17, S2: 18, S3: 19, R1: 20, R2: 21}     # the program's numbers
SOP, SOP1, HARD_RESET = (S1, S1, S1, S2), (S1, S1, S3, S3), (R1, R1, R1, R2)
GOODCRC, ACCEPT, SOURCE_CAP, REQUEST = 1, 3, 1, 2


def set_word(ordered, addr=0):
    return addr | sum(CODES[k] << (12 + 5 * i) for i, k in enumerate(ordered))


def header(kind, msg_id, count=0, source=0, dfp=0):
    """Message header, revision 2.0 (specification revision field 01)."""
    return kind | dfp << 5 | 1 << 6 | source << 8 | msg_id << 9 | count << 12


def packet_symbols(ordered, head=None, objects=(), flip_crc=0):
    out = list(ordered)
    if head is None:
        return out
    body = head.to_bytes(2, 'little') + b''.join(o.to_bytes(4, 'little') for o in objects)
    body += (zlib.crc32(body) ^ flip_crc).to_bytes(4, 'little')
    for byte in body:
        out += [SYMBOLS[byte & 15], SYMBOLS[byte >> 4]]
    return out + [EOP]


def packet_bits(symbols):
    return [0, 1] * 32 + [s >> k & 1 for s in symbols for k in range(5)]


def parse(line, half):
    """Every packet on a recorded line, by the rules of the standard. Checks
    each edge against the half-bit grid. Returns dicts."""
    edges = [k for k in range(1, len(line)) if line[k] != line[k - 1]]
    bursts = []
    for k in edges:
        if not bursts or k - bursts[-1][-1] > 4 * half:
            bursts.append([])
        bursts[-1].append(k)
    out = []
    for burst in bursts:
        bits, k = [], 0
        while k + 1 < len(burst):
            wide = round((burst[k + 1] - burst[k]) / half)
            assert abs(burst[k + 1] - burst[k] - wide * half) <= 0.1 * half, 'edge off the grid'
            if wide == 2:
                bits.append(0)
                k += 1
            elif k + 2 < len(burst) and wide == 1 and burst[k + 2] - burst[k + 1] < 1.5 * half:
                bits.append(1)
                k += 2
            else:
                break                            # the fall that ends the packet
        assert bits[:64] == [0, 1] * 32, 'preamble'
        if len(bits) % 5 == 0:                   # high for one bit after the frame
            assert bits.pop() == 0
            k -= 1
        rest = bits[64:]
        symbols = [sum(b << i for i, b in enumerate(rest[n:n + 5]))
                   for n in range(0, len(rest) - 4, 5)]
        info = {'start': burst[0], 'end': burst[k], 'last': burst[-1],
                'set': tuple(symbols[:4]), 'extra': len(rest) % 5}
        if len(symbols) > 4:
            assert symbols[-1] == EOP
            nibbles = [SYMBOLS.index(s) for s in symbols[4:-1]]
            body = bytes(a | b << 4 for a, b in zip(nibbles[::2], nibbles[1::2]))
            info['crc'] = zlib.crc32(body[:-4]) == int.from_bytes(body[-4:], 'little')
            info['header'] = int.from_bytes(body[:2], 'little')
            info['objects'] = [int.from_bytes(body[n:n + 4], 'little')
                               for n in range(2, len(body) - 4, 4)]
        out.append(info)
    return out


def sigrok(line, speed):
    """Packet type, header, data, checksum and warning texts."""
    cls = oracle.get_decoder(SIGROK_ID)
    rate = CLOCK_HZ / speed
    padded = list(line) + [line[-1]] * round(2.2e-3 * rate)   # it flushes after 1 ms
    out = oracle.decode(SIGROK_ID, padded, rate, {'cc1': 0, 'cc2': 1}, annotations=True)
    keep = ('sop', 'header', 'data', 'crc', 'eop', 'warning')
    return [(cls.annotations[a][0], t[0]) for _, _, (a, t) in out
            if cls.annotations[a][0] in keep]


def expected(head, objects=(), name='SOP'):
    body = head.to_bytes(2, 'little') + b''.join(o.to_bytes(4, 'little') for o in objects)
    return ([('sop', name), ('header', 'H:%04x' % head)]
            + [('data', '[%d]%08x' % (i, o)) for i, o in enumerate(objects)]
            + [('crc', 'CRC:%08x' % zlib.crc32(body)), ('eop', 'EOP')])


class Port:
    """The chip, the CC line and the port partner."""

    def __init__(self, dut):
        self.dut = dut
        self.partner = None                      # level it drives, or None
        self.clear()

    def clear(self):
        self.line, self.chip_oe = [], []

    async def start(self, half=FAST):
        self.spi = spi = await reset(self.dut)
        prog = asm.assemble_file(PROGRAM)[0]
        assert prog.base + len(prog.words) <= MESSAGES
        self.labels = prog.labels
        await spi.write(prog.base, prog.words)
        await spi.write(host.engine_addr(0, host.CFG0), host.cfg_words(prog.config(), 0x100))
        await self.set_rate(half)
        await spi.write(host.lane_addr(0, host.L_CTRL), [host.lane_ctrl(idle_bits=2)])
        await spi.write(host.lane_addr(0, host.L_SYNC), [host.lane_sync(0x4444, 16)])
        await spi.write(host.lane_addr(1, host.L_DIV), [0x400])
        crc = host.lane_crc_preset('a', 32, 0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF)
        for reg, value in crc + [(host.L_CTRL, host.lane_ctrl(32)),
                                 (host.L_SYNC, host.lane_sync(0, 1))]:
            await spi.write(host.lane_addr(1, reg), [value])
        await spi.write(host.X_LANE_IN, [host.lane_input_selects(lane0_p=host.in_pin_uio(0))])
        await spi.write(host.xbar_bidir_addr(0),
                        [host.route(host.src_lane(0), oe_src=host.src_lane(0))])
        self.recorder = cocotb.start_soon(self._wire())
        await spi.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])

    async def set_rate(self, half):
        self.half = half
        await self.spi.write(host.lane_addr(0, host.L_DIV), [half << 8])
        await self.spi.write(self.labels['gap'], [340 * half // NOMINAL])

    async def _wire(self):
        while True:
            await FallingEdge(self.dut.clk)
            oe = int(self.dut.uio_oe.value[0])
            level = int(self.dut.uio_out.value[0]) if oe else self.partner or 0
            assert not (oe and self.partner is not None), 'both ports drive CC'
            self.dut.uio_in.value = level
            self.line.append(level)
            self.chip_oe.append(oe)

    async def send(self, symbols, scale=1.0, stop=None):
        """Partner: one packet, then the closing edge and a low level."""
        bits = packet_bits(symbols)[:stop]
        level, at, done = 0, 0.0, 0
        halves = []
        for bit in bits:
            level ^= 1
            halves.append(level)
            level ^= bit
            halves.append(level)
        halves += [level ^ 1] * 2                # the edge that ends the last bit
        halves += [0, 0]
        for value in halves:
            self.partner = value
            at += self.half * scale
            await ClockCycles(self.dut.clk, round(at) - done)
            done = round(at)
        self.partner = None

    async def queue(self, slot, ordered, head, objects=()):
        """Host: put a message in memory and give it to the chip."""
        addr = MESSAGES + 8 * slot
        await self.spi.write(addr, [head] + list(objects))
        await self.spi.write(host.engine_addr(0, host.TX_FIFO), [set_word(ordered, addr)])

    async def receive(self):
        """Host: (status, ordered set word, header, objects)."""
        for _ in range(60):
            status = await self.spi.read(host.engine_addr(0, host.FIFO_STATUS))
            if status[0] >> 2 & 3:
                break
        else:
            raise AssertionError('no message')
        word = (await self.spi.read(host.engine_addr(0, host.RX_FIFO)))[0]
        status, addr = word >> 10 & 3, word & 0x3FF
        if status:
            return status, word >> 12, None, []
        head = (await self.spi.read(addr))[0]
        count = head >> 12 & 7
        objects = await self.spi.read(addr + 1, count) if count else []
        return status, word >> 12, head, objects

    async def quiet(self, halves=24):
        """Wait until nothing has driven the line for a while."""
        while any(self.chip_oe[-halves * self.half:]) or self.partner is not None \
                or len(self.line) < halves * self.half:
            await ClockCycles(self.dut.clk, 2 * self.half)

    def check_line(self, count):
        """Parse the line; check gaps and how the chip ends its packets."""
        packets = parse(self.line, self.half)
        assert len(packets) == count, packets
        us = self.half * 2 * 300e3 / 1e6         # clocks per us, scaled
        for a, b in zip(packets, packets[1:]):
            assert b['start'] - a['end'] >= 25 * us, 'tInterFrameGap'
        for p in packets:
            if self.chip_oe[p['start'] + 2]:
                p['chip'] = True
                assert p['extra'] == 0
                release = self.chip_oe.index(0, p['start'] + 2)
                assert not any(self.line[p['last']:release]), 'ends low'
                assert p['last'] - p['end'] in (0, 2 * self.half), 'high for one bit'
                assert release - p['last'] >= 1 * us, 'tHoldLowBMC'
                assert release - p['end'] <= 23 * us, 'tEndDriveBMC'
        return packets


@cocotb.test(skip=oracle is None)
async def chip_usb_pd_contract(dut):
    """Sink: the source offers, the chip answers GoodCRC, requests and gets
    Accept. Then the chip as source sends its own offer at 300 kbit/s."""
    port = Port(dut)
    await port.start()
    rng = random.Random(34)
    offer = [0x0801912C, 0x0002D0C8]             # fixed 5 V 3 A, 9 V 2 A
    caps = header(SOURCE_CAP, 3, 2, source=1, dfp=1)
    await port.send(packet_symbols(SOP, caps, offer))
    assert await port.receive() == (0, set_word(SOP) >> 12, caps, offer)
    await port.quiet()

    request = header(REQUEST, 0, 1)
    rdo = 2 << 28 | 200 << 10 | 200
    await port.queue(0, SOP, request, [rdo])
    await ClockCycles(dut.clk, 40 * FAST)
    await port.quiet(17)
    answer = header(GOODCRC, 0, source=1, dfp=1)
    await port.send(packet_symbols(SOP, answer), scale=0.95)
    assert await port.receive() == (0, set_word(SOP) >> 12, answer, [])
    await port.quiet(17)
    accept = header(ACCEPT, 4, source=1, dfp=1)
    await port.send(packet_symbols(SOP, accept), scale=1.05)
    assert await port.receive() == (0, set_word(SOP) >> 12, accept, [])
    await port.quiet()

    # The partner's packets at 95% and 105% are off the nominal grid: judge
    # the chip's packets alone, and the whole line with sigrok.
    whole = list(port.line)
    texts = sigrok(whole, 4)
    good3, good4 = header(GOODCRC, 3), header(GOODCRC, 4)
    assert texts == (expected(caps, offer) + expected(good3) + expected(request, [rdo])
                     + expected(answer) + expected(accept) + expected(good4)), texts
    port.line = [v & e for v, e in zip(whole, port.chip_oe)]
    packets = port.check_line(3)
    assert [(p['set'], p['header'], p['objects'], p['crc']) for p in packets] == [
        (SOP, good3, [], True), (SOP, request, [rdo], True), (SOP, good4, [], True)]
    # GoodCRC follows within tTransmit (195 us) of the partner's last edge.
    us = FAST * 0.6
    for p in (packets[0], packets[2]):
        before = p['start'] - max(k for k in range(p['start']) if whole[k] != whole[k - 1])
        assert 25 * us <= before + 3 * FAST and before <= 195 * us, before / us

    # Source, at the real rate: capabilities, then a hard reset behind it.
    port.clear()
    await port.set_rate(NOMINAL)
    mine = [rng.getrandbits(28)]
    caps = header(SOURCE_CAP, 1, 1, source=1, dfp=1)
    await port.queue(1, SOP, caps, mine)
    await port.spi.write(host.engine_addr(0, host.TX_FIFO), [set_word(HARD_RESET)])
    await ClockCycles(dut.clk, (189 + 84 + 20) * 2 * NOMINAL)
    packets = port.check_line(2)
    assert packets[0]['header'] == caps and packets[0]['objects'] == mine
    assert packets[0]['crc'] and packets[1]['set'] == HARD_RESET
    assert sigrok(port.line, 1) == expected(caps, mine)


@cocotb.test(skip=oracle is None)
async def chip_usb_pd_negative(dut):
    """Damaged packets get no GoodCRC and are reported; the next good one is
    received. sigrok sees the same bad CRC, also in a damaged chip packet."""
    port = Port(dut)
    await port.start()
    rng = random.Random(43)
    head = header(SOURCE_CAP, 5, 1, source=1, dfp=1)
    objects = [rng.getrandbits(32)]
    good = packet_symbols(SOP, head, objects)
    broken = list(good)
    broken[9] = 0b00000                          # no such symbol
    cable = header(GOODCRC + 14, 2, 1)           # a vendor message to SOP'
    three = [S1, S3, S1, S2] + good[4:]          # 3 of 4 symbols are enough
    cases = [(packet_symbols(SOP, head, objects, flip_crc=1 << 21), None, 2, False),
             (broken, None, 2, False),
             (good, 130, 2, False),              # breaks off
             (packet_symbols(SOP1, cable, objects), None, 0, False),
             (list(HARD_RESET), None, 1, False),
             (three, None, 0, True)]
    for n, (symbols, stop, want, answered) in enumerate(cases):
        first = len(port.line)
        await port.send(symbols, stop=stop)
        status, ordered, got, data = await port.receive()
        assert status == want, (n, status)
        if want == 0:
            assert (got, data) == (cable if n == 3 else head, objects)
        assert ordered == set_word(symbols[:4]) >> 12
        await port.quiet(40)
        assert any(port.chip_oe[first:]) == answered, n
        if n == 0:
            texts = sigrok(port.line, 4)
            assert [t for t in texts if t[0] == 'warning'][0][1].startswith('Bad CRC')

    # The chip's last GoodCRC, with one 1 bit of the header turned into a 0.
    start = port.chip_oe.index(1)
    reply = [v & e for v, e in zip(port.line, port.chip_oe)][start - 40 * FAST:]
    answer = header(GOODCRC, 5)
    assert sigrok(reply, 4) == expected(answer)
    bits = packet_bits(packet_symbols(SOP, answer))
    k = next(k for k in range(84, len(bits)) if bits[k])
    begin = reply.index(1)
    middle = begin + (2 * k + 1) * FAST
    damaged = reply[:middle] + [1 - v for v in reply[middle:]]
    texts = sigrok(damaged, 4)
    assert texts != expected(answer)
    assert any(t[0] == 'warning' and t[1].startswith('Bad CRC') for t in texts), texts
