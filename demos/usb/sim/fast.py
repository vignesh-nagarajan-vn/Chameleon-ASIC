"""Clock the Verilated top in C++. Exchange complete SPI frames and USB symbols."""

import asyncio
import os
from pathlib import Path
import subprocess
import time

from chameleon import host
from usbsim import link


class FastBus:
    def __init__(self):
        self.process = subprocess.Popen(
            [os.getenv("H1_SIM", Path(__file__).parent / "obj_dir" / "Vchip")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.trace = []
        self.last_error = None
        self.idle(0)

    def close(self):
        self.process.stdin.close()
        self.process.wait()
        self.process.stdout.close()
        if self.process.returncode:
            raise RuntimeError(f"Verilator exited with {self.process.returncode}")

    def _call(self, cmd):
        print(cmd, file=self.process.stdin, flush=True)
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("Verilator stopped during " + cmd[:32])
        clocks, _, data = line.strip().partition(" ")
        self.clock = int(clocks)
        return data

    def idle(self, clocks):
        self._call(f"i {clocks}")

    def _spi(self, frame):
        return bytes.fromhex(self._call("s " + bytes(frame).hex()))

    async def write(self, addr, words):
        self._spi(host.write_frame(addr, words))

    async def read(self, addr, count=1):
        return host.parse_read(self._spi(host.read_frame(addr, count)), count)

    async def send(self, packet):
        self.trace.append((self.clock, "host", link.describe(packet)))
        self._call("t " + "".join(str(dp * 2 + dm) for dp, dm in link.encode(packet)))

    async def receive(self, timeout_bits=18):
        raw = self._call(f"r {timeout_bits * 40}")
        symbols = [(int(c) >> 1, int(c) & 1) for c in raw]
        packet, self.last_error = link.decode(symbols) if raw else (None, "timeout")
        self.trace.append((self.clock, "device", self.last_error or link.describe(packet)))
        return None if self.last_error else packet

    async def reset(self):
        self.trace.append((self.clock, "host", "bus reset"))
        self.idle(400)  # allow the last device EOP to finish
        self._call("z 0")


async def benchmark():
    bus = FastBus()
    try:
        words = [0x12345678, 0xAA55AA55]
        await bus.write(0, words)
        assert await bus.read(0, 2) == words
        from sim.usb_init import load
        from usbsim.hostctl import Host

        await load(bus)
        bus.idle(320)
        controller = Host(bus, nak_limit=20)
        before = bus.clock
        start = time.perf_counter()
        for _ in range(10):
            descriptor = await controller.get_descriptor(0, 1, 0, 18)
            assert descriptor[:2] == bytes([18, 1])
        elapsed = time.perf_counter() - start
        clocks = bus.clock - before
        print(f"{clocks} clocks in {elapsed:.3f} s, {clocks / elapsed / 1e6:.3f} MHz, "
              f"{elapsed * 60e6 / clocks:.1f} ms per simulated ms (GET_DESCRIPTOR)")
    finally:
        bus.close()


if __name__ == "__main__":
    asyncio.run(benchmark())
