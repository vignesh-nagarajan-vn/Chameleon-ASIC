"""USB low-speed control and interrupt transfers through the chip pins (public
draw #35). The chip is the host with usb_ls_packets; the bench is a device."""

import cocotb

from test import reset
from chameleon import host
from draw_bench import DrawBench, bidir, pull_up, rng, stack, named, refused
import indep_usb
from test_usb_chip import BIT_CLOCKS, token_word, data_words, handshake_word

SIGROK_ID = 'usb_request'
RATE = 60e6
DP, DM = LINES = bidir(0), bidir(1)
OUT, IN, SETUP, DATA0, DATA1, ACK = 0xE1, 0x69, 0x2D, 0xC3, 0x4B, 0xD2
ADDRESS = 5
J, SE0 = 2, 0                                  # DP in bit 0, DM in bit 1


class Device:
    """The bench's USB device. `script` lists what it answers to each packet
    that ends on the bus: None, or (pid, payload)."""

    def __init__(self, b, script):
        self.b, self.script, self.seen, self.gaps = b, list(script), [], []

    def line(self):
        return self.b.pin(DP) | self.b.pin(DM) << 1

    async def packet(self):
        """Take one packet: a sample in the middle of each bit from the first
        K on, and the parser of indep_usb."""
        while self.line() == J:
            await self.b.changed.wait()
        start, states = self.b.us(), []
        while states[-3:] != ['0', '0', 'J']:
            await self.b.wait(max(0.01, start + (len(states) + 0.5) / 1.5 - self.b.us()))
            states.append({0: '0', 1: 'K', 2: 'J'}[self.line()])
        return indep_usb.parse(states)

    async def run(self):
        while True:
            pid, body = await self.packet()
            self.seen.append((pid, body))
            answer = self.script.pop(0) if self.script else None
            if answer is None:
                continue
            await self.b.wait(4 / 1.5)
            kind, payload = answer
            line = indep_usb.pid_bits(kind) if payload is None else indep_usb.data(kind, payload)
            for s in indep_usb.states(line):
                self.b.drive(DP, int(s == 'K'))
                self.b.drive(DM, int(s == 'J'))
                await self.b.wait(1 / 1.5)
            self.b.drive(DP, None)
            self.b.drive(DM, None)
            end = self.b.us()
            while self.line() == J:            # until the next packet on the bus
                await self.b.changed.wait()
            self.gaps.append((self.b.us() - end) * 1.5)


async def open_host(b):
    """usb_ls_packets on engine 1 and lane 0, usb_host_rx on engine 2 and lane
    1, usb_ack on engine 3."""
    spi = b.spi
    pull_up(b, DM)                             # J on a free bus
    await b.load(1, 'usb_ls/usb_ls_packets.cham', 1 / 15, autopull=True)
    await b.load(2, 'usb_request/usb_host_rx.cham', 1 / 15, base=0x40, in_right=False,
                 autopush=True)
    await b.load(3, 'usb_request/usb_ack.cham', 1 / 15, base=0x80)
    writes = [(0, host.L_DIV, BIT_CLOCKS * 256), (0, host.L_CTRL, host.lane_ctrl(16, stuff_n=6))]
    writes += [(0, *w) for w in host.lane_crc_preset('a', 16, 0x8005, 0xFFFF, 0xFFFF)]
    writes += [(0, *w) for w in host.lane_crc_preset('b', 5, 0x05, 0x1F, 0x1F)]
    writes += [(1, host.L_DIV, BIT_CLOCKS * 256), (1, host.L_SYNC, host.lane_sync(0x01, 8)),
               (1, host.L_CRC_POLY, 0x8005_0000), (1, host.L_CRC_INIT, 0xFFFF_0000),
               (1, host.L_CRC_RESIDUE, 0x800D_0000), (1, host.L_CTRL, 0x610)]
    for lane, offset, word in writes:
        await spi.write(host.lane_addr(lane, offset), [word])
    await spi.write(host.X_LANE_IN, [host.lane_input_selects(
        lane1_p=host.in_pin_uio(1), lane1_n=host.in_pin_uio(0))])
    for pad, n in ((0, True), (1, False)):
        source = host.src_lane(0, n=n)
        await spi.write(host.xbar_bidir_addr(pad), [host.route(source, source)])
    await b.start(1, 2, 3)


def check(samples, want):
    """want: (kind of transfer, setup bytes or None, data bytes)."""
    ann = stack([('usb_signalling', {'signalling': 'low-speed'}), ('usb_packet', {}),
                 (SIGROK_ID, {})], samples, RATE, {'dp': 0, 'dm': 1})
    got = [t for _, t in named(SIGROK_ID, ann)]
    lines = []
    for kind, setup, data in want:
        text = ''.join(' %02X' % v for v in data)
        lines.append(kind + ': [' + (''.join(' %02X' % v for v in setup) + ' ]['
                                     if setup else '') + text + ' ] : ACK')
    assert got == lines, (got, lines)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_usb_request_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('usb_request')
    await open_host(b)
    led, report = [r.randrange(256)], [r.randrange(256) for _ in range(8)]
    configure = [0x00, 0x09, 1, 0, 0, 0, 0, 0]
    set_report = [0x21, 0x09, 0, 2, 0, 0, 1, 0]
    ack = (indep_usb.ACK, None)
    device = Device(b, [
        None, ack, (indep_usb.DATA1, b''), None,             # SETUP, DATA0; IN; ACK
        None, ack, None, ack, (indep_usb.DATA1, b''), None,
        (indep_usb.DATA0, bytes(report)), None])
    cocotb.start_soon(device.run())
    fifo = host.engine_addr(1, host.TX_FIFO)

    async def idle():
        while (await b.spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] & 3:
            pass

    async def send(token, words):
        """A token and its data packet, queued back to back."""
        words = [token] + words
        await b.spi.write(fifo, words[:3])
        for word in words[3:]:
            while (await b.spi.read(host.engine_addr(1, host.FIFO_STATUS)))[0] & 3 > 1:
                pass
            await b.spi.write(fifo, [word])
        await idle()

    async def reply(count, handshake=False):
        """The payload of the device's packet, or None for a handshake."""
        data = []
        while True:
            word = (await b.get(2, 1))[0]
            if len(data) * 4 >= count:
                break
            data.append(word)
        size = word & 0xFF
        assert size == count and (handshake or word >> 15 & 1), hex(word)
        return b''.join((w << 8 * max(0, 4 * k + 4 - count)).to_bytes(8, 'big')[-4:]
                        for k, w in enumerate(data))[:count]

    async def ask(endpoint, count):
        """An IN transaction. The ACK is ready before the token goes out."""
        await b.put(3, [0x80 | ACK << 8])
        await b.spi.write(fifo, [token_word(IN, ADDRESS, endpoint)])
        got = await reply(count + 3)
        await b.wait(30)
        return list(got[1:count + 1])
    await send(token_word(SETUP, ADDRESS, 0), data_words(DATA0, configure))
    assert (await reply(1, True))[0] == ACK
    assert await ask(0, 0) == []
    await send(token_word(SETUP, ADDRESS, 0), data_words(DATA0, set_report))
    assert (await reply(1, True))[0] == ACK
    await send(token_word(OUT, ADDRESS, 0), data_words(DATA1, led))
    assert (await reply(1, True))[0] == ACK
    assert await ask(0, 0) == []
    assert await ask(1, 8) == report
    assert [p for p, _ in device.seen] == [
        indep_usb.SETUP, indep_usb.DATA0, indep_usb.IN, indep_usb.ACK,
        indep_usb.SETUP, indep_usb.DATA0, indep_usb.OUT, indep_usb.DATA1, indep_usb.IN,
        indep_usb.ACK, indep_usb.IN, indep_usb.ACK]
    # USB 2.0, 7.1.18: the answer comes 2 to 7.5 bit times after the packet.
    assert all(2 <= device.gaps[k] <= 7.5 for k in (1, 4, 5)), device.gaps
    want = [('SETUP out', configure, []), ('SETUP out', set_report, led), ('BULK in', None, report)]
    samples = b.samples(LINES, RATE)
    check(samples, want)
    dut._log.info(refused(check, samples, want[:-1] + [('BULK in', None, report[::-1])]))
