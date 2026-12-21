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


class Bridge:
    """One usbredir connection, backed by a hostctl.Host on any bus.

    Read only the descriptors required to announce the device. Guest
    requests always go back to the bus, even for those descriptors."""

    def __init__(self, host, reader, writer, address=1, log=print, on_poll=None):
        self.host = host
        self.reader = reader
        self.writer = writer
        self.address = address
        self.log = log
        self.on_poll = on_poll
        self.peer_caps = 0
        self.configuration = 0
        self.lock = asyncio.Lock()
        self.pollers = {}
        self.next_id = 0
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

    async def reset(self):
        self.log('bus reset and SET_ADDRESS %d' % self.address)
        async with self.lock:
            await self.host.bus.reset()
            await self.host.control(0, hostctl.request(0x00, 5, self.address, 0, 0))
            self.configuration = 0
            self.host.toggles.clear()

    async def attach(self):
        await self.reset()
        self.log('reading device and configuration for usbredir metadata')
        d = await self.host.get_descriptor(self.address, 1, 0, 18)
        header = await self.host.get_descriptor(self.address, 2, 0, 9)
        total = int.from_bytes(header[2:4], 'little')
        config = await self.host.get_descriptor(self.address, 2, 0, total)
        interfaces, endpoints = hostctl.parse_config(config)
        self.endpoints = {e['address']: e for e in endpoints}
        self.send(INTERFACE_INFO, interface_info(interfaces))
        self.send(EP_INFO, ep_info(endpoints, self.mutual(CAP_EP_INFO_MAX_PACKET_SIZE)))
        self.send(DEVICE_CONNECT, device_connect(d, self.mutual(CAP_CONNECT_DEVICE_VERSION)))
        await self.writer.drain()
        self.log('attached %04x:%04x at address %d' % (
            d[8] | d[9] << 8, d[10] | d[11] << 8, self.address))

    async def run(self):
        self.send(HELLO, hello())
        await self.writer.drain()
        try:
            while True:
                kind, ident, body = await self.read_packet()
                await self.handle(kind, ident, body)
                await self.writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            self.log('peer closed the connection')
        finally:
            for task in self.pollers.values():
                task.cancel()

    async def handle(self, kind, ident, body):
        if kind == HELLO:
            version = body[:64].split(b'\0')[0].decode(errors='replace')
            self.peer_caps = struct.unpack_from('<I', body, 64)[0] if len(body) >= 68 else 0
            self.log('peer hello "%s", caps %#x' % (version, self.peer_caps))
            await self.attach()
        elif kind == CONTROL_PACKET:
            await self.control(ident, body)
        elif kind == SET_CONFIGURATION:
            value = body[0]
            status, _ = await self.request(hostctl.request(0x00, 9, value, 0, 0))
            if status == SUCCESS:
                self.configuration = value
            self.send(CONFIGURATION_STATUS, bytes([status, self.configuration]), ident)
            if status == SUCCESS:
                self.host.toggles.clear()
        elif kind == GET_CONFIGURATION:
            status, data = await self.request(hostctl.request(0x80, 8, 0, 0, 1))
            self.send(CONFIGURATION_STATUS, bytes([status, data[0] if data else 0]), ident)
        elif kind == SET_ALT_SETTING:
            iface, alt = body[0], body[1]
            status, _ = await self.request(hostctl.request(0x01, 11, alt, iface, 0))
            self.send(ALT_SETTING_STATUS, bytes([status, iface, alt]), ident)
        elif kind == GET_ALT_SETTING:
            status, data = await self.request(hostctl.request(0x81, 10, 0, body[0], 1))
            self.send(ALT_SETTING_STATUS, bytes([status, body[0], data[0] if data else 0]), ident)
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
            await self.reset()
        elif kind in (CANCEL_DATA_PACKET, FILTER_FILTER, FILTER_REJECT, DEVICE_DISCONNECT_ACK):
            pass   # transfers finish before the next packet is read, so nothing to cancel
        elif kind == INTERRUPT_PACKET:
            ep, _, length = INTERRUPT.unpack_from(body)
            async with self.lock:
                toggle = self.host.toggles.get((self.address, ep), 0)
                data = body[INTERRUPT.size:][:length]
                result = await self.host.data_out(self.address, ep & 15, data, toggle)
                if result == 'ACK':
                    self.host.toggles[(self.address, ep)] = toggle ^ 1
            status = {'ACK': SUCCESS, 'STALL': STALL, 'NAK': TIMEOUT}.get(result, IOERROR)
            self.send(INTERRUPT_PACKET, INTERRUPT.pack(ep, status, length if not status else 0), ident)
        else:
            self.log('ignored usbredir packet %s' % NAMES.get(kind, kind))

    async def request(self, setup, out_data=b''):
        self.stats['control'] += 1
        self.log('control %s' % setup.hex())
        async with self.lock:
            try:
                reply = await self.host.control(self.address, setup, out_data)
                return SUCCESS, reply
            except hostctl.UsbError as e:
                self.log('control %s: %s' % (setup.hex(), e))
                self.stats['stall'] += 1
                return STALL, b''

    async def control(self, ident, body):
        ep, req, rtype, _, value, index, length = CONTROL.unpack_from(body)
        data = body[CONTROL.size:]
        setup = hostctl.request(rtype, req, value, index, length)
        status, reply = await self.request(setup, data)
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
            async with self.lock:
                try:
                    data = await self.host.interrupt_in(self.address, ep & 0x0F)
                    status = SUCCESS
                    if self.configuration and ep == 0x81 and self.on_poll:
                        await self.on_poll(data)
                except hostctl.UsbError:
                    data, status = b'', STALL
            if data is not None:
                self.send(INTERRUPT_PACKET, INTERRUPT.pack(ep, status, len(data)) + data)
                await self.writer.drain()
                self.stats['reports'] += 1
                if status != SUCCESS:
                    return
            await asyncio.sleep(interval)
