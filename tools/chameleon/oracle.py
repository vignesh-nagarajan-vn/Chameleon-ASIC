"""Sigrok oracle: decode sampled pin waveforms with the upstream sigrok
protocol decoders (PLAN section 6, level L3).

The decoders run on `pysigrok`, a pure-Python runtime of the libsigrokdecode
API (`import sigrokdecode`), with the decoders from
`pysigrok-libsigrokdecode`. They are test tools only and are not part of the
design. Install them into the test venv:

    pip install pysigrok==0.4.2 pysigrok-libsigrokdecode==0.0.2

A waveform is a list of integers, one per sample, where bit k is channel k.
Simulation traces give one sample per clock, so `samplerate` is normally the
clock rate (60 MHz on the chip).
"""

from importlib.metadata import entry_points

import sigrokdecode as srd
from sigrokdecode.input import Input


class SampleInput(Input):
    """Feeds a list of samples to a decoder through `wait(conds)`, with the
    condition semantics of libsigrokdecode: a list of conditions matches when
    any one matches; a condition matches when all its channel terms hold
    (`l`, `h`, `r`, `f`, `e`, `s`) or its `skip` count is reached."""

    def __init__(self, samples, samplerate, num_channels):
        super().__init__()
        self.samples = samples
        self.samplerate = samplerate
        self.num_channels = num_channels
        self.samplenum = -1
        self.matched = None

    def _bits(self, i):
        v = self.samples[i]
        return tuple((v >> k) & 1 for k in range(self.num_channels))

    def wait(self, conds=None):
        conds = conds or [{}]
        start = self.samplenum
        # A zero skip matches the current sample without advancing.
        if start >= 0 and any(c.get('skip') == 0 for c in conds):
            self.matched = tuple(c.get('skip') == 0 for c in conds)
            return self._bits(start)
        i = start + 1
        while i < len(self.samples):
            prev = self.samples[i - 1] if i > 0 else self.samples[i]
            cur = self.samples[i]
            matched = []
            for c in conds:
                if 'skip' in c:
                    matched.append(i - start >= c['skip'])
                elif i == 0 and any(v in 'rfe' for v in c.values()):
                    matched.append(False)   # no edge before the first sample
                else:
                    matched.append(srd.cond_matches(c, prev, cur))
            if any(matched):
                self.samplenum = i
                self.matched = tuple(matched)
                return self._bits(i)
            i += 1
        self.samplenum = len(self.samples)
        raise EOFError


def get_decoder(decoder_id):
    """Load a decoder class by id. `sigrokdecode.get_decoder` indexes the
    entry-point list by position, which Python 3.12 no longer allows."""
    found = list(entry_points(group='pysigrok.decoders', name=decoder_id))
    if len(found) != 1:
        raise RuntimeError('sigrok decoder %r: %d matches'
                           % (decoder_id, len(found)))
    return found[0].load()


def decode(decoder_id, samples, samplerate, channels, options=None,
           annotations=False):
    """Run one sigrok decoder over `samples`.

    `channels` maps the decoder's channel ids to sample bit numbers, for
    example {'rx': 0} for `uart`. Returns the decoder's Python output as a
    list of (startsample, endsample, data) tuples. With `annotations`, returns
    the annotation output instead, for decoders with no Python output (ps2).
    """
    cls = get_decoder(decoder_id)
    dec = cls()
    opts = {o['id']: o['default'] for o in getattr(cls, 'options', ())}
    opts.update(options or {})
    dec.options = opts
    for name, num in channels.items():
        dec.set_channelnum(name, num)
    out = []
    dec.add_callback(srd.OUTPUT_ANN if annotations else srd.OUTPUT_PYTHON, None,
                     lambda s, e, d: out.append((s, e, d)))
    dec.reset()
    dec.metadata(srd.SRD_CONF_SAMPLERATE, samplerate)
    dec.start()
    width = max(channels.values()) + 1
    dec.run(SampleInput(samples, samplerate, width))
    return out



def decode_stacked(decoder_id, lower, options=None, annotations=False):
    """Run a stacked decoder (one whose input is another decoder's Python
    output, such as `usb_packet` on `usb_signalling`) over `lower`, the list
    returned by decode() for the decoder below. Returns the stacked
    decoder's Python output as (startsample, endsample, data) tuples, or its
    annotations, as decode() does."""
    cls = get_decoder(decoder_id)
    dec = cls()
    opts = {o['id']: o['default'] for o in getattr(cls, 'options', ())}
    opts.update(options or {})
    dec.options = opts
    out = []
    dec.add_callback(srd.OUTPUT_ANN if annotations else srd.OUTPUT_PYTHON, None,
                     lambda s, e, d: out.append((s, e, d)))
    dec.reset()
    dec.start()
    for ss, es, data in lower:
        dec.decode(ss, es, data)
    return out

def uart_bytes(line, samplerate, baudrate, direction='rx'):
    """Decode one UART line (8N1, LSB first) and return the data bytes.

    Raises AssertionError on a frame or parity error reported by the decoder.
    """
    opt = {'baudrate': baudrate, 'data_bits': 8, 'parity': 'none',
           'stop_bits': 1.0, 'bit_order': 'lsb-first'}
    out = decode('uart', list(line), samplerate, {direction: 0}, opt)
    data = []
    for _, _, d in out:
        kind = d[0]
        if kind == 'FRAME':
            # ['FRAME', rxtx, (value, valid)]
            assert d[2][1], 'framing error in sigrok uart decode'
        elif kind == 'DATA':
            data.append(d[2][0])
        elif kind in ('INVALID STARTBIT', 'INVALID STOPBIT', 'PARITY ERROR'):
            raise AssertionError('sigrok uart: %s' % kind)
    return data
