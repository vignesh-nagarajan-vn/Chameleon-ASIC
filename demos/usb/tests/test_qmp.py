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


def test_cancel_during_stop_still_resumes(tmp_path):
    path = str(tmp_path / 'qmp.sock')
    seen = []

    async def slow_qemu(reader, writer):
        writer.write(b'{"QMP": {}}\n')
        await writer.drain()
        while True:
            line = await reader.readline()
            if not line:
                return
            seen.append(json.loads(line)['execute'])
            await asyncio.sleep(0.05)
            writer.write(b'{"return": {}}\n')
            await writer.drain()

    async def run():
        server = await asyncio.start_unix_server(slow_qemu, path)
        guest = qmp.Qmp(path)
        await guest.command('query-status')

        async def poll():
            async with guest.paused():
                await asyncio.sleep(1)

        task = asyncio.ensure_future(poll())
        await asyncio.sleep(0.02)          # inside 'stop'
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.sleep(0.2)
        server.close()
        return guest

    guest = asyncio.run(run())
    assert guest.depth == 0
    assert seen[-2:] == ['stop', 'cont'], seen


def test_guest_time_stands_still_while_paused(tmp_path):
    path = str(tmp_path / 'qmp.sock')

    async def fake_qemu(reader, writer):
        writer.write(b'{"QMP": {}}\n')
        await writer.drain()
        while await reader.readline():
            writer.write(b'{"return": {}}\n')
            await writer.drain()

    async def run():
        server = await asyncio.start_unix_server(fake_qemu, path)
        guest = qmp.Qmp(path)
        t0 = guest.guest_seconds()
        async with guest.paused():
            await asyncio.sleep(0.3)
            inside = guest.guest_seconds() - t0
        await asyncio.sleep(0.1)
        after = guest.guest_seconds() - t0
        server.close()
        return inside, after

    inside, after = asyncio.run(run())
    assert inside < 0.1, inside           # no guest time while paused
    assert 0.08 < after < 0.2, after      # only the 0.1 s after the pause
