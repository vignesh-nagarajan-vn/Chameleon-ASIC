"""Runs the programs in which a late host was suspected to do harm in silence, each with a host on time and a late one.

    python3 formal/ontime/late_host.py            # run all, print them, write late_host.json
    python3 formal/ontime/late_host.py --check    # run all, fail if something differs from late_host.json
    python3 formal/ontime/late_host.py --only usb # the programs whose name holds this text, prints only

Everything here runs on the golden model. The settings are those of chosen.json. Where a case needs another rate or
another place in memory, its code says so. The other end of the wire is either another program of the library or a
few lines of Python. Host words arrive in one clock here; on the SPI link they take longer.

Classes:
  fault             the program breaks its protocol, or loses or mixes data. Its README and comments say something else
                    or nothing, and the host gets no sign, or a wrong one.
  documented limit  it happens, and a page says so, or the host sees RX_OVERFLOW (docs/isa.md, docs/host-interface.md).
  not so            it does not happen, or nothing is broken by it.
  not checked       no run was made. The reason is in `what`.

`readme` says what the page of the program said when the case was first run, on 2027-01-01.
"""

import argparse
import json
import os
import sys
import time

import library
from library import HERE, ROOT
from chameleon import host as words_of
from chameleon import model

sys.path.append(os.path.join(ROOT, 'test'))
import eth10_partner  # noqa: E402

CHOSEN = library.read('chosen.json')
ISA_PUSH = 'docs/isa.md:197 (PUSH noblock on a full FIFO drops the word and sets RX_OVERFLOW)'
CASES = []


def case(program, line, what, readme, told, kind, repaired=None):
    """Registers a function that takes `late` and returns (what was seen, the world it ran in). `repaired` is (FV number,
    what the run with `late` showed before the repair). Then both runs have to show the same now."""
    def add(f):
        CASES.append({'program': program, 'line': line, 'what': what, 'readme': readme, 'told': told, 'class': kind, 'run': f,
                      'repaired': repaired})
        return f
    return add


# ---------------------------------------------------------------- the model, hosts and wires

class NoLane:
    """Stands in for a lane that nobody uses, so that it costs no time."""
    _cmds = ()

    def present(self, *a):
        pass
    step = present


class World:
    """Programs on the golden model. add() loads one with its settings of chosen.json."""

    def __init__(self):
        self.m = model.Model()
        self.real = self.m.lanes
        self.m.lanes = [NoLane(), NoLane()]
        self.hosts, self.labels = [], {}

    def add(self, name, engine, at=None, start=True, **change):
        folder, program = name.split('/')
        key = '%s/%s.cham#%s' % (folder, program, program)
        setup = dict(CHOSEN[key])
        move = 0 if at is None else at - setup['base']
        setup['base'] += move
        setup['patched'] = {str(int(a, 0) + move): w for a, w in setup['patched'].items()}
        p, image, _ = library.image(key, setup)
        self.m.load(image, setup['base'])
        cfg = library.config(setup)
        for k in ('entry', 'wrap_bottom', 'wrap_top'):
            cfg[k] += move
        cfg.update(change)
        self.m.engines[engine].cfg.update(**cfg)
        for n, regs in setup['lanes'].items():
            if regs:
                lane = self.m.lanes[int(n)] = self.real[int(n)]
                for a, v in enumerate(regs):
                    lane.write_cfg(a, v)
        if start:
            self.m.start_before(engine)
        self.labels[engine] = p.labels
        return self

    def host(self, engine, words=(), away=(), answer=None):
        h = Host(self.m, engine, words, away, answer)
        self.hosts.append(h)
        return h

    def run(self, clocks, wire, until=None):
        m = self.m
        for t in range(m.cycle, m.cycle + clocks):
            wire(t)
            for h in self.hosts:
                h.step(t)
            m.step()
            if until is not None and until():
                break
        return self

    def driven(self, engine, k):
        """Level of engine pin k at the pad, None while its output is off."""
        out, oe = self.m.pad_out(engine)
        return out >> k & 1 if oe >> k & 1 else None

    def low(self, *pins):
        """A wire with a pull-up: 0 if one of these (engine, pin) drives 0."""
        return 0 if any(self.driven(e, k) == 0 for e, k in pins) else 1

    def overflow(self):
        return any(e.rx_overflow for e in self.m.engines)


class Host:
    """The software behind one engine. It writes its words in order, each as soon as there is room, and reads every word
    at once, except while it is away. A word written (gap, word) waits for `gap` clocks after the one before.
    `answer(n, word)` gives (delay, word) pairs to write after word number n was read."""

    def __init__(self, m, engine, words, away, answer):
        self.m, self.e, self.engine = m, engine, m.engines[engine]
        self.todo = [w if isinstance(w, tuple) else (0, w) for w in words]
        self.away, self.answer = list(away), answer
        self.last, self.due, self.got, self.when = 0, [], [], []

    def step(self, t):
        if self.todo and t >= self.last + self.todo[0][0] and self.m.host_push(self.e, self.todo[0][1]):
            self.todo.pop(0)
            self.last = t
        if self.due and t >= self.due[0][0] and self.m.host_push(self.e, self.due[0][1]):
            self.due.pop(0)
        if self.engine.rx and not any(a <= t < b for a, b in self.away):
            self.got.append(self.m.host_pop(self.e))
            self.when.append(t)
            if self.answer:
                self.due += [(t + d, w) for d, w in self.answer(len(self.got) - 1, self.got[-1])]


class Wave:
    """A signal from a list of (level, clocks), beginning at clock `start`. Before and after it: `rest`."""

    def __init__(self, parts, start=0, rest=1):
        self.ends, t = [], start
        self.start = self.end = start
        for level, n in [(rest, 0)] + list(parts):
            t += n
            self.ends.append((t, level))
        self.end, self.rest, self.i = t, rest, 0

    def at(self, t):
        if t < self.start:
            return self.rest
        while self.i < len(self.ends) and t >= self.ends[self.i][0]:
            self.i += 1
        return self.ends[self.i][1] if self.i < len(self.ends) else self.rest


class Changes:
    """Keeps (clock, value) of a signal when it changes."""

    def __init__(self):
        self.list = []

    def put(self, t, v):
        if not self.list or self.list[-1][1] != v:
            self.list.append((t, v))

    def spans(self, end):
        """(value, start, length) of each level."""
        times = [t for t, _ in self.list] + [end]
        return [(v, t, times[i + 1] - t) for i, (t, v) in enumerate(self.list)]


def hexes(words, width=2):
    return ' '.join('%0*X' % (width, w) for w in words) or 'nothing'


def bits_of(value, n):
    """The low n bits, the lowest first."""
    return [value >> i & 1 for i in range(n)]


def msb(value, n):
    return bits_of(value, n)[::-1]


def uart(data, bit, parity=False, gap=0):
    """(level, clocks) of bytes with a start and a stop bit, 8E1 with `parity`."""
    out = []
    for b in data:
        bits = [0] + bits_of(b, 8) + ([bin(b).count('1') & 1] if parity else []) + [1]
        out += [(v, bit) for v in bits] + [(1, gap)]
    return out


# ---------------------------------------------------------------- USB Power Delivery

class PdPartner:
    """Sends packets on the CC line and repeats each up to three times until the chip answers, as a sender has to
    (nRetryCount 2 and a wait of 195 us, four times as fast here)."""
    HALF, WAIT, GAP = 25, 2925, 1500

    def __init__(self, w, packets):
        self.w, self.packets = w, packets
        self.codes = [w.m.mem[w.labels[0]['table'] + n] >> 16 for n in range(23)]
        self.wave, self.tries, self.sent, self.next, self.heard = None, 0, [], 2000, False

    def halves(self, packet):
        """Half bits of a packet: a list of symbols, or (header, data objects)."""
        half = [0, 1, 0, 0] * 32
        if isinstance(packet, tuple):
            data = packet[0].to_bytes(2, 'little') + b''.join(o.to_bytes(4, 'little') for o in packet[1])
            data += crc32(data)
            packet = [17, 17, 17, 18] + [n for b in data for n in (b & 15, b >> 4)] + [22]
        for s in packet:
            half += bits_of(self.codes[s], 10)
        return half + [0]

    def line(self, t):
        lane = self.w.m.lanes[0]
        if lane.tx_oe:
            self.heard, self.next = True, t + self.GAP
            return lane.tx_p
        if self.wave is None or t >= self.next:
            if self.wave is not None and self.heard or self.tries == 3:
                self.packets, self.tries = self.packets[1:], 0
            if not self.packets:
                self.wave = Wave([], t, 0)
                self.next = 1 << 40
                return 0
            level, parts = 0, []
            for h in self.halves(self.packets[0]):
                level ^= 1 - h
                parts.append((level, self.HALF))
            self.wave = Wave(parts + [(0, 2 * self.HALF)], max(t, self.next), 0)
            self.next = self.wave.end + self.WAIT
            self.heard = isinstance(self.packets[0], list)      # nobody answers or repeats a reset
            self.tries += 1
            self.sent.append(self.wave.start)
        return self.wave.at(t)


def crc32(data):
    return eth10_partner.zlib.crc32(data).to_bytes(4, 'little')


def pd_world(packets, away):
    w = World().add('usb_power_delivery/usb_pd', 0)
    h = w.host(0, away=away)
    p = PdPartner(w, packets)

    def wire(t):
        v = p.line(t)
        w.m.lane_in[0] = (v, 0)
        w.m.pad_in[0] = v
    return w, h, p, wire


PD_MESSAGES = [(0x1161, [0x11111111]), (0x1361, [0x22222222]), (0x1561, [0x33333333])]


def pd_text(m, report):
    a = report & 0x3FF
    return 'header %04X with object %08X' % (m.mem[a], m.mem[a + 1])


@case('usb_power_delivery/usb_pd', '171-187',
      'Two good messages wait in the FIFO. The sender repeats a third one three times. The third time it lands in the buffer '
      'of the first message, which the host has not read yet.',
      'programs/usb_power_delivery/README.md:24 and 34 (one of four buffers; with a full FIFO the message is dropped and the '
      'sender tries again). Neither says that an unread message can be overwritten.',
      'nothing: the report still says good message', 'fault')
def pd_overwritten(late):
    w, h, p, wire = pd_world(PD_MESSAGES, [(0, 78000 if late else 0)])
    seen = []
    w.run(80000, lambda t: (wire(t), len(h.got) > len(seen) and seen.append(pd_text(w.m, h.got[-1]))))
    return 'message 1: %s. Reports: %d, status %s' % (seen[0], len(h.got), sorted({g >> 10 & 3 for g in h.got})), w


@case('usb_power_delivery/usb_pd', '251-254',
      'The same, and the host reads the first message while the third one is being written over it.',
      'programs/usb_power_delivery/README.md:24 and 34, as above', 'nothing: the report still says good message', 'fault')
def pd_mixed(late):
    w, h, p, wire = pd_world(PD_MESSAGES, [(0, 1 << 30 if late else 0)])
    seen = []

    def look(t):
        wire(t)
        if late and w.m.mem[0x3C0] == PD_MESSAGES[2][0] and h.away:
            h.away = []
        if len(h.got) > len(seen):
            seen.append(pd_text(w.m, h.got[-1]))
    w.run(80000, look, until=lambda: seen)
    return 'message 1: %s' % seen[0], w


@case('usb_power_delivery/usb_pd', '219',
      'A message that finds the FIFO full gets no GoodCRC. If the host is late for all three tries, it is lost.',
      'programs/usb_power_delivery/README.md:34', 'nothing', 'documented limit')
def pd_dropped(late):
    w, h, p, wire = pd_world(PD_MESSAGES, [(0, 78000 if late else 0)])
    w.run(80000, wire)
    return 'packets on the wire: %d, messages reported: %d' % (len(p.sent), len(h.got)), w


@case('usb_power_delivery/usb_pd', '279',
      'A hard reset that comes while two reports wait is not reported.',
      ISA_PUSH + '. README.md:34 speaks of messages only, and nobody repeats a reset.', 'RX_OVERFLOW', 'documented limit')
def pd_reset(late):
    w, h, p, wire = pd_world(PD_MESSAGES[:2] + [[20, 20, 20, 21]], [(0, 1 << 30 if late else 0)])
    w.run(60000, wire, until=lambda: len(p.sent) == 3 and w.m.cycle > p.sent[2] + 9000)
    w.run(200, wire)
    h.away = []
    w.run(200, wire)
    return 'status of the reports: %s' % [g >> 10 & 3 for g in h.got], w


# ---------------------------------------------------------------- transmitters that need the next word in time

@case('sae_j1850_vpw/sae_j1850_vpw_tx', '62-66',
      'A byte comes late. The program cuts the frame off and says so, but it does not drop the rest. The bytes that come '
      'later go out as a frame of their own with a right CRC. After a lost arbitration the rest is dropped.',
      'programs/sae_j1850_vpw/README.md:21-22 (reply 2: the host was late with a byte). Nothing about the rest.',
      'reply 2 for the cut frame, then reply 1 (sent) for the rest', 'fault')
def j1850(late):
    w = World().add('sae_j1850_vpw/sae_j1850_vpw_tx', 0).add('sae_j1850_vpw/sae_j1850_vpw_rx', 1)
    tx = w.host(0, [0x68000000, 0x6A000000, 0xF1000000, (12000 if late else 0, 0x01000000), 0x00000001])
    rx = w.host(1)

    def wire(t):
        w.m.pad_in[0] = w.m.pad_in[1] = w.driven(0, 0) or 0
    w.run(40000, wire)
    return 'a receiver hears %s. Replies %s' % (hexes(rx.got), tx.got), w


def pocsag_word(w):
    kind = {0x7CD215D8: 'sync', 0x7A89C197: 'idle'}.get(w)
    return kind or '%s %05X' % ('message' if w >> 31 else 'address', w >> 11 & 0xFFFFF)


@case('pocsag/pocsag_tx', '23-48, 99-100',
      'The last message word comes after the transmission has ended. It starts a new one, but is never sent, and it keeps the '
      'transmitter on with batches of idle code words until the host writes another word.',
      'programs/pocsag/README.md:48-49 (late words start a new transmission; its first word must be an address word). Nothing '
      'says that the word is lost and the transmitter stays on.', 'nothing', 'fault')
def pocsag(late):
    w = World().add('pocsag/pocsag_tx', 0)
    lane, bit = w.m.lanes[0], 20                       # 20 clocks a bit, not 50: less to simulate
    lane.write_cfg(0, bit << 8)
    w.host(0, [0x4B5A1808, 0x8000F800, (26000 if late else 0, 0x9234F800)])
    key, sample = Changes(), []
    w.run(85000, lambda t: (key.put(t, w.driven(0, 0)), sample.append(lane.tx_p)))
    on = [(s, n) for v, s, n in key.spans(85000) if v]
    text = []
    for s, n in on:
        first = next(t for t in range(s, s + n) if sample[t] == 0)      # the preamble is 1, 0, 1, 0
        bits = [sample[t] for t in range(first + bit // 2 - bit, s + n, bit)]
        got = []
        for i in range(576, len(bits) - 31, 32):
            got.append(pocsag_word(int(''.join(map(str, bits[i:i + 32])), 2)))
        text.append('%s%d batches, not idle: %s' % ('' if s + n < 85000 else 'still on after ', got.count('sync'),
                                                    [g for g in got if g not in ('idle', 'sync')]))
    return '; then '.join(text), w


def i2s_words(samples):
    """Words from (ws, sd) at each rising edge of SCK. WS changes one bit before the first bit of a word."""
    out = []
    for i in range(1, len(samples)):
        if i == 1 or samples[i - 1][0] != samples[i - 2][0]:
            out.append([samples[i - 1][0], []])
        out[-1][1].append(samples[i][1])
    return ['%s=%02X' % ('LR'[ws], int(''.join(map(str, b[:8])), 2)) for ws, b in out if len(b) == 16]


I2S_LATE = ('The right word comes more than half a frame after the left one. Zeros go out for it, and then it is sent as the '
            'left word of the next frame. Left and right stay swapped from then on.')
I2S_DOC = ('programs/i2s/README.md:51 (the right word must come within half a frame), but README.md:27 and %s say that left and '
           'right cannot swap.')


def i2s_tx(n, late):
    """Left words A1, A2 ..., right words B1, B2 ..., and B3 two frames late."""
    out = []
    for i in range(1, n + 1):
        out += [0xA0000000 + (i << 24), (2600 if late and i == 3 else 0, 0xB0000000 + (i << 24))]
    return out


@case('i2s/i2s_controller', '37', I2S_LATE, I2S_DOC % 'i2s_controller.cham:8-10', 'nothing', 'fault')
def i2s_controller(late):
    w = World().add('i2s/i2s_controller', 0)
    w.host(0, [13] + i2s_tx(7, late))
    seen, last = [], [0]

    def wire(t):
        out = w.m.pad_out(0)[0]
        if out & 1 and not last[0]:
            seen.append((out >> 1 & 1, out >> 2 & 1))
        last[0] = out & 1
    w.run(12000, wire)
    return ' '.join(i2s_words(seen)[:14]), w


@case('i2s/i2s_target', '37', I2S_LATE, 'programs/i2s/README.md:51 (the right word must come within half a frame), but README.md:27 says '
      'that the channels cannot swap', 'nothing', 'fault')
def i2s_target(late):
    w = World().add('i2s/i2s_controller', 0).add('i2s/i2s_target', 1, at=64)
    w.host(0, [13] + [0x10000000] * 30)
    w.host(1, i2s_tx(7, late))
    seen, last = [], [0]

    def wire(t):
        out = w.m.pad_out(0)[0]
        w.m.pad_in[1] = out & 7
        if out & 1 and not last[0]:
            seen.append((out >> 1 & 1, w.driven(1, 0) or 0))
        last[0] = out & 1
    w.run(12500, wire)
    return ' '.join(i2s_words(seen)[:14]), w


TDM = ('A missing word goes out as zeros, and all later words are one slot late for good.',
       'programs/tdm_audio/README.md:57-58', 'nothing', 'documented limit')


def tdm_slots(samples):
    """Words from (fs, sd) at each rising edge. FS is high in the last bit of a frame."""
    first = next(i for i, s in enumerate(samples) if s[0]) + 1
    bits = [s[1] for s in samples[first:]]
    got = ['%02X' % int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - 31, 32)]
    return ' | '.join(' '.join(got[i:i + 4]) for i in range(0, 12, 4))


def tdm_tx(late):
    return [(4200 if late and i == 5 else 0, (i + 1) << 24) for i in range(12)]


@case('tdm_audio/tdm_controller', '35, 46', *TDM)
def tdm_controller(late):
    w = World().add('tdm_audio/tdm_controller', 0, div=0x100)           # the fastest rate, to save time
    w.host(0, tdm_tx(late))
    seen, last = [], [0]

    def wire(t):
        out = w.m.pad_out(0)[0]
        if out & 1 and not last[0]:
            seen.append((out >> 1 & 1, out >> 2 & 1))
        last[0] = out & 1
    w.run(6800, wire)
    return tdm_slots(seen), w


@case('tdm_audio/tdm_target', '17, 36, 45', *TDM)
def tdm_target(late):
    w = World().add('tdm_audio/tdm_controller', 0, div=0x280).add('tdm_audio/tdm_target', 1, at=64)
    w.host(0, [1] * 40)
    w.host(1, tdm_tx(late))
    seen, last = [], [0]

    def wire(t):
        out = w.m.pad_out(0)[0]
        w.m.pad_in[1] = out & 7
        if out & 1 and not last[0]:
            seen.append((out >> 1 & 1, w.driven(1, 3) or 0))
        last[0] = out & 1
    w.run(17000, wire)
    return tdm_slots(seen), w


@case('dcf77/dcf77_source', '23',
      'The second word of a minute is not there at second 31. The output then stays high until it comes.',
      'programs/dcf77/README.md:19 and 29-31 (two words in one write, in time)', 'nothing', 'documented limit')
def dcf77(late):
    w = World().add('dcf77/dcf77_source', 0)
    w.host(0, [0x28555554, (40000 if late else 0, 0x0190DE20)])
    pin = Changes()
    w.run(50000, lambda t: pin.put(t, w.driven(0, 0) or 0))
    return 'longest pulse in the first 50 s: %d ms' % max(n for v, _, n in pin.spans(50000) if v), w


@case('can/can_tx', '26',
      'The second data word is late. The queue of the lane runs empty inside the frame, and no receiver gets it.',
      'programs/can/README.md:58-60', 'nothing', 'documented limit')
def can_tx(late):
    w = World().add('can/can_tx', 0).add('can/can_rx', 1, at=64)
    a, b, c = words_of.can_words(0x123, [1, 2, 3, 4, 5, 6, 7, 8])
    w.host(0, [(2000, a), b, (7000 if late else 0, c)])
    rx = w.host(1)
    w.run(30000, can_bus(w))
    return 'frames that can_rx delivers: %d' % len(rx.got), w


def can_bus(w):
    """The bus is the sender's lane and the receiver's ACK pin. 0 is dominant."""
    def wire(t):
        lane = w.m.lanes[0]
        v = (lane.tx_p if lane.tx_oe else 1) & w.low((1, 0))
        w.m.pad_in[1] = v
        w.m.lane_in[1] = (v, 0)
    return wire


@case('can/can_rx', '92-101',
      'With two frames unread, a third is acknowledged and dropped. The program counts it in its word `dropped`.',
      'programs/can/README.md:93-94. It says that nothing tells the host. can_rx.cham:14-15 is right: the word `dropped` does.',
      'the word `dropped` in memory', 'documented limit')
def can_rx(late):
    w = World().add('can/can_tx', 0).add('can/can_rx', 1, at=64)
    frames = [x for i in range(4) for x in words_of.can_words(0x100 + i, [i])]
    w.host(0, [(2000, frames[0])] + frames[1:])
    rx = w.host(1, away=[(0, 39000 if late else 0)])
    acks, bus = Changes(), can_bus(w)
    w.run(40000, lambda t: (bus(t), acks.put(t, w.low((1, 0)))))
    return 'acknowledged %d, delivered %d, `dropped` = %d' % (
        sum(1 for v, _, _ in acks.spans(0) if not v), len(rx.got), w.m.mem[w.labels[1]['dropped']]), w


@case('ax25/ax25_tx', '38', 'A late word leaves the line at 1 inside the frame.', 'programs/ax25/README.md:48', 'nothing',
      'documented limit')
def ax25(late):
    w = World().add('ax25/ax25_tx', 0)
    w.host(0, [16 | 3 << 16, 0x12345678, 0x00FF00FF, (6000 if late else 0, 0x13579BDF), 0x2468ACE0])
    line, key = Changes(), Changes()

    def wire(t):
        line.put(t, w.m.lanes[0].tx_p)
        key.put(t, w.driven(0, 0) or 0)
    w.run(20000, wire)
    begin, end = [t for t, _ in key.list if t][:2]
    return 'longest time without an edge while the transmitter is on: %d bits' % (
        max(n for _, s, n in line.spans(20000) if begin < s and s + n <= end) // 50), w


@case('cec/cec_tx', '48',
      'A block of a broadcast comes 10 ms late. The acknowledge bit before it gets too long, a follower gives the frame up, and '
      'the program reports that it was sent.',
      'programs/cec/README.md:15-17 (queue the whole frame always; reply 0 is sent). The FIFO has room for '
      'two blocks.', 'reply 0 (sent), which is wrong', 'fault')
def cec_tx(late):
    w = World().add('cec/cec_tx', 0).add('cec/cec_rx', 1)
    blocks = [0x0F, 0x87, 0x01, 0x02, 0x03]             # device 0 to all: its vendor ID
    words = [b << 8 | (i == 4) << 7 | 0x40 for i, b in enumerate(blocks)]
    words[3] = (22500 + 2400 if late else 0, words[3])  # block 4 is due 22,500 clocks after block 3 was written
    tx, rx = w.host(0, words), w.host(1, [4])

    def wire(t):
        w.m.pad_in[0] = w.m.pad_in[1] = w.low((0, 0), (1, 0))
    w.run(50000, wire)
    return 'a follower gets %s. Reply %s' % (hexes(g >> 1 & 0xFF for g in rx.got), tx.got), w


@case('em4100/em4100_tag', '24, 64',
      'Only the first word of a new tag is there at the end of a frame. The program takes it, and the line stays high until the '
      'second one comes. With both words in time a change of the tag takes 11 half bits.',
      'programs/em4100/README.md:17-20 (two words per tag, the frame repeats without a gap)', 'nothing', 'fault')
def em4100(late):
    w = World().add('em4100/em4100_tag', 0)
    w.host(0, [0x49, 0x8240519E, 0xFF, (16000 if late else 0, 0xFFFFFFFF)])
    pin = Changes()
    w.run(34000, lambda t: pin.put(t, w.driven(0, 0) or 0))
    return 'longest level between two edges: %d half bits' % max(round(n / 64) for _, _, n in pin.spans(34000)[2:-1]), w


@case('lpc/lpc_host', '11', 'The clock stops between words, but high and not low.',
      'programs/lpc/lpc_host.cham:5 says that the clock stops low between words. README.md:22 says only that it stops.',
      'nothing', 'fault')
def lpc(late):
    w = World().add('lpc/lpc_host', 2)
    w.host(2, [0x0FC00FDF, (3000 if late else 0, 0x0FD20FD6)])
    clock = Changes()
    w.run(4000, lambda t: clock.put(t, w.driven(2, 5) or 0), until=lambda: len(clock.list) > 8)
    v, _, n = max(clock.spans(w.m.cycle)[1:-1], key=lambda s: s[2])
    return 'longest level of LCLK between two edges: %d for %s clocks' % (v, 'more than 2,000' if n > 2000 else n), w


SWD = ('The clock stops right after a transfer, without the 8 idle clocks of ADIv5, until the host %s.',
       'programs/swd/README.md:27-28', 'nothing', 'documented limit')


def swd(words, away, transfer, clocks):
    """Counts the clocks up to the first stop. A target says OK to every write, and a pull-up answers a read."""
    w = World().add('swd/swd', 1)
    h = w.host(1, words, away=[(0, away)])
    clock, rises = Changes(), [0]

    def wire(t):
        v = w.driven(1, 0) or 0
        rises[0] += v and clock.list and clock.list[-1][1] == 0
        clock.put(t, v)
        w.m.pad_in[1] = 2 if transfer == 13 or rises[0] % 46 == 9 else 0
    w.run(clocks, wire)
    at = [s for v, s, _ in clock.spans(clocks) if v]
    run = next((i + 1 for i, (a, b) in enumerate(zip(at, at[1:])) if b - a > 1000), len(at))
    return 'idle clocks before the clock stops: %d. Status words %s' % (run - transfer, h.got), w


@case('swd/swd', '21, 100', SWD[0] % 'writes the idle word', *SWD[1:])
def swd_idle(late):
    return swd([words_of.swd_request(0, 1, 0), (5000 if late else 0, 0x100), 0], 0, 13, 7000)


@case('swd/swd', '97', SWD[0] % 'writes the data of a write that was refused', *SWD[1:])
def swd_refused(late):
    return swd([words_of.swd_request(0, 0, 0), (5000 if late else 0, 1), 0x100, 0], 0, 13, 7000)


@case('swd/swd', '87', SWD[0] % 'reads a status word', *SWD[1:])
def swd_status(late):
    return swd([words_of.swd_request(0, 0, 0), 1] * 3 + [0x100, 0], 9000 if late else 0, 3 * 46, 12000)


@case('jtag/jtag', '15',
      'While the FIFO is full TCK stands still at 1. No bit is lost or added. No source in the repository forbids a stop at 1, '
      'and its pages do not say where TCK stops.',
      None, 'nothing', 'not so')
def jtag(late):
    w = World().add('jtag/jtag', 1)
    sent = [0x11551155, 0x22AA8800, 0x81450000, 0x20A2047A]
    h = w.host(1, sent, away=[(0, 8000 if late else 0)])
    clock = Changes()

    def wire(t):
        out = w.m.pad_out(1)[0]
        w.m.pad_in[1] = (out >> 2 & 1) << 3             # TDI back into TDO
        clock.put(t, out & 1)
    w.run(12000, wire)
    want = [sum((v >> 2 * i + 1 & 1) << i for i in range(16)) for v in sent]
    v, _, n = max(clock.spans(12000)[1:-1], key=lambda s: s[2])
    return 'TCK stands longest at %d, for %d clocks. All bits come back right: %s' % (
        v, n, [g >> 16 for g in h.got] == want), w


@case('spi_controller/spi_stream', '12',
      'As the controller of WS2801 LEDs: a data word is 600 us late. The LED takes the rest for a new frame, so the first LED '
      'shows the color of the second.',
      'programs/spi_controller/README.md:24-27 (refill in time for the longest pause of the target), programs/rgb_led_spi/README.md:11-12 '
      '(500 us)', 'nothing', 'documented limit')
def ws2801_write(late):
    return ws2801(36000 if late else 0, 0)


@case('spi_controller/spi_stream', '16',
      'The same with a host that is late to read: SCK stands still at 1 for 600 us. The LED of the library looks for a pause only '
      'while SCK is 0, so it does not start again. The repository does not say what a real WS2801 does.',
      'programs/spi_controller/README.md:24-27, as above', 'nothing', 'not so')
def ws2801_read(late):
    return ws2801(0, 38000 if late else 0)


def ws2801(gap, away):
    w = World().add('spi_controller/spi_stream', 1).add('rgb_led_spi/rgb_led', 2)
    data = [0x11, 0x22, 0x33, 0x44, 0x55, 0x66]
    words = [5 << 16] + [b << 24 for b in data]
    words[4] = (gap, words[4])
    w.host(1, words, away=[(0, away)])
    led, clock = w.host(2), Changes()

    def wire(t):
        v = w.m.pad_in[2] = w.m.pad_out(1)[0] & 3
        clock.put(t, v & 1)
    w.run(44000, wire)
    high = max(n for v, _, n in clock.spans(44000) if v)
    return 'colors that the first LED takes: %s. SCK stands at 1 for up to %.1f us' % (hexes(led.got, 6), high / 60), w


@case('capture_replay/replay', '7-11',
      'The second word, with the idle level, is late. The output stays at 0 until then, and a UART receiver takes that for a '
      'byte with a framing error. With both words there at the start the output is 0 only from the reset to the first instructions.',
      'programs/capture_replay/README.md:31-34 (the second word has the levels to hold before the first sample, 0xFF for a UART). '
      'Nothing says that the pins are 0 until then.', 'nothing', 'fault')
def replay(late):
    w = World().add('capture_replay/replay', 0, at=32).add('uart_rx/uart_rx', 1, at=0, start=False)
    line = [v for v, n in [(1, 120)] + uart(b'Hi', 15) for _ in range(n)]     # one entry for 4 clocks
    line = line[::4] + [1] * 8                          # one sample for 16 clocks
    for i in range(0, len(line) - 3, 4):
        w.m.mem[0x200 + i // 4] = int(''.join('FF' if v else '00' for v in line[i:i + 4]), 16)
    w.host(0, [(len(line) // 4 - 1) << 16 | 0x200, (3000 if late else 0, 0xFF000000)])
    rx = w.host(1)

    def wire(t):
        w.m.pad_in[1] = w.m.pad_out(0)[0] & 1
        if t == 200:
            w.m.start(1)                                # the receiver listens from here on
    w.run(6000, wire)
    return 'a UART receiver reads %s' % hexes(rx.got, 3), w


# ---------------------------------------------------------------- an answer that goes to the wrong question

@case('dali/dali_gear', '57-62',
      'The answer to a frame is written after the next frame has ended, within 5.7 ms. It goes out as the answer to that frame.',
      'programs/dali/dali_gear.cham:9-11 (a word that comes too late is dropped when the next frame arrives)', 'nothing', 'fault')
def dali(late):
    w = World().add('dali/dali_controller', 0).add('dali/dali_gear', 2, at=128)
    ask = w.host(0, [0x03A08000, 0x05A08000])
    level = {0x03: 0x11000000, 0x05: 0x22000000}        # the lamps at addresses 1 and 2
    asked = []

    def answer(n, word):
        asked.append(word >> 8)
        todo = asked[-1:] if not late else asked[-2:] if n else []
        return [(1000 + 50 * i, level[a]) for i, a in enumerate(todo)]
    w.host(2, answer=answer)

    def wire(t):
        w.m.pad_in[0] = w.m.pad_in[2] = w.low((0, 0), (2, 0))
    w.run(120000, wire, until=lambda: len(ask.got) == 2)
    return 'lamp 1 answers %s, lamp 2 answers %s' % tuple('%02X' % g if g < 0x100 else 'nothing' for g in ask.got), w


def pdi_frame(byte):
    return byte << 1 | (bin(byte).count('1') & 1) << 9 | 3 << 10


def pdi_world(requests, **hosts):
    """Programmer on engine 0, target on engine 1. DATA has a pull-up. Returns also the clocks in which both drive it."""
    w = World().add('avr_pdi/pdi_programmer', 0).add('avr_pdi/pdi_target', 1, at=64)
    fights = [0]
    words = [11 | n << 5 | pdi_frame(b) << 13 for b, n in requests]

    def wire(t):
        a, b = w.driven(0, 1), w.driven(1, 1)
        if a is not None and b is not None and a != b:
            fights[0] += 1
        data = b if a is None else a
        w.m.pad_in[0] = w.m.pad_in[1] = (w.driven(0, 0) or 0) | (1 if data is None else data) << 1
    return w, words, wire, fights


@case('avr_pdi/pdi_target', '31',
      'The answer to a request is written after the programmer has given up and sent the next request. It goes out as the answer '
      'to that one.',
      'programs/avr_pdi/README.md:54-55 and 82 (queue the answer when the request is complete; its time depends on the host). '
      'Nothing says that an old answer is kept.', 'nothing', 'fault')
def pdi_target(late):
    w, words, wire, fights = pdi_world([(0x80, 1), (0x81, 1)])
    ask = w.host(0, words)
    seen = []

    def answer(n, word):
        if word >= 0x400:
            return []
        seen.append(word & 0xFF)
        todo = seen[-1:] if not late else seen[-2:] if len(seen) > 1 else []
        return [(800 + i, pdi_frame(b ^ 0xFF)) for i, b in enumerate(todo)]
    w.host(1, answer=answer)
    w.run(40000, wire, until=lambda: len(ask.got) == 2)
    return 'request 80 is answered with %s, request 81 with %s' % tuple(
        'nothing' if g == 0xFFFFFFFF else '%02X' % (g & 0xFF) for g in ask.got), w


@case('avr_pdi/pdi_programmer', '49, 60',
      'The host reads late. CLK stands still until then, and the target ends the link after 100 us. Frames of the answer are '
      'lost.',
      'programs/avr_pdi/README.md:75 (a full FIFO stretches CLK), 43-44 and 52 (the target ends the link after 100 us without a '
      'clock)', 'RX word 0xFFFFFFFF at the end, but not which frame is missing', 'documented limit')
def pdi_programmer(late):
    w, words, wire, fights = pdi_world([(0x80, 5)])
    ask = w.host(0, words, away=[(0, 24000 if late else 0)])
    link = w.host(1, answer=lambda n, word: [(800, pdi_frame(b)) for b in (1, 2, 3, 4, 5)] if word < 0x400 else [])
    clock = Changes()
    w.run(60000, lambda t: (wire(t), clock.put(t, w.driven(0, 0))), until=lambda: len(ask.got) == 5 or 0xFFFFFFFF in ask.got)
    still = max(n for v, _, n in clock.spans(w.m.cycle)[2:])
    return 'the programmer reads %s. CLK stands still for up to %.1f us. Link off at the target: %s' % (
        ' '.join('no answer' if g == 0xFFFFFFFF else '%02X' % (g & 0xFF) for g in ask.got), still / 60, 0x800 in link.got), w


def pjdl_world():
    w = World().add('pjdl/pjdl_send', 0, div=0x180).add('pjdl/pjdl_receive', 1, at=128, div=0x180)
    fights = [0]

    def wire(t):
        a, b = w.driven(0, 0), w.driven(1, 0)
        if a is not None and b is not None and a != b:
            fights[0] += 1
        w.m.pad_in[0] = w.m.pad_in[1] = (a or 0) | (b or 0)
    return w, wire, fights


def pjdl_send(data, polls=20):
    return [193, polls << 16 | len(data) - 1] + [int.from_bytes(data[i:i + 4], 'little') for i in range(0, len(data), 4)]


@case('pjdl/pjdl_receive', '42-44',
      'The answer to a frame is written when the next frame has begun. It goes out as the answer to that frame.',
      'programs/pjdl/README.md:47-48 and pjdl_receive.cham:8-9 (an answer that comes too late is dropped at the next frame)',
      'nothing', 'fault')
def pjdl_answer(late):
    w, wire, fights = pjdl_world()
    tx = w.host(0, pjdl_send([1]) + pjdl_send([2]))
    said = {1: 0x06, 2: 0x15}                           # frame 1 is accepted, frame 2 refused

    def answer(n, word):
        if word >= 0x200:
            return []
        return [(50, said[word])] if not late else [(50, said[1])] if word == 2 else []
    w.host(1, answer=answer)
    w.run(40000, wire, until=lambda: len(tx.got) == 2)
    return 'answers that the sender gets: %s (06 yes, 15 no, 100 none)' % hexes(tx.got), w


@case('pjdl/pjdl_receive', '82-94',
      'The host reads late, so the program stands still at line 82 while the sender gives up and sends the next frame. Then it '
      'takes that frame for the old sender, and the answer is driven into it.',
      'programs/pjdl/README.md:87-88 (the end word is never lost) and 45 (0x203 if the sender gave up first)', 'nothing', 'fault')
def pjdl_fight(late):
    w, wire, fights = pjdl_world()
    tx = w.host(0, pjdl_send([1, 2], 8) + pjdl_send([0x55] * 6, 8))
    rx = w.host(1, away=[(0, 11500 if late else 0)], answer=lambda n, word: [(50, 6)] if word == 0x201 else [])
    w.run(40000, wire, until=lambda: len(tx.got) == 2)
    w.run(2000, wire)
    return 'clocks in which both sides drive the wire to different levels: %d. Words of the receiver: %s' % (fights[0], hexes(rx.got)), w


@case('usb_request/usb_ack', '10-12', 'The word for the ACK comes after the data packet. The device gets no ACK.',
      'programs/usb_request/usb_ack.cham:5 (the word before each IN token)', 'nothing', 'documented limit')
def usb_ack(late):
    return usb_reply(6000 if late else 0, 0)


@case('usb_request/usb_host_rx', '28, 34',
      'A packet of 8 data bytes gives four words, and the FIFO holds two. Flag 0, which starts the ACK, comes after the third. If the '
      'host has not read one by then, the ACK waits for it.',
      'programs/usb_request/README.md:12-14 (the receiver sets a flag, so that the ACK comes within 16 bit times). Nothing says '
      'that it waits for the host.', 'nothing', 'fault')
def usb_host_rx(late):
    return usb_reply(0, 7000 if late else 0)


def usb_reply(gap, away):
    """A low-speed device sends 8 data bytes. When does the ACK of the chip begin?"""
    w = World().add('usb_request/usb_host_rx', 2).add('usb_request/usb_ack', 3)
    w.m.lanes[0].write_mode(0xB5)                       # as usb_ls_packets leaves it
    data = [0x4B, 1, 2, 3, 4, 5, 6, 7, 8]
    crc = 0xFFFF
    for v in [b for d in data[1:] for b in bits_of(d, 8)]:
        crc = crc >> 1 ^ (0xA001 if (crc ^ v) & 1 else 0)
    bits, ones = [], 0
    for v in [b for d in [0x80] + data + [~crc & 0xFF, ~crc >> 8 & 0xFF] for b in bits_of(d, 8)]:
        bits.append(v)
        ones = ones + 1 if v else 0
        if ones == 6:
            bits.append(0)
            ones = 0
    j, k, parts = (1, 0), (0, 1), []
    level = j
    for v in bits:
        level = level if v else (k if level == j else j)
        parts.append((level, 40))
    wave = Wave(parts + [((0, 0), 80)], 1000, j)
    w.host(3, [(gap, 0xD280)])
    rx = w.host(2, away=[(0, away)])
    begin = []

    def wire(t):
        lane = w.m.lanes[0]
        if lane.tx_oe and not begin:
            begin.append(t)
        v = (lane.tx_p, lane.tx_n) if lane.tx_oe else wave.at(t)
        w.m.lane_in = [v, v]
    w.run(10000, wire)
    return 'the ACK begins %s. Words of the packet: %d' % (
        '%.1f bit times after the packet' % ((begin[0] - wave.end) / 40) if begin else 'never', len(rx.got)), w


@case('z80/z80_data', '9',
      'The word for the data lines comes after the word for the control lines. The cycle runs without the data: a write puts nothing '
      'on the bus, and the reply to a read has the byte of a later cycle or of none.',
      None, 'nothing: the reply looks like any other', 'fault')
def z80(late):
    w = World().add('z80/z80_control', 2).add('z80/z80_data', 3)
    read, write = 0x15 << 5 | 0x15, 0x13 << 5 | 0x17
    w.host(2, [(100, write), read, (4000, read)])
    data = w.host(3, [(2000 if late else 0, 0x155), 0, 0])
    taken, last, reads = [], [1, 1], [0x70]

    def wire(t):
        rd, wr = (1 if v is None else v for v in (w.driven(2, 1), w.driven(2, 2)))
        bus = [w.driven(3, k) for k in range(8)]
        reads[0] += last[0] and not rd                  # the memory gives 71 to the first read, 72 to the second
        w.m.pad_in[3] = reads[0] if not rd else 0xFF
        if wr and not last[1]:
            taken.append('nothing' if None in bus else '%02X' % sum(b << k for k, b in enumerate(bus)))
        last[:] = rd, wr
    w.run(6000, wire)
    return 'the memory is written with %s, and the host gets %s (sent: 55, 71 and 72)' % (' '.join(taken), hexes(data.got)), w


@case('z80/z80_data', '23',
      'Two replies wait, so the program stands still with the third. The next read cycle passes without it, and the reply has what '
      'is on the bus after that cycle.',
      None, 'nothing: the reply looks like any other', 'fault')
def z80_reply(late):
    w = World().add('z80/z80_control', 2).add('z80/z80_data', 3)
    w.host(2, [(1000, 0x15 << 5 | 0x15)] * 4)
    data = w.host(3, [0] * 4, away=[(0, 5500 if late else 0)])
    last, reads = [1], [0x70]

    def wire(t):
        rd = 0 if w.driven(2, 1) == 0 else 1
        reads[0] += last[0] and not rd
        w.m.pad_in[3] = reads[0] if not rd else 0xFF
        last[0] = rd
    w.run(6500, wire)
    return 'the memory gives 71 72 73 74, and the host gets %s' % hexes(data.got), w


# ---------------------------------------------------------------- receivers that stand still, and buffers used again

@case('lane_uart/lane_uart_rx', '13',
      'While the FIFO is full the lane is not armed. Bytes are lost, and the program starts again in the middle of a byte.',
      'programs/lane_uart/README.md:21 (no check of the framing). Nothing about a late host.', 'nothing: RX_OVERFLOW stays 0', 'fault')
def lane_uart(late):
    w = World().add('lane_uart/lane_uart_rx', 1)
    data = [0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88]
    wave = Wave(uart(data, 60), 400)
    rx = w.host(1, away=[(0, 2980 if late else 0)])

    def wire(t):
        w.m.lane_in[1] = (wave.at(t), 0)
    w.run(6500, wire)
    return 'sent %s, received %s' % (hexes(data), hexes(rx.got)), w


@case('10base_t/eth10_rx', '102',
      'Two reports wait, so the program stands still with the third. Frames that pass meanwhile are lost, also with a free buffer, '
      'and are not counted in `dropped`.',
      'programs/10base_t/README.md:72-74 (`dropped` counts frames that found no free buffer) and 127-128 (the host is slower than the '
      'line). Nothing says that frames can be lost without being counted.', 'nothing', 'fault')
def eth10(late):
    w = World().add('10base_t/eth10_rx', 1)
    waves = []
    for i in range(5):
        edges = eth10_partner.frame_edges(eth10_partner.with_fcs(bytes([i] * 14)))
        at = [round(e[0] * 0.06) for e in edges]
        waves += [(0, 600 + at[0])] + [(e[1], b - a) for e, a, b in zip(edges, at, at[1:])]
    wave = Wave(waves, 200, 0)
    w.host(1, [words_of.eth10_rx_buffer(0x100 + 0x20 * i, 0x20) for i in range(5)])
    rx = w.host(1, away=[(0, 16500 if late else 0)])
    w.hosts[0].away = [(0, 1 << 30)]                    # the first one only writes the buffers
    pipe = [0, 0, 0]

    def wire(t):
        v = w.m.pad_in[1] = wave.at(t)
        w.m.lane_in[1] = (pipe.pop(0), 0)
        pipe.append(v)
    w.run(wave.end + 400, wire)
    got = [w.m.mem[(g & 0xFFFF) - 16] & 0xFF for g in rx.got]
    return 'frames sent 5, reported %s, `dropped` = %d, `no_sfd` = %d' % (
        got, w.m.mem[w.labels[1]['dropped']], w.m.mem[w.labels[1]['no_sfd']]), w


def modbus(late_buffer, away):
    w = World().add('modbus/modbus_rx', 1)
    parts = []
    for i in range(4):
        data, crc = bytes([i + 1, 3, 0, 0, 0, 1]), 0xFFFF
        for v in [b for d in data for b in bits_of(d, 8)]:
            crc = crc >> 1 ^ (0xA001 if (crc ^ v) & 1 else 0)
        parts += uart(data + crc.to_bytes(2, 'little'), 64, parity=True) + [(1, 64 * 45)]
    wave = Wave(parts, 3000)
    buffers = [0x140, 0x180, 0x1C0, 0x200]
    buffers[2] = (late_buffer, buffers[2])
    h = w.host(1, buffers, away=[(0, away)])

    def wire(t):
        w.m.pad_in[1] = wave.at(t)
    w.run(wave.end + 300, wire)
    got = [w.m.mem[a if isinstance(a, int) else a[1]] & 0xFF for a, _ in zip(buffers, h.got)]
    return 'frames sent 1 to 4, reported %s with status %s' % (got, [g >> 16 for g in h.got]), w


@case('modbus/modbus_rx', '27-31', 'No buffer is there when a frame begins. The frame is skipped, and nothing counts or reports it.',
      'programs/modbus/README.md:13', 'nothing', 'documented limit')
def modbus_buffer(late):
    return modbus(22000 if late else 0, 0)


@case('modbus/modbus_rx', '142-147',
      'Two reports wait, so the program stands still with the third. The next frame is lost, also with a free buffer.',
      'programs/modbus/README.md:13 (a frame is skipped while no buffer is posted). modbus_rx.cham:145 says that a slow host makes '
      'it look for a silence again, not that frames are lost.', 'nothing', 'fault')
def modbus_report(late):
    return modbus(0, 37000 if late else 0)


def miller_wave(bits, n):
    """Modified Miller: a pause of a third of a bit in the middle of a 1, or at the start of a 0 after a 0."""
    out, before = [], 0
    for b in [0] + bits + [0]:
        out += [(1, n // 2), (0, n // 3), (1, n // 2 - n // 3)] if b else [(0, n // 3), (1, n - n // 3)] if not before else [(1, n)]
        before = b
    return out


@case('miller/miller_rx', '19-55',
      'The host reads late in the middle of a frame. The program stands still at a 16th bit and misses pauses. The frame then has '
      'too few or wrong bits, and the bit count agrees with them.',
      None, 'nothing', 'fault')
def miller(late):
    w = World().add('miller/miller_rx', 2, div=0x100)
    bits = [b for v in (0x93, 0x70, 0x12, 0x34, 0x56, 0x78, 0x9A, 0xBC, 0xDE) for b in bits_of(v, 8)]
    wave = Wave(miller_wave(bits, 128), 400)
    rx = w.host(2, away=[(0, 7500 if late else 0)])

    def wire(t):
        w.m.pad_in[2] = wave.at(t)
    w.run(wave.end + 1000, wire)
    count = ~rx.got[-1] & 0xFFFF
    full = [b for g in rx.got[:-2] for b in msb(g, 16)]
    got = full + msb(rx.got[-2], count - len(full)) if count > len(full) else full
    return '72 bits sent. The count says %d, and %s' % (
        count, 'they are right' if got[1:73] == bits else 'from bit %d on they are wrong' % (
            next(i for i, (a, b) in enumerate(zip(got[1:], bits)) if a != b) + 1)), w


LIN = ('programs/lin/README.md:65-66 (the host must not change a buffer while its frame is on the bus). Nothing about reading one '
       'late.')


def lin(read):
    """Two frames with ID 11, data A1 A2 and B1 B2. `read(w, h)` says when the host reads the buffer for its first report."""
    w = World().add('lin/lin_node', 0)
    w.m.mem[0x311] = 0x11 | 2 << 8 | 0x340 << 16
    bit, parts = 64 * 4 * 261 / 256, []
    for data in ((0xA1, 0xA2), (0xB1, 0xB2)):
        check = 0x11 + sum(data)
        check = ~(check + (check >> 8)) & 0xFF
        parts += [(0, 13), (1, 1)] + uart([0x55, 0x11, *data, check], 1) + [(1, 4)]
    wave = Wave([(v, round(n * bit)) for v, n in parts if n], 2000)
    h = w.host(0)
    seen = []

    def wire(t):
        w.m.pad_in[0] = wave.at(t)
        if not seen and read(w, h):
            seen.append(hexes(w.m.mem[0x340:0x342]))
    w.run(wave.end + 1000, wire)
    return 'first report %03X, data %s. Reports: %d' % (h.got[0], seen[0], len(h.got)), w


@case('lin/lin_node', '92, 141',
      'The next frame with the same ID is stored in the same buffer. A host that reads during it gets one byte of each, with the report '
      'of a good frame.', LIN, 'nothing', 'fault')
def lin_mixed(late):
    return lin(lambda w, h: h.got and (not late or w.m.mem[0x340] == 0xB1))


@case('lin/lin_node', '141', 'With two reports unread, the third is dropped.', ISA_PUSH, 'RX_OVERFLOW', 'documented limit')
def lin_report(late):
    w = World().add('lin/lin_node', 0)
    w.m.mem[0x311] = 0x11 | 2 << 8 | 0x340 << 16
    parts = []
    for i in range(3):
        check = ~(0x11 + 2 * i) & 0xFF
        parts += [(0, 13 * 261), (1, 261)] + uart([0x55, 0x11, i, i, check], 261) + [(1, 1000)]
    wave = Wave(parts, 2000)
    h = w.host(0, away=[(0, wave.end if late else 0)])

    def wire(t):
        w.m.pad_in[0] = wave.at(t)
    w.run(wave.end + 1000, wire)
    return 'frames sent 3, reports %d' % len(h.got), w


AC97 = ('The next frame follows without a pause and is stored in the same 16 words. A host that begins to read a third of a frame '
        'late gets words of two frames.')
AC97_DOC = 'programs/ac97/README.md:10 (both repeat a frame from memory and store the one they receive). Nothing says how long it stays.'


def ac97_host(w, engine, start):
    """A function for each clock: the host begins `start` clocks after report 1 and reads a word every 384 clocks, as on the
    SPI link. It returns what it has read."""
    h, words = w.host(engine), []

    def step(t):
        if h.when and len(words) < 16 and t >= h.when[0] + start + 384 * len(words):
            words.append(w.m.mem[w.labels[engine]['in'] + len(words)])
        return words
    return step


def ac97_text(words):
    frames = [v >> 12 for v in words]
    return 'the 16 words are of frame %s' % ' and '.join(
        '%d (%d words)' % (f, frames.count(f)) for f in sorted(set(frames)))


def ac97_bit(n):
    """Bit n of a stream of frames. Word i of frame f is f000 + i."""
    v = (n // 256 + 1 & 15) << 12 | n % 256 // 16
    return v >> 15 - n % 16 & 1


@case('ac97/ac97_controller', '22-26', AC97, AC97_DOC, 'nothing', 'fault')
def ac97_controller(late):
    w = World().add('ac97/ac97_controller', 3)
    read = ac97_host(w, 3, 7000 if late else 0)
    words = []

    def wire(t):
        n = (t - 200) // 80
        w.m.pad_in[3] = (n >= 0 and (t - 200) % 80 < 40) | (ac97_bit(n) if n >= 0 else 0) << 1
        words[:] = read(t)
    w.run(46000, wire)
    return ac97_text(words), w


@case('ac97/ac97_codec', '30-34', AC97, AC97_DOC, 'nothing', 'fault')
def ac97_codec(late):
    w = World().add('ac97/ac97_codec', 2)
    read = ac97_host(w, 2, 7000 if late else 0)
    words, state = [], {'n': -3, 'clock': 0}

    def wire(t):
        clock = w.driven(2, 0) or 0
        if clock and not state['clock']:
            state['n'] += 1
        state['clock'], n = clock, state['n']
        # SYNC rises one bit before the first bit of the frame.
        w.m.pad_in[2] = (n >= 0 and n % 256 < 16) | (ac97_bit(n - 1) if n > 0 else 0) << 1
        words[:] = read(t)
    w.run(46000, wire)
    return ac97_text(words), w


@case('maple_bus/maple_rx', '33, 38',
      'The ring has 64 words. Three frames of 33 words run over the first one, which the host has not read yet.',
      'programs/maple_bus/maple_rx.cham:6 (a ring of 64 words). README.md says nothing about it.', 'nothing', 'fault')
def maple(late):
    w = World().add('maple_bus/maple_rx', 1)
    parts = []
    for bit in (1, 0, 0):                               # a frame of ones, then two of zeros, 33 words each
        parts += [((1, bit), 16), ((0, bit), 16)] * (33 * 32 - 2) + [((1, bit), 1000)]
    wave = Wave(parts, 2000, (1, 1))
    h = w.host(1, away=[(0, wave.end if late else 0)])
    ring, seen = w.labels[1]['ring'], []

    def wire(t):
        a, b = wave.at(t)
        w.m.pad_in[1] = a | b << 1
        if h.got and not seen:
            seen.extend(w.m.mem[ring:ring + 32])
    w.run(wave.end + 500, wire)
    return 'of the first 32 words of frame 1, right: %d' % seen.count(0xFFFFFFFF), w


@case('maple_bus/maple_rx', '16, 33-34, 38',
      'No late host is needed here. The address turned round at the start of a frame only. Two frames of 41 words, or of 21 on the '
      'other run: the second long one wrote past the end of the ring.',
      'programs/maple_bus/maple_rx.cham:6 (a ring of 64 words, a frame starts at a new word)', 'nothing',
      'fault without a late host', repaired=('FV-91', 'words behind the ring that were written: 18'))
def maple_past(late):
    w = World().add('maple_bus/maple_rx', 1)
    words = 41 if late else 21
    parts = []
    for _ in range(2):
        parts += [((1, 1), 16), ((0, 1), 16)] * (words * 32 - 2) + [((1, 1), 1000)]
    wave = Wave(parts, 2000, (1, 1))
    w.host(1)
    ring = w.labels[1]['ring']

    def wire(t):
        a, b = wave.at(t)
        w.m.pad_in[1] = a | b << 1
    w.run(wave.end + 500, wire)
    return 'words behind the ring that were written: %d' % sum(v != 0 for v in w.m.mem[ring + 64:ring + 128]), w


@case('wiegand/wiegand_controller', '47-51',
      'A frame gives three words and the FIFO holds two. The host has to read one before the next frame begins. If not, the first '
      'bits of that frame are missing, and its error bit is 0.',
      'programs/wiegand/README.md:30-32 (three words for each frame). Nothing about the time to read them.', 'nothing', 'fault')
def wiegand(late):
    w = World().add('wiegand/wiegand_controller', 1)
    parts = []
    for v in (0x2EC8643, 0x1555555):
        for b in msb(v, 26):
            parts += [((1, 0) if b else (0, 1), 36), ((1, 1), 564)]
        parts += [((1, 1), 18000)]
    wave = Wave(parts, 2000, (1, 1))
    h = w.host(1, away=[(0, 42000 if late else 0)])

    def wire(t):
        a, b = wave.at(t)
        w.m.pad_in[1] = a | b << 1
    w.run(wave.end, wire)
    return 'two frames of 26 bits. Counts %s, second frame %s' % (['%X' % g for g in h.got[2::3]], hexes(h.got[4:5], 7)), w


@case('xy2_100/xy2_100_rx', '21, 27',
      'The host has the last 4 pairs of one frame from the FIFO and the first 16 pairs of a later one from memory.',
      'programs/xy2_100/README.md:17-19', 'nothing', 'documented limit')
def xy2_100(late):
    w = World().add('xy2_100/xy2_100_rx', 2)
    h = w.host(2)
    seen = []

    def wire(t):
        n = t // 30 - 4
        frame, bit = divmod(n, 20)
        tag = frame & 3                                 # every pair of a frame holds its number
        w.m.pad_in[2] = (t % 30 < 15) | (bit != 19) << 1 | (tag if n >= 0 else 0) << 2
        if h.got and not seen and t >= h.when[0] + (800 if late else 0):
            seen.append((h.got[0] >> 24 & 3, w.m.mem[w.labels[2]['first']] & 3))
    w.run(2600, wire)
    return 'the word in the FIFO is of frame %d, the word in memory of frame %d' % seen[0], w


@case('qi/qi_rx', '58, 66', 'The word that marks the end of a packet is dropped when two bytes wait. The bytes of two packets then follow each '
      'other without a mark.', ISA_PUSH + '. programs/qi/README.md:20-22 does not say it.', 'RX_OVERFLOW', 'documented limit')
def qi(late):
    w = World().add('qi/qi_rx', 1, div=0x100)
    parts, level = [], 0
    for packet in ((0x01, 0x50, 0x51), (0x02, 0x10, 0x12)):
        bits = [1] * 12
        for b in packet:
            bits += [0] + bits_of(b, 8) + [~bin(b).count('1') & 1, 1]
        for b in bits:
            parts += [(1 - level, 160), (level, 160)] if b else [(1 - level, 320)]
            level = level if b else 1 - level
        parts += [(level, 4480)]
    wave = Wave(parts, 2000, 0)
    wave.rest = level
    h = w.host(1)
    away = h.away

    def wire(t):
        w.m.pad_in[1] = wave.at(t)
        if late and len(h.got) == 1 and not away:
            away.append((t, t + 11000))
    w.run(wave.end, wire)
    return 'words %s' % ' '.join('end' if g == 0x400 else '%02X' % (g & 0xFF) for g in h.got), w


# ---------------------------------------------------------------- results

def measure(c):
    """One entry of late_host.json."""
    seen = {}
    for name, late in (('seen_on_time', False), ('seen_late', True)):
        seen[name], w = c['run'](late)
        # The sticky bit must be where `told` says, and nowhere else.
        if w.overflow() != (late and c['told'] == 'RX_OVERFLOW'):
            raise AssertionError('%s %s: RX_OVERFLOW is %d in %s' % (c['program'], c['line'], w.overflow(), name))
    same = seen['seen_on_time'] == seen['seen_late']
    if c['repaired'] and not same:
        raise AssertionError('%s %s: the repair does not hold: %s' % (c['program'], c['line'], seen['seen_late']))
    if c['class'] != 'not so' and not c['repaired'] and same:
        raise AssertionError('%s %s: no difference' % (c['program'], c['line']))
    if c['repaired']:
        seen.update(repaired=c['repaired'][0], seen_before_the_repair=c['repaired'][1])
    return dict({k: c[k] for k in ('program', 'line', 'what', 'readme', 'told', 'class')}, **seen)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--only', default='')
    a = ap.parse_args()
    begin, rows = time.time(), []
    for c in CASES:
        if a.only not in c['program']:
            continue
        r = measure(c)
        rows.append(r)
        print('%s %s: %s\n  on time: %s\n  late:    %s\n  told:    %s' % (
            r['program'], r['line'], r['class'], r['seen_on_time'], r['seen_late'], r['told']), flush=True)
    count = {k: sum(r['class'] == k for r in rows) for k in ('fault', 'documented limit', 'not so', 'fault without a late host')}
    print(', '.join('%s: %d' % k for k in count.items()), 'in %.0f s' % (time.time() - begin))
    if a.check:
        with open(os.path.join(HERE, 'late_host.json'), encoding='utf-8') as f:
            want = json.load(f)
        want = [r for r in want if a.only in r['program']]
        if rows != want:
            sys.exit('late_host.json differs: ' + (', '.join(
                '%s %s' % (r['program'], r['line']) for r in rows if r not in want) or 'it has other cases'))
    elif not a.only:
        library.write('late_host.json', rows)


if __name__ == '__main__':
    main()
