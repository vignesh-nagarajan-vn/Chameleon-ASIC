"""Breakpoints on bad wires: how much noise the chip's glitch filter removes.

    python3 demos/breakpoints/wires.py HARNESS           writes docs/bad-wires.md
    python3 demos/breakpoints/wires.py HARNESS --check   10 trials a cell, for CI

HARNESS is the program that run.sh builds from harness.cpp. Every trial is one
read of the temperature sensor through the RTL. A breakpoint stops it, the host
changes the byte and lets the bus go on. Then an EEPROM write and a read back.
"""

import multiprocessing
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from chameleon import asm, host, wirebreak  # noqa: E402

FILTERS = (0, 1, 2, 4, 8)
HOLD = 18                           # 300 ns, what I2C asks of a transmitter
# Name, rise time in clocks, noise (sigma), spike width in clocks, mean gap
CASES = [
    ('Ideal wires', 0, 0, 0, 0),
    ('300 ns edges, no noise', 18, 0, 0, 0),
    ('1000 ns edges, no noise', 60, 0, 0, 0),
    ('300 ns edges, 1 % noise', 18, .01, 0, 0),
    ('1000 ns edges, 1 % noise', 60, .01, 0, 0),
    ('1000 ns edges, 3 % noise', 60, .03, 0, 0),
    ('1000 ns edges, 5 % noise', 60, .05, 0, 0),
    ('Spikes of 17 ns', 0, 0, 1, 2000),
    ('Spikes of 50 ns', 0, 0, 3, 2000),
    ('Spikes of 50 ns, SDA hold 0', 0, 0, 3, 2000, 0),
    ('Spikes of 100 ns', 0, 0, 6, 2000),
    ('Spikes of 150 ns', 0, 0, 9, 2000),
    ('1000 ns edges, 3 % noise, spikes of 50 ns', 60, .03, 3, 2000),
]


class Chip:
    def __init__(self, harness, filter_clocks, wires, seed):
        self.sim = subprocess.Popen([harness, os.devnull], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True)
        p = self.program = asm.assemble_file(
            os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham'))[0]
        self.write(p.base, p.words)
        for k in range(4):
            src = host.src_engine(0, k)
            self.write(host.xbar_bidir_addr(k), [host.route(src, oe_src=src)])
        self.write(host.xbar_in_addr(0),
                   [host.input_selects([host.in_pin_uio(k) for k in range(4)])])
        self.write(host.X_FILTER_UI,
                   list(host.filter_words({host.in_pin_uio(k): filter_clocks for k in range(4)})))
        self.write(host.engine_addr(0, host.CFG0), host.cfg_words(
            p.config(), 0x100, in_base=1, in_right=False, out_base=3, out_right=False))
        self.write(host.global_addr(host.G_IRQ_MASK), [1])
        self.write(host.engine_addr(0, host.CONTROL), [host.CTRL_START])
        for address, words in wirebreak.writes(*wirebreak.breakpoint(p, 0, 0x48, 0, True)):
            self.write(address, words)
        self.call('w %d %g %d %d %d %d' % (*wires, seed))

    def close(self):
        self.sim.stdin.close()
        self.sim.wait()

    def call(self, command):
        self.sim.stdin.write(command + '\n')
        self.sim.stdin.flush()
        _, irq, busy, answer = self.sim.stdout.readline().rstrip('\n').split(' ', 3)
        self.irq, self.busy = int(irq), int(busy)
        return answer

    def write(self, address, words):
        self.call('s ' + bytes(host.write_frame(address, words)).hex())

    def read(self, address):
        return host.parse_read(bytes.fromhex(
            self.call('s ' + bytes(host.read_frame(address, 1)).hex())), 1)[0]

    def transfer(self, spec, stop=None):
        """The controller's bytes, or None. `stop` is (sensor's byte, new one)."""
        self.call('x ' + spec)
        for _ in range(200):
            self.call('i 2000')
            if self.irq:
                key, value = (self.read(self.program.labels[n]) for n in ('key', 'byte'))
                if not stop or key != 0x9100 or value != stop[0]:
                    return None
                self.write(self.program.labels['byte'], [stop[1]])
                self.write(host.engine_addr(0, host.CONTROL), [host.CTRL_STICKY_CLEAR])
                self.write(host.global_addr(host.G_FLAGS_SET), [wirebreak.RESUME_FLAG])
                stop = None
            elif not self.busy:
                self.call('i 4000')
                answer = self.call('r')
                return bytes.fromhex(answer[3:]) if answer != 'nak' and not stop else None
        return None

    def trial(self, rng):
        sent, new = rng.randrange(126), rng.randrange(126)
        self.call('t %d' % (sent * 1000))
        if self.transfer('48 w00 r2', (sent, new)) != bytes([new, 0]):
            return False
        at, text = rng.randrange(32) * 8, rng.randbytes(4)
        return (self.transfer('50 w%02x%s' % (at, text.hex())) == b''
                and self.transfer('50 w%02x r4' % at) == text)


def cell(job):
    harness, case, clocks, seed, trials = job
    wires = case[1:] if len(case) == 6 else (*case[1:], HOLD)
    rng, good, chip = random.Random(seed), 0, None
    for _ in range(trials):
        chip = chip or Chip(harness, clocks, wires, rng.randrange(1 << 32))
        if chip.trial(rng):
            good += 1
        else:                       # a lost bus is not the next trial's fault
            chip.close()
            chip = None
    if chip:
        chip.close()
    return good


PAGE = """# Breakpoints on Bad Wires

Generated by `demos/breakpoints/wires.py`. Do not edit.

Can the breakpoint demo survive wires that are not ideal? Yes, with the
crossbar's glitch filter at 8 clocks. Without the filter it starts to
fail at 1 % noise on slow edges, and at 3 % it always fails.

Each number is how many of {trials} trials passed. One trial is a read of the
sensor that a breakpoint stops and the host changes, then an EEPROM write and a
read back. It passes if the stop is on the right byte, the controller receives
the new byte, and nothing else changes.

{table}

**The wires.** An edge falls at once and rises like a resistor charging a
capacitor. The times are from 30 to 70 % of the supply; I2C allows 1000 ns at
100 kHz. Noise is Gaussian, new on every clock, with its sigma given in percent
of the supply. Spikes reach the opposite level and come every 33 us on each
line, on average. The chip has one threshold at 50 % with no hysteresis, which
is the hard case. Noise and spikes reach the chip only. The controller and the
devices switch at 30 and 70 %, as I2C asks.

**What the table shows.**

- **Slow edges alone are harmless. Noise on them is not.** Near the threshold,
  noise turns one edge into several, and the program counts each as a clock.
- **The filter removes what is shorter than itself.** At 8 clocks that is
  133 ns, so spikes of 150 ns get through and every trial fails. The chip has no
  longer filter.
- **The controller must hold SDA after SCL falls.** I2C asks a transmitter for
  300 ns. With no hold, a spike can delay the chip's view of SCL past the change
  of SDA, and that looks like a START or a STOP.

**What it does not prove.** This is a simulation of the RTL. The wires are a
model, with no crosstalk, ground bounce or reflections, and nobody has measured
the threshold of the real pads. Synchronizer metastability is not modelled.
"""


def main():
    check = '--check' in sys.argv
    harness, = [os.path.abspath(a) for a in sys.argv[1:] if a != '--check']
    trials = 10 if check else 100
    jobs = [(harness, case, f, 1000 * i + f, trials)
            for i, case in enumerate(CASES) for f in FILTERS]
    with multiprocessing.Pool(max(2, (os.cpu_count() or 2) - 2)) as pool:
        results = pool.map(cell, jobs, chunksize=1)
    rows = {case[0]: results[len(FILTERS) * i:][:len(FILTERS)] for i, case in enumerate(CASES)}
    table = ['| Wires | ' + ' | '.join('Filter %s' % (f or 'off') for f in FILTERS) + ' |',
             '|---|' + '---:|' * len(FILTERS)]
    table += ['| %s | %s |' % (name, ' | '.join(map(str, row))) for name, row in rows.items()]
    print('\n'.join(table))
    if not check:
        with open(os.path.join(ROOT, 'docs', 'bad-wires.md'), 'w', newline='\n') as page:
            page.write(PAGE.format(trials=trials, table='\n'.join(table)))
        return 0
    # The filter must carry the demo, and the wires must be bad enough to need it.
    beyond = {'Spikes of 50 ns, SDA hold 0', 'Spikes of 150 ns'}
    lost = [name for name, row in rows.items() if name not in beyond and row[-1] < trials]
    easy = [name for name in ('1000 ns edges, 3 % noise', 'Spikes of 50 ns') if rows[name][0]]
    print('FAIL with the filter on: %s; without it, passing: %s' % (lost, easy)
          if lost or easy else 'PASS: every trial with the filter at 8 clocks, none without it')
    return bool(lost or easy)


if __name__ == '__main__':
    sys.exit(main())
