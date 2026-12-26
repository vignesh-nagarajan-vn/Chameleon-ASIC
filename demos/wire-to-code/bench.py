"""The bench of demos/wire-to-code: the chip's host, which serves two debuggers.

    GDB --> debugger.py --+--> OpenOCD --> harness.cpp --> engine 0 --> JTAG
                          +--> I2C breakpoints ----------> engine 1 --> bus

    python3 bench.py HARNESS WAVEFILE JTAG_PORT OPENOCD_GDB_PORT GDB_PORT
"""

import asyncio
import os
import signal
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'breakpoints'))

import bench                                # noqa: E402  demos/breakpoints/bench.py
from board import ROOT, log                 # noqa: E402
from chameleon import asm, host             # noqa: E402
from debugger import Debugger               # noqa: E402

JTAG = 0                                    # engine
PAGE = {0x50: 8}                            # a 24C02 stores up to 8 bytes at once


class Byte(bench.Byte):
    """A byte where the device puts it. The chip counts up from the register
    pointer. In a write, an EEPROM counts inside a page: after its last byte
    comes its first one (24C02 data sheet, page write)."""

    def __init__(self, device, read, register, index, value, clock):
        page = PAGE.get(device)
        if page and not read and register is not None:
            first = register - index
            register = (first & -page | register & page - 1) & 0xFF
        super().__init__(device, read, register, index, value, clock)


bench.Byte = Byte                           # its Bus makes them


class Bus(bench.Bus):
    engine, base = 1, 3                     # programs/jtag has the first three words
    ended = every = wraps = False

    def __init__(self, harness, wave, jtag_port, gdb_port):
        super().__init__(harness, wave, jtag_port)
        self.stub = Debugger(self, int(gdb_port), log)
        jtag = asm.assemble_file(os.path.join(ROOT, 'programs', 'jtag', 'jtag.cham'))[0]
        assert len(jtag.words) <= self.base
        self.write(jtag.base, jtag.words)
        self.write(host.engine_addr(JTAG, host.CFG0), host.cfg_words(   # its README
            jtag.config(), 0x100, autopull=True, autopush=True, pull_bits=32, push_bits=16,
            side_base=0, out_base=1, in_base=3))
        self.write(host.engine_addr(JTAG, host.CONTROL), [host.CTRL_START])
        log('programs/jtag: %d words, on the JTAG port' % len(jtag.words))

    def set_watches(self, wanted):
        """The chip looks for the address it counted to. A write that wraps in a
        page gets to the watched one by another way, so then the host looks."""
        self.wraps = any(not read and address >> 16 in PAGE for address, read in wanted)
        self.step(self.every)
        return super().set_watches(wanted)

    def step(self, on):
        self.every = on
        super().step(on or self.wraps)

    def end(self):
        self.ended = True

    async def run(self):
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, self.end)     # run.sh is done
        while not self.ended:
            self.call('i 4000' if self.pending else 'j 4000')
            if not self.pending:
                self.drain()
                self.check()
            await asyncio.sleep(0)


async def main(harness, wave, jtag_port, openocd_port, port):
    bus = Bus(harness, wave, jtag_port, openocd_port)
    await asyncio.start_server(bus.stub.serve, '127.0.0.1', int(port))
    log('ready: JTAG for OpenOCD on port %s, GDB on port %s' % (jtag_port, port))
    await bus.run()
    log('JTAG clocks: ' + bus.call('c'))


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
