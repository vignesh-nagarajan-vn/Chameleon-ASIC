"""Bench for the public-draw chip tests (docs/draw). It adds to blind_bench.py:

- decoder stacks (`stack`), with the annotations of the top decoder;
- links: the SPI, I2C and UART programs of the library, set up and driven as a
  host does it, so that a test holds only the words of its protocol;
- partners written from the link standards: an SPI device in any mode, an I2C
  target (NXP UM10204) and a UART sender. They share no code with the programs.

BLIND_SEED picks the random data. DRAW_SKEW makes every time a partner waits
longer by that fraction, for a sender clock that is off: DRAW_SKEW=0.01.
"""

import os

import cocotb
import sigrokdecode as srd
from cocotb.triggers import ClockCycles

from blind_bench import Bench, annotations, bidir, out, rng, ui  # noqa: F401
from chameleon import host, oracle

SKEW = float(os.environ.get('DRAW_SKEW', '0'))


class DrawBench(Bench):
    async def wait(self, us):
        await super().wait(us * (1 + SKEW))


def bits(value, n):
    """The n low bits of a number, highest first."""
    return [value >> (n - 1 - k) & 1 for k in range(n)]


def number(bit_list):
    """The inverse of bits()."""
    value = 0
    for b in bit_list:
        value = value << 1 | b
    return value


def stack(layers, samples, rate, channels, both=False):
    """Run decoders on top of each other. `layers` lists (sigrok id, options)
    from the bottom up; the bottom one reads `samples` and `channels`. Returns
    the annotations [(start, end, [class, texts])] of the top decoder. With
    `both`, a pair: annotations and Python output."""
    (first, options), *rest = layers
    data = oracle.decode(first, samples, rate, channels, options)
    if not rest:
        ann = oracle.decode(first, samples, rate, channels, options, annotations=True)
        return (ann, data) if both else ann
    for ident, options in rest:
        cls = oracle.get_decoder(ident)
        dec = cls()
        dec.options = {o['id']: o['default'] for o in getattr(cls, 'options', ())}
        dec.options.update(options)
        ann, up = [], []
        dec.add_callback(srd.OUTPUT_ANN, None, lambda s, e, d, a=ann: a.append((s, e, d)))
        dec.add_callback(srd.OUTPUT_PYTHON, None, lambda s, e, d, u=up: u.append((s, e, d)))
        dec.reset()
        if hasattr(dec, 'metadata'):
            dec.metadata(srd.SRD_CONF_SAMPLERATE, rate)
        dec.start()
        for ss, es, d in data:
            dec.decode(ss, es, d)
        data = up
    return (ann, data) if both else ann


def texts(ann, *kinds):
    """The longest text of each annotation, all classes or the given ones."""
    return [d[1][0] for _, _, d in ann if not kinds or d[0] in kinds]


def named(ident, ann, *names):
    """[(class name, longest text)] of a decoder's annotations, all classes or
    the named ones."""
    title = [a[0] for a in oracle.get_decoder(ident).annotations]
    found = [(title[d[0]], d[1][0]) for _, _, d in ann]
    return [f for f in found if not names or f[0] in names]


def refused(check, *args, **kwargs):
    """The negative control: `check` must raise AssertionError. Returns the
    message, for the log."""
    try:
        check(*args, **kwargs)
    except AssertionError as error:
        return str(error)[:200]
    raise RuntimeError('the check accepted wrong data')


# SPI.

SCK, MOSI, MISO, CS = (bidir(k) for k in range(4))
SPI_PINS = (SCK, MOSI, MISO, CS)
SPI_CHANNELS = {'clk': 0, 'mosi': 1, 'miso': 2, 'cs': 3}


def pull_up(b, *pins):
    """A pull-up on lines that nobody drives before the program starts."""
    b.od.update({p: 1 for p in pins})
    b._update()


class SpiLink:
    """programs/spi_controller/spi_stream on one engine: SPI mode 0, highest
    bit first, any number of bytes under one CS_N."""

    def __init__(self, bench, engine=1):
        self.b, self.engine = bench, engine

    async def open(self, mhz=1.0, pins=SPI_PINS):
        self.pins = pins
        sck, mosi, miso, cs = pins
        pull_up(self.b, cs)
        await self.b.load(self.engine, 'spi_controller/spi_stream.cham', 1 / (3 * mhz),
                          outs=(sck, mosi, None, cs), ins=(None, None, miso, None),
                          out_right=False, in_right=False, autopush=True, push_bits=8,
                          out_base=1, in_base=2)
        await self.b.start(self.engine)
        return self

    @staticmethod
    def words(data):
        return [len(data) - 1 << 16] + [byte << 24 for byte in data]

    async def many(self, frames):
        """Frames queued back to back; the bytes read for each of them."""
        frames = [list(f) for f in frames]
        cocotb.start_soon(self.b.put(self.engine, [w for f in frames for w in self.words(f)]))
        got = await self.b.get(self.engine, sum(map(len, frames)))
        await ClockCycles(self.b.dut.clk, 60)
        result = []
        for f in frames:
            result.append(got[:len(f)])
            got = got[len(f):]
        return result

    async def xfer(self, data):
        return (await self.many([data]))[0]


async def spi_device(b, reply, pins=SPI_PINS, cpol=0, cpha=0, active=0, delay=0.02):
    """An SPI device, highest bit first. `reply(got)` is called when it is
    selected (got = []) and after each byte with all bytes so far, and returns
    the next byte to send, or None to let go of MISO. `reply(None)` tells the
    end of the selection. MISO changes `delay` us after the edge."""
    sck, mosi, miso, cs = pins
    rising = cpol == cpha                      # the edge that samples
    while True:
        await b.until(cs, active)
        got, shift, send = [], [], reply([])
        level = b.pin(sck)

        async def put(k):
            if delay:
                await b.wait(delay)
            b.drive(miso, None if send is None else send >> (7 - k) & 1)
        if not cpha:
            await put(0)
        while b.pin(cs) == active:
            await b.changed.wait()
            now = b.pin(sck)
            if now == level or b.pin(cs) != active:
                continue
            level = now
            if bool(now) == rising:
                shift.append(b.pin(mosi))
                if len(shift) == 8:
                    got.append(number(shift))
                    shift, send = [], reply(got)
            elif not (cpha == 0 and not shift and not got):
                await put(len(shift))
        b.drive(miso, None)
        assert not shift, 'CS_N rose in the middle of a byte'
        reply(None)


# I2C.

SCL, SDA = bidir(0), bidir(1)
I2C_PINS = (SCL, SDA)
I2C_CHANNELS = {'scl': 0, 'sda': 1}


class I2cLink:
    """programs/i2c_controller/i2c_transfer on one engine."""

    def __init__(self, bench, engine=1):
        self.b, self.engine = bench, engine

    async def open(self, khz=400, pins=I2C_PINS):
        scl, sda = pins
        await self.b.load(self.engine, 'i2c_controller/i2c_transfer.cham', 1000 / khz / 8,
                          outs=pins, ins=pins, out_right=False, in_right=False,
                          pull_bits=16, out_base=1, in_base=1)
        await self.b.start(self.engine)
        return self

    @staticmethod
    def write(address, data, stop=True):
        """Words: START, address, bytes, STOP."""
        frame = [address << 1] + list(data)
        return [host.i2c_transfer_write(v, start=k == 0, stop=stop and k == len(frame) - 1)
                for k, v in enumerate(frame)]

    @staticmethod
    def read(address, count):
        """Words: (repeated) START, address, `count` bytes, NACK, STOP."""
        return [host.i2c_transfer_write(address << 1 | 1, start=True)] + [
            host.i2c_transfer_read(k < count - 1, stop=k == count - 1) for k in range(count)]

    async def run(self, words):
        """[(byte, acked)] of every word."""
        cocotb.start_soon(self.b.put(self.engine, words))
        got = await self.b.get(self.engine, len(words))
        await self.b.wait(5)
        return [host.i2c_transfer_result(w) for w in got]


class I2cRegs:
    """An I2C device with a register pointer. Override what differs."""

    def __init__(self, address, regs, wrap=256):
        self.addresses = (address,) if isinstance(address, int) else tuple(address)
        self.regs, self.wrap, self.pointer = list(regs), wrap, 0
        self.first = True

    def start(self, address, read):
        self.first = not read
        return address in self.addresses

    def wrote(self, byte):
        """A byte from the controller. Returns True to acknowledge it."""
        if self.first:
            self.first, self.pointer = False, byte % self.wrap
        else:
            self.regs[self.pointer] = byte
            self.pointer = (self.pointer + 1) % self.wrap
        return True

    def send(self):
        byte = self.regs[self.pointer]
        self.pointer = (self.pointer + 1) % self.wrap
        return byte

    def stop(self):
        pass


async def i2c_device(b, dev, pins=I2C_PINS, hold=0.05):
    """An I2C target: `dev` as I2cRegs. SDA changes `hold` us after SCL falls."""
    scl, sda = pins
    old, mode, count, shift, nack = (1, 1), None, 0, 0, False

    async def put(level):
        await b.wait(hold)
        b.drive(sda, level)
    while True:
        await b.changed.wait()
        now = (b.pin(scl), b.pin(sda))
        (pc, pd), (c, d) = old, now
        old = now
        if pc and c and pd != d:
            b.drive(sda, None)
            if d:
                if mode is not None:
                    dev.stop()
                mode = None
            else:
                mode, count, shift = 'address', 0, 0
        elif mode is None or pc == c:
            continue
        elif c:
            if count < 8:
                shift = shift << 1 | d
            else:
                nack = bool(d)
            count += 1
        elif count == 8:
            if mode == 'address':
                read = shift & 1
                if not dev.start(shift >> 1, read):
                    mode = None
                    continue
                mode, nack = ('read' if read else 'write'), False
                await put(0)
                count = 8
            elif mode == 'write':
                await put(0 if dev.wrote(shift) else None)
            else:
                await put(None)
            old = (b.pin(scl), b.pin(sda))
        elif count == 9:
            count, shift = 0, 0
            if mode == 'write':
                await put(None)
            elif nack:
                mode = 'done'
                await put(None)
            else:
                byte = dev.send()
                await put(None if byte >> 7 & 1 else 0)
            old = (b.pin(scl), b.pin(sda))
        elif mode == 'read' and count:
            await put(None if byte >> (7 - count) & 1 else 0)
            old = (b.pin(scl), b.pin(sda))


# UART.

UART_TX, UART_RX = out(0), ui(0)


class UartLink:
    """programs/uart_tx on engine 0 and programs/uart_rx on engine 2, 8N1."""

    def __init__(self, bench):
        self.b = bench

    async def open(self, baud, tx=UART_TX, rx=UART_RX):
        self.bit = 1e6 / baud
        await self.b.load(0, 'uart_tx/uart_tx.cham', self.bit / 2, outs=(tx,), pull_bits=8)
        await self.b.load(2, 'uart_rx/uart_rx.cham', self.bit / 4, base=0x40, ins=(rx,),
                          autopush=True)
        self.b.drive(rx, 1)
        await self.b.start(0, 2)
        await self.b.wait(5 * self.bit)        # a decoder needs an idle line first
        return self

    async def send(self, data):
        """Bytes from the chip, and the wait until the last one is out."""
        await self.b.put(0, list(data))
        await self.b.wait(33 * self.bit)

    def receive(self, count):
        """Start reading `count` bytes. Await the result after the sender is
        done: the RX FIFO holds only 2, so the host has to read meanwhile.
        At 60 MHz the host keeps up to about 300 kbaud."""
        return cocotb.start_soon(self.b.get(2, count))


async def uart_sender(b, pin, baud, data, gap=0, parity=None, stop=1):
    """A partner's UART: start bit, 8 data bits lowest first, parity, stop."""
    bit = 1e6 / baud
    for byte in data:
        frame = [0] + [byte >> k & 1 for k in range(8)]
        if parity is not None:
            frame.append(byte.bit_count() + (parity == 'odd') & 1)
        for level in frame:
            b.drive(pin, level)
            await b.wait(bit)
        b.drive(pin, 1)
        await b.wait(bit * (stop + gap))


def uart_options(baud, **more):
    return {'baudrate': round(baud), 'data_bits': 8, 'parity': 'none', 'stop_bits': 1.0,
            'bit_order': 'lsb-first', **more}
