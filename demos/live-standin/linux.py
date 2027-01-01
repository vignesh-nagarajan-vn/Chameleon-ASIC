"""The bench of ../live-repair/linux.sh for this demo: Linux talks, and its sensor dies and comes back.

    python3 linux.py HARNESS WAVEFILE SOCKET standin|nothing RESULT.json
"""

import asyncio
import json
import os
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import talk                     # noqa: E402
from vhost_i2c import Adapter   # noqa: E402


async def main(harness, wave, path, kind, out):
    bus = talk.Bus(harness, wave, 'linux', fix=kind == 'standin')
    loop, listener = asyncio.get_running_loop(), socket.socket(socket.AF_UNIX)
    listener.bind(path)
    listener.listen(1)
    talk.bench.log('ready')
    talk.bench.log = lambda text: None
    loop.add_reader(listener, lambda: Adapter(listener.accept()[0], loop, bus.transfer, talk.bench.log))
    work = asyncio.create_task(bus.run())
    while not os.path.exists(path + '.end') and not work.done():
        await asyncio.sleep(0.2)
    if work.done():
        work.result()                   # it ends only with an error
    work.cancel()
    with open(out, 'w') as f:
        json.dump(dict(readings=bus.readings, writes=bus.writes, before=bus.before, deaths=bus.deaths), f)


if __name__ == '__main__':
    asyncio.run(main(*sys.argv[1:]))
