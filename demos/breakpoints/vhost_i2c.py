"""An I2C adapter for a QEMU guest: the device side of vhost-user for
`-device vhost-user-i2c-pci`.

Written from the vhost-user protocol text in QEMU's documentation and the
virtio 1.2 specification (split virtqueues, section 5.21 I2C adapter). It
hands each Linux transfer to `transfer(address, messages, done)` and knows
nothing about what happens on the wire. There is no timeout on this path: the
guest waits until `done` is called, as it would for a target that stretches.
"""

import mmap
import os
import socket
import struct

GET_FEATURES, SET_FEATURES, SET_OWNER, SET_MEM_TABLE = 1, 2, 3, 5
SET_VRING_NUM, SET_VRING_ADDR, SET_VRING_BASE, GET_VRING_BASE = 8, 9, 10, 11
SET_VRING_KICK, SET_VRING_CALL, GET_PROTOCOL_FEATURES = 12, 13, 15

# VERSION_1, PROTOCOL_FEATURES (QEMU 10 needs it; none are offered),
# INDIRECT_DESC (QEMU's queue has 4 slots and a register read takes 6
# descriptors), and the I2C ZERO_LENGTH_REQUEST that Linux needs
FEATURES = 1 << 32 | 1 << 30 | 1 << 28 | 1 << 0
NEXT, INDIRECT = 1, 4               # descriptor flags
FAIL_NEXT, M_RD = 1, 2              # request flags
OK, ERR = 0, 1


class Adapter:
    def __init__(self, conn, loop, transfer, log):
        self.conn, self.loop, self.transfer, self.log = conn, loop, transfer, log
        self.regions = []
        self.size = self.desc = self.avail = self.used = 0
        self.seen = self.used_idx = 0
        self.kick = self.call = None
        self.group = []
        loop.add_reader(conn, self.message)

    # vhost-user messages ----------------------------------------------------
    def message(self):
        head, fds, _, _ = socket.recv_fds(self.conn, 12, 8)
        if not head:
            self.loop.remove_reader(self.conn)
            if self.kick is not None:
                self.loop.remove_reader(self.kick)
            return
        request, _, size = struct.unpack('<III', head)
        body = self.conn.recv(size, socket.MSG_WAITALL) if size else b''
        if request == GET_FEATURES:
            self.reply(request, struct.pack('<Q', FEATURES))
        elif request == GET_PROTOCOL_FEATURES:
            self.reply(request, struct.pack('<Q', 0))
        elif request == SET_MEM_TABLE:
            count = struct.unpack_from('<I', body)[0]
            self.regions = []
            for k in range(count):
                phys, length, user, offset = struct.unpack_from('<QQQQ', body, 8 + 32 * k)
                self.regions.append((phys, user, length, offset,
                                     mmap.mmap(fds[k], length + offset)))
                os.close(fds[k])
        elif request == SET_VRING_NUM:
            self.size = struct.unpack('<II', body)[1]
        elif request == SET_VRING_BASE:
            self.seen = struct.unpack('<II', body)[1]
        elif request == SET_VRING_ADDR:
            _, _, self.desc, self.used, self.avail, _ = struct.unpack('<IIQQQQ', body)
            self.used_idx = struct.unpack('<H', self.user(self.used + 2, 2))[0]
        elif request == GET_VRING_BASE:
            self.reply(request, struct.pack('<II', 0, self.seen))
        elif request == SET_VRING_KICK:
            if self.kick is not None:
                self.loop.remove_reader(self.kick)
            self.kick = fds[0]
            self.loop.add_reader(self.kick, self.kicked)
        elif request == SET_VRING_CALL:
            self.call = fds[0] if fds else None

    def reply(self, request, body):
        self.conn.sendall(struct.pack('<III', request, 1 | 4, len(body)) + body)

    # guest memory -----------------------------------------------------------
    def find(self, address, column):
        for region in self.regions:
            if region[column] <= address < region[column] + region[2]:
                return region[4], address - region[column] + region[3]
        raise ValueError('address %#x is not guest memory' % address)

    def user(self, address, size, data=None):
        return self.access(*self.find(address, 1), size, data)

    def phys(self, address, size, data=None):
        return self.access(*self.find(address, 0), size, data)

    @staticmethod
    def access(memory, at, size, data):
        if data is None:
            return memory[at:at + size]
        memory[at:at + size] = data

    # the queue --------------------------------------------------------------
    def kicked(self):
        os.read(self.kick, 8)
        newest = struct.unpack('<H', self.user(self.avail + 2, 2))[0]
        while self.seen != newest:
            slot = self.avail + 4 + 2 * (self.seen % self.size)
            self.request(struct.unpack('<H', self.user(slot, 2))[0])
            self.seen = (self.seen + 1) & 0xFFFF

    def request(self, head):
        """One message of a transfer. The last one has FAIL_NEXT clear."""
        table, chain, k = self.user(self.desc, 16 * self.size), [], head
        address, length, flags, _ = struct.unpack_from('<QIHH', table, 16 * head)
        if flags & INDIRECT:
            table, k = self.phys(address, length), 0
        while True:
            address, length, flags, following = struct.unpack_from('<QIHH', table, 16 * k)
            chain.append((address, length))
            if not flags & NEXT:
                break
            k = following
        target, _, flags = struct.unpack('<HHI', self.phys(chain[0][0], 8))
        buffer = chain[1] if len(chain) == 3 else (0, 0)
        read = bool(flags & M_RD)
        data = b'' if read or not buffer[1] else self.phys(*buffer)
        self.group.append((head, read, buffer, data, chain[-1][0]))
        if flags & FAIL_NEXT:
            return
        group, self.group = self.group, []
        messages = [(r, b[1] if r else d) for _, r, b, d, _ in group]
        self.transfer(target >> 1, messages, lambda ok, got: self.finish(group, ok, got))

    def finish(self, group, ok, got):
        for head, read, buffer, _, status in group:
            size = 1
            if ok and read:
                self.phys(buffer[0], buffer[1], got[:buffer[1]])
                got = got[buffer[1]:]
                size += buffer[1]
            self.phys(status, 1, bytes([OK if ok else ERR]))
            slot = self.used + 4 + 8 * (self.used_idx % self.size)
            self.user(slot, 8, struct.pack('<II', head, size))
            self.used_idx = (self.used_idx + 1) & 0xFFFF
            self.user(self.used + 2, 2, struct.pack('<H', self.used_idx))
        if self.call is not None:
            os.write(self.call, struct.pack('<Q', 1))
