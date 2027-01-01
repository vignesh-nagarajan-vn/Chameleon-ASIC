"""The bench of demos/i2c-block: the one of ../wire-to-code with six devices on the bus, a program that
is in the RAM from the start, and the debugger that looks for the thread that waits (waiting.py).

    python3 bench.py HARNESS WAVEFILE JTAG_PORT OPENOCD_GDB_PORT GDB_PORT PROGRAM.elf
"""

import asyncio
import importlib.util
import os
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
W2C = os.path.join(HERE, '..', 'wire-to-code')
sys.path[:0] = [W2C, HERE]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


from waiting import Waiting                 # noqa: E402

wire = load('wire_to_code_bench', os.path.join(W2C, 'bench.py'))
log, host = wire.log, wire.host
EEPROMS = 0x50, 0x51, 0x52
wire.bench.LINEAR |= set(EEPROMS)           # the devices of harness.cpp
wire.PAGE.update({device: 8 for device in EEPROMS})
CROSS = os.environ.get('CROSS', 'riscv64-unknown-elf-')


class Bus(wire.Bus):
    def __init__(self, harness, wave, jtag_port, gdb_port, elf):
        super().__init__(harness, wave, jtag_port, gdb_port)
        self.stub = Waiting(self, int(gdb_port), log, elf)
        image = os.path.splitext(elf)[0] + '.image'
        subprocess.run([CROSS + 'objcopy', '-O', 'binary', elf, image], check=True)
        log('%s bytes of the program are in the RAM' % self.call('l ' + image))

    def release(self):
        """A controller that waited too long has given up, and it does not move the clock again. The chip's
        program still waits for that. So then it starts anew, and both sides of the bus are free."""
        byte, patience = self.pending, self.stub.patience
        late = byte and patience and self.stub.held(byte) > patience
        super().release()
        if late:
            self.call('i 60000')                # the byte goes to the device
            self.drain()
            log('%s: the controller had given up. The program on the chip starts anew' % byte)
            self.restart()

    def restart(self):
        watches, self.watches = list(self.watches), {}
        self.write(host.engine_addr(self.engine, host.CONTROL), [host.CTRL_STOP | host.CTRL_FIFO_CLEAR])
        self.load()
        self.set_watches(watches)

    async def run(self):
        """As in ../wire-to-code, but the chip's clock goes slowly while it holds a byte. JTAG clocks are
        real. The time in which GDB, OpenOCD and this program think is not: a simulation is slower than
        a chip, and they are not."""
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, self.end)
        while not self.ended:
            if self.pending:
                self.call('h 640')
            else:
                self.call('j 4000')
            if not self.pending:
                self.drain()
                self.check()
            await asyncio.sleep(0)


async def main(harness, wave, jtag_port, openocd_port, port, elf):
    bus = Bus(harness, wave, jtag_port, openocd_port, elf)
    await asyncio.start_server(bus.stub.serve, '127.0.0.1', int(port))
    log('ready: JTAG for OpenOCD on port %s, GDB on port %s' % (jtag_port, port))
    await bus.run()
    log('JTAG clocks: ' + bus.call('c'))


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
