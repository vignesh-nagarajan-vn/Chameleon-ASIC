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
import sys
import time

from . import device, hostctl, usbredir


def log(msg):
    print('[bridge %.3f] %s' % (time.monotonic(), msg), flush=True)


async def serve(args):
    done = asyncio.Event()

    async def on_connect(reader, writer):
        kb = device.Keyboard()
        host = hostctl.Host(hostctl.ModelBus(kb))

        typed = []

        def configured(bridge):
            # QEMU sets the configuration more than once; type only once.
            if typed:
                return
            typed.append(True)

            async def later():
                await asyncio.sleep(args.type_delay)
                log('typing %r' % args.type)
                kb.type_text(args.type)
            if args.type:
                asyncio.ensure_future(later())

        bridge = usbredir.Bridge(host, reader, writer, log=log, on_configured=configured)
        log('QEMU connected')
        await bridge.run()
        log('stats %s, LEDs %#04x' % (bridge.stats, kb.leds))
        for line in kb.log:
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
    p.add_argument('--type-delay', type=float, default=2.0)
    p.add_argument('--verbose', action='store_true')
    args = p.parse_args(argv)
    args.type = args.type.encode().decode('unicode_escape')
    asyncio.run(serve(args))


if __name__ == '__main__':
    sys.exit(main())
