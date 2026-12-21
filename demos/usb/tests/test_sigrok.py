"""sigrok's usb_signalling and usb_packet decoders, written by others, judge
the packets the link layer puts on the wire: PIDs, fields, data bytes and
both CRCs."""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'tools'))

from usbsim import link  # noqa: E402

try:
    import sigrokdecode as srd  # noqa: E402
    from chameleon import oracle  # noqa: E402
except ImportError:  # pysigrok not installed
    oracle = None

OVERSAMPLE = 8
RATE = 1.5e6 * OVERSAMPLE


def sigrok_packets(symbols):
    samples = []
    for dp, dm in [link.J] * 4 + symbols + [link.J] * 4:
        samples += [dp | dm << 1] * OVERSAMPLE
    bits = oracle.decode('usb_signalling', samples, RATE, {'dp': 0, 'dm': 1},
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
    return out


@pytest.mark.skipif(oracle is None, reason='pysigrok not installed')
@pytest.mark.parametrize('seed', range(25))
def test_sigrok_reads_tokens_and_data(seed):
    rng = random.Random(seed)
    addr, endp = rng.randrange(128), rng.randrange(16)
    data = [rng.choice([0xFF, rng.randrange(256)]) for _ in range(rng.randrange(9))]
    symbols = (link.encode(link.token(rng.choice(link.TOKENS), addr, endp)) + [link.J] * 3
               + link.encode(link.data_packet(link.DATA1, data)) + [link.J] * 3
               + link.encode(link.handshake(link.ACK)))
    out = sigrok_packets(symbols)
    kinds = [d[0] for d in out]
    assert 'CRC5 ERROR' not in kinds and 'CRC16 ERROR' not in kinds, out
    packets = [d[1] for d in out if d[0] == 'PACKET']
    assert len(packets) == 3, out
    token, datap, hs = packets
    assert token[0] == 'TOKEN' and token[2][2:4] == [addr, endp]
    assert datap[:2] == ['DATA', 'DATA1'] and datap[2][2] == data
    assert hs[:2] == ['HANDSHAKE', 'ACK']


@pytest.mark.skipif(oracle is None, reason='pysigrok not installed')
def test_sigrok_catches_a_wrong_crc():
    """The check must be able to fail: a packet with a corrupted CRC16."""
    packet = link.data_packet(link.DATA0, [1, 2, 3])
    packet[-1] ^= 0x40
    kinds = [d[0] for d in sigrok_packets(link.encode(packet))]
    assert 'CRC16 ERROR' in kinds
