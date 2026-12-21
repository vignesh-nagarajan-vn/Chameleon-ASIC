"""A small QMP client: pause the QEMU guest while a slow device works.

Linux gives a control transfer 5 s (USB_CTRL_GET_TIMEOUT). The chip RTL
runs about 30 s of wall time per ms of bus time, so the bridge stops the
guest's clocks while a transfer runs and starts them again once QEMU has
the answer. The guest sees a device that answers in no time at all.
"""

import asyncio
import contextlib
import json
import time


class Qmp:
    def __init__(self, path, log=print):
        self.path = path
        self.log = log
        self.reader = self.writer = None
        self.pauses = 0
        self.paused_seconds = 0.0
        self.depth = 0                  # paused() can nest (a poll and a request)
        self.started = self.t0 = time.monotonic()
        self.lock = asyncio.Lock()

    async def connect(self):
        self.reader, self.writer = await asyncio.open_unix_connection(self.path)
        await self.reader.readline()                 # greeting
        await self._exchange('qmp_capabilities')     # the caller holds the lock

    async def command(self, name):
        # Shielded and locked: a cancelled caller still reads its answer,
        # and two callers never interleave on the socket.
        return await asyncio.shield(asyncio.ensure_future(self._command(name)))

    async def _command(self, name):
        async with self.lock:
            return await self._exchange(name)

    async def _exchange(self, name):
        if self.writer is None:
            await self.connect()
        self.writer.write((json.dumps({'execute': name}) + '\n').encode())
        await self.writer.drain()
        while True:
            reply = json.loads(await self.reader.readline())
            if 'return' in reply:
                return reply['return']
            if 'error' in reply:
                raise RuntimeError('QMP %s: %s' % (name, reply['error']))
            # anything else is an event (STOP, RESUME): skip it

    def guest_seconds(self):
        """Wall time the guest has run since this client started: its
        clocks stand still while paused."""
        now = time.monotonic()
        current = now - self.t0 if self.depth else 0.0
        return now - self.started - self.paused_seconds - current

    @contextlib.asynccontextmanager
    async def paused(self):
        self.depth += 1
        try:
            # inside the try: a caller cancelled during 'stop' still
            # brings the depth back down and resumes the guest
            if self.depth == 1:
                self.t0 = time.monotonic()
                await self.command('stop')
            yield
        finally:
            self.depth -= 1
            if self.depth == 0:
                self.pauses += 1
                self.paused_seconds += time.monotonic() - self.t0
                await self.command('cont')
