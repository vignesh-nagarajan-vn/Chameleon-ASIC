"""A parallel port card for a QEMU guest, in this process: the server side of
vfio-user for `-device vfio-user-pci`.

Linux finds a PCI card with one parallel port (NetMos 9805) and uses its stock
drivers on it: parport_pc for the port, i2c-parport for an I2C adapter on the
port's pins. That driver has no bus controller to talk to. It makes every edge
of SCL and SDA itself, by writing the port's data register, and reads both
lines back in the status register. So here Linux is the bus controller, with
its own patience: it waits one second for a clock that somebody holds.

Written from the vfio-user protocol text in QEMU's documentation, the PCI
register layout and the PC parallel port registers. `lines(scl, sda)` sets
what the port lets go (1) or pulls low (0), lets time pass, and returns the
levels on the bus.
"""

import json
import os
import socket
import struct

VERSION, DMA_MAP, DMA_UNMAP, DEVICE_INFO, REGION_INFO = 1, 2, 3, 4, 5
IRQ_INFO, SET_IRQS, REGION_READ, REGION_WRITE, RESET = 7, 8, 9, 10, 13
REPLY, NO_REPLY, ERROR = 1, 0x10, 0x20
BAR0, CONFIG = 0, 7
REGIONS, IRQS = 9, 5                # as many as a VFIO PCI device has
DATA, STATUS, CONTROL = 0, 1, 2     # registers of the port

# The ELV adapter (i2c-parport type=3): data bits 0 and 1 pull SCL and SDA low,
# status bits 3 and 6 are 1 while the line is low.
PULL_SCL, PULL_SDA, SCL_LOW, SDA_LOW = 1, 2, 0x08, 0x40


def config_space():
    space = bytearray(256)
    struct.pack_into('<HHHH', space, 0, 0x9710, 0x9805, 1, 0)   # I/O enabled
    space[8:12] = bytes([1, 0, 1, 7])                           # a parallel port
    struct.pack_into('<I', space, 0x10, 1)                      # BAR 0: I/O
    struct.pack_into('<HH', space, 0x2C, 0x1000, 0x0010)        # one port, no serial
    return space


class Card:
    def __init__(self, conn, loop, lines, log):
        self.conn, self.loop, self.lines, self.log = conn, loop, lines, log
        self.config = config_space()
        self.regs = {DATA: 0, CONTROL: 0x0C}
        self.stream = b''
        loop.add_reader(conn, self.receive)

    def receive(self):
        data, fds, _, _ = socket.recv_fds(self.conn, 65536, 8)
        for fd in fds:                  # guest memory, which the card never uses
            os.close(fd)
        if not data:
            self.loop.remove_reader(self.conn)
            return
        self.stream += data
        while len(self.stream) >= 16:
            number, command, size, flags, _ = struct.unpack_from('<HHIII', self.stream)
            if len(self.stream) < size:
                break
            body, self.stream = self.stream[16:size], self.stream[size:]
            answer = self.message(command, body)
            if flags & NO_REPLY:
                continue
            kind, error = (REPLY, 0) if answer is not None else (REPLY | ERROR, 22)
            answer = answer or b''
            self.conn.sendall(struct.pack('<HHIII', number, command, 16 + len(answer), kind, error) + answer)

    def message(self, command, body):
        if command == VERSION:
            offer = {'capabilities': {'max_msg_fds': 8, 'max_data_xfer_size': 65536}}
            return struct.pack('<HH', 0, struct.unpack_from('<HH', body)[1]) + json.dumps(offer).encode() + b'\0'
        if command == DEVICE_INFO:
            return struct.pack('<IIII', 16, 1 | 2, REGIONS, IRQS)       # can reset, PCI
        if command == REGION_INFO:
            index = struct.unpack_from('<III', body)[2]
            size = {BAR0: 8, CONFIG: 256}.get(index, 0)
            return struct.pack('<IIIIQQ', 32, 3 if size else 0, index, 0, size, 0)
        if command == IRQ_INFO:
            return struct.pack('<IIII', 16, 0, struct.unpack_from('<III', body)[2], 0)
        if command in (DMA_MAP, SET_IRQS, RESET):
            return b''
        if command == DMA_UNMAP:
            return body
        if command in (REGION_READ, REGION_WRITE):
            offset, region, count = struct.unpack_from('<QII', body)
            if command == REGION_READ:
                return body[:16] + bytes(self.read(region, offset + k) for k in range(count))
            for k, value in enumerate(body[16:16 + count]):
                self.write(region, offset + k, value)
            return body[:16]
        return None

    def read(self, region, at):
        if region == CONFIG:
            return self.config[at]
        if at == STATUS:
            scl, sda = self.bus()
            return (0 if scl else SCL_LOW) | (0 if sda else SDA_LOW)
        return self.regs.get(at, 0xFF)

    def write(self, region, at, value):
        if region == CONFIG:
            if at in (4, 5):
                self.config[at] = value
        elif at in self.regs:
            self.regs[at] = value
            if at == DATA:
                self.bus()

    def bus(self):
        data = self.regs[DATA]
        return self.lines(not data & PULL_SCL, not data & PULL_SDA)
