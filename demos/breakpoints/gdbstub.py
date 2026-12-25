"""A GDB remote stub for a bus instead of a processor.

Any stock GDB connects with `target remote`. Device registers are memory:

    0xDDRRII    device DD, register pointer RR, byte II after it
    0xDD00RR    for devices that count their pointer up (an EEPROM)

A watchpoint stops the bus when that byte is on the wire. While the bus is
stopped, reading the address gives the byte in flight and writing it changes
what the other side will get. Other addresses read back the last byte seen
there. `stepi` lets one byte go. The program counter is the address of the
byte in flight.

A bus that keeps a `history` (history.py) can also run backwards. The live bus
stays held while GDB is in the past:

    reverse-continue   back to the last byte that a watchpoint stops on. If that
                       is a write, it is taken back: its address reads as it did
                       before, as with a program that runs backwards
    reverse-stepi      back by one byte, which then shows at its address
    continue, stepi    forward through the past, up to the byte on the live bus

demos/serial-break uses the same stub for a serial line. What an address means
and which bytes can be changed is up to the bus.

Written from the "Remote Serial Protocol" chapter of the GDB manual.
"""

import asyncio

from history import Gap

KINDS = {'2': ('watch', (False,)), '3': ('rwatch', (True,)), '4': ('awatch', (False, True))}
SIGINT, SIGTRAP = 2, 5
PAST = 'E.This byte has passed. Only the byte on the live bus can be changed.'
MOST = 0x800                            # bytes in one packet of 0x1000 digits
PATIENCE = 0.3                          # seconds to wait for a byte after Ctrl-C


def describe(event):
    text = '%s, %d' % (event, event.value)
    if event.original not in (None, event.value):
        text += ' (GDB changed it, %d came)' % event.original
    return text


class Stub:
    def __init__(self, bus, log):
        self.bus, self.log = bus, log
        self.writer = None
        self.attached = False           # GDB is there and wants the stops
        self.watches = {}               # (address, digit of KINDS): directions
        self.running = True
        self.stepping = False           # the next byte is a stop, wanted or not
        self.interrupted = None         # the timer that answers a Ctrl-C
        self.asked = False              # a Ctrl-C came while GDB was being told of
                                        # a stop: the next move answers it
        self.past = getattr(bus, 'history', None)
        self.seen = None                # the byte GDB's registers show
        self.at = None                  # None: on the live bus. Else in the past:
                                        # (event, was it taken back)

    # packets ----------------------------------------------------------------
    async def serve(self, reader, writer):
        if self.writer:
            writer.close()
            return
        self.writer = writer
        self.log('GDB connected')
        self.attached = True
        last = None                     # the packet whose answer GDB has not acked
        try:
            self.halt()
            while True:
                c = await reader.readexactly(1)
                if c == b'\x03':
                    self.ctrl_c()
                elif c == b'+':
                    last = None
                elif c == b'$':
                    body = (await reader.readuntil(b'#'))[:-1]
                    await reader.readexactly(2)
                    if body == last:
                        continue        # GDB repeats itself after two seconds
                    last = body
                    writer.write(b'+')
                    try:
                        answer = self.packet(body.decode('latin1'))
                        if asyncio.iscoroutine(answer):     # demos/wire-to-code
                            answer = await answer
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
            return 'PacketSize=1000' + (';ReverseContinue+;ReverseStep+' if self.past else '')
        if p == '?':
            return 'T%02x' % SIGTRAP
        if p == 'qAttached':
            return '1'
        if p[0] == 'H':
            return 'OK'
        if p == 'g':
            here = self.seen = self.here()
            pc = here.address if here else 0
            regs = [0] * 8 + [pc] + [0] * 7                 # i386: eip is the ninth
            return ''.join(r.to_bytes(4, 'little').hex() for r in regs)
        if p[0] == 'm':
            start, size = (int(v, 16) for v in p[1:].split(','))
            data = []
            for a in range(start, start + min(size, MOST)):
                value = self.past.look(a, *self.at) if self.at else self.bus.look(a)
                if value is None:
                    break
                data.append(value)
            return bytes(data).hex() or 'E01'
        if p[0] == 'M':
            place, data = p[1:].split(':')
            if self.at:
                return PAST
            start = int(place.split(',')[0], 16)
            return 'OK' if self.bus.change(start, bytes.fromhex(data)) else 'E01'
        if p[0] in 'Zz' and p[1] in KINDS:
            address, size = (int(v, 16) for v in p[3:].split(','))
            if size > MOST:
                return 'E02'
            wanted = dict(self.watches)
            for a in range(address, address + size):
                if p[0] == 'Z':
                    wanted[a, p[1]] = KINDS[p[1]][1]
                else:
                    wanted.pop((a, p[1]), None)
            if not self.bus.set_watches(list(dict.fromkeys(
                    (a, d) for (a, _), ds in wanted.items() for d in ds))):
                return 'E02'                                # no free slot
            self.watches = wanted
            return 'OK'
        back = p in ('bc', 'bs') and self.past
        if back or p[0] in 'csCS':          # C and S bring a signal, which a bus ignores
            if self.asked:
                self.asked = False
                return 'T%02x' % SIGINT
            move = self.back if back else self.forward if self.at else self.go
            return move(step=p[-1] == 's' if back else p[0] in 'sS')
        if p[0] in 'Dk':
            self.free()
            return 'OK' if p[0] == 'D' else None
        if p.startswith('qRcmd,'):
            command = bytes.fromhex(p[6:]).decode()
            text = self.tell(command) if self.past else None
            text = text or self.bus.monitor(command)
            return text.encode().hex() if text else 'OK'
        return ''

    # running and stopping ---------------------------------------------------
    def halt(self):
        """Nothing passes from here on: the next byte will wait on the wire."""
        self.running = False
        self.bus.step(True)

    def ctrl_c(self):
        if self.running:
            self.halt()                 # frozen() answers if a byte comes
            self.interrupted = asyncio.get_running_loop().call_later(
                PATIENCE, self.interrupt)
            if self.bus.pending:
                self.interrupt()
        elif not self.interrupted:
            self.asked = True

    def interrupt(self):
        """Answer a Ctrl-C. A watchpoint on the byte that waits is named when GDB
        goes on: named here, GDB may pass over it, and the Ctrl-C with it."""
        self.interrupted.cancel()
        self.interrupted, live = None, self.bus.pending
        if live:
            live.shown = not self.hit(live)
        self.send('T%02x' % SIGINT)

    def free(self):
        if self.interrupted:
            self.interrupted.cancel()
            self.interrupted = None
        self.attached, self.asked, self.at = False, False, None
        self.watches = {}
        self.bus.set_watches([])
        self.running = True
        self.bus.step(False)
        self.bus.release()

    def hit(self, event, kinds='234'):
        """The stop reply for this byte, if a watchpoint wants it."""
        for (address, k), directions in self.watches.items():
            if k in kinds and event.matches(address, directions):
                return 'T%02x%s:%x;' % (SIGTRAP, KINDS[k][0], address)

    def go(self, step):
        if self.bus.pending and not self.bus.pending.shown:
            # It arrived while GDB had the bus halted, so no stop has named it. If
            # GDB found it by itself, as after connecting, a step goes past it.
            new = self.bus.pending is not self.seen
            answer = self.hit(self.bus.pending) or ('T%02x' % SIGTRAP if step and new else None)
            self.bus.pending.shown = bool(answer) or step
            if answer:
                return answer
        self.running, self.stepping = True, step
        self.bus.step(step)
        self.bus.release()

    def frozen(self):
        """The bus just stopped on a byte."""
        if not self.attached:
            self.bus.release()          # it hit just before GDB left
            return
        if self.interrupted:
            self.interrupt()
            return
        if not self.running:
            return                      # halted: GDB finds it when it goes on
        answer = self.hit(self.bus.pending)
        if not answer and not self.stepping:
            self.bus.release()          # it came while halt() was being taken back
            return
        self.bus.pending.shown = True
        self.running = False
        self.bus.step(True)
        self.send(answer or 'T%02x' % SIGTRAP)

    # The past ---------------------------------------------------------------
    #
    # GDB drops a stop at a `watch` if the value there is the one it saw last, and
    # calls the next byte at the address the culprit. So whenever a move does or
    # undoes a write that is watched, the reply says so.

    def here(self):
        """The byte GDB stands on, or None between two bytes."""
        if self.at and self.at[0] < self.past.end:
            return self.past.event(self.at[0])
        return self.bus.pending

    def watched_write(self, n, event, step):
        """The stop for doing or undoing event n. A step past a write that
        changed nothing needs none."""
        if not event or not event.write or \
                step and self.past.look(event.address, n, True) == event.value:
            return None
        return self.hit(event, '24')

    def land(self, n, undone, answer):
        if not self.at:
            self.say('The bus stays held. This is the past: it can be read, not changed.')
        self.at = n, undone
        if isinstance(self.here(), Gap):
            self.say('Here is ' + str(self.here()))
        return answer or 'T%02x' % SIGTRAP

    def say(self, text):
        """A line on GDB's console. Only allowed before a stop reply."""
        self.send('O' + (text + '\n').encode().hex())

    def back(self, step):
        past, here = self.past, self.here()
        n, undone = self.at or (past.end, not here)
        own = None if undone else self.watched_write(n, here, step)    # to take back
        if own and not step:
            return self.land(n, True, own)
        for m in range(n - 1, past.first - 1, -1):
            event = past.event(m)
            if step:
                return self.land(m, False, own or self.hit(event, '34'))
            if self.hit(event) or isinstance(event, Gap):
                return self.land(m, event.write, self.hit(event))
        if past.end > past.first and not step:
            self.land(past.first, past.event(past.first).write, None)
        return 'T%02xreplaylog:begin;' % SIGTRAP

    def forward(self, step):
        past, (n, undone) = self.past, self.at
        own = self.watched_write(n, self.here(), step) if undone else None  # to do again
        if own and n < past.end and (not step or n + 1 == past.end):
            return self.land(n, False, own)
        for m in range(n + 1, past.end):
            event = past.event(m)
            if step or self.hit(event) or isinstance(event, Gap):
                return self.land(m, False, own or self.hit(event))
        # GDB always hears that the past ends here. It may pass over a watchpoint,
        # and the live byte would be gone. The next move names the watchpoint.
        self.at, live = None, self.bus.pending
        if live:
            live.shown = not self.hit(live)
        return 'T%02xreplaylog:end;' % SIGTRAP

    def tell(self, command):
        past, here = self.past, self.here()
        n = self.at[0] if self.at else past.end
        words = command.split()
        if words == ['here']:
            if not here:
                return 'on the live bus, between two bytes\n'
            if isinstance(here, Gap):
                return 'in the past, in %s\n' % here
            return '%s, byte %d of %d: %s\n' % (
                'in the past' if self.at else 'on the live bus', past.number(n),
                past.number(past.end) - (not self.bus.pending), describe(here))
        if words[:1] == ['history'] and len(words) == 2:
            try:
                address = int(words[1], 0)
            except ValueError:
                return 'monitor history ADDRESS, such as 0x500020\n'
            rows = ['byte %d: %s\n' % (past.number(m), describe(past.event(m)))
                    for m in past.at(address)[-32:]]
            live = self.bus.pending
            if live and live.address == address:
                rows.append('byte %d, on the live bus: %s\n' % (
                    past.number(past.end), describe(live)))
            return ''.join(rows) or 'no byte at 0x%x\n' % address
