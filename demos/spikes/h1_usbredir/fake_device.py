"""Minimal usbredir peer that answers as a USB low-speed HID keyboard.

Spike for gate G5 (H1 tooling). QEMU's `usb-redir` device is the usbredir
"guest" side; this script is the "host" side, the role usbredirhost plays
for a real device. It speaks the protocol of usbredirproto.h (version 0.7)
directly, with 32-bit packet ids (we do not advertise cap_64bits_ids).

Usage: python3 fake_device.py [port]   (QEMU connects as a chardev client)

The descriptors are canned here. In the real H1 bridge, every control
packet becomes SETUP/IN/OUT transactions on the simulated D+/D- pins of
Chameleon, and the bytes come from the chip.
"""

import socket
import struct
import sys
import threading
import time

# Packet types (usbredirproto.h)
HELLO, DEVICE_CONNECT, DEVICE_DISCONNECT, RESET = 0, 1, 2, 3
INTERFACE_INFO, EP_INFO = 4, 5
SET_CONFIGURATION, GET_CONFIGURATION, CONFIGURATION_STATUS = 6, 7, 8
SET_ALT_SETTING, GET_ALT_SETTING, ALT_SETTING_STATUS = 9, 10, 11
START_INTERRUPT_RECEIVING, STOP_INTERRUPT_RECEIVING = 15, 16
INTERRUPT_RECEIVING_STATUS = 17
CANCEL_DATA_PACKET = 21
CONTROL_PACKET, BULK_PACKET, ISO_PACKET, INTERRUPT_PACKET = 100, 101, 102, 103

ST_SUCCESS, ST_STALL = 0, 4
SPEED_LOW = 0
CAP_CONNECT_DEVICE_VERSION = 1
CAP_EP_INFO_MAX_PACKET_SIZE = 4
CAPS = (1 << CAP_CONNECT_DEVICE_VERSION) | (1 << CAP_EP_INFO_MAX_PACKET_SIZE)

NAMES = {v: k for k, v in globals().items() if isinstance(v, int) and k.isupper()
         and k not in ('CAPS', 'SPEED_LOW') and not k.startswith(('ST_', 'CAP_'))}

# Descriptors: boot keyboard, VID 1209 (pid.codes) PID 0001 (test PID).
DEVICE = bytes([18, 1, 0x10, 0x01, 0, 0, 0, 8, 0x09, 0x12, 0x01, 0x00,
                0x00, 0x01, 1, 2, 0, 1])
REPORT = bytes([
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7,
    0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02, 0x95, 0x01,
    0x75, 0x08, 0x81, 0x01, 0x95, 0x05, 0x75, 0x01, 0x05, 0x08, 0x19, 0x01,
    0x29, 0x05, 0x91, 0x02, 0x95, 0x01, 0x75, 0x03, 0x91, 0x01, 0x95, 0x06,
    0x75, 0x08, 0x15, 0x00, 0x25, 0x65, 0x05, 0x07, 0x19, 0x00, 0x29, 0x65,
    0x81, 0x00, 0xC0])
HID = bytes([9, 0x21, 0x11, 0x01, 0, 1, 0x22, len(REPORT), 0])
IFACE = bytes([9, 4, 0, 0, 1, 3, 1, 1, 0])
EP1 = bytes([7, 5, 0x81, 3, 8, 0, 10])
CONFIG_BODY = IFACE + HID + EP1
CONFIG = bytes([9, 2, 9 + len(CONFIG_BODY), 0, 1, 1, 0, 0x80, 50]) + CONFIG_BODY


def string_desc(s):
    b = s.encode('utf-16-le')
    return bytes([2 + len(b), 3]) + b


STRINGS = {0: bytes([4, 3, 0x09, 0x04]),
           1: string_desc('Chameleon'),
           2: string_desc('Chameleon USB LS keyboard (spike)')}


def log(*a):
    print(f'[{time.monotonic():9.3f}]', *a, flush=True)


class Peer:
    def __init__(self, sock):
        self.s = sock
        self.lock = threading.Lock()
        self.buf = b''
        self.irq_on = False

    def send(self, ptype, body=b'', pid=0):
        with self.lock:
            self.s.sendall(struct.pack('<III', ptype, len(body), pid) + body)

    def recv(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise EOFError
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def hello(self):
        version = b'chameleon-g5-spike'.ljust(64, b'\0')
        self.send(HELLO, version + struct.pack('<I', CAPS))

    def connect_device(self):
        n = 32
        ii = struct.pack('<I', 1) + bytes([0] + [0] * 31) + bytes([3] + [0] * 31) \
            + bytes([1] + [0] * 31) + bytes([1] + [0] * 31)
        self.send(INTERFACE_INFO, ii)
        types = [255] * n
        intervals = [0] * n
        mps = [0] * n
        for idx in (0, 16):          # EP0 OUT and IN: control
            types[idx], mps[idx] = 0, 8
        types[17], intervals[17], mps[17] = 3, 10, 8   # EP1 IN: interrupt
        ei = bytes(types) + bytes(intervals) + bytes([0] * n) + struct.pack('<32H', *mps)
        self.send(EP_INFO, ei)
        dc = struct.pack('<BBBBHHH', SPEED_LOW, 0, 0, 0, 0x1209, 0x0001, 0x0100)
        self.send(DEVICE_CONNECT, dc)
        log('sent interface_info, ep_info, device_connect (low speed)')

    def control(self, pid, body):
        ep, req, rtype, _st, value, index, length = struct.unpack('<BBBBHHH', body[:10])
        data = None
        if rtype == 0x80 and req == 6:
            kind, idx = value >> 8, value & 0xFF
            data = {1: DEVICE, 2: CONFIG}.get(kind) if kind != 3 else STRINGS.get(idx)
        elif rtype == 0x81 and req == 6 and value >> 8 == 0x22:
            data = REPORT
        elif rtype == 0x80 and req == 0:
            data = b'\0\0'
        elif rtype in (0x21,) and req in (0x0A, 0x09, 0x0B):   # SET_IDLE, SET_REPORT, SET_PROTOCOL
            data = b''
        elif rtype == 0x00 and req in (5, 9):                    # SET_ADDRESS / SET_CONFIG (rare here)
            data = b''
        if data is None:
            log(f'control rt={rtype:02x} req={req:02x} val={value:04x} idx={index:04x} len={length} -> STALL')
            self.send(CONTROL_PACKET, struct.pack('<BBBBHHH', ep, req, rtype, ST_STALL, value, index, 0), pid)
            return
        if rtype & 0x80:
            data = data[:length]
        log(f'control rt={rtype:02x} req={req:02x} val={value:04x} idx={index:04x} len={length} -> {len(data)} bytes')
        out_len = len(data) if rtype & 0x80 else length
        self.send(CONTROL_PACKET,
                  struct.pack('<BBBBHHH', ep, req, rtype, ST_SUCCESS, value, index, out_len)
                  + (data if rtype & 0x80 else b''), pid)

    def typist(self):
        """While the guest polls EP1, type 'h', 'i', Enter every 2 s.

        SeaBIOS enumerates the keyboard first, then Linux; both poll EP1."""
        while True:
            time.sleep(2)
            if not self.irq_on:
                continue
            for usage in (0x0B, 0x0C, 0x28):
                for report in (bytes([0, 0, usage, 0, 0, 0, 0, 0]), bytes(8)):
                    self.send(INTERRUPT_PACKET, struct.pack('<BBH', 0x81, ST_SUCCESS, 8) + report, 0)
                    time.sleep(0.05)
            log('typed h, i, Enter on EP1')

    def run(self):
        self.hello()
        while True:
            ptype, length, pid = struct.unpack('<III', self.recv(12))
            body = self.recv(length)
            name = NAMES.get(ptype, ptype)
            if ptype == HELLO:
                caps = struct.unpack('<I', body[64:68])[0] if length >= 68 else 0
                log(f'hello from {body[:64].rstrip(bytes(1)).decode()!r} caps={caps:#x}')
                self.connect_device()
            elif ptype == CONTROL_PACKET:
                self.control(pid, body)
            elif ptype in (SET_CONFIGURATION, GET_CONFIGURATION):
                cfg = body[0] if ptype == SET_CONFIGURATION else 1
                log(f'{name} {cfg}')
                self.send(CONFIGURATION_STATUS, bytes([ST_SUCCESS, cfg]), pid)
            elif ptype in (SET_ALT_SETTING, GET_ALT_SETTING):
                log(f'{name} {body.hex()}')
                self.send(ALT_SETTING_STATUS, bytes([ST_SUCCESS, body[0], 0]), pid)
            elif ptype == START_INTERRUPT_RECEIVING:
                log(f'start_interrupt_receiving ep={body[0]:#x}')
                self.send(INTERRUPT_RECEIVING_STATUS, bytes([ST_SUCCESS, body[0]]), pid)
                if not self.irq_on and not hasattr(self, 'typing'):
                    self.typing = threading.Thread(target=self.typist, daemon=True)
                    self.typing.start()
                self.irq_on = True
            elif ptype == STOP_INTERRUPT_RECEIVING:
                self.irq_on = False
                self.send(INTERRUPT_RECEIVING_STATUS, bytes([ST_SUCCESS, body[0]]), pid)
            elif ptype == INTERRUPT_PACKET:
                log(f'interrupt OUT {body.hex()}')
            elif ptype == RESET:
                self.irq_on = False
                log('reset')
            else:
                log(f'{name} len={length} (ignored)')


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', port))
    srv.listen(1)
    log(f'listening on 127.0.0.1:{port}')
    conn, _ = srv.accept()
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    log('QEMU connected')
    try:
        Peer(conn).run()
    except EOFError:
        log('QEMU closed the connection')


if __name__ == '__main__':
    main()
