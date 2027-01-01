"""One GDB target made of two: a processor and the I2C bus it drives.

GDB sees the microcontroller as usual, through OpenOCD. The registers of the
devices on its bus are memory too, from WINDOW up:

    WINDOW + 0xDD00RR    register RR of an EEPROM at device address DD
    WINDOW + 0xDDRRII    byte II after register pointer RR of another device

A watchpoint there stops the wire, and then the processor. While the chip holds
the clock line low, the program cannot get past the loop that waits for it. So
however long the JTAG port takes to halt it, it is still inside the call that
moves this byte, and `backtrace` shows who asked for it.

`monitor record writes` does that at every byte that the program writes and keeps the registers, the
variables and the stack. `reverse-continue` then goes back to the byte that
spoiled a value, and `backtrace` works there as well.

`monitor author` goes on from the line that sent the byte to the line that computed it
(demos/author). It needs the ELF file in the environment variable PROGRAM.

`monitor suspect FILE` stops at the first byte that good runs or a data sheet do not expect
(demos/suspect), when nobody knows which byte is wrong.

The wire's half is the server of demos/breakpoints. Everything that is not about
the bus goes to OpenOCD unchanged.
"""

import asyncio
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'breakpoints'))

from gdbstub import PAST, SIGINT, SIGTRAP, Stub  # noqa: E402

WINDOW, WINDOW_SIZE = 0xC0000000, 1 << 25
WORDS = ('trace', 'here', 'history', 'record', 'repair')      # `monitor` commands of the bus
SYMBOLS = ('__data_start', '__bss_end', '__stack_top')
SP = 2
AGAIN = 2                                           # seconds
DEBUG = os.environ.get('DEBUG')
LET_GO = os.environ.get('LET_GO')     # a control for judge.py: do not hold the wire


def packet(text):
    data = text.encode('latin1')
    return b'$%s#%02x' % (data, sum(data) & 255)


class Processor:
    """OpenOCD's GDB port, from the side where GDB usually sits."""

    def __init__(self, port, console):
        self.port, self.console = port, console
        self.replies = asyncio.Queue()

    async def connect(self):
        self.reader, self.writer = await asyncio.open_connection('127.0.0.1', self.port)
        self.writer.write(b'+')
        self.task = asyncio.create_task(self.listen())

    async def listen(self):
        try:
            while True:
                if await self.reader.readexactly(1) != b'$':
                    continue                            # an acknowledgement
                body = (await self.reader.readuntil(b'#'))[:-1].decode('latin1')
                await self.reader.readexactly(2)
                self.writer.write(b'+')
                if body[:1] == 'O' and body != 'OK':
                    self.console(body)
                else:
                    self.replies.put_nowait(body)
        except (asyncio.IncompleteReadError, ConnectionError):
            self.replies.put_nowait(None)

    def tell(self, text):
        self.writer.write(packet(text))

    async def ask(self, text):
        if self.task.done():
            raise ConnectionError('OpenOCD closed its port')
        self.tell(text)
        answer = await self.replies.get()
        if answer is None:
            raise ConnectionError('OpenOCD closed its port')
        return answer

    async def interrupt(self, still_wanted):
        """Ask for a halt until there is one. OpenOCD sends an empty message now
        and then to keep GDB waiting. An interrupt that comes before its
        acknowledgement is only looked at with the next input."""
        while still_wanted():
            self.writer.write(b'\x03')
            await asyncio.sleep(AGAIN)

    def close(self):
        self.task.cancel()
        self.writer.close()


class Snapshot:
    """The program at the moment when a byte was on the wire."""

    def __init__(self, registers, ranges):
        self.registers, self.ranges = registers, ranges     # hex as `g` has it; (start, bytes)

    def read(self, address, size):
        for start, data in self.ranges:
            if start <= address and address + size <= start + len(data):
                return data[address - start:][:size]


class Debugger(Stub):
    def __init__(self, bus, port, log):
        super().__init__(bus, log)
        self.port, self.cpu = port, None
        self.named = None           # the watchpoint of the last stop. GDB steps past it
        self.stepping = self.halting = self.ctrl = False
        self.recording, self.snapshots = False, {}      # by the number of the byte
        self.symbols = {}
        self.suspects = None        # what `monitor suspect` compares every byte with
        self.lost, self.interrupts = None, 0
        self.busy = asyncio.Lock()  # one conversation with OpenOCD at a time

    async def serve(self, reader, writer):
        if not self.writer:
            self.cpu = Processor(self.port, self.console)
            await self.cpu.connect()
            await super().serve(reader, writer)
            if not self.running:            # GDB left without a word
                self.cpu.tell('D')
            self.cpu.close()
        else:
            writer.close()

    def console(self, text):
        if self.writer:
            self.writer.write(packet(text))

    # Packets ------------------------------------------------------------------
    async def packet(self, p):
        if DEBUG:
            self.log('GDB: %.60s' % p)
        kind = p[0]
        if kind in 'cCsS' or p in ('bc', 'bs'):
            return await self.move(p)
        if kind in 'mMX' or kind in 'zZ' and p[1] in '01234':
            head = re.match(r'([mMX]|[zZ]\d,)([0-9a-f]+)', p)
            address = int(head[2], 16)
            if WINDOW <= address < WINDOW + WINDOW_SIZE:
                if kind == 'X':
                    p = 'M' + p[1:p.index(':') + 1] + unescape(p[p.index(':') + 1:]).hex()
                where = '%x' % (address - WINDOW)
                return super().packet(p[:head.start(2)] + where + p[head.end():])
            if self.at and kind in 'mMX':
                if kind != 'm':
                    return PAST
                return await self.remember(address, int(p.split(',')[1], 16), p)
        if self.at and kind in 'gpGP':
            return self.recall(p)
        if p.startswith('qSupported'):
            theirs = await self.ask(p)
            keep = [f for f in theirs.split(';') if not f.startswith(('QStartNoAck', 'vCont'))]
            return ';'.join(keep + ['ReverseContinue+', 'ReverseStep+'])
        if p.startswith('qSymbol:'):
            return self.symbol(p)
        if p.startswith('qRcmd,'):
            words = bytes.fromhex(p[6:]).decode().split()
            if words[:1] == ['record']:
                return self.record(words[1:])
            if words[:1] == ['author']:
                return await self.author(words[1:])
            if words[:1] == ['suspect']:
                return self.suspect(words[1:])
            if words and words[0] in WORDS:
                return super().packet(p)
        if kind in 'Dk':
            answer = await self.ask('D')
            self.free()
            return answer if kind == 'D' else None
        if p in ('vCont?', 'QStartNoAckMode'):
            return ''
        return await self.ask(p)

    async def ask(self, p):
        async with self.busy:
            return await self.cpu.ask(p)

    def symbol(self, p):
        """GDB offers its symbols. The stub wants to know where the variables are."""
        value, name = p[8:].split(':')
        if value:
            self.symbols[bytes.fromhex(name).decode()] = int(value, 16)
        asked = SYMBOLS.index(bytes.fromhex(name).decode()) + 1 if name else 0
        return 'qSymbol:' + SYMBOLS[asked].encode().hex() if asked < len(SYMBOLS) else 'OK'

    # Moving -------------------------------------------------------------------
    async def move(self, p):
        back, step = p[0] == 'b', p[0] in 'sS' or p == 'bs'
        if self.named and self.named not in self.watches:
            # GDB expects a RISC-V core to stop before the access that a watchpoint
            # caught. So the first thing it does is to take the watchpoint away and
            # step past it, with `s` or with a breakpoint on the next instruction
            # and `c`. Here the byte is already on the wire, and must stay there.
            self.named = None
            return 'T%02x' % SIGTRAP
        self.named = None
        if self.asked:
            self.asked = False
            return 'T%02x' % SIGINT
        if back:
            return self.name(self.back(step))
        if self.at:
            return self.name(self.forward(step))
        return await self.go(step)

    def name(self, answer):
        """Remember which watchpoint this stop is for, and put its address where
        GDB knows it."""
        hit = re.fullmatch(r'(T\d\d)(r|a|)watch:(\w+);', answer or '')
        if hit:
            address = int(hit[3], 16)
            self.named = address, {'': '2', 'r': '3', 'a': '4'}[hit[2]]
            return '%s%swatch:%x;' % (hit[1], hit[2], WINDOW + address)
        return answer

    async def go(self, step):
        byte = self.bus.pending
        if byte:
            await self.remember_now()
            if not byte.shown:              # it came while the program was halted
                answer = self.hit(byte)
                byte.shown = True
                if answer:
                    return self.name(answer)
        self.running, self.stepping, self.halting = True, step, False
        self.bus.release()
        asyncio.create_task(self.wait())
        return None

    async def wait(self):
        """Let the program run until something stops it."""
        async with self.busy:
            while True:
                answer = await self.cpu.ask('s' if self.stepping else 'c')
                own = not self.ctrl and answer[:3] == 'T%02x' % SIGINT
                byte = self.lost or self.bus.pending
                self.running = self.halting = self.ctrl = False
                self.lost = None
                if DEBUG:
                    self.log('stop %s, byte %s, clock %d, %.2f s, %s' % (
                        answer, byte, self.bus.clock, time.monotonic(), self.bus.call('c')))
                if byte:
                    await self.snapshot()
                if own:                     # the byte did it, not the program
                    answer = byte and self.name(self.hit(byte))
                    if byte:
                        byte.shown = True
                    if not answer:          # only recorded, or an interrupt too many
                        self.running = True
                        self.bus.release()
                        continue
                break
        if self.writer:
            self.send(answer)

    def frozen(self):
        """The bus holds a byte."""
        byte = self.bus.pending
        if DEBUG:
            self.log('frozen %s, running %s, halting %s, %.2f s' % (
                byte, self.running, self.halting, time.monotonic()))
        if not self.attached or self.running and not self.stepping and not (
                self.lost or self.recorded(byte) or self.hit(byte)):
            self.bus.release()              # nobody is interested in this one
        elif self.running and not self.stepping and not self.halting:
            if LET_GO and not self.lost:
                self.lost = byte
                self.bus.step(True)         # hold the next byte and not this one
                self.bus.release()
                return
            self.halting = True
            self.interrupt()

    def ctrl_c(self):
        if self.running:
            self.ctrl = True
            if not self.halting:
                self.halting = True
                self.interrupt()
        else:
            self.asked = True

    def interrupt(self):
        self.interrupts += 1
        mine = self.interrupts
        asyncio.create_task(self.cpu.interrupt(
            lambda: self.halting and self.interrupts == mine))

    def halt(self):
        self.running = False                # OpenOCD has halted the core for GDB

    def free(self):
        self.recording, self.suspects = False, None
        super().free()

    # The program's past -------------------------------------------------------
    def record(self, words):
        if words not in (['writes'], ['all'], ['off']):
            text = 'monitor record writes|all|off\n'
        elif words != ['off'] and len(self.symbols) < len(SYMBOLS):
            text = 'GDB has no symbols for %s\n' % ', '.join(SYMBOLS)
        else:
            self.recording = words[0] != 'off' and words[0]
            self.bus.step(bool(self.recording or self.suspects))        # stop at every byte
            text = 'Recording is off.\n'
            if self.recording:
                text = ('The program halts for a moment at every byte %s.\n' %
                        ('it writes to a device' if self.recording == 'writes' else 'on the bus'))
        return text.encode().hex()

    def suspect(self, words):
        """Nobody knows which byte is wrong: look at every byte while the chip holds it."""
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'suspect'))
        try:
            import suspect
            if words:
                self.suspects = None if words == ['off'] else suspect.Live(' '.join(words))
                self.bus.step(bool(self.suspects or self.recording))
            text = self.suspects.state(self.bytes()) if self.suspects else 'Nothing is suspected.\n'
        except (OSError, ValueError) as problem:
            text = '%s\nmonitor suspect FILE|off\n' % problem
        return text.encode().hex()

    def hit(self, event, kinds='234'):
        answer = super().hit(event, kinds)
        if self.suspects and event is self.bus.pending:
            found = self.suspects.byte(self.bytes())
            if found and not self.running:
                self.say(found)
            return answer or found and 'T%02x' % SIGTRAP
        return answer

    async def author(self, words):
        """Who computed the byte on the wire? A second run of the program, on this computer,
        with the bytes that have passed as its input. Nothing is asked of the processor."""
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'author'))
        try:
            import author
            register = words[:1] == ['register']
            right = int(words[register], 0) if words[register:] else None
            text = await asyncio.to_thread(author.answer, os.environ.get('PROGRAM'), self.bytes(), right, register)
        except ImportError as problem:
            text = 'monitor author needs Python\'s %s (pip install pyelftools).\n' % problem.name
        except ValueError:
            text = ('monitor author [WHAT THE BYTE SHOULD HAVE BEEN]\n'
                    'monitor author register [WHERE IT SHOULD HAVE GONE]\n')
        return text.encode().hex()

    def bytes(self):
        """Every byte up to the one where GDB stands: what the program sent, and what it got."""
        past = self.bus.history
        rows = [past.event(n) for n in range(past.first, min(self.at[0] + 1, past.end) if self.at else past.end)]
        if not self.at and self.bus.pending:
            rows.append(self.bus.pending)
        if past.first or any(not hasattr(b, 'device') for b in rows):
            return None                     # some are gone
        return [(b.device, b.read, b.register, b.index, b.value if b.read else b.original) for b in rows]

    def recorded(self, byte):
        return self.recording == 'all' or self.recording == 'writes' and byte.write

    async def remember_now(self):
        async with self.busy:
            await self.snapshot()

    async def snapshot(self):
        """Registers, variables and stack, for the byte on the wire."""
        n = self.bus.history.end
        if n in self.snapshots or not self.recorded(self.bus.pending):
            return
        registers = await self.cpu.ask('g')
        sp = int.from_bytes(bytes.fromhex(registers[SP * 8:SP * 8 + 8]), 'little')
        low, high, top = (self.symbols[s] for s in SYMBOLS)
        ranges = []
        for start, end in ((low, high), (sp & ~3, top)):
            if start < end <= top:
                data = await self.cpu.ask('m%x,%x' % (start, end - start))
                ranges.append((start, bytes.fromhex(data)))
        self.snapshots[n] = Snapshot(registers, ranges)

    def recall(self, p):
        """The registers at the byte GDB stands on."""
        if p[0] in 'GP':
            return PAST
        shot = self.snapshots.get(self.at[0])
        if shot:
            registers = shot.registers
        else:                               # GDB needs a place. The wire has one
            place = WINDOW + (self.here().address or 0)
            registers = 'x' * 32 * 8 + place.to_bytes(4, 'little').hex()
        if p[0] == 'g':
            return registers
        n = int(p[1:], 16)
        return registers[n * 8:n * 8 + 8] or 'x' * 8

    async def remember(self, address, size, p):
        """Memory at that byte. Code does not change, so it comes from now. What
        was not recorded is an error and not a guess."""
        shot = self.snapshots.get(self.at[0])
        data = shot and shot.read(address, size)
        if data is not None:
            return data.hex()
        if address + size <= self.symbols.get('__data_start', 0):
            return await self.ask(p)
        return 'E01'

    def land(self, n, undone, answer):
        answer = super().land(n, undone, answer)
        if n not in self.snapshots:
            self.say('The program was not recorded at this byte (monitor record writes).')
        return answer


def unescape(text):
    data, out = text.encode('latin1'), bytearray()
    data = iter(data)
    for b in data:
        out.append(next(data) ^ 0x20 if b == 0x7D else b)
    return bytes(out)
