"""Hands a recorded on-off signal to rtl_433 and multimon-ng, as they get it
from a radio: rtl_433 as a list of pulses in its own text format, multimon-ng
as audio samples."""

import json
import os
import struct
import subprocess
import tempfile


def rtl_433(pulses, decoder=None):
    """[(level, us)] -> the messages of rtl_433, one dict each. Without
    `decoder` (its number) all of the default decoders listen."""
    pulses = list(pulses)
    while pulses and not pulses[0][0]:
        pulses.pop(0)
    lines = [';pulse data', ';version 1', ';timescale 1us', ';ook %d pulses' % (len(pulses) // 2),
             ';freq1 433920000', ';samplerate 1000000 Hz', ';sampledepth 8 bits']
    lines += ['%d %d' % (round(a[1]), round(b[1])) for a, b in zip(pulses[::2], pulses[1::2])]
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'chip.ook')
        with open(path, 'w') as f:
            f.write('\n'.join(lines + [';end', '']))
        cmd = ['rtl_433', '-c', '/dev/null', '-r', path, '-F', 'json']
        if decoder is not None:
            cmd += ['-R', str(decoder)]
        done = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return [json.loads(x) for x in done.stdout.splitlines() if x.startswith('{')]


def rtl_433_version():
    done = subprocess.run(['rtl_433', '-V'], capture_output=True, text=True)
    return ' '.join((done.stdout + done.stderr).split()[:3])


def multimon(samples, demodulator, *options, rate=22050):
    """Samples from -1 to 1 -> the text multimon-ng prints."""
    raw = b''.join(struct.pack('<h', max(-32767, min(32767, round(v * 32767)))) for v in samples)
    done = subprocess.run(['multimon-ng', '-q', '-a', demodulator, *options, '-t', 'raw', '-'],
                          input=raw, capture_output=True, check=True)
    return done.stdout.decode('latin-1')


def multimon_version():
    done = subprocess.run(['multimon-ng', '-h'], capture_output=True, text=True)
    return (done.stdout + done.stderr).splitlines()[0].strip()
