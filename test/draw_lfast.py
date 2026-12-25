"""LFAST frames for the public-draw tests: the chip as sender and receiver,
and a bench sender written from the frame format."""

from draw_bench import bits, out, ui
from chameleon import host

LINE_TX, LINE_RX = out(0), ui(0)
BIT = 0.2                                      # us, 5 Mbit/s
RATE = 120e6
SYNC = 0xA84B
SIZES = {1: 0, 4: 1, 8: 2, 12: 3, 16: 4, 32: 5, 64: 6, 36: 7}


def frame(channel, payload, cts=0, sleep=0):
    """The bits of a frame: sync, size, channel, CTS, payload, sleep bit."""
    out = bits(SYNC, 16) + bits(SIZES[len(payload)], 3) + bits(channel, 4) + [cts]
    for v in payload:
        out += bits(v, 8)
    return out + [sleep]


class LfastLink:
    """lfast_tx on engine 1 with lane 0, lfast_rx on engine 2 with lane 1."""

    def __init__(self, bench):
        self.b, self.where = bench, 0

    async def open(self, tx=LINE_TX, rx=LINE_RX):
        spi = self.b.spi
        self.tx = await self.b.load(1, 'lfast/lfast_tx.cham', 1 / 15, base=0x100)
        self.rx = await self.b.load(2, 'lfast/lfast_rx.cham', 1 / 15, base=0)
        await spi.write(self.rx.labels['ring'], [0] * 129)
        await spi.write(host.xbar_out_addr(tx), [host.route(host.src_lane(0))])
        await spi.write(host.X_LANE_IN, [host.lane_input_selects(
            lane1_p=host.in_pin_ui(rx - 16) if rx >= 16 else host.in_pin_uio(rx - 8))])
        for lane in (0, 1):
            for offset, word in ((host.L_DIV, 12 << 8), (host.L_CTRL, host.lane_ctrl(idle_bits=20)),
                                 (host.L_SYNC, host.lane_sync(SYNC, 16))):
                await spi.write(host.lane_addr(lane, offset), [word])
        await self.b.start(2, 1)
        await self.b.wait(5)
        self.b.begin = self.b.us()                 # the line is low from here on
        return self

    async def send(self, frames):
        """Frames back to back, at least 8 bits of pause between them."""
        words = []
        for f in frames:
            full = f + [0] * (32 - len(f) % 32)
            if len(full) - len(f) < 8:
                full += [0] * 32
            words += [sum(v << k for k, v in enumerate(full[n:n + 32]))
                      for n in range(0, len(full), 32)]
        await self.b.spi.write(self.tx.labels['frame'], words)
        await self.b.put(1, [len(words) - 1])
        await self.b.wait(len(words) * 32 * BIT + 5)

    async def receive(self):
        """(header byte, payload, sleep bit) of the next frame."""
        word, = await self.b.get(2, 1)
        end, data = word >> 16, []
        while self.where != end:
            data += await self.b.spi.read(self.rx.labels['ring'] + self.where, 1)
            self.where = self.where + 1 & 127
        return word & 0xFF, data, word >> 8 & 1


async def lfast_sender(b, pin, frame_bits, bit=BIT):
    await b.wait(1)
    for level in frame_bits:
        b.drive(pin, level)
        await b.wait(bit)
    b.drive(pin, 0)
    await b.wait(12 * bit)
