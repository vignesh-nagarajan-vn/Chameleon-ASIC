"""RemoteBus keeps requests and answers paired, also when a caller is
cancelled mid-request (QEMU stops an interrupt poll)."""

import asyncio
import json

from usbsim.remotebus import RemoteBus


def test_cancelled_request_does_not_shift_answers():
    async def slow_sim(reader, writer):
        n = 0
        while True:
            line = await reader.readline()
            if not line:
                return
            req = json.loads(line)
            n += 1
            await asyncio.sleep(0.05)          # the simulation is slow
            answer = {'packet': [n]} if req['op'] == 'receive' else {}
            writer.write((json.dumps(answer) + '\n').encode())
            await writer.drain()

    async def run():
        server = await asyncio.start_server(slow_sim, '127.0.0.1', 0)
        port = server.sockets[0].getsockname()[1]
        bus = RemoteBus('127.0.0.1', port)
        await bus.connect()
        poll = asyncio.ensure_future(bus.receive())   # answer 1
        await asyncio.sleep(0.01)
        poll.cancel()
        await bus.reset()                             # answer 2: {}
        got = await bus.receive()                     # answer 3
        bus.close()
        server.close()
        return got

    assert asyncio.run(run()) == [3]
