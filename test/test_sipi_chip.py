"""SIPI (Zipwire) over LFAST through the chip pins (public draw #24): the
chip writes and reads registers of a bench node, and answers one itself."""

import cocotb

from test import reset
from draw_bench import DrawBench, rng, stack, named, refused
from draw_lfast import LfastLink, LINE_TX, LINE_RX, RATE, frame, lfast_sender

SIGROK_ID = 'sipi'
CODES = {'Read 4 byte': 0b00010, 'Write 4 byte with ACK': 0b00110, 'ACK': 0b01000,
         'Read Answer with ACK': 0b01010, 'Read 4-byte JTAG ID': 0b10010,
         'Trigger with ACK': 0b01100}


def crc(data):
    """CRC-16 CCITT, start 0xFFFF, highest bit first."""
    reg = 0xFFFF
    for v in data:
        reg ^= v << 8
        for _ in range(8):
            reg = (reg << 1 ^ (0x1021 if reg & 0x8000 else 0)) & 0xFFFF
    return reg


def message(tag, name, channel, address=None, data=None):
    """Header, address, data and CRC. The LFAST channel is A to D for 0 to 3."""
    head = tag << 13 | CODES[name] << 8 | channel << 1
    body = list(head.to_bytes(2, 'big'))
    for v in (address, data):
        if v is not None:
            body += list(v.to_bytes(4, 'big'))
    return 4 + channel, body + list(crc(body).to_bytes(2, 'big'))


def check(samples, messages):
    ann = stack([('lfast', {}), (SIGROK_ID, {})], samples, RATE, {'data': 0})
    want = []
    for tag, name, channel, *rest in messages:
        want += [('header_tag', '%02X' % tag), ('header_cmd', name), ('header_ch', str(channel))]
        for kind, v in zip(('address', 'data'), rest):
            want += [(kind, '%02X' % c) for c in v.to_bytes(4, 'big')]
        want.append(('crc', 'CRC OK'))
    got = named(SIGROK_ID, ann)
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_sipi_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('sipi')
    b.drive(LINE_RX, 0)
    link = await LfastLink(b).open()
    address, data = r.randrange(1 << 30) << 2, r.randrange(1 << 32)
    # A read answer has header, data and CRC, no address: 64 bits (Infineon AURIX
    # TC3xx user's manual, part 2, figure 358).
    exchange = [((1, 'Write 4 byte with ACK', 0, address, data), (1, 'ACK', 0)),
                ((3, 'Trigger with ACK', 2), (3, 'ACK', 2)),
                ((2, 'Read 4 byte', 1, address), (2, 'Read Answer with ACK', 1, None, data)),
                ((4, 'Read 4-byte JTAG ID', 3), (4, 'Read Answer with ACK', 3, None, 0x101DA083))]
    # The two requests at the start go out back to back.
    out = [message(*q) for q, _ in exchange]
    for part in (out[:2], out[2:3], out[3:]):
        await link.send([frame(*m) for m in part])
    heard = None
    for _, answer in exchange:
        if answer[1] != 'ACK':
            # The decoder expects an address in a read answer and stops with an
            # IndexError without it. So it sees the acknowledges only.
            heard = heard or b.samples((LINE_RX,), RATE)
        channel, body = message(*answer)
        assert len(body) == (4 if answer[1] == 'ACK' else 8)
        await lfast_sender(b, LINE_RX, frame(channel, body))
        header, payload, _ = await link.receive()
        assert header >> 1 & 15 == channel and payload == body and crc(payload[:-2]) == \
            payload[-2] << 8 | payload[-1], (payload, body)
    await b.wait(3)
    check(b.samples((LINE_TX,), RATE), [q for q, _ in exchange])
    check(heard, [a for _, a in exchange if a[1] == 'ACK'])
    wrong = [exchange[0][0][:4] + (data ^ 1,)] + [q for q, _ in exchange[1:]]
    dut._log.info(refused(check, b.samples((LINE_TX,), RATE), wrong))
    at = b.edges(LINE_TX)[1][0] + 0.2 * (16 + 8 + 16 + 5)
    dut._log.info(refused(check, b.samples((LINE_TX,), RATE, flip=[(LINE_TX, at, at + 0.2)]),
                          [q for q, _ in exchange]))
