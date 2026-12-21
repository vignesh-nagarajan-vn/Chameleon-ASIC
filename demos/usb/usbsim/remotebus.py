"""hostctl's bus, served by another process: the chip simulation.

The bridge runs in its own process with asyncio; the cocotb simulation of
the chip serves the bus (demos/usb/sim/test_usb_linux.py). One JSON line
per request and per answer over TCP:

    {"op": "send", "packet": [45, 0, 16]}       -> {}
    {"op": "receive"}                            -> {"packet": [...] or null}
    {"op": "reset"}                              -> {}
    {"op": "type", "text": "..."}                -> {}   the keyboard types it

The simulation blocks while it waits for a request, so the chip's clock
stands still between them: the time a request spends on TCP costs no bus
time, and a receive that follows a send still sees the device's answer.
"""

import asyncio
import json


class RemoteBus:
    def __init__(self, host, port):
        self.host, self.port = host, port
        self.reader = self.writer = None
        self.lock = asyncio.Lock()

    async def connect(self, tries=600):
        for _ in range(tries):
            try:
                self.reader, self.writer = await asyncio.open_connection(self.host, self.port)
                return
            except OSError:
                await asyncio.sleep(0.5)    # the simulation is still compiling
        raise ConnectionError('no bus at %s:%d' % (self.host, self.port))

    async def call(self, **request):
        # Shielded: if the caller is cancelled (QEMU stops an interrupt
        # poll), the request still reads its own answer, so the next one
        # does not read it instead.
        return await asyncio.shield(asyncio.ensure_future(self._call(request)))

    async def _call(self, request):
        async with self.lock:
            self.writer.write((json.dumps(request) + '\n').encode())
            await self.writer.drain()
            line = await self.reader.readline()
        if not line:
            raise ConnectionError('the bus closed')
        return json.loads(line)

    async def send(self, packet):
        await self.call(op='send', packet=list(packet))

    async def receive(self):
        return (await self.call(op='receive'))['packet']

    async def reset(self):
        await self.call(op='reset')

    async def type_text(self, text):
        await self.call(op='type', text=text)

    def close(self):
        if self.writer:
            self.writer.close()
