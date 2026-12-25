"""The ST7735 TFT controller through the chip pins (public draw #63): commands
and pixels, against a model with a picture."""

import cocotb

from test import reset
from draw_bench import DrawBench, bidir, rng, stack, named, refused, pull_up

SIGROK_ID = 'st7735'
RATE = 30e6
PINS = SCL, SDA, DC, CS = tuple(bidir(k) for k in range(4))
TEXT = {0x11: 'SLPOUT: Sleep out & booster on', 0x3A: 'COLMOD: Interface pixel format',
        0x2A: 'CASET: Column address set', 0x2B: 'RASET: Row address set',
        0x2C: 'RAMWR: Memory write', 0x29: 'DISPON: Display on'}


def words(command, data=()):
    """CS_N low for the command and all its data."""
    items = [(0, command)] + [(1, v) for v in data]
    return [(dc << 12 | byte << 3 | (k == len(items) - 1) << 2 | dc << 1) << 18
            for k, (dc, byte) in enumerate(items)]


class Display:
    """Takes SDA and D/C as SCL rises. Checks 10 ns of setup."""

    def __init__(self, b):
        self.b, self.picture, self.log, self.window = b, {}, [], [0, 0, 0, 0]

    async def run(self):
        b, bits, last = self.b, [], self.b.us()
        level = [b.pin(p) for p in PINS]
        while True:
            await b.changed.wait()
            now = [b.pin(p) for p in PINS]
            if now[1:3] != level[1:3]:
                assert not now[0] or now[3], 'SDA or D/C changes while SCL is high'
                last = b.us()
            if now[3]:
                assert not bits, 'CS_N rises inside a byte'
            elif now[0] and not level[0]:
                assert b.us() - last >= 0.01
                bits.append(now[1])
                if len(bits) == 8:
                    self.byte(now[2], int(''.join(map(str, bits)), 2))
                    bits = []
            level = now

    def byte(self, dc, value):
        if not dc:
            self.log.append((value, []))
            return
        command, data = self.log[-1]
        data.append(value)
        if command in (0x2A, 0x2B) and len(data) == 4:
            k = command - 0x2A
            self.window[2 * k:2 * k + 2] = [data[0] << 8 | data[1], data[2] << 8 | data[3]]
        if command == 0x2C and not len(data) % 2:
            left, right, top, _ = self.window
            n, width = len(data) // 2 - 1, right - left + 1
            self.picture[left + n % width, top + n // width] = data[-2] << 8 | data[-1]


def check(samples, items):
    ann = stack([(SIGROK_ID, {})], samples, RATE, {'clk': 0, 'mosi': 1, 'dc': 2, 'cs': 3})
    got = [named(SIGROK_ID, ann, 'command', 'data'), named(SIGROK_ID, ann, 'description')]
    want = [[], [('description', TEXT[c]) for c, _ in items if c]]
    for command, data in items:
        want[0] += [('command', '%02X' % command)] + [('data', '%02X' % v) for v in data]
    assert got == want, (got, want)


@cocotb.test(timeout_time=5, timeout_unit='ms')
async def chip_st7735_and_negative(dut):
    b, r = DrawBench(dut, await reset(dut)), rng('st7735')
    pull_up(b, CS)
    display = Display(b)
    await b.load(2, 'st7735/st7735_write.cham', 1 / 15, outs=PINS, out_right=False, out_base=1)
    await b.start(2)
    await b.wait(1)
    cocotb.start_soon(display.run())
    left, top, width, height = r.randrange(120), r.randrange(150), r.randrange(2, 5), 3
    pixels = [r.randrange(1 << 16) for _ in range(width * height)]
    items = [(0x11, []), (0x3A, [0x05]), (0x2A, [0, left, 0, left + width - 1]),
             (0x2B, [0, top, 0, top + height - 1]),
             (0x2C, [v for p in pixels for v in (p >> 8, p & 255)]), (0x29, []), (0x00, [])]
    begin = b.us()
    await b.put(2, [w for item in items for w in words(*item)])
    await b.wait(5)
    assert display.log == items, display.log
    assert display.picture == {(left + k % width, top + k // width): p
                               for k, p in enumerate(pixels)}
    samples = b.samples(PINS, RATE, start=begin)
    check(samples, items)                 # the last command shows the one before it
    dut._log.info(refused(check, samples, items[:-2] + [(0x29, [1]), (0x00, [])]))
    rise = [t for t, v in b.edges(SCL, begin)[1:] if v][-20]
    dut._log.info(refused(check, b.samples(PINS, RATE, start=begin,
                                           flip=[(SDA, rise - 0.07, rise + 0.07)]), items))
