"""The chip takes the place of a device in a recording.

Everything that the device had put on the line is taken out of the recording.
What is left are the edges of the other side. The chip gets those, its program
answers, and sigrok reads the pins. The conversation has to be the same as in
the recording."""

import bisect
import os
import tempfile

from board import ROOT, Board, bidir, out, ui
from capture import DUMPS, Line, Recording, samples, shorten
from chameleon import host, oracle

SCL, SDA = bidir(0), bidir(1)


def walk(scl, sda):
    """The events of an I2C recording in order: ('start', t), ('stop', t) and
    ('bit', t0, t1, level), from one fall of SCL to the next."""
    edges = sorted([(t, 0) for t in scl.edges] + [(t, 1) for t in sda.edges])
    level, fall, bit, events = [scl.first, sda.first], None, None, []
    for t, line in edges:
        level[line] ^= 1
        if line and level[0]:                   # SDA moves while SCL is high
            events.append(('stop' if level[1] else 'start', t))
            fall = bit = None
        elif not line and level[0]:
            bit = level[1]
        elif not line:
            if fall is not None and bit is not None:
                events.append(('bit', fall, t, bit))
            fall = t
    return events


def transfers(events):
    """[address, read, bytes, bits], bits as (t0, t1, level, number in the byte)."""
    found, now = [], None
    for kind, *event in events:
        if kind != 'bit':
            now = None
            if kind == 'start':
                now = []
                found.append(now)
        elif now is not None:
            now.append((*event, len(now) % 9))
    result = []
    for bits in found:
        values = [sum(b[2] << 7 - k for k, b in enumerate(bits[n:n + 8]))
                  for n in range(0, len(bits) - 7, 9)]
        if len(bits) > 8:
            result.append((values[0] >> 1, values[0] & 1, values[1:], bits))
    return result


def released(line, free):
    """The line, high during the spans in `free`."""
    level = out_ = line.first
    spans = iter(free + [(float('inf'), 0)])
    t0, t1 = next(spans)
    edges, toggles = [], set(line.edges)
    for t in sorted({t for s in free for t in s} | toggles):
        if t in toggles:
            level ^= 1
        while t >= t1 and t0 != float('inf'):
            t0, t1 = next(spans)
        if (1 if t0 <= t < t1 else level) != out_:
            out_ ^= 1
            edges.append(t)
    return Line(line.first, edges, line.length)


def without_device(sda, parts, address):
    """SDA as the controller alone would leave it: released wherever the device
    at this address had the line."""
    free = []
    for at, read, _, bits in parts:
        if at != address or bits[8][2]:         # not acknowledged
            continue
        for n, (t0, t1, _, k) in enumerate(bits):
            if n == 8 or n > 8 and (k < 8 if read else k == 8):
                free.append((t0, t1))
    return released(sda, free)


def decode(lines, rate):
    """What sigrok hears: one text for each transfer."""
    notes = oracle.decode('i2c', samples(lines, rate), rate, {'scl': 0, 'sda': 1},
                          annotations=True)
    said = []
    for _, _, (_, texts) in notes:
        text = texts[0]
        if text[:5] == 'Start':
            said.append([])
        elif said and (text[:7] in ('Address', 'Data re', 'Data wr') or text in ('ACK', 'NACK')):
            said[-1].append(text.replace('Address ', '').replace('Data ', ''))
    return [' '.join(x) for x in said if x]


def play(b, pins, lines, begin):
    """Puts the lines of a recording on the pins from `begin` on."""
    for pin, line in zip(pins, lines):
        if line.edges:
            times = line.edges + [line.length]
            b.play(pin, [(line.first ^ 1 ^ k & 1, t1 - t0)
                         for k, (t0, t1) in enumerate(zip(times, times[1:]))], at=begin + times[0])


def seen(b, pins, begin, length):
    """What was on the pins since then, as lines."""
    found = []
    for pin in pins:
        e = b.edges(pin, begin - 1)
        found.append(Line(e[0][1], [t - begin for t, _ in e[1:]], length))
    return found


def mdio(name):
    """The chip as the network transceiver at address 1. The host writes the
    registers that the recording shows. The filter on MDIO is in the README of
    the program."""
    r = Recording(name)
    mdc, line = shorten([r.line('MDC'), r.line('MDIO')], 500)[0]

    def decode(lines):
        notes = oracle.decode('mdio', samples(lines, 24e6), 24e6, {'mdc': 0, 'mdio': 1},
                              annotations=True)
        return [t[0] for _, _, (row, t) in notes if t[0][:6] in ('READ: ', 'WRITE:')]
    sigrok = decode([mdc, line])
    # The bits at the rises of MDC, and which of them the transceiver drives: in
    # a read the second bit of the turnaround and the data.
    rises = [t for k, t in enumerate(mdc.edges) if mdc.first ^ k & 1 == 0]
    bits = [line.first ^ bisect.bisect_right(line.edges, t) & 1 for t in rises]
    free, registers, k = [], {}, 0
    text = ''.join(map(str, bits))
    while (k := text.find('1' * 32 + '01', k)) >= 0:
        while text[k + 32] == '1':
            k += 1
        k += 32
        phy, reg, value = (int(text[k + a:k + b], 2) for a, b in ((4, 9), (9, 14), (16, 32)))
        if text[k + 2:k + 4] == '10' and phy == 1:
            registers.setdefault(reg, value)
            free.append((rises[k + 14] + .05, rises[k + 31] + .05))
        k += 32
    alone = released(line, free)
    b = Board(od=(SDA,))
    pins = ui(0), SDA
    for pin, x in zip(pins, (mdc, alone)):
        b.drive(pin, x.first)
    b.write(host.X_FILTER_UIO, [host.filter_words({host.in_pin_uio(1): 8})[1]])
    prog = b.load(1, 'mdio/mdio_phy.cham', 1 / 15, outs=(None, SDA), ins=pins, od=(SDA,),
                  in_base=1, in_right=False, out_base=1, out_right=False)
    b.write(prog.labels['want'], [0x41])
    b.write(prog.labels['regs'], [registers.get(n, 0) << 16 for n in range(32)])
    if 'SILENT' not in os.environ:
        b.start(1)
    b.wait_us(5)
    begin = b.us() + 5
    play(b, pins, (mdc, alone), begin)
    b.wait_us(mdc.length + 100)
    chip = decode(seen(b, pins, begin, mdc.length))
    b.close()
    return [mdc, line], chip, sigrok


def spi_target(name):
    """The chip as an SPI device. The host gives it the recorded answers."""
    r = Recording(name)
    names = {k.upper().replace('#', ''): k for k in r.names}
    if 'CLK' in names:
        lines = [r.line(names[n]) if n in names else None for n in ('CLK', 'MOSI', 'MISO', 'CS')]
    else:                                       # the README of spi_atmega32
        lines = [r.line(n) for n in '2013']
    lines[2] = lines[2] or Line(0, [], lines[0].length)
    lines = shorten(lines, 500)[0]

    def decode(lines):
        notes = oracle.decode('spi', samples(lines, 8e6), 8e6,
                              {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3}, annotations=True)
        both = [[t[0] for _, _, (row, t) in notes if row == n] for n in (1, 0)]
        return [' '.join(x) for x in zip(*both)]
    sigrok = decode(lines)
    b = Board()
    pins = ui(0), ui(1), ui(2)
    given = lines[0], lines[1], lines[3]
    for pin, x in zip(pins, given):
        b.drive(pin, x.first)
    b.load(1, 'spi_target/spi_target.cham', 1 / 15, outs=(None, None, out(0)),
           ins=(ui(0), ui(1), None, ui(2)), out_base=2, in_base=1, out_right=False,
           in_right=False, pull_bits=8, autopush=True, push_bits=8)
    answers = [int(x.split()[1], 16) for x in sigrok]
    b.put(1, answers[:2])
    b.start(1)
    b.wait_us(5)
    answers, heard = answers[2:], []
    begin = b.us() + 5
    play(b, pins, given, begin)
    while b.us() < begin + lines[0].length + 100:
        sent, got = b.levels(1)
        for _ in range(got):
            heard += b.read(host.engine_addr(1, host.RX_FIFO))
        if answers and sent < 2:
            b.write(host.engine_addr(1, host.TX_FIFO), [answers.pop(0)])
        elif not got:
            b.wait_us(5)
    clk, mosi, cs, miso = seen(b, (*pins, out(0)), begin, lines[0].length)
    b.close()
    chip = decode([clk, mosi, miso, cs])
    if [w & 255 for w in heard] != [int(x.split()[0], 16) for x in sigrok]:
        chip.append('error')
    return lines, chip, sigrok


def usable(name):
    """Whether the recording names its lines, and a device answers in it."""
    if os.path.getsize(os.path.join(DUMPS, name)) > 60_000:
        return False
    r = Recording(name)
    names = {k.lower(): k for k in r.names}
    if not r.rate or not {'scl', 'sda'} <= set(names):
        return False
    parts = transfers(walk(r.line(names['scl']), r.line(names['sda'])))
    return any(not bits[8][2] for _, _, _, bits in parts)


def i2c_target(name):
    r = Recording(name)
    names = {k.lower(): k for k in r.names}
    lines = shorten([r.line(names['scl']), r.line(names['sda'])], 500)[0]
    parts = transfers(walk(*lines))
    heard = [a for a, _, _, bits in parts if not bits[8][2]]
    address = max(set(heard), key=heard.count)
    # A read whose last byte was acknowledged takes one byte more from the host.
    answers = [v for a, read, values, bits in parts if a == address and read and not bits[8][2]
               for v in values + [0xff] * (len(bits) % 9 != 8
                                           and not bits[9 * len(values) + 8][2])]
    scl, sda = lines[0], without_device(lines[1], parts, address)
    with open(os.path.join(ROOT, 'programs', 'i2c_target', 'i2c_target.cham')) as f:
        text = f.read()
    for old, new in (('cmp x, 0xa0', address << 1), ('cmp x, 0xa1', address << 1 | 1)):
        assert text.count(old) == 1
        text = text.replace(old, f'cmp x, 0x{new:02x} ')
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'i2c_target.cham')
        with open(path, 'w') as f:
            f.write(text)
        b = Board(od=(SCL, SDA))
        b.drive(SCL, scl.first)
        b.drive(SDA, sda.first)
        b.load(1, path, 1 / 15, outs=(SCL, SDA), ins=(SCL, SDA), od=(SCL, SDA), in_base=1,
               in_right=False, autopush=False, out_base=1, out_right=False, pull_bits=8)
    if 'SILENT' not in os.environ:              # a control: the chip does not answer
        b.start(1)
    b.wait_us(5)
    for word in answers[:2]:
        b.put(1, [word])
    answers, begin, written = answers[2:], b.us() + 5, []
    play(b, (SCL, SDA), (scl, sda), begin)
    while b.us() < begin + scl.length + 500:
        sent, got = b.levels(1)
        for _ in range(got):
            written += b.read(host.engine_addr(1, host.RX_FIFO))
        if answers and sent < 2:
            # As many as fit in one SPI message, or a fast read runs dry.
            b.write(host.engine_addr(1, host.TX_FIFO), answers[:2 - sent])
            answers = answers[2 - sent:]
        elif not got:
            b.wait_us(1)
    pads = seen(b, (SCL, SDA), begin, scl.length)
    b.close()
    # The host has every byte that was written to the device.
    wanted = [v for a, read, values, bits in parts if a == address and not read
              and not bits[8][2] for v in values]
    rate = max(r.rate, 8e6)
    chip, sigrok = decode(pads, rate), decode(lines, rate)
    if [w & 255 for w in written if w < 0x200] != wanted:
        chip.append('error')
    return lines, chip, sigrok
