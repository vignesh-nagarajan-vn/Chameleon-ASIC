"""PJON packets through the chip pins (public draw #62), on the PJDL link of
the first round: one engine sends, the other receives and answers. The bus and
the frame helpers are those of test_pjdl_chip.py. Time runs 5 times faster."""

import zlib

import cocotb

from test_pjdl_chip import SEND, RECV, ACK, CLOCK_HZ, start, push, pop, sender_words
from chameleon import host
from draw_bench import rng, stack, named, refused

SIGROK_ID = 'pjon'
# start() of test_pjdl_chip loads these.
PROGRAMS = 'pjdl/pjdl_send.cham', 'pjdl/pjdl_receive.cham'
SHARED, TX_INFO, ACKNOWLEDGE, PORT, CRC32, PACKET_ID = 1, 2, 4, 16, 32, 128
FLAGS = ((PACKET_ID, 'pkt_id'), (64, 'len16'), (CRC32, 'crc32'), (PORT, 'svc_id'),
         (8, 'ack_mode'), (ACKNOWLEDGE, 'ack'), (TX_INFO, 'tx_info'), (SHARED, 'bus_id'))


def crc8(data):
    """PJON's CRC8, polynomial 0x97 as written there, lowest bit first."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = crc >> 1 ^ (0x97 if crc & 1 else 0)
    return crc


def packet(to, sender, payload, flags, port=0, ident=0):
    """The bytes and the decoder's lines for them."""
    body = []
    lines = [('rx_info', 'RX_ID %d' % to),
             ('hdr_cfg', 'CFG ' + ' '.join(name if flags & bit else '-' for bit, name in FLAGS))]
    if flags & TX_INFO:
        body.append(sender)
        lines.append(('anon', 'TX_ID %d' % sender))
    if flags & PORT:
        body += [port >> 8, port & 255]
        lines.append(('anon', 'PORT %d' % port))
    if flags & PACKET_ID:
        body += [ident >> 8, ident & 255]
        lines.append(('anon', 'PKT %04x' % ident))
    size = 4 + len(body) + len(payload) + (4 if flags & CRC32 else 1)
    head = [to, flags, size]
    head.append(crc8(head))
    data = head + body + payload
    end = list(zlib.crc32(bytes(data)).to_bytes(4, 'big')) if flags & CRC32 else [crc8(data)]
    text = ' '.join('%02x' % v for v in payload)
    lines[2:2] = [('pkt_len', 'LENGTH %d (PAYLOAD %d)' % (size, len(payload))),
                  ('meta_crc', 'META_CRC %02x' % head[3])]
    lines += [('payload', 'PAYLOAD ' + text),
              ('end_crc', 'END_CRC ' + ''.join('%02x' % v for v in end)),
              ('syn_rsp', 'ACK 06')]
    return data + end, lines


async def exchange(spi, words, count):
    """One host for both engines: feeds the sender, takes `count` words from
    the receiver and gives it the answer after the first one."""
    todo, got = list(words), []
    while len(got) < count:
        if todo:
            level = (await spi.read(host.engine_addr(SEND, host.FIFO_STATUS)))[0] & 3
            if level < 2:
                await push(spi, SEND, [todo.pop(0)])
        level = (await spi.read(host.engine_addr(RECV, host.FIFO_STATUS)))[0] >> 2 & 3
        if level:
            got += await spi.read(host.engine_addr(RECV, host.RX_FIFO), level)
            if len(got) == level:
                await push(spi, RECV, [ACK])
    return got


def check(samples, bus, want):
    got = named(SIGROK_ID, stack([('pjdl', {'mode': bus.mode}), (SIGROK_ID, {})], samples,
                                 CLOCK_HZ / 60e6 * 1e6 * bus.us, {'data': 0}))
    got = [g for g in got if g[0] != 'relation']
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_pjon_and_negative(dut):
    r = rng('pjon')
    spi, bus = await start(dut, fast=5)
    want = []
    for flags, size in ((TX_INFO | ACKNOWLEDGE, r.randrange(2, 7)),
                        (TX_INFO | ACKNOWLEDGE | PORT | CRC32 | PACKET_ID, r.randrange(5, 10))):
        data, lines = packet(r.randrange(1, 255), r.randrange(1, 255),
                             [r.randrange(256) for _ in range(size)], flags,
                             r.randrange(1 << 16), r.randrange(1 << 16))
        want += lines
        got = await exchange(spi, sender_words(bus, data, polls=60), len(data) + 1)
        assert got.pop() == 0x201                   # the sender waits for the answer
        assert await pop(spi, SEND, 400) == ACK
        assert got == data, (got, data)
        begin = len(bus.samples)
        await bus.wait_us(200)
    samples = bus.samples + [0] * int(1200 * bus.us)
    check(samples, bus, want)
    dut._log.info(refused(check, samples, bus, want[:-1] + [('syn_rsp', 'ACK 15')]))
    # One bit of the last packet's CRC is wrong on the wire. The last byte before
    # the keep-busy pulses of the sender: find a long high run well before the end.
    first = begin - round(len(data) * bus.us * 40)
    bit = next(k for k in range(first, begin) if bus.samples[k] and not bus.samples[k - 1])
    broken = list(samples)
    for k in range(bit, bit + round(bus.bit * bus.us)):
        broken[k] ^= 1
    dut._log.info(refused(check, broken, bus, want))
