"""Compare dist/chip.js with Hardcaml's own simulator on every clock.

    python3 playground/test_chip.py REPLAY [SEEDS]

REPLAY is the program that playground/build.sh makes from replay.ml. Each seed
loads random code (the generator of the lockstep tests), gives the lanes and
the crossbar random settings, starts all four engines, and keeps the 13 input
pins and the host busy. All three output bytes must match on every clock.
"""
import os
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from chameleon import host, isa

sys.path.insert(0, 'test/lockstep')
from test_lockstep import random_word  # noqa: E402

CS, SCK, MOSI = 128, 64, 5
SIZE = 48


class Stream:
    def __init__(self, rng):
        self.rng, self.ui, self.pins, self.uio = rng, bytearray(), 0, 0

    def hold(self, level, clocks):
        for _ in range(clocks):
            if self.rng.random() < 0.08:
                pin = self.rng.randrange(13)
                if pin < 5:
                    self.pins ^= 1 << pin
                else:
                    self.uio ^= 1 << pin - 5
            self.ui += bytes([level | self.pins, self.uio])

    def frame(self, data):
        self.hold(0, 6)
        for byte in data:
            for bit in range(7, -1, -1):
                level = (byte >> bit & 1) << MOSI
                self.hold(level, 6)
                self.hold(level | SCK, 6)
        self.hold(0, 6)
        self.hold(CS, 12)


def scenario(seed):
    rng = random.Random(seed)
    s = Stream(rng)
    word = lambda: rng.getrandbits(32)
    # One region of random code that all engines run, from different entries.
    # Words that can wait, fault or loop keep an engine from the rest of the code,
    # so most seeds have none.
    blocking = rng.choice([0, 0, .03])
    side = [rng.randrange(3) for _ in range(4)]
    code = [isa.encode('set', {'dst': 1, 'imm': 0xFFFF})]     # drive all pins
    while len(code) < SIZE:
        candidate = random_word(rng, 0, SIZE, side[0], v14=True)
        d = isa.decode(candidate)
        stalls = d['name'] in ('wait', 'halt', 'pull', 'push', 'call', 'ret', 'lane', 'jmp') or d['illegal'] or (
            (d['name'], d.get('dst', d.get('src'))) in (('out', 5), ('in', 4)))
        if not stalls or rng.random() < blocking:
            code.append(candidate)
    s.frame(host.write_frame(0, code))
    configs = [host.cfg_words(
        dict(entry=0, wrap_bottom=0, wrap_top=SIZE - 1, side_count=side[engine]),
        rng.choice([0x100, 0x100, 0x180, 0x240]), rng.random() < .5, rng.random() < .5,
        rng.random() < .2, rng.random() < .2, rng.choice([8, 16, 32]), rng.choice([8, 16, 32]),
        2 * engine, 2 * engine, rng.randrange(8)) for engine in range(4)]
    for lane in range(2):
        s.frame(host.write_frame(host.lane_addr(lane, 0),
                                 [rng.choice([0x100, 0x200, 0x280])] + [word() for _ in range(host.LANE_REGS - 1)]))
    source = lambda: rng.choice([rng.randrange(32), rng.randrange(64)])
    for pin in range(6):
        s.frame(host.write_frame(host.xbar_out_addr(pin), [host.route(source())]))
    for pin in range(8):
        s.frame(host.write_frame(host.xbar_bidir_addr(pin), [
            host.route(source(), source(), rng.random() < .3, rng.random() < .3)]))
    # Any of the 13 pins on any input of the engines and lanes, some through a filter.
    selects = lambda count: host.input_selects([rng.choice([rng.randrange(13), None]) for _ in range(count)])
    s.frame(host.write_frame(host.xbar_in_addr(0), [selects(8) for _ in range(4)] + [selects(4) & 0xFFFF]))
    s.frame(host.write_frame(host.X_FILTER_UI, host.filter_words(
        {pin: rng.choice([0, 0, 0, 1, 2, 4, 8]) for pin in range(13)})))
    for engine in range(4):
        s.frame(host.write_frame(host.engine_addr(engine, host.CFG0), configs[engine]))
        s.frame(host.write_frame(host.engine_addr(engine, host.TX_FIFO), [word(), word()]))
        s.frame(host.write_frame(host.engine_addr(engine, host.CONTROL), [host.CTRL_START]))
    for _ in range(24):
        s.hold(CS, rng.randrange(20, 1200))
        engine = rng.randrange(4)
        s.frame(rng.choice([
            lambda: host.write_frame(host.engine_addr(engine, host.TX_FIFO), [word()]),
            lambda: host.read_frame(host.engine_addr(engine, host.RX_FIFO), 1),
            lambda: host.read_frame(host.engine_addr(engine, host.DEBUG0), 2),
            lambda: host.write_frame(host.engine_addr(engine, host.CONTROL), [host.CTRL_START]),
            lambda: host.write_frame(host.engine_addr(engine, host.CONTROL), [host.CTRL_START]),
            lambda: host.write_frame(host.global_addr(host.G_FLAGS_SET), [rng.getrandbits(8)]),
        ])())
    return bytes(s.ui)


def compare(name, ui, replay):
    js = subprocess.run(['node', 'playground/run_chip.mjs'], input=ui, capture_output=True, check=True)
    reference = subprocess.run([replay], input=ui, capture_output=True, check=True).stdout
    assert len(js.stdout) == len(reference) == 3 * (len(ui) // 2)
    if js.stdout != reference:
        at = next(i for i, (a, b) in enumerate(zip(js.stdout, reference)) if a != b)
        sys.exit(f'FAIL {name}: clock {at // 3}, output byte {at % 3}: '
                 f'chip.js {js.stdout[at]:#x}, Hardcaml {reference[at]:#x}')
    pads = [reference[k::3] for k in range(3)]
    changes = sum(a != b for a, b in zip(reference[3:], reference))
    return len(ui) // 2, int(js.stderr), changes, tuple(len(set(p)) for p in pads)


def main():
    replay = sys.argv[1]
    seeds = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        done = list(pool.map(lambda seed: compare(f'seed {seed}', scenario(seed), replay), range(seeds)))
    clocks, changes = sum(d[0] for d in done), sum(d[2] for d in done)
    assert changes >= 500 * seeds, 'the pins hardly move, so this proves little'
    print(f'PASS chip.js is Hardcaml on {clocks} clocks of {seeds} random setups, '
          f'{changes} changes of the output bytes · {min(d[1] for d in done)} to {max(d[1] for d in done)} clocks/s')


if __name__ == '__main__':
    main()
