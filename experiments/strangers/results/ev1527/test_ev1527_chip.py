"""EV1527 remote control, received through the chip pins: ui_in[0] is the output
of the radio receiver.

Two runs use the same remote, which is written from the description of the
protocol and not from the program:

- As a cocotb module (test/Makefile, scripts/check_jobs.py) everything is 15
  times faster than life, because a frame takes 26 to 58 ms.
- `python3 test/test_ev1527_chip.py` uses the Verilator model of test/realrate.
  It plays nine frames at their real times, and then some 120 whole and
  broken ones 15 times faster. `--edges` also writes programs/ev1527/edges.txt
  and values.txt from the real times. SEED picks other codes.
"""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'tools')]

import cocotb  # noqa: E402

from test import reset, oracle  # noqa: E402
from blind_bench import Bench, ui  # noqa: E402

PROGRAM = 'ev1527/ev1527.cham'
FOLDER = os.path.join(HERE, '..', 'programs', 'ev1527')
ENGINE, RX = 1, ui(0)
TICK_US = 1.0
CFG = dict(in_right=False)
REST = 17_000                       # us of silence after a key
RATE = 200_000                      # samples per second for sigrok
SEED = os.environ.get('SEED') or os.environ.get('COCOTB_RANDOM_SEED') or '1'


# The remote, from the description only.

def frame(code, unit, bits=range(24), stretch=0):
    """[(level, us)]: the sync, then the bits, the highest of the 24 first.
    `bits` are the ones that are sent. A radio receiver can make each high
    time longer and the low time after it shorter, by `stretch` units."""
    result = [(1, 1), (0, 31)]
    for k in bits:
        result += [(1, 3), (0, 1)] if code >> (23 - k) & 1 else [(1, 1), (0, 3)]
    return [(level, (n + (stretch if level else -stretch)) * unit) for level, n in result]


def rest(pulses, us=REST):
    """The line stays low after the last pulse."""
    return pulses[:-1] + [(0, pulses[-1][1] + us)]


def sigrok_bits(samples):
    """sigrok's rc_encode decoder on one frame without its sync pulse. It gives
    the 24 bits in the order on the wire, and U for a bad pair of pulses."""
    result = oracle.decode('rc_encode', samples, RATE, {'data': 0},
                           {'linecoding': 'xx1527'}, annotations=True)
    return ''.join(data[1][0] for _, _, data in result if data[0] < 4)


def check_wire(bench, start, unit, code):
    """The wire of the test carries `code`: sigrok agrees with the remote."""
    samples = bench.samples([RX], RATE, start=start + 16 * unit, end=start + 128 * unit)
    samples += [1, 1]               # sigrok wants an edge after the last low time
    assert sigrok_bits(samples) == f'{code:024b}', f'sigrok reads {sigrok_bits(samples)}'


def compare(words, codes):
    assert words == codes, (f'the host got {[f"{w:06x}" for w in words]}, '
                            f'the remote sent {[f"{c:06x}" for c in codes]}')


# The fast run, 15 times faster than life.

async def setup(dut, change=None):
    b = Bench(dut, await reset(dut), scale=15)
    b.drive(RX, 0)
    prog = await b.load(ENGINE, PROGRAM, TICK_US, ins=[RX], **CFG)
    for address, old, new in change or ():
        assert prog.words[address] == old, 'the program has changed'
        await b.spi.write(address, [new])
    await b.start(ENGINE)
    return b


async def play(b, pulses):
    for level, us in pulses:
        b.drive(RX, level)
        await b.wait(us)


async def read(b):
    """The words that the host finds in the FIFO."""
    level = await b.rx_level(ENGINE)
    return await b.get(ENGINE, level) if level else []


@cocotb.test(skip=oracle is None, timeout_time=12, timeout_unit='ms')
async def chip_ev1527(dut):
    """A frame at the longest unit, and then one at the shortest."""
    b = await setup(dut)
    r = random.Random(SEED)
    codes = {450: r.getrandbits(24), 200: r.getrandbits(24)}
    await b.wait(1000)
    starts = []
    for unit, code in codes.items():
        starts.append(b.us())
        await play(b, frame(code, unit))
    await b.wait(REST)
    for start, (unit, code) in zip(starts, codes.items()):
        check_wire(b, start, unit, code)
    compare(await read(b), list(codes.values()))


@cocotb.test(timeout_time=12, timeout_unit='ms')
async def chip_ev1527_broken_frames(dut):
    """Frames that are not whole give no word, and the next one arrives."""
    b = await setup(dut)
    good, unit = 0xA5C3F0, 200
    for count in (5, 23):
        await play(b, frame(0x123456, unit, range(count)))
    await play(b, rest(frame(good, unit)))
    compare(await read(b), [good])


@cocotb.test(skip=oracle is None, timeout_time=12, timeout_unit='ms')
async def chip_ev1527_negative(dut):
    """The check must notice a wrong limit: an eighth of the sync, 3.9 T, in
    place of a sixteenth (`shr y, 3` for `shr y, 4`)."""
    b = await setup(dut, change=[(0x00D, 0xB0020004, 0xB0020003)])
    try:
        await play(b, rest(frame(0x5A3C01, 200)))
        compare(await read(b), [0x5A3C01])
    except AssertionError as error:
        dut._log.info('the check failed, as it should: %s', error)
    else:
        raise RuntimeError('the check passed a wrong limit')


# The run in Verilator.

def real(write_edges):
    os.environ.setdefault('REALRATE_BUILD', os.path.join(HERE, 'sim_build', 'realrate'))
    sys.path.insert(0, os.path.join(HERE, 'realrate'))
    from board import Board

    r = random.Random(SEED)

    def board(scale=1):
        b = Board()
        b.scale = scale
        b.drive(RX, 0)
        b.load(ENGINE, PROGRAM, TICK_US / scale, ins=[RX], **CFG)
        b.start(ENGINE)
        b.wait_us(1000)
        return b

    def run(b, name, pulses, codes):
        """Play the pulses, read until they are over, compare."""
        start = b.us()
        end = b.play(RX, [(level, us / b.scale) for level, us in pulses])
        words = b.get(ENGINE, len(codes) + 1, end - start)
        compare(words, codes)
        print(f'ok  {name}: ' + ' '.join(f'{w:06x}' for w in words))
        return start

    # A key held for three frames, at three units. This is edges.txt.
    with board() as b:
        sent = []
        for unit in (200, 300, 450):
            code = r.getrandbits(24)
            start = run(b, f'T = {unit} us, 3 frames', rest(frame(code, unit) * 3), [code] * 3)
            for n in range(3):
                check_wire(b, start + 128 * unit * n, unit, code)
            sent += [code] * 3
        if write_edges:
            with open(os.path.join(FOLDER, 'edges.txt'), 'w') as f:
                f.write('# ev1527: data\n')
                for us, level in b.edges(RX, 0):
                    f.write(f'{round(us * 1000)} {level}\n')
            with open(os.path.join(FOLDER, 'values.txt'), 'w') as f:
                f.write('# the word of each frame: 24 bits in hex, the first bit on the wire '
                        'is the highest. Address 23:4, keys 3:0\n')
                f.writelines(f'0x{code:06X}\n' for code in sent)

    with board(15) as b:
        for code in (0x000000, 0xFFFFFF, 0xAAAAAA, 0x000001, 0xFFFFFE):
            run(b, 'a special code, T = 300', rest(frame(code, 300) * 2), [code] * 2)
        for _ in range(12):
            unit, code = r.uniform(200, 450), r.getrandbits(24)
            run(b, f'T = {unit:.1f}', rest(frame(code, unit) * 2), [code] * 2)
        for stretch in (0.4, -0.4):
            for unit in (200, 450):
                code = r.getrandbits(24)
                run(b, f'high times {stretch:+} T, T = {unit}',
                    rest(frame(code, unit, stretch=stretch) * 2), [code] * 2)
        for unit in (200, 300, 450):
            a, c = r.getrandbits(24), r.getrandbits(24)
            for count in (*range(4), 12, *range(20, 24)):
                run(b, f'cut after {count} bits, then a whole frame, T = {unit}',
                    frame(a, unit, range(count)) + rest(frame(c, unit)), [c])
            for lost in (*range(4), 12, *range(20, 24)):
                kept = [k for k in range(24) if k != lost]
                # A lost pulse: its time stays low.
                pulses = frame(a, unit)
                at = 2 + 2 * lost
                pulses[at - 1:at + 2] = [(0, sum(us for _, us in pulses[at - 1:at + 2]))]
                run(b, f'pulse {lost} lost', pulses + rest(frame(c, unit)), [c])
                run(b, f'bit {lost} left out', frame(a, unit, kept) + rest(frame(c, unit)), [c])
        noise = []
        for _ in range(3000):
            noise += [(1, r.uniform(5, 1500)), (0, r.uniform(5, 1500))]
        code = r.getrandbits(24)
        run(b, 'noise, then a key', noise + rest(frame(code, 300) * 2), [code] * 2)
        b.wait_us(200_000 / 15)
        code = r.getrandbits(24)
        run(b, 'after a long silence', rest(frame(code, 450)), [code])
        pulses = rest(frame(code, 200) * 4)              # the host reads nothing
        b.play(RX, [(level, us / 15) for level, us in pulses])
        b.wait_us(sum(us for _, us in pulses) / 15)
        compare(b.get(ENGINE, 3, 1000), [code] * 2)
        run(b, 'after a host that did not read', rest(frame(code ^ 0xFF, 300)), [code ^ 0xFF])
        print(f'{b.us() / 1e6:.1f} s of chip time, 15 times faster than life')
    print('all passed')


if __name__ == '__main__':
    real('--edges' in sys.argv[1:])
