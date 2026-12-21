"""The usbredir protocol, device side, so QEMU's usb-redir device can attach
a USB device we drive at the packet level.

Written from usbredirproto.h (usbredir 0.7, LGPL; only the wire format is
used, no code). The other side of the socket is QEMU's `usb-redir` device,
which plays the usbredir guest. This module plays the usbredir host: it
announces the device, answers control transfers and forwards interrupt IN
reports.

All fields are little endian. This side does not announce 64-bit ids, so
every header is 12 bytes: type, length of what follows, 32-bit id.

QEMU handles SET_ADDRESS itself and turns SET_CONFIGURATION and
SET_INTERFACE into their own packets (hw/usb/redirect.c), so the bridge
gives the device its bus address itself when it attaches.
"""

import asyncio
import contextlib
import traceback
import struct

from . import hostctl

# Packet types (usbredirproto.h enum).
HELLO, DEVICE_CONNECT, DEVICE_DISCONNECT, RESET = 0, 1, 2, 3
INTERFACE_INFO, EP_INFO = 4, 5
SET_CONFIGURATION, GET_CONFIGURATION, CONFIGURATION_STATUS = 6, 7, 8
SET_ALT_SETTING, GET_ALT_SETTING, ALT_SETTING_STATUS = 9, 10, 11
START_INTERRUPT_RECEIVING, STOP_INTERRUPT_RECEIVING = 15, 16
INTERRUPT_RECEIVING_STATUS = 17
CANCEL_DATA_PACKET = 21
FILTER_REJECT, FILTER_FILTER, DEVICE_DISCONNECT_ACK = 22, 23, 24
CONTROL_PACKET, BULK_PACKET, ISO_PACKET, INTERRUPT_PACKET = 100, 101, 102, 103

NAMES = {v: k for k, v in globals().items() if isinstance(v, int) and k.isupper()}

# Status codes.
SUCCESS, CANCELLED, INVAL, IOERROR, STALL, TIMEOUT = 0, 1, 2, 3, 4, 5

# Capabilities (bit numbers).
CAP_BULK_STREAMS = 0
CAP_CONNECT_DEVICE_VERSION = 1
CAP_EP_INFO_MAX_PACKET_SIZE = 4
CAP_64BITS_IDS = 5
OUR_CAPS = 1 << CAP_CONNECT_DEVICE_VERSION | 1 << CAP_EP_INFO_MAX_PACKET_SIZE

SPEED_LOW = 0
TYPE_CONTROL, TYPE_INTERRUPT, TYPE_INVALID = 0, 3, 255

HEADER = struct.Struct('<III')
CONTROL = struct.Struct('<BBBBHHH')     # endpoint, request, requesttype, status, value, index, length
INTERRUPT = struct.Struct('<BBH')       # endpoint, status, length


def ep_index(ep):
    """usbredir's endpoint array index: OUT endpoints 0 to 15, IN 16 to 31."""
    return ((ep & 0x80) >> 3) | (ep & 0x0F)


def hello(version='chameleon-usb-bridge'):
    return version.encode().ljust(64, b'\0')[:64] + struct.pack('<I', OUR_CAPS)


def interface_info(interfaces):
    body = struct.pack('<I', len(interfaces))
    for field in ('number', 'class', 'subclass', 'protocol'):
        values = [i[field] for i in interfaces] + [0] * (32 - len(interfaces))
        body += bytes(values)
    return body


def ep_info(endpoints, with_max_packet):
    types, intervals, ifaces, sizes = [TYPE_INVALID] * 32, [0] * 32, [0] * 32, [0] * 32
    for ep in (0x00, 0x80):
        types[ep_index(ep)], sizes[ep_index(ep)] = TYPE_CONTROL, 8
    for e in endpoints:
        k = ep_index(e['address'])
        types[k], intervals[k], ifaces[k], sizes[k] = (e['type'], e['interval'],
                                                       e['interface'], e['max_packet'])
    body = bytes(types) + bytes(intervals) + bytes(ifaces)
    if with_max_packet:
        body += struct.pack('<32H', *sizes)
    return body


def device_connect(device, with_version):
    body = struct.pack('<BBBBHH', SPEED_LOW, device[4], device[5], device[6],
                       device[8] | device[9] << 8, device[10] | device[11] << 8)
    if with_version:
        body += struct.pack('<H', device[12] | device[13] << 8)
    return body


@contextlib.asynccontextmanager
async def _not_paused():
    yield


class Bridge:
    """One usbredir connection, backed by a hostctl.Host on any bus.

    The device is enumerated on its own bus first (reset, SET_ADDRESS, the
    descriptors), then announced to QEMU, which runs its own enumeration
    through control packets."""

    def __init__(self, host, reader, writer, address=1, log=print, on_configured=None,
                 paused=None, on_leds=None, pause_polls=False):
        self.host = host
        # paused(): an async context during which the guest's clocks stop,
        # for a device slower than the guest's timeouts (usbsim.qmp)
        self.paused = paused or _not_paused
        self.trace = False
        # pause_polls: also stop the guest during each interrupt poll, so
        # its clocks advance only by the poll interval (a slow device)
        self.pause_polls = pause_polls
        self.reader = reader
        self.writer = writer
        self.address = address
        self.log = log
        self.on_configured = on_configured
        # on_leds(bridge): the guest's HID driver set the keyboard LEDs
        # (SET_REPORT), so the OS, not the BIOS, has the keyboard now
        self.on_leds = on_leds
        self.peer_caps = 0
        self.configuration = 0
        self.lock = asyncio.Lock()
        self.pollers = {}
        self.next_id = 0
        self.info = None
        self.stats = {'control': 0, 'stall': 0, 'reports': 0}

    def mutual(self, cap):
        return bool(self.peer_caps & OUR_CAPS & 1 << cap)

    def send(self, kind, body, ident=None):
        if ident is None:
            ident, self.next_id = self.next_id, self.next_id + 1
        self.writer.write(HEADER.pack(kind, len(body), ident & 0xFFFFFFFF) + body)

    async def read_packet(self):
        head = await self.reader.readexactly(HEADER.size)
        kind, length, ident = HEADER.unpack(head)
        body = await self.reader.readexactly(length)
        return kind, ident, body

    async def attach(self):
        async with self.lock:
            self.info = await self.host.enumerate(self.address)
        interfaces, endpoints = hostctl.parse_config(self.info['config'])
        self.endpoints = {e['address']: e for e in endpoints}
        self.send(INTERFACE_INFO, interface_info(interfaces))
        self.send(EP_INFO, ep_info(endpoints, self.mutual(CAP_EP_INFO_MAX_PACKET_SIZE)))
        self.send(DEVICE_CONNECT, device_connect(self.info['device'],
                                                 self.mutual(CAP_CONNECT_DEVICE_VERSION)))
        await self.writer.drain()
        d = self.info['device']
        self.log('attached %04x:%04x "%s" at address %d' % (
            d[8] | d[9] << 8, d[10] | d[11] << 8,
            self.info['strings'].get(d[15], ''), self.address))

    async def run(self):
        self.send(HELLO, hello())
        await self.writer.drain()
        try:
            while True:
                kind, ident, body = await self.read_packet()
                if self.trace:
                    self.log('<- %s %s' % (NAMES.get(kind, kind), body[:16].hex()))
                await self.handle(kind, ident, body)
                await self.writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError) as e:
            self.log('connection closed: %r' % e)
            if self.trace:
                self.log(''.join(traceback.format_exc()))
        finally:
            for task in self.pollers.values():
                task.cancel()

    async def handle(self, kind, ident, body):
        if kind in (HELLO, CONTROL_PACKET, SET_CONFIGURATION, SET_ALT_SETTING, RESET):
            # Each of these makes the guest wait for the device.
            async with self.paused():
                await self._handle(kind, ident, body)
                await self.writer.drain()
        else:
            await self._handle(kind, ident, body)

    async def _handle(self, kind, ident, body):
        if kind == HELLO:
            version = body[:64].split(b'\0')[0].decode(errors='replace')
            self.peer_caps = struct.unpack_from('<I', body, 64)[0] if len(body) >= 68 else 0
            self.log('peer hello "%s", caps %#x' % (version, self.peer_caps))
            await self.attach()
        elif kind == CONTROL_PACKET:
            await self.control(ident, body)
        elif kind == SET_CONFIGURATION:
            value = body[0]
            status = await self.request(hostctl.request(0x00, 9, value, 0, 0))
            if status == SUCCESS:
                self.configuration = value
            self.send(CONFIGURATION_STATUS, bytes([status, self.configuration]), ident)
            if status == SUCCESS and value and self.on_configured:
                self.on_configured(self)
        elif kind == GET_CONFIGURATION:
            self.send(CONFIGURATION_STATUS, bytes([SUCCESS, self.configuration]), ident)
        elif kind == SET_ALT_SETTING:
            iface, alt = body[0], body[1]
            status = await self.request(hostctl.request(0x01, 11, alt, iface, 0))
            self.send(ALT_SETTING_STATUS, bytes([status, iface, alt]), ident)
        elif kind == GET_ALT_SETTING:
            self.send(ALT_SETTING_STATUS, bytes([SUCCESS, body[0], 0]), ident)
        elif kind == START_INTERRUPT_RECEIVING:
            ep = body[0]
            if ep not in self.pollers:
                self.pollers[ep] = asyncio.ensure_future(self.poll(ep))
            self.send(INTERRUPT_RECEIVING_STATUS, bytes([SUCCESS, ep]), ident)
        elif kind == STOP_INTERRUPT_RECEIVING:
            ep = body[0]
            task = self.pollers.pop(ep, None)
            if task:
                task.cancel()
            self.send(INTERRUPT_RECEIVING_STATUS, bytes([SUCCESS, ep]), ident)
        elif kind == RESET:
            # A port reset puts the device back at address 0.
            async with self.lock:
                await self.host.bus.reset()
                await self.host.control(0, hostctl.request(0x00, 5, self.address, 0, 0))
            self.configuration = 0
        elif kind in (CANCEL_DATA_PACKET, FILTER_FILTER, FILTER_REJECT, DEVICE_DISCONNECT_ACK):
            pass   # transfers finish before the next packet is read, so nothing to cancel
        elif kind == INTERRUPT_PACKET:
            ep, _, length = INTERRUPT.unpack_from(body)
            self.send(INTERRUPT_PACKET, INTERRUPT.pack(ep, STALL, 0), ident)
        else:
            self.log('ignored usbredir packet %s' % NAMES.get(kind, kind))

    async def request(self, setup, out_data=b''):
        async with self.lock:
            try:
                await self.host.control(self.address, setup, out_data)
                return SUCCESS
            except hostctl.UsbError:
                self.stats['stall'] += 1
                return STALL

    async def control(self, ident, body):
        ep, req, rtype, _, value, index, length = CONTROL.unpack_from(body)
        data = body[CONTROL.size:]
        setup = hostctl.request(rtype, req, value, index, length)
        self.stats['control'] += 1
        async with self.lock:
            try:
                reply = await self.host.control(self.address, setup, data)
                status = SUCCESS
            except hostctl.UsbError as e:
                self.log('control %s: %s' % (setup.hex(), e))
                reply, status = b'', STALL
                self.stats['stall'] += 1
        if rtype == 0x21 and req == 0x09 and status == SUCCESS and self.on_leds:
            self.on_leds(self)
        if rtype & 0x80:
            self.send(CONTROL_PACKET, CONTROL.pack(ep, req, rtype, status, value, index,
                                                   len(reply)) + reply, ident)
        else:
            self.send(CONTROL_PACKET, CONTROL.pack(ep, req, rtype, status, value, index,
                                                   len(data) if status == SUCCESS else 0), ident)

    async def poll(self, ep):
        """Poll an interrupt IN endpoint at its interval and forward data."""
        interval = max(1, self.endpoints.get(ep, {}).get('interval', 10)) / 1000
        while True:
            async with contextlib.AsyncExitStack() as stack:
                if self.pause_polls:
                    await stack.enter_async_context(self.paused())
                async with self.lock:
                    try:
                        data = await self.host.interrupt_in(self.address, ep & 0x0F)
                        status = SUCCESS
                    except hostctl.UsbError:
                        data, status = b'', STALL
            if data is not None:
                self.send(INTERRUPT_PACKET, INTERRUPT.pack(ep, status, len(data)) + data)
                if self.trace:
                    self.log('-> interrupt %s' % data.hex())
                await self.writer.drain()
                self.stats['reports'] += 1
                if status != SUCCESS:
                    return
            await asyncio.sleep(interval)
