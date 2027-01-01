"""The bench of linux.sh: a Linux guest, the chip with a repair in it, and a sensor that lies.

    python3 linux.py HARNESS WAVEFILE SOCKET repair|nothing TRUTH.json

Bit 6 of every whole degree that the sensor sends is stuck at 1, so 21.5 degrees arrive as 85.5.
The repair clears that bit, in every reading, from the moment it is installed. After that the
host never touches the chip again: `write` and `read` of its SPI raise an error.
"""

import asyncio
import json
import os
import random
import socket
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'breakpoints'))
import bench                    # noqa: E402
import repair                   # noqa: E402
from vhost_i2c import Adapter   # noqa: E402

SENSOR, TEMPERATURE, STUCK = 0x48, 0, 0x40


class Bus(bench.Bus):
    def __init__(self, *arguments, fix):
        super().__init__(*arguments)
        repair.quiet(self)
        if fix:
            repair.install(self, 0, (SENSOR, TEMPERATURE, True, 0), repair.bits(0xFF & ~STUCK, 0))
        self.frames, self.truth, self.took = 0, [], []
        self.random, self.now = random.Random('live repair'), 43

    def write(self, address, words):
        assert not hasattr(self, 'frames'), 'the host is not needed any more'
        super().write(address, words)

    def read(self, address, count=1):
        assert not hasattr(self, 'frames'), 'the host is not needed any more'
        return super().read(address, count)

    def drain(self):
        pass

    def check(self):
        pass

    def transfer(self, address, messages, done):
        if address == SENSOR and messages[0] == (False, bytes([TEMPERATURE])) and len(messages) == 2:
            # Half degrees from 0 to 63.5. The next one differs by up to 3 degrees
            self.now = min(127, max(0, self.now + self.random.randint(-6, 6)))
            self.call('t %d' % ((self.now // 2 | STUCK) * 1000 + self.now % 2 * 500))
            self.truth.append(self.now * 500)
            first = self.clock

            def finished(ok, got):
                self.took.append(self.clock - first)
                done(ok, got)
            return super().transfer(address, messages, finished)
        super().transfer(address, messages, done)


async def main(harness, wave, path, kind, out):
    bus = Bus(harness, wave, fix=kind == 'repair')
    loop, listener = asyncio.get_running_loop(), socket.socket(socket.AF_UNIX)
    listener.bind(path)
    listener.listen(1)
    bench.log('ready')
    if not os.environ.get('VERBOSE'):
        bench.log = lambda text: None

    def guest():
        Adapter(listener.accept()[0], loop, bus.transfer, bench.log)
    loop.add_reader(listener, guest)
    work = asyncio.create_task(bus.run())
    while not os.path.exists(path + '.end') and not work.done():
        await asyncio.sleep(0.2)
    if work.done():
        work.result()                   # it ends only with an error
    work.cancel()
    with open(out, 'w') as f:
        json.dump(dict(truth=bus.truth, clocks=bus.took), f)


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
