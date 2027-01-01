"""How long does this controller put up with a held clock? The part that talks to the chip.

programs/i2c_break can hold the clock line at a chosen byte for as long as its host likes, so this needs
no new program for the chip. Only the bus is used: no debugger, and nothing about the other side but
that it writes a byte to register 0x20 of device 0x50 and then the number of its failed writes to 0x21.

A hold is fine if that second write follows within 5 ms, and says that nothing has failed.
"""

import asyncio
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('i2c_block_bench', os.path.join(HERE, '..', 'bench.py'))
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

MS = 60000                                  # clocks
HELD, REPORT = 0x500020, 0x500021
FIRST, MOST = 1.0, 1000.0                   # ms
NEAR = .01                                  # stop the search when the two ends are 1% apart


class Alone:
    """Instead of the debugger: nobody is there."""
    patience = at = None

    def __init__(self, bus):
        self.bus, self.hold = bus, True

    def frozen(self):
        """The chip stops at every write, in case it wraps in a page (../../wire-to-code/bench.py)."""
        if self.bus.pending.address != HELD or not self.hold:
            self.bus.release()


class Probe:
    def __init__(self, bus):
        self.bus, self.errors = bus, 0
        bus.stub = Alone(bus)
        bus.set_watches([(HELD, False)])

    def until(self, wanted, ms):
        """Run until `wanted` gives something, for at most so many ms."""
        end = self.bus.clock + ms * MS
        while self.bus.clock < end:
            self.bus.call('j 2000')
            self.bus.drain()
            self.bus.check()
            if (found := wanted()) is not None:
                return found

    def report(self):
        """The next number of failed writes."""
        history = self.bus.history
        seen = history.end
        return self.until(lambda: next((history.event(n).value for n in range(seen, history.end)
                                        if history.event(n).address == REPORT), None), 5)

    def hold(self, ms):
        """True if the transfer still ends well after that long."""
        bus = self.bus
        byte = self.until(lambda: bus.pending, 20)
        assert byte, 'the program does not write'
        bus.call('i %d' % max(0, byte.clock + ms * MS - bus.clock))
        ms = (bus.clock - byte.clock) / MS
        bus.stub.hold = False
        bus.release()
        said = self.report()
        fine = said == self.errors
        before = self.errors
        tries = 20
        while not fine and (said is None or said != self.errors):
            tries -= 1
            if not tries:
                bench.log('held for %.2f ms: the controller gave up, and the bus did not come back' % ms)
                return fine
            self.errors = said              # until two reports in a row are the same: the bus works again
            if said is None:                # the chip still waits for a controller that has given up
                bus.restart()
            said = self.report()
        bench.log('held for %.2f ms: %s. Failed writes: %d before, %d now, modulo 256' % (
            ms, 'fine' if fine else 'the controller gave up', before, said))
        self.errors, bus.stub.hold = said, True
        return fine

    def search(self):
        """(longest hold that was fine, shortest that was not) in ms."""
        good, bad = 0, FIRST
        if os.environ.get('EXPECTED'):      # the driver's own timeout in ms, if one knows it
            good, bad = (float(os.environ['EXPECTED']) * k for k in (1 - NEAR / 3, 1 + NEAR / 3))
            if not self.hold(good) or self.hold(bad):
                raise ValueError('it is not near %s ms' % os.environ['EXPECTED'])
            return good, bad
        while self.hold(bad):
            if bad >= MOST:
                return bad, None
            good, bad = bad, min(2 * bad, MOST)
        while bad - good > NEAR * bad:
            middle = (good + bad) / 2
            good, bad = (middle, bad) if self.hold(middle) else (good, middle)
        return good, bad


async def main(harness, wave, jtag_port, openocd_port, port, elf):
    bus = bench.Bus(harness, wave, jtag_port, openocd_port, elf)
    server = await asyncio.start_server(bus.stub.serve, '127.0.0.1', int(port))
    bench.log('ready')
    running = asyncio.create_task(bus.run())
    while not bus.stub.writer:
        await asyncio.sleep(.01)
    while bus.stub.writer:                  # GDB starts the program and leaves
        await asyncio.sleep(.01)
    await asyncio.sleep(.1)
    bus.end()
    await running
    server.close()
    good, bad = Probe(bus).search()
    with open('patience.json', 'w') as f:
        json.dump(dict(good=good, bad=bad), f)


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
