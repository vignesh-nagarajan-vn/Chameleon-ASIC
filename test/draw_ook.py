"""On-off keying with Manchester code for the public-draw tests: ook_tx on
engine 1, ook_rx on engine 2, and a bench sender."""

from draw_bench import bidir, ui

KEY, SLICER = bidir(0), ui(0)


class OokLink:
    def __init__(self, bench, bit):
        self.b, self.bit = bench, bit          # bit in us

    async def open(self):
        self.b.drive(SLICER, 0)
        await self.b.load(1, 'ook/ook_tx.cham', self.bit / 8, outs=(KEY,), out_right=False,
                          autopull=True)
        await self.b.load(2, 'ook/ook_rx.cham', self.bit / 16, base=0x40, ins=(SLICER,),
                          in_right=False, autopush=True)
        await self.b.start(1, 2)
        await self.b.wait(5)
        self.b.begin = self.b.us()
        return self

    async def send(self, data):
        full = data + [0] * (-len(data) % 32)
        await self.b.put(1, [len(data) - 1] + [int(''.join(map(str, full[n:n + 32])), 2)
                                               for n in range(0, len(full), 32)])

    async def receive(self, data):
        """Read the frame `data` and return it as the chip saw it. ook_rx does
        not report the bits up to the first falling edge (10 or 01 1 ...)."""
        lost = 1 if data[0] else 2
        count = len(data) - lost
        whole = count // 32
        words = await self.b.get(2, whole + 2)
        assert words[-1] == count, (words, count)
        got = ''.join(f'{w:032b}' for w in words[:whole])
        # The last sample of a frame is of the pause.
        rest = f'{words[whole]:032b}'[-(count % 32) - 1:-1] if count % 32 else ''
        return data[:lost] + [int(c) for c in got + rest]


async def ook_sender(b, pin, data, bit):
    for v in data:
        for level in (v, 1 - v):
            b.drive(pin, level)
            await b.wait(bit / 2)
    b.drive(pin, 0)
