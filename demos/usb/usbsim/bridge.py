"""Command-line bridge: QEMU's usb-redir device on one side, a USB device on
the other.

    python -m usbsim.bridge --port 4000 --type "echo hello from Chameleon\\n"

then start QEMU with

    -chardev socket,id=redir0,host=127.0.0.1,port=4000
    -device usb-redir,chardev=redir0

The device is the reference keyboard (usbsim.device). The same Bridge runs
against the chip's pins inside a cocotb simulation (demos/usb/sim), once the
USB device firmware exists for ISA v1.4.
"""

import argparse
import asyncio
import contextlib
import sys
import time

from . import device, hostctl, qmp, remotebus, usbredir


def log(msg):
    print('[bridge %.3f] %s' % (time.monotonic(), msg), flush=True)


async def serve(args):
    done = asyncio.Event()

    async def on_connect(reader, writer):
        if args.bus:
            # The device is the chip, in a simulation that serves the bus.
            addr, port = args.bus.rsplit(':', 1)
            bus = remotebus.RemoteBus(addr, int(port))
            await bus.connect()
            kb = None
            type_text = bus.type_text
        else:
            kb = device.Keyboard()
            bus = hostctl.ModelBus(kb)

            async def type_text(text):
                kb.type_text(text)
        host = hostctl.Host(bus)

        typed = []

        def leds_set(bridge):
            # Type once the guest's HID driver has the keyboard: the BIOS
            # also configures it and polls it, and would eat the keys.
            if typed:
                return
            typed.append(True)

            async def later():
                # Guest time, not wall time: usbhid drops reports for 50 ms
                # after it opens the device, and a paused guest's clocks
                # stand still.
                clock = guest.guest_seconds if guest else time.monotonic
                start = clock()
                while clock() - start < args.type_delay:
                    await asyncio.sleep(0.05)
                log('typing %r' % args.type)
                await type_text(args.type)
            if args.type:
                asyncio.ensure_future(later())

        guest = qmp.Qmp(args.qmp, log=log) if args.qmp else None

        @contextlib.asynccontextmanager
        async def paused():
            # --delay makes the reference keyboard as slow as the chip RTL,
            # to show the guest needs pausing (and that pausing works).
            if guest:
                async with guest.paused():
                    await asyncio.sleep(args.delay)
                    yield
            else:
                await asyncio.sleep(args.delay)
                yield

        bridge = usbredir.Bridge(host, reader, writer, log=log, on_leds=leds_set,
                                 paused=paused, pause_polls=bool(args.bus) or args.pause_polls)
        bridge.trace = args.verbose
        log('QEMU connected')
        await bridge.run()
        log('stats %s' % bridge.stats)
        if kb:
            log('LEDs %#04x' % kb.leds)
        if guest:
            log('guest paused %d times, %.1f s in all' % (guest.pauses, guest.paused_seconds))
        for line in (kb.log if kb else []):
            if args.verbose:
                log('device: ' + line)
        done.set()

    server = await asyncio.start_server(on_connect, args.host, args.port)
    log('listening on %s:%d' % (args.host, args.port))
    async with server:
        await done.wait()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=4000)
    p.add_argument('--type', default='', help='text the keyboard types after it is configured')
    p.add_argument('--type-delay', type=float, default=2.0,
                   help='seconds of guest time from the LEDs to the first key')
    p.add_argument('--verbose', action='store_true')
    p.add_argument('--qmp', help="QEMU's QMP socket: stop the guest while the device works")
    p.add_argument('--bus', help='HOST:PORT of a simulation that serves the bus (the chip RTL)')
    p.add_argument('--pause-polls', action='store_true',
                   help='also stop the guest during interrupt polls (always on with --bus)')
    p.add_argument('--delay', type=float, default=0.0,
                   help='seconds each request takes, to stand in for a slow device')
    args = p.parse_args(argv)
    args.type = args.type.encode().decode('unicode_escape')
    asyncio.run(serve(args))


if __name__ == '__main__':
    sys.exit(main())
