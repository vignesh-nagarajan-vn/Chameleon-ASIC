"""USB host controller at the transaction level (USB 2.0 chapter 8.5).

The host talks to a bus with three coroutines:

    await bus.send(packet)        # one packet from the host
    await bus.receive()           # the device's reply packet, or None on a
                                  # bus timeout (16 to 18 bit times, 8.7.2)
    await bus.reset()             # bus reset: SE0 for at least 10 ms (7.1.7.5)

ModelBus connects to a packet-level device model (device.Keyboard). The
cocotb bus in demos/usb/sim drives the chip's pins with the same packets.
"""

from . import link


class UsbError(Exception):
    pass


class ModelBus:
    """A device model on a perfect wire. Keeps a log of the traffic."""

    def __init__(self, device):
        self.device = device
        self.reply = None
        self.trace = []

    async def send(self, packet):
        self.trace.append(('host', list(packet)))
        self.reply = self.device.receive(list(packet))

    async def receive(self):
        reply, self.reply = self.reply, None
        if reply is not None:
            self.trace.append(('device', list(reply)))
        return reply

    async def reset(self):
        self.trace.append(('host', 'reset'))
        self.device.reset()


class Host:
    """Transactions, control transfers and enumeration for one device."""

    def __init__(self, bus, nak_limit=2000, retries=3):
        self.bus = bus
        self.nak_limit = nak_limit
        self.retries = retries
        self.toggles = {}
        self.log = []

    async def _handshake(self):
        reply = await self.bus.receive()
        if reply is None:
            return None
        if link.check_packet(reply) or reply[0] not in link.HANDSHAKES:
            self.log.append('bad handshake %r' % (reply,))
            return None
        return reply[0]

    async def setup(self, addr, setup):
        """SETUP stage: always DATA0, and a device must ACK it (8.5.3)."""
        for _ in range(self.retries):
            await self.bus.send(link.token(link.SETUP, addr, 0))
            await self.bus.send(link.data_packet(link.DATA0, setup))
            hs = await self._handshake()
            if hs == link.ACK:
                return
            if hs is not None:
                raise UsbError('SETUP answered with %s' % link.PID_NAMES[hs])
        raise UsbError('no ACK to SETUP')

    async def data_in(self, addr, ep, toggle):
        """One IN transaction. Returns (payload, toggle seen), 'NAK',
        'STALL', or None after errors. ACKs every good data packet, also a
        repeated one, so the device can move on (8.6.4)."""
        for _ in range(self.retries):
            await self.bus.send(link.token(link.IN, addr, ep))
            reply = await self.bus.receive()
            if reply is None:
                continue
            error = link.check_packet(reply)
            if error:
                self.log.append('IN %d.%d: %s' % (addr, ep, error))
                continue   # no handshake: the device repeats the packet
            if reply[0] == link.NAK:
                return 'NAK'
            if reply[0] == link.STALL:
                return 'STALL'
            if reply[0] in link.DATA:
                await self.bus.send(link.handshake(link.ACK))
                return bytes(link.payload(reply)), int(reply[0] == link.DATA1)
            self.log.append('IN %d.%d: unexpected %s' % (addr, ep, link.describe(reply)))
        return None

    async def data_out(self, addr, ep, data, toggle):
        for _ in range(self.retries):
            await self.bus.send(link.token(link.OUT, addr, ep))
            await self.bus.send(link.data_packet(link.DATA1 if toggle else link.DATA0, data))
            hs = await self._handshake()
            if hs is not None:
                return link.PID_NAMES[hs]
        return None

    async def control(self, addr, setup, out_data=b''):
        """A control transfer (8.5.3). Returns the IN data (b'' for OUT
        requests). Raises UsbError on a stall or a dead device."""
        setup = bytes(setup)
        length = setup[6] | setup[7] << 8
        await self.setup(addr, setup)
        toggle, data = 1, b''
        if setup[0] & 0x80:
            while len(data) < length:
                for _ in range(self.nak_limit):
                    r = await self.data_in(addr, 0, toggle)
                    if r != 'NAK':
                        break
                if r in ('NAK', None):
                    raise UsbError('IN data stage: %s' % r)
                if r == 'STALL':
                    raise UsbError('stall')
                chunk, seen = r
                if seen != toggle:
                    continue     # a repeat of a packet already taken
                data += chunk
                toggle ^= 1
                if len(chunk) < 8:
                    break
            status = await self._out_status(addr)
        else:
            for k in range(0, len(out_data), 8):
                for _ in range(self.nak_limit):
                    hs = await self.data_out(addr, 0, out_data[k:k + 8], toggle)
                    if hs != 'NAK':
                        break
                if hs != 'ACK':
                    raise UsbError('OUT data stage: %s' % hs)
                toggle ^= 1
            status = await self._in_status(addr)
        if status != 'ok':
            raise UsbError('status stage: %s' % status)
        return data

    async def _out_status(self, addr):
        for _ in range(self.nak_limit):
            hs = await self.data_out(addr, 0, b'', 1)
            if hs == 'ACK':
                return 'ok'
            if hs != 'NAK':
                return hs
        return 'NAK'

    async def _in_status(self, addr):
        for _ in range(self.nak_limit):
            r = await self.data_in(addr, 0, 1)
            if r == 'NAK':
                continue
            if isinstance(r, tuple):
                return 'ok' if r[0] == b'' else 'data in status stage'
            return r
        return 'NAK'

    async def interrupt_in(self, addr, ep):
        """One poll of an interrupt IN endpoint: new report bytes, or None
        when the device NAKs."""
        toggle = self.toggles.get((addr, ep), 0)
        r = await self.data_in(addr, ep, toggle)
        if isinstance(r, tuple):
            data, seen = r
            if seen != toggle:
                return None   # a repeat after a lost ACK
            self.toggles[(addr, ep)] = toggle ^ 1
            return data
        if r == 'STALL':
            raise UsbError('interrupt endpoint stalled')
        return None

    async def get_descriptor(self, addr, kind, index, length, rtype=0x80, w_index=0):
        return await self.control(addr, request(rtype, 6, kind << 8 | index, w_index, length))

    async def enumerate(self, new_address=1):
        """What a host does after attach (USB 2.0 9.1.2, and the order
        Linux uses): reset, read 8 bytes of the device descriptor at
        address 0, reset again, set the address, read the full
        descriptors. Returns them as a dict."""
        await self.bus.reset()
        head = await self.get_descriptor(0, 1, 0, 8)
        if len(head) < 8 or head[1] != 1:
            raise UsbError('bad device descriptor head %r' % head)
        await self.bus.reset()
        await self.control(0, request(0x00, 5, new_address, 0, 0))
        device = await self.get_descriptor(new_address, 1, 0, 18)
        config_head = await self.get_descriptor(new_address, 2, 0, 9)
        total = config_head[2] | config_head[3] << 8
        config = await self.get_descriptor(new_address, 2, 0, total)
        strings = {}
        for k in (14, 15, 16):
            if device[k]:
                raw = await self.get_descriptor(new_address, 3, device[k], 255, w_index=0x0409)
                strings[device[k]] = raw[2:].decode('utf-16-le')
        self.toggles = {}
        return {'address': new_address, 'device': device, 'config': config,
                'strings': strings}


def request(rtype, req, value, index, length):
    return bytes([rtype, req, value & 0xFF, value >> 8, index & 0xFF, index >> 8,
                  length & 0xFF, length >> 8])


def parse_config(config):
    """Interfaces and endpoints of a configuration descriptor."""
    interfaces, endpoints, k = [], [], 0
    while k + 2 <= len(config) and config[k] >= 2:
        length, kind = config[k], config[k + 1]
        d = config[k:k + length]
        if kind == 4:
            interfaces.append({'number': d[2], 'alt': d[3], 'class': d[5],
                               'subclass': d[6], 'protocol': d[7]})
        elif kind == 5:
            endpoints.append({'address': d[2], 'type': d[3] & 3,
                              'max_packet': d[4] | d[5] << 8, 'interval': d[6],
                              'interface': interfaces[-1]['number'] if interfaces else 0})
        k += length
    return interfaces, endpoints
