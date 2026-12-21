"""MicroPython driver. Copy tools/chameleon/host.py alongside as chameleon_host.py."""
try:
    import chameleon_host as host
except ImportError:  # CPython, in the repository
    from chameleon import host


class Board:
    """Tiny Tapeout SDK transport. The RP2040 owns ui_in and starts with UIO released."""

    def __init__(self, tt, sleep_us=None):
        if sleep_us is None:
            from time import sleep_us
        self.tt = tt
        self.delay = sleep_us
        tt.uio_oe_pico.value = 0
        self._idle(0)

    async def inputs(self, value):
        self._idle(value)

    def _idle(self, value):
        self.ui = value & 31
        self.tt.ui_in.value = self.ui | 128
        self.delay(10)

    def outputs(self):
        return int(self.tt.uo_out.value)

    def bidir(self):
        return int(self.tt.uio_out.value)

    async def drive(self, mask, value):
        self.tt.uio_oe_pico.value = mask
        if mask:
            self.tt.uio_in.value = value
        self.delay(10)

    async def xfer(self, frame):
        port = self.tt.ui_in
        rx = bytearray(len(frame))
        try:
            port.value = self.ui  # CS low, SCK low
            self.delay(1)
            for i, byte in enumerate(frame):
                for shift in range(7, -1, -1):
                    low = self.ui | (((byte >> shift) & 1) << 5)
                    port.value = low
                    self.delay(1)
                    port.value = low | 64
                    self.delay(1)
                    rx[i] = (rx[i] << 1) | (self.outputs() >> 7)
                    port.value = low
            self.delay(1)
        finally:
            self._idle(self.ui)
        return rx


class Chameleon:
    def __init__(self, bus):
        self.bus = bus
        self.version = None

    async def read(self, addr, count=1):
        return host.parse_read(await self.bus.xfer(host.read_frame(addr, count)), count)

    async def write(self, addr, words):
        await self.bus.xfer(host.write_frame(addr, words))

    async def identify(self):
        self.version = None
        chip = (await self.read(host.global_addr(host.G_ID)))[0]
        if chip not in (0x43480001, 0x43480002):
            raise ValueError("unexpected ID 0x%08x" % chip)
        self.version = chip & 0xffff
        return self.version

    def irq(self):
        return bool(self.bus.outputs() & 64)

    async def load(self, words, base=0):
        """Write and verify a word image. Stop engines using it first."""
        if base < 0 or base + len(words) > host.PM_WORDS:
            raise ValueError("image outside SRAM")
        for i in range(0, len(words), 32):
            block = list(words[i:i + 32])
            await self.write(base + i, block)
            if await self.read(base + i, len(block)) != block:
                raise OSError("SRAM mismatch in block at %d" % (base + i))

    async def configure(self, engine, words):
        if len(words) != 4:
            raise ValueError("expected CFG0 through CFG3")
        await self.write(host.engine_addr(engine, host.CFG0), words)

    async def start(self, engine):
        await self.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])

    async def stop(self, engine, clear=False):
        command = host.CTRL_STOP
        if clear:
            command |= host.CTRL_FIFO_CLEAR | host.CTRL_STICKY_CLEAR
        await self.write(host.engine_addr(engine, host.CONTROL), [command])

    async def push(self, engine, words):
        status = (await self.read(host.engine_addr(engine, host.FIFO_STATUS)))[0]
        if len(words) > 2 - (status & 3):
            raise ValueError("TX FIFO lacks space")
        if words:
            await self.write(host.engine_addr(engine, host.TX_FIFO), words)

    async def pop(self, engine):
        status = (await self.read(host.engine_addr(engine, host.FIFO_STATUS)))[0]
        count = (status >> 2) & 3
        return await self.read(host.engine_addr(engine, host.RX_FIFO), count) if count else []

    async def output(self, pin, src, invert=False):
        await self.write(host.xbar_out_addr(pin), [host.route(src, invert=invert)])

    async def bidir(self, pin, src, oe_src=62, open_drain=False, invert=False):
        await self.write(host.xbar_bidir_addr(pin),
                         [host.route(src, oe_src, open_drain, invert)])

    async def inputs(self, engine, pins):
        await self.write(host.xbar_in_addr(engine), [host.input_selects(pins)])

    async def lane(self, lane, offset, words):
        limit = 13 if self.version == 2 else 8
        if not 0 <= offset < limit or offset + len(words) > limit:
            raise ValueError("lane register outside identified version")
        await self.write(host.lane_addr(lane, 0) + offset, words)
