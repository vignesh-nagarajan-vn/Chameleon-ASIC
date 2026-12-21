"""USB low-speed link layer, written from the USB 2.0 specification
(chapter 7.1 signalling, chapter 8 packets), without the chip's lane code.

Packets are lists of bytes: the PID byte first, then the payload, with the
CRC included. Line symbols are (D+, D-) pairs, one per bit time. At low
speed the idle state J is D- high and D+ low.

This module is the bit-level judge for the H1 demo, so it shares no code
with tools/chameleon or the RTL. Its CRCs are checked against the worked
examples in the USB specification in tests/test_link.py.
"""

# PIDs (USB 2.0 table 8-1). The PID byte is the 4-bit code and its complement.
OUT, IN, SOF, SETUP = 0xE1, 0x69, 0xA5, 0x2D
DATA0, DATA1 = 0xC3, 0x4B
ACK, NAK, STALL = 0xD2, 0x5A, 0x1E

TOKENS = (OUT, IN, SETUP)
DATA = (DATA0, DATA1)
HANDSHAKES = (ACK, NAK, STALL)

PID_NAMES = {OUT: 'OUT', IN: 'IN', SOF: 'SOF', SETUP: 'SETUP', DATA0: 'DATA0',
             DATA1: 'DATA1', ACK: 'ACK', NAK: 'NAK', STALL: 'STALL'}

J = (0, 1)    # low speed: D- high
K = (1, 0)
SE0 = (0, 0)

SYNC = 0x80   # KJKJKJKK after NRZI from idle J


def pid_ok(pid):
    return (pid & 0x0F) == (~pid >> 4) & 0x0F


def crc5(value, nbits=11):
    """CRC5 of a token's address and endpoint field, sent LSB first.
    Generator x^5 + x^2 + 1, register preset to ones, result inverted."""
    crc = 0x1F
    for i in range(nbits):
        bit = (value >> i) & 1
        crc = (crc >> 1) ^ (0x14 if (crc ^ bit) & 1 else 0)
    return crc ^ 0x1F


def crc16(data):
    """CRC16 of a data packet's payload. Generator x^16 + x^15 + x^2 + 1,
    preset to ones, result inverted, sent LSB first."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc ^ 0xFFFF


def token(pid, addr, endp):
    field = (addr & 0x7F) | (endp & 0x0F) << 7
    field |= crc5(field) << 11
    return [pid, field & 0xFF, field >> 8]


def data_packet(pid, payload):
    crc = crc16(payload)
    return [pid] + list(payload) + [crc & 0xFF, crc >> 8]


def handshake(pid):
    return [pid]


def check_packet(packet):
    """Return None if the packet is well formed, else the reason."""
    if not packet:
        return 'empty packet'
    pid = packet[0]
    if not pid_ok(pid):
        return 'PID check bits wrong: %#04x' % pid
    if pid in TOKENS:
        if len(packet) != 3:
            return 'token of %d bytes' % len(packet)
        field = packet[1] | packet[2] << 8
        if crc5(field & 0x7FF) != field >> 11:
            return 'bad CRC5'
    elif pid in DATA:
        if len(packet) < 3:
            return 'data packet of %d bytes' % len(packet)
        crc = packet[-2] | packet[-1] << 8
        if crc16(packet[1:-2]) != crc:
            return 'bad CRC16'
    elif pid in HANDSHAKES:
        if len(packet) != 1:
            return 'handshake of %d bytes' % len(packet)
    elif pid not in PID_NAMES:
        return 'unknown PID %#04x' % pid
    return None


def token_fields(packet):
    field = packet[1] | packet[2] << 8
    return field & 0x7F, (field >> 7) & 0x0F


def payload(packet):
    return packet[1:-2]


def describe(packet):
    if not packet:
        return '<none>'
    name = PID_NAMES.get(packet[0], '%#04x' % packet[0])
    if packet[0] in TOKENS:
        return '%s addr %d ep %d' % ((name,) + token_fields(packet))
    if packet[0] in DATA:
        return '%s [%s]' % (name, ' '.join('%02x' % b for b in payload(packet)))
    return name


# Line coding

def to_bits(packet):
    """SYNC and packet bytes, LSB first, before stuffing."""
    bits = []
    for byte in [SYNC] + list(packet):
        bits += [(byte >> i) & 1 for i in range(8)]
    return bits


def stuff(bits):
    """Insert a 0 after every six consecutive 1s (USB 2.0 7.1.9)."""
    out, ones = [], 0
    for b in bits:
        out.append(b)
        ones = ones + 1 if b else 0
        if ones == 6:
            out.append(0)
            ones = 0
    return out


def nrzi(bits, start=J):
    """A 0 is a change of state, a 1 keeps it (USB 2.0 7.1.8)."""
    level, out = start, []
    for b in bits:
        if b == 0:
            level = K if level == J else J
        out.append(level)
    return out


def encode(packet):
    """Line symbols of one packet, from the first SYNC bit to the end of
    packet: SE0 for two bit times, then J for one."""
    return nrzi(stuff(to_bits(packet))) + [SE0, SE0, J]


def decode(symbols):
    """Packet bytes from line symbols that start at the first SYNC bit.
    Returns (packet, error). The symbols end at the first SE0."""
    bits, prev = [], J
    for sym in symbols:
        if sym == SE0:
            break
        if sym not in (J, K):
            return None, 'SE1 on the line'
        bits.append(1 if sym == prev else 0)
        prev = sym
    else:
        return None, 'no end of packet'
    raw, ones, skip = [], 0, False
    for b in bits:
        if skip:
            if b != 0:
                return None, 'bit stuffing error'
            skip, ones = False, 0
            continue
        raw.append(b)
        ones = ones + 1 if b else 0
        if ones == 6:
            skip = True
    if raw[:8] != [0, 0, 0, 0, 0, 0, 0, 1]:
        return None, 'no SYNC'
    raw = raw[8:]
    if len(raw) % 8:
        # USB 2.0 7.1.9: a final stuff bit after six ones at the very end
        # is still sent; anything else is a framing error.
        return None, 'packet of %d bits is not whole bytes' % len(raw)
    packet = [sum(raw[k + i] << i for i in range(8)) for k in range(0, len(raw), 8)]
    return packet, check_packet(packet)
