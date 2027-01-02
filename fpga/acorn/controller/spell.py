"""From the calls of a program to the data bytes on the wire, without the debugger.

A call is one ioctl: I2C_RDWR with its messages, or I2C_SMBUS with its arguments. The kernel turns the second
into messages (i2c_smbus_xfer_emulated in i2c-core-smbus.c), and `messages` does the same. `Places` then gives
each data byte the address that the debugger uses for it (demos/breakpoints/bench.py): an EEPROM counts its
pointer up, any other device gives register and index."""

READ = 1
QUICK, BYTE, BYTE_DATA, WORD_DATA, PROC_CALL, _, OLD_BLOCK, _, I2C_BLOCK = range(9)     # linux/i2c.h
# OLD_BLOCK is the same for 32 bytes, under the number from before Linux 2.6.23. i2c-tools uses it for that length
BLOCKS = OLD_BLOCK, I2C_BLOCK
LINEAR = {0x50}


def messages(address, read, command, size, data):
    """[(address, is it a read, bytes or a count)]. `data` is what a write carries."""
    if size == QUICK:
        return [(address, read, 0 if read else b'')]
    if size == BYTE:
        return [(address, True, 1)] if read else [(address, False, bytes([command]))]
    first = bytes([command])
    if size == PROC_CALL:
        return [(address, False, first + data[:2]), (address, True, 2)]
    count = len(data) if size in BLOCKS else {BYTE_DATA: 1, WORD_DATA: 2}[size]
    if read:
        return [(address, False, first), (address, True, count)]
    return [(address, False, first + data[:count])]


class Places:
    def __init__(self):
        self.pointer, self.start = {}, {}

    def call(self, sent, answers=()):
        """One call. `sent` is a list as above, `answers` the bytes that the reads brought, in order.
        Returns (kind, address, value) for each data byte."""
        out, answers = [], list(answers)
        for device, read, what in sent:
            if read:
                count = what
                got = answers.pop(0) if answers else bytes(count)
                for k in range(count):
                    out.append(('r', self.place(device, k), got[k]))
            elif what:
                self.pointer[device] = self.start[device] = what[0]
                for k, v in enumerate(what[1:]):
                    out.append(('w', self.place(device, k), v))
        return out

    def place(self, device, index):
        if device in LINEAR:
            at = self.pointer.get(device, 0)
            self.pointer[device] = at + 1 & 0xFF
            return device << 16 | at
        return device << 16 | self.start.get(device, 0) << 8 | index


class Devices:
    """The EEPROM and the thermometer, for a run without the chip."""

    def __init__(self, memory, registers):
        self.memory, self.registers, self.places = bytearray(memory), [list(r) for r in registers], Places()

    def call(self, sent):
        """Returns the bytes of the reads, and what `Places.call` returns."""
        at, answers, rows = Places(), [], []
        for device, read, what in sent:
            if read:
                rows1 = self.places.call([(device, True, what)], [bytes(what)])
                got = bytes(self.memory[a & 0xFF] if device == 0x50 else self.registers[a >> 8 & 3][a & 1] for _, a, _ in rows1)
                answers.append(got)
                rows += [(k, a, v) for (k, a, _), v in zip(rows1, got)]
            else:
                rows1 = self.places.call([(device, False, what)])
                for _, a, v in rows1:
                    if device == 0x50:
                        self.memory[a & 0xFF] = v
                    else:
                        self.registers[a >> 8 & 3][a & 1] = v
                rows += rows1
        return answers, rows
