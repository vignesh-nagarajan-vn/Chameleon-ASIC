"""sigrok's USB decoders read what was on the shared pair.

pins.SharedPair keeps every change of D+ and D-. This turns them into
samples and runs sigrok's usb_signalling and usb_packet decoders (written
by others) over the whole bus, host and chip packets alike.
"""

import sigrokdecode as srd

from chameleon import oracle
from usbsim import link

STEP = 5                     # clocks per sample: 12 MHz, 8 samples a bit
RATE = 60e6 / STEP


def samples(edges, end):
    out = []
    for (c0, (dp, dm)), (c1, _) in zip(edges, edges[1:] + [(end, None)]):
        n = c1 // STEP - c0 // STEP
        out += [dp | dm << 1] * n
    return out


def decode(edges, end):
    """(packets as byte lists, sigrok's error annotations)."""
    bits = oracle.decode('usb_signalling', samples(edges, end), RATE, {'dp': 0, 'dm': 1},
                         {'signalling': 'low-speed'})
    cls = oracle.get_decoder('usb_packet')
    dec = cls()
    dec.options = {o['id']: o['default'] for o in getattr(cls, 'options', ())}
    dec.options['signalling'] = 'low-speed'
    out = []
    dec.add_callback(srd.OUTPUT_PYTHON, None, lambda s, e, d: out.append(d))
    dec.reset()
    dec.metadata(srd.SRD_CONF_SAMPLERATE, RATE)
    dec.start()
    for s, e, d in bits:
        dec.decode(s, e, d)
    errors = [d for d in out if 'ERROR' in d[0]]
    pids = [d[1][1] for d in out if d[0] == 'PACKET']
    return pids, errors


def pid_names(packets):
    return [link.PID_NAMES[p[0]] for p in packets]
