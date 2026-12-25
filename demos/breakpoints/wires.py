"""Breakpoints on bad wires: how much noise the chip's glitch filter removes,
and what one spike on the host's own SPI link does.

    python3 demos/breakpoints/wires.py HARNESS           writes docs/bad-wires.md
    python3 demos/breakpoints/wires.py HARNESS --check   fewer trials, for CI

HARNESS is the program that run.sh builds from harness.cpp. Every trial is one
read of the temperature sensor through the RTL. A breakpoint stops it, the host
changes the byte and lets the bus go on. Then an EEPROM write and a read back.

The serial trials do the same with programs/uart_break, on one of 24 bytes.
The host's link gets one spike of one clock, at every clock of a frame.
"""

import multiprocessing
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from chameleon import asm, host, serialbreak, wirebreak  # noqa: E402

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


# The same for a serial line: rise and fall time, noise, spike width, mean gap
SERIAL = [
    ('Ideal wires', 0, 0, 0, 0),
    ('300 ns edges, 3 % noise', 18, .03, 0, 0),
    ('1000 ns edges, 5 % noise', 60, .05, 0, 0),
    ('Spikes of 17 ns', 0, 0, 1, 2000),
    ('Spikes of 50 ns', 0, 0, 3, 2000),
    ('Spikes of 100 ns', 0, 0, 6, 2000),
    ('Spikes of 150 ns', 0, 0, 9, 2000),
    ('1000 ns edges, 3 % noise, spikes of 50 ns', 60, .03, 3, 2000),
]
BAUD = 460_800


class Link:
    """The simulated board, and the host's SPI to the chip on it."""

    def __init__(self, harness):
        self.sim = subprocess.Popen([harness, os.devnull], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True)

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

    def read(self, address, count=None):
        words = host.parse_read(bytes.fromhex(
            self.call('s ' + bytes(host.read_frame(address, count or 1)).hex())), count or 1)
        return words if count else words[0]


class Chip(Link):
    def __init__(self, harness, filter_clocks, wires, seed):
        super().__init__(harness)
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


def serial_trial(harness, wires, filter_clocks, rng):
    """24 bytes each way. A breakpoint stops one, and the host changes it."""
    chip, rx, tx = Link(harness), 1, 2
    try:
        p = asm.assemble_file(os.path.join(ROOT, 'programs', 'uart_break', 'uart_break.cham'))[0]
        chip.write(p.base, p.words)
        for pin in (0, 1):
            chip.write(host.xbar_out_addr(pin), [host.route(host.src_engine(tx, pin))])
        for pin in (2, 3):
            chip.write(host.xbar_out_addr(pin), [host.route(host.src_pass(host.in_pin_ui(pin)))])
        chip.write(host.X_FILTER_UI, list(host.filter_words(
            {host.in_pin_ui(k): filter_clocks for k in range(4)})))
        for engine, pin, words in zip((rx, tx), (0, 1), serialbreak.configs(p, BAUD)):
            chip.write(host.xbar_in_addr(engine), [host.input_selects([host.in_pin_ui(pin)])])
            chip.write(host.engine_addr(engine, host.CFG0), words)
        chip.write(host.global_addr(host.G_IRQ_MASK), [1 << tx])
        for engine in (rx, tx):
            chip.write(host.engine_addr(engine, host.CONTROL), [host.CTRL_START])
        for address, words in serialbreak.writes(*serialbreak.value(p, 0, 0xF5)):
            chip.write(address, words)
        bit = 60e6 / BAUD
        chip.call('b %f %f' % (bit * rng.uniform(.99, 1.01), bit * rng.uniform(.99, 1.01)))
        chip.call('n %g %g %d %d %d' % (*wires, rng.randrange(1 << 32)))
        there = [rng.randrange(0xF0) for _ in range(24)]
        back = rng.randbytes(24)
        at = rng.randrange(24)
        there[at] = 0xF5
        chip.call('u 0 ' + bytes(there).hex())
        chip.call('u 1 ' + back.hex())
        there[at] = 0x11
        stops = 0
        for _ in range(60):
            chip.call('i %d' % (10 * bit))
            if chip.irq:
                places = serialbreak.waiting(p, chip.read(p.labels['head']), chip.read(p.labels['tail']))
                if stops or not places or chip.read(places[0]) != 0xF5:
                    return False
                stops = 1
                chip.write(places[0], [0x11])
                chip.write(host.engine_addr(tx, host.CONTROL), [host.CTRL_STICKY_CLEAR])
                chip.write(p.labels['hold'], [0])
        a, b, _, _, errors = chip.call('v').split()
        return stops == 1 and b == bytes(there).hex() and a == back.hex() and errors == '0'
    finally:
        chip.close()


def serial_cell(job):
    harness, case, clocks, seed, trials = job
    rng = random.Random(seed)
    return sum(serial_trial(harness, case[1:], clocks, rng) for _ in range(trials))


PINS = {5: 'MOSI', 6: 'SCK', 7: 'CS_N'}
BLOCK = 0x100
REGISTERS = [(host.engine_addr(e, host.CFG0), 4) for e in range(4)] + [
    (host.xbar_out_addr(0), 32), (host.global_addr(host.G_IRQ_MASK), 1)]


def link_cell(job):
    """One frame of four words with a spike of one clock on one pin, once for
    each place of the spike. Counts what happened."""
    harness, kind, pin, places = job
    rng = random.Random(5)
    words = [rng.getrandbits(32) for _ in range(4)]
    memory = [0xA5000000 | k * 0x101 for k in range(1024)]
    image = ''.join('%08x' % w for w in memory)
    want = list(memory)
    if kind == 'write':
        want[BLOCK:BLOCK + 4] = words
        frame = host.write_frame(BLOCK, words)
    else:
        frame = host.read_frame(BLOCK, 4)
    count = dict.fromkeys(('tried', 'harmless', 'seen', 'elsewhere', 'silent'), 0)
    chip = clean = None
    for at in places:
        if chip is None:
            chip = Link(harness)
            clean = [chip.read(*r) for r in REGISTERS]
        chip.call('p ' + image)
        chip.call('h %d %d 1' % (pin, at))
        answer = bytes.fromhex(chip.call('s ' + bytes(frame).hex()))
        text = chip.call('p')
        now = [int(text[k:k + 8], 16) for k in range(0, 8192, 8)]
        registers = [chip.read(*r) for r in REGISTERS] != clean
        block = slice(BLOCK, BLOCK + 4)
        seen = now[block] != want[block] if kind == 'write' else host.parse_read(answer, 4) != memory[block]
        other = registers or now[:BLOCK] + now[BLOCK + 4:] != want[:BLOCK] + want[BLOCK + 4:] or (
            kind == 'read' and now[block] != memory[block])
        for name, yes in (('tried', True), ('harmless', not seen and not other), ('seen', seen),
                          ('elsewhere', other), ('silent', other and not seen)):
            count[name] += yes
        if registers:
            chip.close()
            chip = None
    if chip:
        chip.close()
    return count


def link_jobs(harness, stride):
    for kind, size in (('write', 3 + 16), ('read', 4 + 16)):
        for pin in PINS:
            places = range(0, 12 * (8 * size + 1), stride)
            for part in range(4):
                yield harness, kind, pin, places[part::4]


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

## A serial line

The same for [uart_break](../programs/uart_break/README.md) at 460,800 baud, {serial_trials}
trials each. 24 bytes go each way, with both clocks up to 1 % off. A breakpoint
stops one byte and the host changes it. A trial passes if everything else
arrives as it was sent. Here a driver pushes both edges, so both are slow.

{serial}

Slow and noisy edges do no harm, because the program looks at the middle of a
bit. A spike at that moment is a wrong bit, with this chip as with any receiver
that looks once. With the filter at 8 clocks, spikes of 100 ns do nothing.

The [USB cable](../demos/usb-break/README.md) has a check of its own in
`faults.py`, with spikes of 50 ns and the same filter.

## The host's link

The three pins of the host's SPI have no filter, and the frames carry no
checksum. So what does one spike of one clock (17 ns) do? Each row is one frame
of four words, with the spike at each of its clocks in turn.

{link}

- **On SCK a spike is a clock.** The bits behind it move by one place, so the
  words are wrong, or the address is.
- **A read can become a write.** The commands are `0x02` and `0x01`, one place
  apart. After an extra clock the chip can take a read for a write, and it
  writes the zeros on MOSI to its program memory.
- **It always shows.** Whenever a spike changed something it should not have,
  the words of that same frame were wrong too.

So a host should compare: read a program back after loading it, before the
engines start, and load all of it again if a word differs. On a link with
spikes, a wrong word while the engines run means the same.
[host-interface.md](host-interface.md) has the rule.

## Limits

**What it does not prove.** This is a simulation of the RTL. The wires are a
model, with no crosstalk, ground bounce or reflections, and nobody has measured
the threshold of the real pads. Synchronizer metastability is not modelled.
"""


def main():
    check = '--check' in sys.argv
    harness, = [os.path.abspath(a) for a in sys.argv[1:] if a != '--check']
    trials, serial_trials = (10, 4) if check else (100, 40)
    jobs = [(harness, case, f, 1000 * i + f, trials)
            for i, case in enumerate(CASES) for f in FILTERS]
    with multiprocessing.Pool(max(2, (os.cpu_count() or 2) - 2)) as pool:
        results = pool.map(cell, jobs, chunksize=1)
        serial = pool.map(serial_cell, [(harness, case, f, 1000 * i + f, serial_trials)
                                        for i, case in enumerate(SERIAL) for f in FILTERS], chunksize=1)
        parts = list(link_jobs(harness, 13 if check else 1))
        link = {}
        for (_, kind, pin, _), count in zip(parts, pool.imap(link_cell, parts)):
            total = link.setdefault((kind, pin), dict.fromkeys(count, 0))
            for name in count:
                total[name] += count[name]
    rows = {case[0]: results[len(FILTERS) * i:][:len(FILTERS)] for i, case in enumerate(CASES)}
    table = ['| Wires | ' + ' | '.join('Filter %s' % (f or 'off') for f in FILTERS) + ' |',
             '|---|' + '---:|' * len(FILTERS)]
    table += ['| %s | %s |' % (name, ' | '.join(map(str, row))) for name, row in rows.items()]
    serial_rows = {case[0]: serial[len(FILTERS) * i:][:len(FILTERS)] for i, case in enumerate(SERIAL)}
    serial_table = table[:2] + ['| %s | %s |' % (name, ' | '.join(map(str, row)))
                                for name, row in serial_rows.items()]
    link_table = ['| Frame | Spike on | Places | No effect | Wrong words in the frame | Something else changed too | Changed without a sign |',
                  '|---|---|---:|---:|---:|---:|---:|']
    link_table += ['| %s | %s | %s |' % (kind.capitalize(), PINS[pin], ' | '.join(
        str(count[n]) for n in ('tried', 'harmless', 'seen', 'elsewhere', 'silent')))
        for (kind, pin), count in link.items()]
    print('\n'.join(table + [''] + serial_table + [''] + link_table))
    if not check:
        with open(os.path.join(ROOT, 'docs', 'bad-wires.md'), 'w', newline='\n') as page:
            page.write(PAGE.format(
                trials=trials, table='\n'.join(table), serial_trials=serial_trials,
                serial='\n'.join(serial_table), link='\n'.join(link_table)))
        return 0
    # The filter must carry the demo, and the wires must be bad enough to need it.
    beyond = {'Spikes of 50 ns, SDA hold 0', 'Spikes of 150 ns'}
    lost = [name for name, row in rows.items() if name not in beyond and row[-1] < trials]
    easy = [name for name in ('1000 ns edges, 3 % noise', 'Spikes of 50 ns') if rows[name][0]]
    lost += [name + ' (serial)' for name, row in serial_rows.items()
             if name != 'Spikes of 150 ns' and row[-1] < serial_trials]
    silent = [key for key, count in link.items() if count['silent']]
    print('FAIL with the filter on: %s; without it, passing: %s; silent on the host link: %s'
          % (lost, easy, silent) if lost or easy or silent
          else 'PASS: every trial with the filter at 8 clocks, the hard ones not without it, '
               'and no change behind the back of the host')
    return bool(lost or easy or silent)


if __name__ == '__main__':
    sys.exit(main())
