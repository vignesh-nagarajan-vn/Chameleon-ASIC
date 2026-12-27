#!/usr/bin/env python3
"""Faults in sigrok's protocol decoders, shown without Chameleon.

Every case builds the waveform of a message from the document of the part,
writes it as a sigrok capture, decodes it and compares the text with what the
document says. No file of the chip is read. docs/decoder-faults.md explains
the cases.

    python3 scripts/decoder_faults.py                   # with pysigrok
    python3 scripts/decoder_faults.py --cli sigrok-cli  # with the real tool
    python3 scripts/decoder_faults.py --out DIR         # keep the captures

Set SIGROKDECODE_DIR to try a changed decoder with the real tool.
"""

import argparse
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
HALF = 5                # samples in half a bit


# ---- Waveforms. A sample is an integer; bit k is channel k.

def spi(messages):
    """Mode 0, most significant bit first. A message is a list of bytes, or
    of (mosi, miso) pairs. Channels: clk 0, mosi 1, miso 2, cs 3 (active low)."""
    out = [0b1000] * 4 * HALF
    for message in messages:
        out += [0b0000] * HALF
        for item in message:
            mosi, miso = item if isinstance(item, tuple) else (item, 0)
            for i in range(7, -1, -1):
                bits = (mosi >> i & 1) << 1 | (miso >> i & 1) << 2
                out += [bits] * HALF + [bits | 1] * HALF
        out += [0b0000] * HALF + [0b1000] * 4 * HALF
    return out


def i2c(parts):
    """`parts` is a list of byte lists. Each one begins with a START, the
    last one ends with a STOP. A part is (bytes, last_ack): the last byte of a
    read has no acknowledge. Channels: scl 0, sda 1."""
    out = [0b11] * 4 * HALF
    for n, (data, last_ack) in enumerate(parts):
        if n:
            out += [0b10] * HALF + [0b11] * HALF        # repeated START
        out += [0b01] * HALF + [0b00] * HALF
        for k, byte in enumerate(data):
            nack = 1 if k == len(data) - 1 and not last_ack else 0
            for bit in [byte >> i & 1 for i in range(7, -1, -1)] + [nack]:
                v = bit << 1
                out += [v] * HALF + [v | 1] * HALF + [v] * HALF
    return out + [0b00] * HALF + [0b01] * HALF + [0b11] * 4 * HALF


def uart(lines):
    """8N1, ten samples for a bit. `lines` is a list of (channel, bytes),
    sent one after another; channels: rx 0, tx 1."""
    out = [0b11] * 40
    for channel, data in lines:
        for byte in data:
            for bit in [0] + [byte >> i & 1 for i in range(8)] + [1]:
                out += [0b11 if bit else 0b11 & ~(1 << channel)] * 10
        out += [0b11] * 40
    return out


SPI = ('spi', {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3}, {}, 1_000_000)
I2C = ('i2c', {'scl': 0, 'sda': 1}, {}, 1_000_000)
UART = ('uart', {'rx': 0, 'tx': 1}, {'baudrate': 100_000}, 1_000_000)


def xfp_memory():
    """Bytes 0 to 109 of an XFP module: a high alarm for AUX 1 and a laser
    that takes 6 mA. INF-8077i 4.5, table 35 and section 5.6."""
    m = [0] * 110
    m[0] = 0x06                             # XFP
    m[42:44] = [0x0C, 0xE4]                 # AUX 1 high alarm, 3300
    m[100:102] = [0x0B, 0xB8]               # TX bias, 3000 steps of 2 uA
    return m


# ---- Cases: name, decoder, bus, waveform, text the document asks for.

CASES = [
    ('rfm12-frequency', 'rfm12', SPI,
     lambda: spi([[0xA6, 0x40]]),
     ['F = 1600.0000']),
    ('rfm12-pattern', 'rfm12', SPI,
     lambda: spi([[0xCA, 0x81], [0xCE, 0xD4]]),
     ['Pattern: 0x2DD4']),
    ('rfm12-deviation', 'rfm12', SPI,
     lambda: spi([[0x98, 0x10]]),
     ['FSK frequency delta: 30kHz']),
    ('nrf905-channel', 'nrf905', SPI,
     lambda: spi([[0x82, 0x75]]),
     ['CHN = 117']),
    ('xfp-aux', 'xfp', I2C,
     lambda: i2c([([0xA0, 0x00], True), ([0xA1] + xfp_memory(), False)]),
     ['AUX 1 high alarm: 3300']),
    ('xfp-bias', 'xfp', I2C,
     lambda: i2c([([0xA0, 0x00], True),
                  ([0xA1] + [0] * 42 + [0, 0] + xfp_memory()[44:], False)]),
     ['TX bias current: 6.0 mA']),
    ('amulet-byte', 'amulet_ascii', UART,
     lambda: uart([(1, b'\xD0' + b'01'), (0, b'\xE0' + b'0138')]),
     ['Address: 0x01', 'Value: 0x38']),
    ('amulet-word', 'amulet_ascii', UART,
     lambda: uart([(1, b'\xD1' + b'03'), (0, b'\xE1' + b'0310E8')]),
     ['Address: 0x03', 'Value: 0x10E8']),
    ('amulet-set', 'amulet_ascii', UART,
     lambda: uart([(1, b'\xD6' + b'7602C9'), (0, b'\xE6' + b'7602C9')]),
     ['Value: 0x02c9', 'Value: 0x02c9']),
    ('mlx90614-read', 'mlx90614', I2C,
     lambda: i2c([([0xB4, 0x07], True), ([0xB5, 0xD2, 0x3A, 0x00], False)]),
     ['Temperature: 301.16 K']),
    ('avr_isp-empty', 'avr_isp', SPI,
     lambda: spi([[(b, 0xFF) for b in (0xAC, 0x53, 0x00, 0x00,
                                       0x30, 0x00, 0x00, 0x00)]]),
     ['Vendor code: 0xff', 'Vendor code was not 0x1e']),
    ('mxc6225xu-read', 'mxc6225xu', I2C,
     lambda: i2c([([0x2A, 0x00], True), ([0x2B, 0xFB, 0x40], False)]),
     ['XOUT: -5', 'YOUT: 64']),
    ('mxc6225xu-write', 'mxc6225xu', I2C,
     lambda: i2c([([0x2A, 0x04, 0x80], True)]),
     ['PD = 1']),
]


# ---- Decoding.

def write_capture(path, samples, samplerate, channels):
    names = sorted(channels, key=channels.get)
    meta = ('[global]\nsigrok version=0.5.2\n\n[device 1]\n'
            'capturefile=logic-1\ntotal probes=%d\nsamplerate=%d Hz\n'
            'total analog=0\n' % (len(names), samplerate)
            + ''.join('probe%d=%s\n' % (i + 1, n) for i, n in enumerate(names))
            + 'unitsize=1\n')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in (('version', '2'), ('metadata', meta),
                           ('logic-1-1', bytes(samples))):
            info = zipfile.ZipInfo(name, (2026, 12, 27, 0, 0, 0))
            z.writestr(info, data)


def command(cli, capture, decoder, bus):
    lower, channels, options, _ = bus
    spec = ':'.join([lower] + ['%s=%s' % (c, c) for c in channels]
                    + ['%s=%s' % kv for kv in options.items()])
    return [cli, '-i', str(capture), '-P', spec + ',' + decoder,
            '-A', decoder]


def with_cli(cli, capture, decoder, bus, _samples):
    r = subprocess.run(command(cli, capture, decoder, bus), text=True,
                       capture_output=True, encoding='utf-8')
    prefix = decoder + '-1: '
    lines = [s[len(prefix):] for s in r.stdout.splitlines()
             if s.startswith(prefix)]
    err = [s for s in r.stderr.splitlines() if 'Error' in s]
    return lines, err[0].strip() if err else ''


def with_pysigrok(_cli, _capture, decoder, bus, samples):
    sys.path.insert(0, str(ROOT / 'tools'))
    from chameleon import oracle
    lower, channels, options, rate = bus
    out = oracle.decode(lower, samples, rate, channels, options)
    try:
        ann = oracle.decode_stacked(decoder, out, annotations=True)
    except Exception as e:                      # the fault itself
        return [], '%s: %s' % (type(e).__name__, e)
    return [text for _, _, (_, (text, *_)) in ann], ''


def missing(lines, wanted):
    """The wanted texts that are not in the output, each used once."""
    left, gone = list(lines), []
    for w in wanted:
        hit = next((s for s in left if w in s), None)
        if hit is None:
            gone.append(w)
        else:
            left.remove(hit)
    return gone


def run(names=(), cli=None, out=None):
    """Yields (name, wanted, lines, error, missing) for every case."""
    runner = with_cli if cli else with_pysigrok
    with tempfile.TemporaryDirectory() as tmp:
        where = pathlib.Path(out or tmp)
        where.mkdir(parents=True, exist_ok=True)
        for name, decoder, bus, wave, wanted in CASES:
            if names and not any(name.startswith(n) for n in names):
                continue
            samples = wave()
            capture = where / (name + '.sr')
            write_capture(capture, samples, bus[3], bus[1])
            lines, err = runner(cli, capture, decoder, bus, samples)
            yield name, wanted, lines, err, missing(lines, wanted)


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('names', nargs='*', help='cases, or how they begin')
    p.add_argument('--cli', help='path of sigrok-cli')
    p.add_argument('--out', help='folder for the captures')
    p.add_argument('--fixed', action='store_true',
                   help='fail if a fault is still there (for a patch)')
    a = p.parse_args()
    if a.cli and not shutil.which(a.cli):
        p.error('%s not found' % a.cli)
    faults = 0
    for name, wanted, lines, err, gone in run(a.names, a.cli, a.out):
        print('== ' + name)
        for s in lines or ['(no output)']:
            print('   prints     ' + s)
        if err:
            print('   stops with ' + err)
        for w in wanted:
            print('   document   ' + w)
        print('   ' + ('FAULT' if gone else 'right'))
        faults += bool(gone)
    print('%d with a fault' % faults)
    return 1 if a.fixed and faults else 0


if __name__ == '__main__':
    sys.exit(main())
