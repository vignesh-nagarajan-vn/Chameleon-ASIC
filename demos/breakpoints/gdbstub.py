"""A GDB remote stub for a bus instead of a processor.

Any stock GDB connects with `target remote`. Device registers are memory:

    0xDDRRII    device DD, register pointer RR, byte II after it
    0xDD00RR    for devices that count their pointer up (an EEPROM)

A watchpoint stops the bus when that byte is on the wire. While the bus is
stopped, reading the address gives the byte in flight and writing it changes
what the other side will get. Other addresses read back the last byte seen
there. `stepi` lets one byte go. The program counter is the address of the
byte in flight.

demos/serial-break uses the same stub for a serial line. What an address means
and which bytes can be changed is up to the bus.

Written from the "Remote Serial Protocol" chapter of the GDB manual.
"""

import asyncio

KINDS = {'2': ('watch', (False,)), '3': ('rwatch', (True,)), '4': ('awatch', (False, True))}
SIGINT, SIGTRAP = 2, 5
MOST = 0x800                            # bytes in one packet of 0x1000 digits


class Stub:
    def __init__(self, bus, log):
        self.bus, self.log = bus, log
        self.writer = None
        self.attached = False           # GDB is there and wants the stops
        self.watches = {}               # address: (kind, directions)
        self.running = True

    # packets ----------------------------------------------------------------
    async def serve(self, reader, writer):
        if self.writer:
            writer.close()
            return
        self.writer = writer
        self.log('GDB connected')
        self.attached = True
        try:
            self.halt()
            while True:
                c = await reader.readexactly(1)
                if c == b'\x03' and self.running:
                    self.halt()
                    self.send('T%02x' % SIGINT)
                elif c == b'$':
                    body = (await reader.readuntil(b'#'))[:-1]
                    await reader.readexactly(2)
                    writer.write(b'+')
                    try:
                        answer = self.packet(body.decode('latin1'))
                    except (ValueError, IndexError):
                        answer = 'E01'              # not a packet GDB would send
                    if answer is not None:
                        self.send(answer)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:                        # whatever happened, the bus goes on
            self.log('GDB left')
            self.writer = None
            writer.close()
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
            for a in range(start, start + min(size, MOST)):
                value = self.bus.look(a)
                if value is None:
                    break
                data.append(value)
            return bytes(data).hex() or 'E01'
        if p[0] == 'M':
            place, data = p[1:].split(':')
            start = int(place.split(',')[0], 16)
            return 'OK' if self.bus.change(start, bytes.fromhex(data)) else 'E01'
        if p[0] in 'Zz' and p[1] in KINDS:
            address, size = (int(v, 16) for v in p[3:].split(','))
            if size > MOST:
                return 'E02'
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
        self.attached = False
        self.watches = {}
        self.bus.set_watches([])
        self.running = True
        self.bus.step(False)
        self.bus.release()

    def hit(self):
        """The stop reply for the byte in flight, if a watchpoint wants it."""
        for address, (kind, directions) in self.watches.items():
            if self.bus.pending.matches(address, directions):
                return 'T%02x%s:%x;' % (SIGTRAP, kind, address)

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
        if not self.attached:
            self.bus.release()          # it hit just before GDB left
            return
        if not self.running:
            return                      # halted: GDB finds it when it goes on
        self.bus.pending.shown = True
        self.running = False
        self.bus.step(True)
        self.send(self.hit() or 'T%02x' % SIGTRAP)
