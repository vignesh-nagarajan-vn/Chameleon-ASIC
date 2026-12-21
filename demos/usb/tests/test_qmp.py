"""The QMP client pauses the guest once, even when two users nest."""

import asyncio
import json

from usbsim import qmp


def test_nested_pauses_stop_and_cont_once_each(tmp_path):
    path = str(tmp_path / 'qmp.sock')
    seen = []

    async def fake_qemu(reader, writer):
        writer.write(b'{"QMP": {"version": {}}}\n')
        await writer.drain()
        while True:
            line = await reader.readline()
            if not line:
                return
            seen.append(json.loads(line)['execute'])
            # QEMU sends events between answers; the client must skip them
            writer.write(b'{"event": "STOP"}\n{"return": {}}\n')
            await writer.drain()

    async def run():
        server = await asyncio.start_unix_server(fake_qemu, path)
        guest = qmp.Qmp(path)

        async def poll():
            async with guest.paused():
                await asyncio.sleep(0.05)

        async def request():
            await asyncio.sleep(0.01)
            async with guest.paused():
                await asyncio.sleep(0.01)

        await asyncio.wait_for(asyncio.gather(poll(), request()), 5)
        server.close()
        return guest

    guest = asyncio.run(run())
    assert seen == ['qmp_capabilities', 'stop', 'cont'], seen
    assert guest.depth == 0 and guest.pauses == 1
