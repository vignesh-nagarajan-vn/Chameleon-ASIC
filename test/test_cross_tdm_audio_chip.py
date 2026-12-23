"""Second reading of TDM audio (sealed list #15), written from the README,
without opening the programs or their first test.

Source: general knowledge of DSP mode A, and search extracts of TI codec
datasheets: PCM1820 (extra bit clocks after the last slot are allowed, the
device sends 0 there) and TAD5212 (FSYNC may be one or more bit clocks wide,
its rising edge starts the frame)."""

import cocotb

from test import reset
from blind_bench import Bench, CLOCK_PS, bidir, out, rng, ui
from chameleon import host

TICK = 4 * CLOCK_PS / 1e6
CFG = dict(out_right=False, in_right=False)


async def frame_length(b, prog, words):
    at = prog.labels['frame']
    word = prog.words[at - prog.base]
    await b.spi.write(at, [word & ~0xFFFF | words - 1])


async def target(dut, words):
    b = Bench(dut, await reset(dut))
    prog = await b.load(0, 'tdm_audio/tdm_target.cham', TICK,
                        outs=[None, None, None, out(0)], ins=[ui(0), ui(1), ui(2)],
                        out_base=3, in_base=2, **CFG)
    await frame_length(b, prog, words)
    return b


async def controller_model(b, frames, clocks, wide=1, period=2.5):
    """DSP mode A: `clocks` bit clocks for each frame. Returns what the
    target sent in the data bits of each frame."""
    seen = []
    line = []
    for f in frames:
        data = [f >> 31 - i & 1 for i in range(32)] + [0] * (clocks - 32)
        line += [(int(i == clocks - 1 or i < wide - 1), d) for i, d in enumerate(data)]
    line[-1] = (0, line[-1][1])         # no frame after the last one
    first = [(0, 0)] * 5 + [(1, 0)]
    for n, (fs, d) in enumerate(first + line):
        b.drive(ui(0), 0)
        b.drive(ui(1), fs)
        b.drive(ui(2), d)
        await b.wait(period / 2)
        b.drive(ui(0), 1)
        seen.append(b.pin(out(0)))
        await b.wait(period / 2)
    seen = seen[len(first):]
    return [int(''.join(map(str, seen[k:k + 32])), 2)
            for k in range(0, len(frames) * clocks, clocks)]


async def exchange(dut, clocks, wide):
    r = rng('tdm%d/%d' % (clocks, wide))
    b = await target(dut, 1)
    there = [r.getrandbits(32) for _ in range(4)]
    back = [r.getrandbits(32) | 0x8000_0001 for _ in range(4)]
    await b.put(0, back[:2])
    await b.start(0)
    got = cocotb.start_soon(b.get(0, 4, 1000))
    feed = cocotb.start_soon(b.put(0, back[2:]))
    sent = await controller_model(b, there, clocks, wide)
    assert await got == there, [hex(w) for w in got.result()]
    await feed
    assert sent == back, ([hex(w) for w in sent], [hex(w) for w in back])


@cocotb.test()
async def cross_target_extra_clocks(dut):
    """32 data bits in a frame of 48 bit clocks."""
    await exchange(dut, 48, 1)


@cocotb.test()
async def cross_target_one_extra_clock(dut):
    """32 data bits in a frame of 33 bit clocks: the next FS comes one clock
    after the place where the target looks for it."""
    await exchange(dut, 33, 1)


@cocotb.test()
async def cross_target_wide_fs(dut):
    """FS high for three bit clocks, in frames without extra clocks."""
    await exchange(dut, 32, 3)


@cocotb.test()
async def cross_controller_and_target(dut):
    """Both programs on one bus at 250 kHz, with the default frame of 4 words."""
    await loop(dut, 4)


@cocotb.test()
async def cross_controller_frame_length(dut):
    """FV-19: the README sets the frame length in the `set y` at label `frame`.
    In the controller that label was on another instruction, so the frame
    stayed at 4 words, and the write could change how many bits go out."""
    await loop(dut, 2)


async def loop(dut, words):
    """Six words each way in frames of `words` words."""
    r = rng('tdm-loop')
    b = Bench(dut, await reset(dut))
    bclk, fs, down, up = (bidir(k) for k in range(4))
    p = await b.load(0, 'tdm_audio/tdm_controller.cham', TICK * 15,
                     outs=[bclk, fs, down], ins=[None, None, None, up],
                     out_base=2, in_base=3, side_base=0, **CFG)
    q = await b.load(1, 'tdm_audio/tdm_target.cham', TICK, base=0x200,
                     outs=[None, None, None, up], ins=[bclk, fs, down],
                     out_base=3, in_base=2, **CFG)
    if words != 4:                      # 4 is in the file
        await frame_length(b, p, words)
    await frame_length(b, q, words)
    there = [r.getrandbits(32) for _ in range(6)]
    back = [r.getrandbits(32) for _ in range(6)]
    await b.put(0, there[:2])
    await b.put(1, back[:2])
    await b.start(1, 0)

    async def serve():
        """One task, so no FIFO waits for another one's traffic."""
        rx, tx = {0: [], 1: []}, {0: there[2:], 1: back[2:]}
        while min(len(v) for v in rx.values()) < 6:
            assert b.us() - b.begin < 1500, rx
            for e in (0, 1):
                at = host.engine_addr(e, 0)
                level = (await b.spi.read(at + host.FIFO_STATUS))[0]
                if level >> 2 & 3:
                    rx[e] += await b.spi.read(at + host.RX_FIFO, level >> 2 & 3)
                room = 2 - (level & 3)
                if room and tx[e]:
                    await b.spi.write(at + host.TX_FIFO, tx[e][:room])
                    tx[e] = tx[e][room:]
        return rx
    rx = await serve()
    assert rx[1][:6] == there, [hex(w) for w in rx[1]]
    assert rx[0][:6] == back, [hex(w) for w in rx[0]]
    assert b.fights == 0
