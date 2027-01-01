"""The debugger of ../wire-to-code, for programs whose bytes are moved by hardware.

There, a program moves the two lines itself, so the processor is inside the call when the wire stops.
With an I2C block the processor does something else by then. But the call has not ended either: while
the chip holds the clock line, the transfer cannot end, and the thread that asked for it waits. This
debugger finds that thread (kernel.py) and gives GDB its registers. So `backtrace` after a stop on the
wire shows the line that asked for the byte.

    monitor who                 which thread, and what the others wait for
    monitor view processor      show what the processor runs, and not the thread that waits
    monitor view caller         back again. GDB keeps registers, so type `maintenance flush
                                register-cache` after a change of view
    monitor bus NAME            which controller the chip holds, if the program has more than one
    monitor patience US         how long the controller puts up with a held clock, in microseconds. The
                                debugger then says when a stop takes longer. patience/ measures it
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
W2C = os.path.join(HERE, '..', 'wire-to-code')
sys.path.insert(0, W2C)

import debugger                             # noqa: E402  demos/wire-to-code/debugger.py
from debugger import Debugger, Snapshot     # noqa: E402
from kernel import Kernel, Program, UNKNOWN     # noqa: E402

CLOCK = 60e6
debugger.AGAIN = 1                          # seconds until the next try to halt
GAP = 32                                    # bytes. Less to read than to ask twice
OURS = '_k_thread_', '_thread_', 'z_'       # what Zephyr puts into a program of ours


def text(words):
    return (words + '\n').encode().hex()


class Waiting(Debugger):
    def __init__(self, bus, port, log, elf):
        super().__init__(bus, port, log)
        self.program = p = Program(elf)
        self.kernel = Kernel(p, self.memory, self.processor_registers, self.nudge)
        self.caller_view, self.found, self.told = True, None, False
        self.patience, self.same = None, None
        self.symbols = {name: 0 for name in debugger.SYMBOLS}       # the ELF file says more than GDB
        self.variables = []
        for start, size in sorted(p.own):
            name = p.covering(p.objects, start)
            if start and name and not name[2].startswith(OURS):
                self.variables.append((start, size))
        self.cache, self.together = [], self.join(self.variables + self.kernel.places())

    # The processor ---------------------------------------------------------------
    async def memory(self, address, size):
        """Used only while this debugger has the word with OpenOCD. The start of a read takes as long as
        about 7 words, so things that are near to each other come together and are kept."""
        for start, data in self.cache:
            if start <= address and address + size <= start + len(data):
                return data[address - start:][:size]
        parts = [(a, b) for a, b in self.together if a <= address and address + size <= b] or \
            [(address, address + size)]
        start, end = parts[0]
        before = self.bus.clock, self.bus.call('c')
        data = await self.cpu.ask('m%x,%x' % (start, end - start))
        if debugger.DEBUG:
            self.log('read %d bytes at 0x%x in %.2f ms: %s, %s' % (
                end - start, start, (self.bus.clock - before[0]) / 60e3, before[1], self.bus.call('c')))
        if data[:1] == 'E' or len(data) != 2 * (end - start):
            raise ValueError('OpenOCD cannot read %d bytes at 0x%x: %s' % (end - start, start, data))
        self.cache.append((start, bytes.fromhex(data)))
        return self.cache[-1][1][address - start:][:size]

    def join(self, parts):
        """Ranges of addresses, with those that are near to each other in one."""
        joined = []
        for start, size in sorted(parts):
            first, end = start & ~3, start + size + 3 & ~3
            if joined and first - joined[-1][1] <= GAP:
                joined[-1] = joined[-1][0], max(end, joined[-1][1])
            else:
                joined.append((first, end))
        return joined

    async def processor_registers(self):
        return await self.cpu.ask('g')

    async def nudge(self):
        self.cache = []
        await self.cpu.ask('s')

    # A stop on the wire ------------------------------------------------------------
    async def wait(self):
        """Let the program run until something stops it.

        The wire has to be held until the processor has halted, and no longer. From then on the program
        cannot change anything: the controller may finish the byte, and the thread stays where it is. So a
        byte that is only recorded goes on at once, and what the threads were doing is read after that.
        Bytes that follow while the processor is halted belong to the same transfer and get the same
        record."""
        async with self.busy:
            while True:
                answer = await self.cpu.ask('s' if self.stepping else 'c')
                own = not self.ctrl and answer[:3] == 'T%02x' % debugger.SIGINT
                byte = self.lost or self.bus.pending
                if byte and own:
                    self.log('%s: the processor halted after %.2f ms' % (byte, self.held(byte) / 1e3))
                self.running = self.halting = self.ctrl = False
                self.lost = None
                if byte and own and byte is self.bus.pending and not self.hit(byte):
                    self.same = [self.bus.history.end] if self.recorded(byte) else []
                    self.bus.release()
                    if self.same:
                        await self.snapshot(byte, self.same)
                    self.same, next_byte = None, self.bus.pending
                    if next_byte:               # one with a watchpoint came meanwhile
                        self.found = next_byte, self.found[1]
                        next_byte.shown = True
                        answer = self.name(self.hit(next_byte))
                        break
                    self.found, self.running = None, True
                    continue
                if byte:
                    await self.snapshot(byte, [self.bus.history.end - (byte is not self.bus.pending)])
                if own:
                    answer = byte and self.name(self.hit(byte))
                    if byte:
                        byte.shown = True
                    if not answer:              # an interrupt too many
                        self.running = True
                        self.bus.release()
                        continue
                break
        if self.writer:
            self.send(answer)

    def frozen(self):
        byte = self.bus.pending
        if self.same is None:
            return super().frozen()
        if self.recorded(byte):
            self.same.append(self.bus.history.end)
        if not self.hit(byte):
            self.bus.release()

    async def remember_now(self):
        async with self.busy:
            if self.bus.pending:
                await self.snapshot(self.bus.pending, [self.bus.history.end])

    async def snapshot(self, byte, numbers):
        """Who waits for this byte? `numbers` are those of the bytes that get the record. The caller holds
        self.busy."""
        if self.found and self.found[0] is byte:
            return
        self.cache = []
        found = await self.kernel.who()
        self.found, self.told = (byte, found), False
        self.log('%s: %s' % (byte, found.text))
        if not self.recorded(byte):
            return
        ranges = [(start, await self.memory(start, size)) for start, size in self.variables]
        registers = found.registers
        if found.sure:
            ranges.append((found.stack[1] - len(found.words), found.words))
        else:
            registers = 'x' * 32 * 8 + '0' * 8          # GDB needs a place. There is none
        shot = Snapshot(registers, ranges)
        shot.found = found
        self.snapshots.update(dict.fromkeys(numbers, shot))

    def held(self, byte):
        """How long the clock line has been low for this byte, in microseconds of the chip."""
        return (self.bus.clock - byte.clock) / CLOCK * 1e6

    def name(self, answer):
        answer = super().name(answer)
        if self.found and self.found[0] is self.bus.pending and not self.at and not self.told and self.named:
            self.told = True
            self.say(self.found[1].text)
            if self.patience:
                held = self.held(self.bus.pending)
                self.say('The wire has been held for %.1f ms. The controller puts up with %.1f ms%s.' % (
                    held / 1e3, self.patience / 1e3, '' if held < self.patience else ': too long, this transfer '
                    'will fail. The stack is still the one of this byte'))
        return answer

    async def go(self, step):
        answer = await super().go(step)
        if answer is None:
            self.found = None
            self.cache = []
        return answer

    def viewed(self):
        """The thread whose registers GDB shall see."""
        live = self.bus.pending
        if self.caller_view and not self.at and self.found and live and self.found[0] is live and self.found[1].sure:
            return self.found[1]

    async def packet(self, p):
        found = self.viewed()
        if found and p[0] in 'gp':
            return found.registers if p[0] == 'g' else \
                found.registers[8 * int(p[1:], 16):][:8] or UNKNOWN
        if found and p[0] in 'GP':
            return 'E.These are the saved registers of a thread that waits. I do not change them.'
        if p[0] == 'm' and not self.at and self.cache:
            address, size = (int(v, 16) for v in p[1:].split(','))
            for start, data in self.cache:
                if start <= address and address + size <= start + len(data):
                    return data[address - start:][:size].hex()
        if p[0] in 'MXGPs':
            self.cache = []
        if p.startswith('qRcmd,'):
            words = bytes.fromhex(p[6:]).decode().split()
            if words == ['who']:
                return text(await self.who())
            if words[:1] == ['view'] and words[1:] in (['caller'], ['processor']):
                self.caller_view = words[1] == 'caller'
                return text('Now type: maintenance flush register-cache')
            if words[:1] == ['bus']:
                if len(words) != 2 or not self.kernel.choose(words[1]):
                    return text('monitor bus NAME, with one of: ' + ', '.join(d.name for d in self.program.devices))
                self.found = None           # look again
                await self.remember_now()
                return text('Now type: maintenance flush register-cache')
            if words[:1] == ['patience']:
                return text(self.set_patience(words[1:]))
        return await super().packet(p)

    async def who(self):
        if self.at:
            shot = self.snapshots.get(self.at[0])
            return shot.found.text if shot else 'This byte was not recorded.'
        if not self.bus.pending:
            return 'No byte is on the wire.'
        await self.remember_now()
        async with self.busy:
            return await self.kernel.table() + self.found[1].text

    def set_patience(self, words):
        if len(words) == 1 and words[0].isdigit():
            self.patience = int(words[0])
        elif words:
            return 'monitor patience MICROSECONDS'
        if not self.patience:
            return 'I do not know how long this controller waits. patience/measure.py finds it.'
        now = self.bus.pending
        return 'The controller puts up with a clock held for %.1f ms.%s' % (self.patience / 1e3, '' if not now else
               ' This byte has been held for %.1f ms%s.' % (self.held(now) / 1e3, '' if self.held(now) < self.patience else
                                                            ': too long, this transfer will fail'))

    # The past --------------------------------------------------------------------
    async def remember(self, address, size, p):
        """What the program cannot change comes from the ELF file."""
        fixed = self.program.constant(address, size)
        shot = self.snapshots.get(self.at[0])
        data = fixed if fixed is not None else shot and shot.read(address, size)
        return data.hex() if data else 'E01'
