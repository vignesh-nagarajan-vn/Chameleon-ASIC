"""Cross test of programs/i2s (sealed list #11), written without its .cham
file or its chip test. Source: general knowledge of the Philips I2S bus
specification and a search extract of it (WS changes one clock before the
MSB, MSB first, word lengths of the two sides may differ). The document was
not opened."""

import cocotb

from test import reset
from blind_bench import Bench, bidir, out, rng, ui


SCK, WS, SD = 0, 1, 2


def slots(edges_sck, level):
    """Channel words on the bus as (ws, bits), sampled when SCK rises. A word
    begins one clock after WS has changed."""
    words, last, bits = [], None, []
    for t, value in edges_sck:
        if not value:
            continue
        ws, sd = level(WS, t), level(SD, t)
        bits.append(sd)                 # this bit still belongs to the old word
        if last is not None and ws != last:
            words.append((last, bits))
            bits = []
        last = ws
    return words


def lookup(b):
    tables = {p: b.edges(p) for p in (SCK, WS, SD)}

    def level(pin, t):
        value = None
        for at, v in tables[pin]:
            if at > t:
                break
            value = v
        return value
    return tables, level


async def controller(dut, bits, sck_us, frames):
    r = rng('i2s controller %d' % bits)
    b = Bench(dut, await reset(dut))
    await b.load(0, 'i2s/i2s_controller.cham', sck_us / 4, outs=[out(0), out(1), out(2)],
                 ins=[ui(0)], out_right=False, in_right=False, out_base=2)
    await b.start(0)
    top = (1 << bits) - 1
    sent = [1, top, top - 1, 1 << bits - 1] + [r.randrange(top + 1) for _ in range(2 * frames - 4)]
    await b.put(0, [bits - 3] + [w << 32 - bits for w in sent])
    await b.wait(sck_us * bits * 6)
    tables, level = lookup(b)
    words = slots(tables[SCK], level)
    full = [(ws, sum(v << len(x) - 1 - i for i, v in enumerate(x)))
            for ws, x in words if len(x) == bits]
    assert len(full) >= len(words) - 1, [len(x) for _, x in words]
    values = [w for _, w in full]
    first = next(k for k in range(len(values)) if values[k:k + len(sent)] == sent)
    assert [ws for ws, _ in full[first:first + 4]] == [0, 1, 0, 1], 'left is WS = 0'


@cocotb.test()
async def cross_i2s_controller_3_bits(dut):
    """The shortest word."""
    await controller(dut, 3, 12, 4)


@cocotb.test()
async def cross_i2s_controller_32_bits(dut):
    """The longest word."""
    await controller(dut, 32, 1.5, 4)


@cocotb.test()
async def cross_i2s_target_starts_late(dut):
    """The target starts in the middle of a left word on a running bus. It
    must begin with a whole left word. The slots are 20 bits long, SCK is
    not symmetric, and the target's words appear one clock after WS."""
    r = rng('i2s target')
    b = Bench(dut, await reset(dut))
    bits, period = 20, 4.0
    for p in (0, 1, 2):
        b.drive(ui(p), 0)
    await b.load(0, 'i2s/i2s_target.cham', 0.0667, outs=[out(SD)],
                 ins=[ui(0), ui(1), ui(2)], out_right=False, in_right=False, in_base=2)
    words = [r.randrange(1 << bits) | (k % 2) for k in range(12)]
    reply = [r.randrange(1 << bits) for _ in range(12)]
    seen = []

    async def bus():
        for k, w in enumerate(words):
            got = []
            for i in range(bits):
                # WS goes to the next channel with the last bit of this one.
                b.drive(ui(0), 0)
                b.drive(ui(1), (k + (i == bits - 1)) % 2)
                b.drive(ui(2), w >> bits - 1 - i & 1)
                await b.wait(period * 0.6)
                b.drive(ui(0), 1)
                got.append(b.pin(SD))
                await b.wait(period * 0.4)
            seen.append(sum(v << bits - 1 - i for i, v in enumerate(got)))

    clock = cocotb.start_soon(bus())
    await b.wait(period * 7)
    await b.start(0)
    sender = cocotb.start_soon(b.put(0, [w << 32 - bits for w in reply[:8]]))
    got = await b.get(0, 8, timeout=2000)
    await clock
    sender.cancel()
    at = words.index(got[0])
    assert at % 2 == 0, 'starts with a left word'
    assert got == words[at:at + 8], ([hex(w) for w in got], [hex(w) for w in words])
    start = next((k for k in range(len(seen)) if seen[k] == reply[0]), None)
    assert start is not None and start % 2 == 0, [hex(w) for w in seen]
    assert seen[start:start + 4] == reply[:4], [hex(w) for w in seen]
