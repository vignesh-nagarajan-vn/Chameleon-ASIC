"""A GDB remote stub for a bus instead of a processor.

Any stock GDB connects with `target remote`. Device registers are memory:

    0xDDRRII    device DD, register pointer RR, byte II after it
    0xDD00RR    for devices that count their pointer up (an EEPROM)

A watchpoint stops the bus when that byte is on the wire. While the bus is
stopped, reading the address gives the byte in flight and writing it changes
what the other side will get. Other addresses read back the last byte seen
there. `stepi` lets one byte go. The program counter is the address of the
byte in flight.

Written from the "Remote Serial Protocol" chapter of the GDB manual.
"""

import asyncio

KINDS = {'2': ('watch', (False,)), '3': ('rwatch', (True,)), '4': ('awatch', (False, True))}
SIGINT, SIGTRAP = 2, 5


class Stub:
    def __init__(self, bus, log):
        self.bus, self.log = bus, log
        self.writer = None
        self.watches = {}               # address: (kind, directions)
        self.running = True

    # packets ----------------------------------------------------------------
    async def serve(self, reader, writer):
        if self.writer:
            writer.close()
            return
        self.writer = writer
        self.log('GDB connected')
        self.halt()
        try:
            while True:
                c = await reader.readexactly(1)
                if c == b'\x03' and self.running:
                    self.halt()
                    self.send('T%02x' % SIGINT)
                elif c == b'$':
                    body = (await reader.readuntil(b'#'))[:-1]
                    await reader.readexactly(2)
                    writer.write(b'+')
                    answer = self.packet(body.decode('latin1'))
                    if answer is not None:
                        self.send(answer)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        self.log('GDB left')
        self.writer = None
        self.free()

    def send(self, text):
        data = text.encode('latin1')
        self.writer.write(b'$%s#%02x' % (data, sum(data) & 255))

    def packet(self, p):
        """The answer to a packet, or None if it comes later."""
        if p.startswith('qSupported'):
            return 'PacketSize=1000'
        if p == '?':
            return 'T%02x' % SIGTRAP
        if p == 'qAttached':
            return '1'
        if p[0] == 'H':
            return 'OK'
        if p == 'g':
            pc = self.bus.pending.address if self.bus.pending else 0
            regs = [0] * 8 + [pc] + [0] * 7                 # i386: eip is the ninth
            return ''.join(r.to_bytes(4, 'little').hex() for r in regs)
        if p[0] == 'm':
            start, size = (int(v, 16) for v in p[1:].split(','))
            data = []
            for a in range(start, start + size):
                value = self.bus.look(a)
                if value is None:
                    break
                data.append(value)
            return bytes(data).hex() or 'E01'
        if p[0] == 'M':
            place, data = p[1:].split(':')
            start, size = (int(v, 16) for v in place.split(','))
            pending = self.bus.pending
            if size != 1 or not pending or pending.address != start:
                return 'E01'                                # only the byte in flight
            self.bus.change(int(data, 16))
            return 'OK'
        if p[0] in 'Zz' and p[1] in KINDS:
            address, size = (int(v, 16) for v in p[3:].split(','))
            wanted = dict(self.watches)
            for a in range(address, address + size):
                if p[0] == 'Z':
                    wanted[a] = KINDS[p[1]]
                else:
                    wanted.pop(a, None)
            if not self.bus.set_watches([(a, d) for a, (_, ds) in wanted.items() for d in ds]):
                return 'E02'                                # no free slot
            self.watches = wanted
            return 'OK'
        if p[0] in 'cs':
            self.go(step=p[0] == 's')
            return None
        if p[0] in 'Dk':
            self.free()
            return 'OK' if p[0] == 'D' else None
        if p.startswith('qRcmd,'):
            command = bytes.fromhex(p[6:]).decode()
            text = self.bus.monitor(command)
            return text.encode().hex() if text else 'OK'
        return ''

    # running and stopping ---------------------------------------------------
    def halt(self):
        """Nothing passes from here on: the next byte will wait on the wire."""
        self.running = False
        self.bus.step(True)

    def free(self):
        self.watches = {}
        self.bus.set_watches([])
        self.running = True
        self.bus.step(False)
        self.bus.release()

    def hit(self):
        """The stop reply for the byte in flight, if a watchpoint wants it."""
        p = self.bus.pending
        kind, directions = self.watches.get(p.address, ('', ()))
        if p.read in directions:
            return 'T%02x%s:%x;' % (SIGTRAP, kind, p.address)

    def go(self, step):
        if self.bus.pending and not self.bus.pending.shown:
            # It arrived while GDB had the bus halted, so nobody has seen it.
            answer = self.hit() or ('T%02x' % SIGTRAP if step else None)
            if answer:
                self.bus.pending.shown = True
                self.send(answer)
                return
        self.running = True
        self.bus.step(step)
        self.bus.release()

    def frozen(self):
        """The bus just stopped on a byte."""
        if not self.running:
            return                      # halted: GDB finds it when it goes on
        self.bus.pending.shown = True
        self.running = False
        self.bus.step(True)
        self.send(self.hit() or 'T%02x' % SIGTRAP)
