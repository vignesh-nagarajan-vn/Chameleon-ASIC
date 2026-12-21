"""Serve the simulated chip over usbredir. Use --model for a reference run."""

import argparse
import asyncio
import json
import socket
import time
from pathlib import Path

from . import device, hostctl, usbredir


def log(msg):
    print('[bridge %.3f] %s' % (time.monotonic(), msg), flush=True)


class GuestClock:
    """Serialize slow transfers and stop guest time while the simulator works."""

    def __init__(self, path):
        self.lock = asyncio.Lock()
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        self.sock.connect(str(path))
        self.stream = self.sock.makefile('rb')
        if 'QMP' not in json.loads(self.stream.readline()):
            raise RuntimeError('missing QMP greeting')
        self.command('qmp_capabilities')

    def command(self, name):
        self.sock.sendall(json.dumps({'execute': name}).encode() + b'\n')
        while True:
            reply = json.loads(self.stream.readline())
            if 'error' in reply:
                raise RuntimeError(reply)
            if 'return' in reply:
                return

    async def __aenter__(self):
        await self.lock.acquire()
        try:
            self.command('stop')
        except Exception:
            self.lock.release()
            raise

    async def __aexit__(self, *exc):
        try:
            self.command('cont')
        finally:
            self.lock.release()

    def close(self):
        self.stream.close()
        self.sock.close()


class Typist:
    """Feed one HID report at a time, after an actual configured IN poll."""

    def __init__(self, text, ready_log, enqueue):
        self.reports = iter(device.key_reports(text))
        self.ready_log = ready_log
        self.enqueue = enqueue
        self.pending = False
        self.started = False

    async def poll(self, data):
        if not self.started:
            if self.ready_log and b'H1: ready' not in self.ready_log.read_bytes():
                return
            log('interrupt IN active, guest ready')
            self.started = True
        if self.pending and data is None:
            return   # keep the same report in SRAM across NAKs
        report = next(self.reports, None)
        if report is not None:
            await self.enqueue(report)
            self.pending = True


async def connect(args, reader, writer):
    if args.model:
        keyboard = device.Keyboard()
        bus = hostctl.ModelBus(keyboard)

        async def enqueue(report):
            keyboard.reports.append(report)
    else:
        from sim.fast import FastBus
        from sim.usb_init import load, send_key

        bus = FastBus()

        async def enqueue(report):
            await send_key(bus, report)

    try:
        if not args.model:
            await load(bus)
        host = hostctl.Host(bus, nak_limit=32)
        typist = Typist(args.type, args.ready_log, enqueue)
        bridge = usbredir.Bridge(host, reader, writer, log=log, on_poll=typist.poll)
        if args.qmp:
            log('pausing guest time during transfers')
            bridge.lock = GuestClock(args.qmp)
        try:
            await bridge.run()
        finally:
            if args.qmp:
                bridge.lock.close()
        log('stats %s' % bridge.stats)
    finally:
        if not args.model:
            bus.close()
        writer.close()


async def serve(args):
    done = asyncio.get_running_loop().create_future()

    async def on_connect(reader, writer):
        server.close()
        log('QEMU connected to %s' % ('model' if args.model else 'chip'))
        try:
            await connect(args, reader, writer)
        except Exception as exc:
            done.set_exception(exc)
        else:
            done.set_result(None)

    server = await asyncio.start_server(on_connect, args.host, args.port)
    log('listening on %s:%d' % (args.host, args.port))
    async with server:
        await done


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=4000)
    p.add_argument('--type', default='', help='one line to type, without the final Enter')
    p.add_argument('--qmp', type=Path, help='pause guest during slow simulation')
    p.add_argument('--model', action='store_true')
    p.add_argument('--ready-log', type=Path, help='wait for guest readiness on this serial log')
    args = p.parse_args()
    args.type = args.type.removesuffix('\\n').removesuffix('\n') + '\n' if args.type else ''
    asyncio.run(serve(args))


if __name__ == '__main__':
    main()
