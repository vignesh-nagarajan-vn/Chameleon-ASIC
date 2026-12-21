"""Reference USB low-speed HID boot keyboard, at the packet level.

This is the behavior the H1 chip firmware has to reproduce: the same
descriptors, the same answers to every standard and HID request Linux sends
while it enumerates a keyboard, and the same handshakes (USB 2.0 chapters
8.5 and 9, HID 1.11 chapter 7 and appendix B).

The bridge can run against this model instead of the chip, so the Linux
side of the H1 demo (QEMU, usbredir, the kernel's HID driver) is proven
before the firmware exists. The descriptor tables are also the data the
firmware stores in program memory with `.word` (ISA v1.4 `LD`).
"""

from . import link

VENDOR_ID = 0x1209   # pid.codes, open hardware vendor ID
PRODUCT_ID = 0x0001  # pid.codes test PID, for use in development only
STRINGS = {1: 'Chameleon', 2: 'Chameleon HID keyboard', 3: 'H1'}

DEVICE_DESCRIPTOR = bytes([
    18, 1,           # bLength, DEVICE
    0x10, 0x01,      # bcdUSB 1.10
    0, 0, 0,         # class in the interface
    8,               # bMaxPacketSize0: the only size low speed allows
    VENDOR_ID & 0xFF, VENDOR_ID >> 8,
    PRODUCT_ID & 0xFF, PRODUCT_ID >> 8,
    0x00, 0x01,      # bcdDevice 1.00
    1, 2, 3,         # manufacturer, product, serial strings
    1,               # one configuration
])

# HID 1.11 appendix B.1: the boot keyboard report descriptor.
REPORT_DESCRIPTOR = bytes([
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01,             # Generic Desktop, Keyboard
    0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7,             # modifiers E0 to E7
    0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    0x95, 0x01, 0x75, 0x08, 0x81, 0x01,             # reserved byte
    0x95, 0x05, 0x75, 0x01, 0x05, 0x08, 0x19, 0x01, 0x29, 0x05, 0x91, 0x02,  # LEDs
    0x95, 0x01, 0x75, 0x03, 0x91, 0x01,             # LED padding
    0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65,
    0x05, 0x07, 0x19, 0x00, 0x29, 0x65, 0x81, 0x00,  # six key codes
    0xC0,
])

INTERVAL_MS = 10
CONFIG_DESCRIPTOR = bytes([
    9, 2, 34, 0,     # CONFIGURATION, total length 34
    1, 1, 0,         # one interface, configuration value 1, no string
    0xA0, 50,        # bus powered, remote wakeup, 100 mA
    9, 4, 0, 0, 1,   # INTERFACE 0, alt 0, one endpoint
    3, 1, 1, 0,      # HID, boot subclass, keyboard protocol, no string
    9, 0x21, 0x11, 0x01, 0, 1,   # HID 1.11, no country, one descriptor
    0x22, len(REPORT_DESCRIPTOR), 0,
    7, 5, 0x81, 3, 8, 0, INTERVAL_MS,   # ENDPOINT 1 IN, interrupt, 8 bytes
])
HID_DESCRIPTOR = CONFIG_DESCRIPTOR[18:27]


def string_descriptor(index):
    if index == 0:
        return bytes([4, 3, 0x09, 0x04])  # US English
    text = STRINGS[index].encode('utf-16-le')
    return bytes([2 + len(text), 3]) + text


# HID usage codes (HID usage tables, keyboard page) for typing text.
_KEYS = {' ': 0x2C, '\n': 0x28, '-': 0x2D, '.': 0x37, '/': 0x38, '=': 0x2E}
_KEYS.update({chr(ord('a') + i): 0x04 + i for i in range(26)})
_KEYS.update({str(i): 0x1E + i - 1 for i in range(1, 10)})
_KEYS['0'] = 0x27
_SHIFTED = {'!': '1', '@': '2', '#': '3', '$': '4', '%': '5', '^': '6', '&': '7',
            '*': '8', '(': '9', ')': '0', '_': '-', '+': '=', '?': '/', '>': '.'}
LEFT_SHIFT = 0x02


def key_reports(text):
    """Boot reports that type [text]: a press and a release per character."""
    reports = []
    for ch in text:
        mod = 0
        if ch.isupper():
            mod, ch = LEFT_SHIFT, ch.lower()
        elif ch in _SHIFTED:
            mod, ch = LEFT_SHIFT, _SHIFTED[ch]
        if ch not in _KEYS:
            raise ValueError('no key for %r' % ch)
        reports.append(bytes([mod, 0, _KEYS[ch], 0, 0, 0, 0, 0]))
        reports.append(bytes(8))
    return reports


class Keyboard:
    """Answers one packet at a time, as a device on the wire does.

    receive(packet) takes a packet from the host and returns the reply
    packet, or None when the device stays silent (a token or data packet it
    ignores, or a handshake from the host)."""

    def __init__(self, text=''):
        self.log = []
        self.reports = key_reports(text)
        self.leds = 0
        self.reset()

    def reset(self):
        self.address = 0
        self.new_address = None
        self.configuration = 0
        self.protocol = 1        # report protocol after reset (HID 7.2.6)
        self.idle = 0
        self.expect = None       # what the last token announced
        self.ep0_in = None       # control data stage still to send
        self.ep0_in_toggle = 1
        self.ep0_sent = 0        # bytes of the last DATA packet, until its ACK
        self.ep0_dir_in = True
        self.ep0_status_pending = False
        self.ep0_out_request = None
        self.ep1_toggle = 0
        self.ep1_sent = None
        self.halted_ep0 = False
        self.last_in = None      # which DATA packet the next ACK is for

    def type_text(self, text):
        self.reports += key_reports(text)

    def receive(self, packet):
        error = link.check_packet(packet)
        if error:
            self.log.append('ignored bad packet: %s' % error)
            self.expect = None
            return None
        pid = packet[0]
        if pid in link.TOKENS:
            addr, endp = link.token_fields(packet)
            if addr != self.address:
                self.expect = None
                return None
            if pid == link.IN:
                self.expect = None
                return self._in(endp)
            self.expect = (pid, endp)
            return None
        if pid in link.DATA:
            expect, self.expect = self.expect, None
            if expect is None:
                return None
            return self._data(expect, pid, link.payload(packet))
        if pid == link.ACK:
            self._acked()
        return None

    # IN tokens

    def _in(self, endp):
        if endp == 0:
            if self.halted_ep0:
                return link.handshake(link.STALL)
            if self.ep0_status_pending and not self.ep0_dir_in:
                self.last_in = 'status'
                return link.data_packet(link.DATA1, b'')   # status stage of an OUT request
            if self.ep0_dir_in and self.ep0_in is not None:
                chunk = self.ep0_in[:8]
                self.ep0_sent = len(chunk)
                self.last_in = 'ep0'
                return link.data_packet(link.DATA1 if self.ep0_in_toggle else link.DATA0, chunk)
            return link.handshake(link.NAK)
        if endp == 1 and self.configuration:
            if self.ep1_sent is None:
                if not self.reports:
                    return link.handshake(link.NAK)
                self.ep1_sent = self.reports[0]
            pid = link.DATA1 if self.ep1_toggle else link.DATA0
            self.last_in = 'ep1'
            return link.data_packet(pid, self.ep1_sent)
        return link.handshake(link.STALL)

    def _acked(self):
        """The host ACKed the last DATA packet this device sent."""
        last, self.last_in = self.last_in, None
        if last == 'status':
            self.ep0_status_pending = False
            if self.new_address is not None:
                self.address, self.new_address = self.new_address, None
        elif last == 'ep0' and self.ep0_in is not None:
            self.ep0_in = self.ep0_in[self.ep0_sent:]
            self.ep0_in_toggle ^= 1
            self.ep0_sent = 0
        elif last == 'ep1' and self.ep1_sent is not None:
            self.reports.pop(0)
            self.ep1_sent = None
            self.ep1_toggle ^= 1

    # SETUP and OUT data

    def _data(self, expect, pid, data):
        token_pid, endp = expect
        if token_pid == link.SETUP:
            if endp != 0 or pid != link.DATA0 or len(data) != 8:
                return None
            self.halted_ep0 = False
            self._setup(bytes(data))
            return link.handshake(link.ACK)
        # OUT
        if endp != 0:
            return link.handshake(link.STALL)
        if self.ep0_out_request is not None and data:
            self._out_data(bytes(data))
        if self.ep0_dir_in:
            # status stage of an IN request: a zero-length DATA1
            self.ep0_in = None
        else:
            self.ep0_status_pending = True
        return link.handshake(link.ACK)

    def _setup(self, setup):
        rtype, req = setup[0], setup[1]
        value = setup[2] | setup[3] << 8
        index = setup[4] | setup[5] << 8
        length = setup[6] | setup[7] << 8
        self.log.append('SETUP %02x %02x value %04x index %04x length %d'
                        % (rtype, req, value, index, length))
        self.ep0_dir_in = bool(rtype & 0x80)
        self.ep0_in_toggle = 1
        self.ep0_sent = 0
        self.ep0_out_request = None
        self.ep0_status_pending = not self.ep0_dir_in and length == 0
        reply = self._request(rtype, req, value, index, length)
        if reply is None:
            self.halted_ep0 = True   # protocol stall until the next SETUP
            self.ep0_status_pending = False
            self.ep0_in = None
            return
        if self.ep0_dir_in:
            self.ep0_in = bytes(reply)[:length]

    def _request(self, rtype, req, value, index, length):
        """Answer for an IN request, b'' for an accepted OUT request, None
        to stall."""
        kind, index_lo = value >> 8, value & 0xFF
        if rtype == 0x80 and req == 6:            # GET_DESCRIPTOR
            if kind == 1:
                return DEVICE_DESCRIPTOR
            if kind == 2:
                return CONFIG_DESCRIPTOR
            if kind == 3 and (index_lo == 0 or index_lo in STRINGS):
                return string_descriptor(index_lo)
            return None
        if rtype == 0x81 and req == 6:            # GET_DESCRIPTOR, interface
            if kind == 0x22:
                return REPORT_DESCRIPTOR
            if kind == 0x21:
                return HID_DESCRIPTOR
            return None
        if rtype == 0x00 and req == 5:            # SET_ADDRESS, after the status stage
            self.new_address = value & 0x7F
            return b''
        if rtype == 0x00 and req == 9:            # SET_CONFIGURATION
            if value not in (0, 1):
                return None
            self.configuration = value
            self.ep1_toggle = 0
            return b''
        if rtype == 0x80 and req == 8:            # GET_CONFIGURATION
            return bytes([self.configuration])
        if rtype in (0x80, 0x81, 0x82) and req == 0:   # GET_STATUS
            return bytes(2)
        if rtype in (0x00, 0x01, 0x02) and req in (1, 3):   # CLEAR/SET_FEATURE
            return b''
        if rtype == 0x81 and req == 10:           # GET_INTERFACE
            return bytes(1)
        if rtype == 0x01 and req == 11:           # SET_INTERFACE, alt 0 only
            return b'' if value == 0 else None
        if rtype == 0x21 and req == 0x0A:         # HID SET_IDLE
            self.idle = value >> 8
            return b''
        if rtype == 0x21 and req == 0x0B:         # HID SET_PROTOCOL
            self.protocol = value & 1
            return b''
        if rtype == 0xA1 and req == 0x03:         # HID GET_PROTOCOL
            return bytes([self.protocol])
        if rtype == 0xA1 and req == 0x02:         # HID GET_IDLE
            return bytes([self.idle])
        if rtype == 0xA1 and req == 0x01:         # HID GET_REPORT
            return bytes(8)
        if rtype == 0x21 and req == 0x09:         # HID SET_REPORT: LED byte follows
            self.ep0_out_request = 'leds'
            return b''
        return None

    def _out_data(self, data):
        if self.ep0_out_request == 'leds':
            self.leds = data[0]
            self.log.append('LEDs %#04x' % self.leds)
        self.ep0_out_request = None
