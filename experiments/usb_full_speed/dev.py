"""The full-speed keyboard usb_fs_dev.cham on a line with jitter, against the host of the low-speed demo. See README.md."""
import asyncio
import json
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

from bench import *
from usbsim import device, hostctl

LIMIT = dict(edge=4.5, pull=4.75, skew=14)
SWAP = {J: link.J, K: link.K, SE0: link.SE0, SE1: (1, 1)}       # link.py has low-speed names: its J is our J
REPORT = 0x308


def levels(line):
    """One level for each bit of an answer, which has to have edges at whole bits of 5 clocks."""
    out, k = [], 0
    while k < len(line):
        n = k
        while n < len(line) and line[n] == line[k]:
            n += 1
        assert (n - k) % 5 == 0, f'a level of {n - k} clocks in {line}'
        out += [int(line[k])] * ((n - k) // 5)
        k = n
    return out


class Bus(Chip):
    """send, receive and reset, as hostctl.Host needs them. Notes how long the chip takes to answer, in bits."""

    def __init__(self, seed=1, ldiv=0x4FF, **wire):
        super().__init__()
        self.rng = random.Random(seed)
        self.line = []                                              # one digit for each clock, both senders
        self.wire, self.delays, self.last_error, self.trace = Wire(self.rng, **wire), [], None, []
        first, *others = programs = assemble('usb_fs_dev.cham')
        for p in programs:
            assert p.base + len(p.words) <= 0x300
            self.write(p.base, p.words)
        common = [(host.L_CRC_POLY, 0x8005 << 16), (host.L_CTRL, host.lane_ctrl(16, stuff_n=6))]
        rx = common + [(host.L_DIV, ldiv), (host.L_SYNC, host.lane_sync(1, 4)), (host.L_CRC_INIT, crc_before(0xC3) << 16),
                       (host.L_CRC_RESIDUE, 0x800D << 16)] + host.lane_crc_preset('b', 16, 0x8005, crc_before(0x4B), 0, 0x800D)
        tx = common + [(host.L_DIV, 0x500), (host.L_CRC_INIT, 0xFFFF << 16), (host.L_CRC_XOROUT, 0xFFFF << 16)]
        for lane, regs in ((0, rx), (1, tx)):
            for reg, value in regs:
                self.write(host.lane_addr(lane, reg), [value])
        pins = [host.in_pin_uio(k) for k in range(4)]
        self.write(host.X_LANE_IN, [host.lane_input_selects(pins[0], pins[1])])
        self.write(host.xbar_in_addr(0), [host.input_selects(pins)])
        self.write(host.X_FILTER_UI, host.filter_words({pins[2]: 2, pins[3]: 2}))
        oe = host.src_lane(1)
        self.write(host.xbar_bidir_addr(0), [host.route(oe, oe_src=oe)])
        self.write(host.xbar_bidir_addr(1), [host.route(host.src_lane(1, n=True), oe_src=oe)])
        for engine, p in ((2, others[1]), (1, others[0]), (0, first)):
            cfg = dict(p.config(), entry=p.labels.get('start', p.base))
            self.write(host.engine_addr(engine, host.CFG0), host.cfg_words(cfg, 0x100, in_right=False))
            self.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
        self.idle(200)

    def idle(self, clocks):
        super().idle(clocks)
        self.line += [J] * clocks

    def play(self, line):
        super().play(line)
        self.line += line

    async def send(self, packet, bits=None):
        # The host leaves 2 bits after a packet of the device, and between two of its own, and sometimes more
        self.idle(self.rng.choice((10, 10, 11, 13, 20, 40)))
        line = self.wire.clocks(symbols(packet, bits), after=0)
        self.play(line)
        self.trace.append(('host', link.describe(packet)))

    async def receive(self, timeout_bits=18):
        waited, _, line = self.ask(f'r {timeout_bits * 5}').partition(' ')
        if waited == '-1':
            self.last_error = 'timeout'
            self.trace.append(('device', 'timeout'))
            return None
        self.delays.append(int(waited) / 5)
        self.line += [J] * int(waited) + [int(c) for c in line]
        packet, self.last_error = link.decode([SWAP[s] for s in levels(line)])
        self.trace.append(('device', self.last_error or link.describe(packet)))
        return None if self.last_error else packet

    async def reset(self):
        self.idle(100)
        self.ask('z 1200')                                         # 20 us. A real one lasts 10 ms
        self.idle(100)

    def key(self, report):
        self.write(REPORT, [int.from_bytes(report[i:i + 4], 'little') for i in (0, 4)])
        self.write(host.global_addr(host.G_FLAGS_SET), [2])


async def enumerate_keyboard(bus, text='hi'):
    h = hostctl.Host(bus, nak_limit=200, retries=1)
    info = await h.enumerate(new_address=bus.rng.randrange(1, 128))
    address = info['address']
    assert info['device'] == device.DEVICE_DESCRIPTOR
    assert info['config'] == device.CONFIG_DESCRIPTOR
    assert info['strings'] == device.STRINGS
    await h.control(address, hostctl.request(0, 9, 1, 0, 0))
    await h.control(address, hostctl.request(0x21, 10, 0, 0, 0))
    assert await h.get_descriptor(address, 0x22, 0, 255, 0x81) == device.REPORT_DESCRIPTOR
    await h.control(address, hostctl.request(0x21, 9, 0x200, 0, 1), b'\2')
    for report in device.key_reports(text):
        assert await h.interrupt_in(address, 1) is None
        bus.key(report)
        assert await h.interrupt_in(address, 1) == report
    return h, address


async def errors(bus, h, address, rounds=30):
    """Damaged packets, other devices, SOF, a lost ACK. The chip has to stay silent, and to answer right afterwards."""
    rng, silent = bus.rng, 0
    setup = hostctl.request(0x80, 6, 0x0100, 0, 18)

    async def nothing():
        nonlocal silent
        assert await bus.receive() is None, bus.trace[-3:]
        silent += 1

    def damaged(packet):
        bits = link.to_bits(packet)
        bits[rng.randrange(8 if rng.random() < .3 else 16, len(bits))] ^= 1
        return bits
    for _ in range(rounds):
        what = rng.choice(('token', 'setup', 'data', 'other', 'sof', 'ack'))
        if what == 'token':
            packet = link.token(link.IN, address, rng.randrange(2))
            await bus.send(packet, damaged(packet))
            await nothing()
        elif what == 'setup':
            packet = link.token(link.SETUP, address, 0)
            await bus.send(packet, damaged(packet))
            await bus.send(link.data_packet(link.DATA0, setup))
            await nothing()
        elif what == 'data':
            packet = link.data_packet(link.DATA0, setup)
            await bus.send(link.token(link.SETUP, address, 0))
            await bus.send(packet, damaged(packet))
            await nothing()
        elif what == 'other':
            other = rng.choice([a for a in range(128) if a != address])
            pid = rng.choice(link.TOKENS)
            await bus.send(link.token(pid, other, rng.randrange(2)))
            if pid != link.IN:
                await bus.send(link.data_packet(rng.choice(link.DATA), [rng.randrange(256) for _ in range(rng.randrange(65))]))
            await nothing()
        elif what == 'sof':
            field = rng.randrange(2048)
            await bus.send(link.token(link.SOF, field & 127, field >> 7))
        else:                                                       # the host's ACK gets lost: the same again
            await h.setup(address, setup)
            seen = []
            while len(seen) < 2:
                await bus.send(link.token(link.IN, address, 0))
                reply = await bus.receive()
                assert reply, bus.last_error
                if reply != [link.NAK]:
                    seen.append(reply)
            assert seen == [link.data_packet(link.DATA1, device.DEVICE_DESCRIPTOR[:8])] * 2
            await bus.send([link.ACK])
        if rng.random() < .3:
            assert await h.get_descriptor(address, 1, 0, 18) == device.DEVICE_DESCRIPTOR
    assert await h.get_descriptor(address, 2, 0, 34) == device.CONFIG_DESCRIPTOR
    return silent


async def session(bus):
    text = ''.join(bus.rng.choice('abcxyz 0129-=') for _ in range(3))
    silent, (h, address) = 0, await enumerate_keyboard(bus, text)
    silent += await errors(bus, h, address)
    await bus.reset()
    await bus.send(link.token(link.IN, address, 1))
    assert await bus.receive() is None, 'an answer to the old address after a reset'
    return silent


def one(job):
    """(what went wrong or '', packets of the host, answers, packets left without one, shortest and longest answer)"""
    seed, wire = job
    with Bus(seed, **wire) as bus:
        silent, why = 0, ''
        try:
            silent = asyncio.run(session(bus))
        except Exception as e:
            why = f'seed {seed} {wire}: {type(e).__name__} {e} {bus.last_error} {bus.trace[-4:]}'
        return (why, sum(t[0] == 'host' for t in bus.trace), len(bus.delays), silent + 1,
                min(bus.delays, default=99), max(bus.delays, default=0))


def sigrok(seed):
    """(packets on the wire of an enumeration, those that sigrok reads otherwise). The line is clean here."""
    from chameleon import oracle
    with Bus(seed) as bus:
        asyncio.run(enumerate_keyboard(bus))
        bus.idle(100)
        samples = [d >> 1 | (d & 1) << 1 for d in bus.line]
    bits = oracle.decode('usb_signalling', samples, 60e6, {'dp': 0, 'dm': 1}, {'signalling': 'full-speed'})
    got = []
    for _, _, (kind, p) in oracle.decode_stacked('usb_packet', bits, {'signalling': 'full-speed'}):
        if 'ERROR' in kind:
            got.append(kind)
        elif kind == 'PACKET':
            text = p[1]
            if p[0] == 'TOKEN':
                text += f' addr {p[2][2]} ep {p[2][3]}'
            elif p[0] == 'DATA':
                text += ' [' + ' '.join(f'{b:02x}' for b in p[2][2]) + ']'
            got.append(text)
    want = [t[1] for t in bus.trace if t[1] != 'timeout']
    return len(want), abs(len(want) - len(got)) + sum(a != b for a, b in zip(want, got))


def exam(first, count):
    build()
    limit = [(f'at the limit, host {r:+} ppm', dict(LIMIT, rate=r), count) for r in (-2500, 0, 2500)]
    lines = [('clean line', {}, count)] + limit + [('control, LDIV 5.0', dict(LIMIT, ldiv=0x500), count // 10),
             ('margin, jitter x1.5', dict(edge=6.75, pull=7.125, skew=14), count // 3)]
    out = {}
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        for k, (name, wire, n) in enumerate(lines):
            got = list(pool.map(one, [(first + 1000 * k + i, wire) for i in range(n)]))
            bad = [g[0] for g in got if g[0]]
            out[name] = dict(sessions=n, passed=n - len(bad), host_packets=sum(g[1] for g in got), answers=sum(g[2] for g in got),
                             silent=sum(g[3] for g in got), shortest=min(g[4] for g in got), longest=max(g[5] for g in got), first_failures=bad[:3])
            print(name, out[name], flush=True)
        got = list(pool.map(sigrok, range(first + 9000, first + 9000 + count // 3)))
        out['sigrok'] = dict(sessions=len(got), packets=sum(g[0] for g in got), different=sum(g[1] for g in got))
        print('sigrok', out['sigrok'])
    return out


if __name__ == '__main__':
    first, count = (int(a) for a in sys.argv[1:3])
    (HERE / 'results-dev.json').write_text(json.dumps(exam(first, count), indent=1) + '\n')
