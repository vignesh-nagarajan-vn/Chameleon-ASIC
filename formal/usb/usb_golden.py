"""usb_break on the golden model, between a computer and a device that work with packets.

    python3 formal/usb/usb_golden.py        # the trace of FV-59, before and after the repair

The computer asks when it is told to. The device answers every packet by itself. Both are
written from USB 2.0, with the link layer of demos/usb, which shares no code with the chip.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'demos', 'usb')]

from chameleon import asm, host, isa, model, usbbreak  # noqa: E402
from usbsim import link  # noqa: E402

BIT = usbbreak.BIT
MILLISECOND = 60_000
PROGRAM = os.path.join(ROOT, 'programs', 'usb_break', 'usb_break.cham')


class Line:
    """One cable: what the chip sends on it, and a packet for the chip."""

    def __init__(self, m, lane):
        self.m, self.lane = m, m.lanes[lane]
        self.sending, self.at = [], 0
        self.heard, self.oe, self.since = [], 0, 0

    def send(self, packet, gap=3):
        self.sending = [link.J] * gap + link.encode(packet)
        self.at = 0

    def levels(self):
        if self.lane.tx_oe:                     # the chip hears itself
            return self.lane.tx_p, self.lane.tx_n
        if not self.sending:
            return 1, 0
        dp, dm = self.sending[self.at // BIT]
        self.at += 1
        if self.at == BIT * len(self.sending):
            self.sending = []
        return dm, dp

    def listen(self):
        """The packet that the chip has just finished, or None."""
        oe = self.lane.tx_oe
        if oe:
            self.since = self.since + 1 if self.oe else 0
            if self.since % BIT == BIT // 2:
                self.heard.append((self.lane.tx_n, self.lane.tx_p))
        done = self.oe and not oe
        self.oe = oe
        if not done:
            return None
        heard, self.heard = self.heard, []
        if (1, 0) not in heard:                 # a keep-alive
            return None
        packet, error = link.decode(heard + [link.J])
        assert not error, error
        return packet


class Device:
    """Two report endpoints. `answer(endpoint)` gives the bytes of a report, 'NAK', 'STALL'
    or None. The same report comes again until the chip's ACK is heard."""

    def __init__(self, answer, hears_ack=lambda endpoint: True, toggles=True):
        self.answer, self.hears_ack, self.toggles = answer, hears_ack, toggles
        self.asked, self.sent = [], []
        self.toggle, self.waits, self.last = {1: 0, 2: 0}, {}, None
        self.token = None

    def receive(self, packet):
        if packet[0] == link.ACK:
            endpoint, self.last = self.last, None
            if endpoint is not None and self.hears_ack(endpoint):
                self.sent.append((endpoint, self.waits.pop(endpoint)))
                self.toggle[endpoint] ^= self.toggles
            return None
        self.last, token, self.token = None, self.token, packet[0]
        if packet[0] in link.DATA:              # `answer` says what to tell the computer
            reply = self.answer('SETUP' if token == link.SETUP else 'OUT')
            return reply and link.handshake(getattr(link, reply))
        if packet[0] != link.IN:
            return None
        endpoint = link.token_fields(packet)[1]
        self.asked.append(endpoint)
        if endpoint == 0:
            reply = self.answer(0)
            return reply and (link.handshake(getattr(link, reply)) if reply in ('NAK', 'STALL')
                              else link.data_packet(link.DATA0, reply))
        report = self.waits.get(endpoint) or self.answer(endpoint)
        if report in ('NAK', 'STALL'):
            return link.handshake(getattr(link, report))
        if report is None:
            return None
        self.waits[endpoint], self.last = report, endpoint
        return link.data_packet(link.DATA1 if self.toggle[endpoint] else link.DATA0, report)


class Golden:
    def __init__(self, device, path=PROGRAM, record=False):
        self.m, self.device = model.Model(), device
        self.lines = [Line(self.m, 0), Line(self.m, 1)]
        for program in asm.assemble_file(path):
            engine = usbbreak.ENGINES[program.name]
            self.m.load_program(engine, program, div=0x100, in_right=False)
            self.m.start(engine)
        for lane in (0, 1):
            for address, value in usbbreak.lane_regs(lane):
                self.m.lane_cfg(lane, address - host.lane_addr(lane, 0), value)
        self.log, self.reply, self.each = [], None, None
        self.steps = [] if record else None
        self.toggle = {1: 0, 2: 0}
        self.got = []
        self.run(20_000)

    def say(self, who, packet):
        self.log.append((self.m.cycle, who, link.describe(packet)))

    def step(self):
        m = self.m
        if self.each:
            self.each(m)
        m.lane_in = [line.levels() for line in self.lines]
        m.step()
        if self.steps is not None:
            self.record()
        packet = self.lines[0].listen()
        if packet:
            self.say('chip to computer', packet)
            self.reply = packet
        packet = self.lines[1].listen()
        if packet:
            self.say('chip to device', packet)
            reply = self.device.receive(packet)
            if reply:
                self.say('device', reply)
                self.lines[1].send(reply, 6)    # USB allows 2 to 6.5 bits

    def record(self):
        """For the comparison with cable.cpp: what an engine did in this clock."""
        t, m = self.m.trace, self.m
        if t['engine'] == 1:
            return
        request = m.engines[t['engine']].mem_req
        name = isa.decode(m.mem[t['pc']])['name'] if t['issue'] or t['retire'] else None
        # A load and a store reach the memory after their first clock, others work at the end.
        if t['issue'] if name in ('ld', 'st') else t['retire']:
            store = request[1:] if name == 'st' else (-1, 0)
            self.steps.append([t['engine'] // 2, t['pc'], None, m.flags, *store])

    def recorded(self):
        """The lines for cable.cpp. Each instruction also has the pc that came after it."""
        after = {}
        for step in reversed(self.steps):
            if step != 'host':
                step[2] = after.get(step[0])
                after[step[0]] = step[1]
        return [step if step == 'host' else ' '.join(map(str, step))
                for step in self.steps if step == 'host' or step[2] is not None]

    def run(self, clocks):
        for _ in range(clocks):
            self.step()

    def until_sent(self, line):
        while line.sending:
            self.step()

    def ask(self, endpoint, ack=True):
        """One question of the computer. Returns the report if it is a new one, or None."""
        self.tell(link.token(link.IN, 0, endpoint))
        reply = self.wait()
        if not reply or reply[0] not in link.DATA:
            return None
        if ack:
            self.tell([link.ACK])
        if not endpoint:
            return bytes(link.payload(reply))
        if reply[0] != (link.DATA1 if self.toggle[endpoint] else link.DATA0):
            return None                         # a repeat
        self.toggle[endpoint] ^= 1
        self.got.append((endpoint, bytes(link.payload(reply))))
        return self.got[-1][1]

    def tell(self, packet):
        self.say('computer', packet)
        self.lines[0].send(packet)
        self.until_sent(self.lines[0])

    def wait(self):
        """The answer of the chip, or None."""
        self.reply = None
        for _ in range(18 * BIT):
            self.step()
            if self.lines[0].oe:
                break
        while self.lines[0].oe:
            self.step()
        return self.reply


def frames(questions, has=(1, 2), path=PROGRAM, frame=MILLISECOND):
    """`questions` has the endpoints that the computer asks for in each frame. The device
    always has a report on the endpoints in `has`, and never on the others."""
    count = {1: 0, 2: 0}

    def answer(endpoint):
        if endpoint not in has:
            return 'NAK'
        count[endpoint] += 1
        return bytes([endpoint, count[endpoint]])
    g = Golden(Device(answer), path)
    for asked in questions:
        begin = g.m.cycle
        for endpoint in asked:
            g.ask(endpoint)
        g.run(begin + frame - g.m.cycle)
    return g


# Endpoint 2 is asked for in every frame, 1 in every second one.
TWICE_AS_OFTEN = ((2, 1), (2,))


def anything(rand, clocks, path=PROGRAM):
    """A recorded run in which everybody does what the search lets them do, at random."""
    mood = {1: rand.choice((.2, .6, .95)), 2: rand.choice((.2, .6, .95))}

    def answer(what):
        if what == 'SETUP':
            return rand.choice(('ACK', 'ACK', None))
        if what == 'OUT':
            return rand.choice(('ACK', 'NAK', 'STALL', None))
        if what == 0:
            return rand.choice((b'\x77', b'\x77', 'NAK', 'STALL', None))
        if rand.random() < mood[what]:
            return bytes([what << 6 | rand.randrange(64)])
        return rand.choice(('NAK', 'NAK', 'NAK', 'STALL', None))
    g = Golden(Device(answer, lambda endpoint: rand.random() < .8, toggles=False), path, record=True)
    down = next(p for p in asm.assemble_file(path) if p.name == 'usb_break_down')
    base, words = usbbreak.breakpoint(down, rand.randrange(4), 0, 1, 1)     # every second report
    g.m.load(words, base)
    held = [None]

    def host_side(m):
        engine = m.engines[usbbreak.ENGINES['usb_break_down']]
        if not engine.irq or m.cycle % 4 != 3:   # a clock in which no engine of ours works
            return
        if held[0] is None:
            held[0] = m.cycle + rand.randrange(4, rand.choice((200, 20_000)))
        elif m.cycle >= held[0]:
            engine.irq, held[0] = False, None
            m.host_flag_write(usbbreak.RESUME_FLAG, 0)
            g.steps.append('host')
    g.each = host_side
    likes = rand.choice(((1, 1, 0), (1, 1, 1), (3, 1, 0), (1, 3, 0), (4, 4, 1)))
    while g.m.cycle < clocks:
        what = rand.choices((1, 2, 0), likes)[0]
        kind = rand.randrange(3)
        if what or kind == 0:
            g.ask(what, ack=rand.random() < .8)
        else:
            data = bytes((0x80, 6, 0, 1, 0, 0, 0x40, 0)) if kind == 1 else b'\0'
            g.tell(link.token(link.SETUP if kind == 1 else link.OUT, 0, 0))
            if rand.random() < .9:               # else the data packet is lost
                g.tell(link.data_packet(link.DATA0, data))
                g.wait()
        g.run(rand.randrange(2 * BIT, rand.choice((3, 30, 300)) * BIT))
    return g


def hurry(silent, path=PROGRAM):
    """A recorded run with one SETUP after the other, as fast as USB allows."""
    g = Golden(Device(lambda what: None if silent else 'ACK', toggles=False), path, record=True)
    for _ in range(12):
        g.tell(link.token(link.SETUP, 0, 0))
        g.tell(link.data_packet(link.DATA0, bytes((0x80, 6, 0, 1, 0, 0, 0x40, 0))))
        assert g.wait() == [link.ACK]
    return g


def reuse(rand, path=PROGRAM):
    """SETUPs that come 2 bits apart, or nearly so, with data that needs many stuffed bits.
    Returns how many bits after the down engine has read a word of a packet buffer the up
    engine writes that word again, at least."""
    g = Golden(Device(lambda what: rand.choice(('ACK', None)) if what == 'SETUP' else 'NAK', toggles=False), path)
    read, least = {}, None

    def look(m):
        nonlocal least
        t = m.trace
        if not t or not t['issue'] or t['engine'] == 1 or isa.decode(m.mem[t['pc']])['name'] not in ('ld', 'st'):
            return
        address = m.engines[t['engine']].mem_req[1]
        if not 0x340 <= address < 0x360:
            return
        if t['engine'] == 2:
            read[address] = m.cycle
        elif address in read:
            bits = (m.cycle - read.pop(address)) / BIT
            least = bits if least is None else min(least, bits)
    g.each = look
    longest = rand.choice((32, 32, 40 * BIT))
    for _ in range(30):
        data = bytes(rand.choice((0xFF, 0xFF, 0, 0x55)) for _ in range(8))
        for packet in (link.token(link.SETUP, 0, 0), link.data_packet(link.DATA0, data)):
            g.lines[0].send(packet, 2)
            g.until_sent(g.lines[0])
        g.wait()
        g.run(rand.randrange(longest))
    return least


def main():
    for name, path in (('before FV-59', os.path.join(HERE, 'old', 'before_fv59.cham')), ('of today', PROGRAM)):
        order = TWICE_AS_OFTEN
        g = frames(order * 6, path=path)
        print('The program ' + name + '. The device always has a report on both endpoints. The computer asks for %s in one frame and for %s in '
              'the next:' % tuple(' and '.join(map(str, asked)) for asked in order))
        for clock, who, text in g.log[:18]:
            print('  %7.3f ms  %-17s %s' % (clock / 60_000, who, text))
        print('  ... in 12 frames the computer got %d reports of endpoint 1 and %d of 2. The chip asked the device '
              '%d times for 1' % (sum(e == 1 for e, _ in g.got), sum(e == 2 for e, _ in g.got),
                                  g.device.asked.count(1)))


if __name__ == '__main__':
    main()
