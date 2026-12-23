"""The keyboard on the chip's cable: QEMU's own USB keyboard.

It sits on the USB controller of a second QEMU whose processor stopped at its
first instruction.
Each packet that the chip sends becomes one transfer descriptor for that
controller (Intel's UHCI design guide 1.1), written over the qtest socket. The
keys are pressed over QMP. So every descriptor, answer and report is QEMU's.
What a cable needs besides is added here: checksums, the DATA0/DATA1 toggle,
the ACK, and the same packet again when an ACK is lost.
"""

import json
import os
import socket
import struct

from usbsim import link

PORT, CONFIG = 0xC000, 0x80002000            # the controller is PCI device 4
COMMAND, FRAMES, PORTSC = PORT, PORT + 8, PORT + 16
LIST, DESCRIPTOR, BUFFER = 0x100000, 0x102000, 0x103000     # in QEMU's memory
STOP, ACTIVE, STALLED, NAK = 1, 1 << 23, 1 << 22, 1 << 19
KEYS = {' ': 'spc', '-': 'minus', '/': 'slash', '.': 'dot', '\n': 'ret'}


class QemuKeyboard:
    def __init__(self, qtest, qmp):
        self._qtest, self._qmp = self._open(qtest), self._open(qmp)
        self._qmp.readline()                 # its greeting
        self._ask('qmp_capabilities')
        self.sent = []                       # the reports that were acknowledged
        self.keys = []                       # (key, down) still to press
        self._tell('outl 0x%x 0x%x' % (0xCF8, CONFIG + 0x20))
        self._tell('outl 0xcfc 0x%x' % PORT)
        self._tell('outl 0x%x 0x%x' % (0xCF8, CONFIG + 4))
        self._tell('outw 0xcfc 0x5')         # ports and bus master
        self._write(LIST, struct.pack('<I', DESCRIPTOR) * 1024)
        self._write(DESCRIPTOR, struct.pack('<4I', STOP, 0, 0, 0))
        self._tell('outl 0x%x 0x%x' % (FRAMES, LIST))
        self._tell('outw 0x%x 0x1' % COMMAND)
        self.reset()

    @staticmethod
    def _open(path):
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(20)
        s.connect(path)
        return s.makefile('rw')

    def _tell(self, command):
        print(command, file=self._qtest, flush=True)
        answer = self._qtest.readline().split()
        assert answer and answer[0] == 'OK', (command, answer)
        return answer[1:]

    def _write(self, address, data):
        self._tell('write 0x%x %d 0x%s' % (address, len(data), data.hex()))

    def _read(self, address, size):
        return bytes.fromhex(self._tell('read 0x%x %d' % (address, size))[0][2:])

    def _ask(self, command, **arguments):
        print(json.dumps({'execute': command, 'arguments': arguments}), file=self._qmp, flush=True)
        while True:
            answer = json.loads(self._qmp.readline())
            assert 'error' not in answer, answer
            if 'return' in answer:
                return

    def reset(self):
        """A bus reset: the port's reset bit, then enable the port."""
        self._tell('outw 0x%x 0x200' % PORTSC)
        self._tell('outw 0x%x 0x4' % PORTSC)
        assert int(self._tell('inw 0x%x' % PORTSC)[0], 16) & 5 == 5, 'the keyboard is plugged in'
        self.toggle, self.expected = {0: 0, 1: 0}, 1
        self.token = self.unacknowledged = None

    def type_text(self, text):
        for letter in text:
            self.keys += [(KEYS.get(letter, letter), True), (KEYS.get(letter, letter), False)]

    def _transfer(self, pid, address, endpoint, data=b''):
        """One packet through the controller: the data of an IN, True, or the
        PID of the refusal; None if the keyboard is silent."""
        size = 8 if pid == link.IN else len(data)
        if data:
            self._write(BUFFER, data)
        self._write(DESCRIPTOR, struct.pack(
            '<4I', STOP, ACTIVE | 1 << 27,
            (size - 1 & 0x7FF) << 21 | endpoint << 15 | address << 8 | pid, BUFFER))
        for _ in range(100_000):             # the controller looks once a millisecond
            status, = struct.unpack('<I', self._read(DESCRIPTOR + 4, 4))
            if not status & ACTIVE or status & NAK:
                break
        self._write(DESCRIPTOR + 4, bytes(4))
        if status & STALLED:
            return link.STALL
        if status & ACTIVE:
            return link.NAK if status & NAK else None
        if status >> 16 & 0x7F:
            return None
        got = status + 1 & 0x7FF
        return self._read(BUFFER, got)[:got] if pid == link.IN and got else \
            b'' if pid == link.IN else True

    def receive(self, packet):
        """What usbsim's device model does: the answer to a packet, or None."""
        pid = packet[0]
        if link.check_packet(packet):
            self.token = None
        elif pid == link.IN:
            return self._in(*link.token_fields(packet))
        elif pid in link.TOKENS:
            self.token = (pid, *link.token_fields(packet))
        elif pid in link.DATA and self.token:
            token, self.token = self.token, None
            return self._data(*token, pid == link.DATA1, bytes(link.payload(packet)))
        elif pid == link.ACK and self.unacknowledged:
            (_, endpoint), data = self.unacknowledged
            self.unacknowledged = None
            self.toggle[endpoint] ^= 1
            if endpoint:
                self.sent.append(data)
        return None

    def _in(self, address, endpoint):
        if not self.unacknowledged or self.unacknowledged[0] != (address, endpoint):
            if endpoint and self.keys:       # one key at a time, as a hand does
                key, down = self.keys.pop(0)
                self._ask('input-send-event', events=[{'type': 'key', 'data': {
                    'down': down, 'key': {'type': 'qcode', 'data': key}}}])
            answer = self._transfer(link.IN, address, endpoint)
            if not isinstance(answer, bytes):
                return answer and link.handshake(answer)
            self.unacknowledged = (address, endpoint), answer
        data = self.unacknowledged[1]
        return link.data_packet((link.DATA0, link.DATA1)[self.toggle[endpoint]], data)

    def _data(self, pid, address, endpoint, toggle, data):
        if pid == link.OUT and toggle != self.expected:
            return link.handshake(link.ACK)  # it has this one already
        answer = self._transfer(pid, address, endpoint, data)
        if answer is not True:
            return answer and link.handshake(answer)
        if pid == link.SETUP:
            self.toggle[0], self.expected, self.unacknowledged = 1, 1, None
            if data[:2] in (b'\0\x09', b'\2\1'):
                self.toggle[1] = 0           # a new configuration starts at DATA0
        else:
            self.expected ^= 1
        return link.handshake(link.ACK)

    @staticmethod
    def from_environment():
        base = os.environ['KEYBOARD']
        return QemuKeyboard(base + '.qtest', base + '.qmp')
