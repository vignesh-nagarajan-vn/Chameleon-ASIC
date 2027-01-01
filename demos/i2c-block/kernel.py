"""Who waits for this transfer? Read from the kernel's own lists, in a halted Zephyr.

While the chip holds the clock line, the transfer cannot end. A driver that sleeps until the end has
put the calling thread on the wait queue of a semaphore in its own data. A driver that polls holds the
lock of the bus. Both stand in RAM, so a debugger can read them:

    every I2C device in the program   from the ELF file (Zephyr keeps the devices of a class together)
    the kernel objects in its data    from the debug information: semaphores, mutexes, events
    the threads on their wait queues  from RAM
    the registers of such a thread    from RAM, where the switch to another thread has put them

Nothing has to be added to the program, and no option of the kernel is needed. The ELF file has to
have debug information.

A semaphore can also be the lock of the bus. A thread on that one waits for the bus, and not for
this transfer. Nothing in RAM tells the two apart, so the name of the member decides, as people chose
it in the drivers of Zephyr. If the names say nothing, the answer is "I am not sure".
"""

import asyncio
import re
from dataclasses import dataclass, field

from elftools.dwarf.callframe import FDE
from elftools.elf.elffile import ELFFile

WAITS = 'k_sem', 'k_event', 'k_condvar'     # kernel objects that a driver can sleep on
LOCK = re.compile(r'lock|mutex|mux|mtx|(^|_)bus_sem')
END = re.compile(r'sync|done|comp|ready|xfer|transfer|operation|wait|event|cmd|int_sem|^sem$')
WORKERS = {'i2c_iodev_submit_work_handler': "RTIO's worker"}    # it makes the transfers of others
GENERATED = re.compile(r'isr_tables\.c$|/misc/generated/|empty_file\.c$')
DEEPEST = 64                                # functions on one stack
MOST = 32                                   # threads on one wait queue

NAMES = ['ra', 'sp', 'gp', 'tp', 't0', 't1', 't2', 's0', 's1'] + ['a%d' % k for k in range(8)] + \
    ['s%d' % k for k in range(2, 12)] + ['t3', 't4', 't5', 't6', 'pc']     # GDB's order, from x1
NUMBER = {name: n for n, name in enumerate(NAMES, 1)}
PC, SP, RA = NUMBER['pc'], NUMBER['sp'], NUMBER['ra']
UNKNOWN = 'x' * 8


def word(data, at=0):
    return int.from_bytes(data[at:at + 4], 'little')


def as_hex(registers):
    """{name: value} as GDB's `g` has it. A register that nobody saved is unknown, and not 0."""
    return ''.join(['0' * 8] + [UNKNOWN if registers.get(name) is None
                                else registers[name].to_bytes(4, 'little').hex() for name in NAMES])


@dataclass
class Thing:
    """A kernel object inside the data of an I2C driver."""
    path: str
    kind: str
    address: int

    @property
    def lock(self):
        """True: the lock of the bus. False: the end of a transfer. None: the name does not say."""
        if self.kind == 'k_mutex':
            return True
        name = self.path.split('.')[-1]
        is_lock, is_end = bool(LOCK.search(name)), bool(END.search(name))
        return is_lock if is_lock != is_end else None


@dataclass
class Device:
    name: str
    address: int
    data: int
    transfer: tuple                         # first and last address of the driver's transfer function
    function: str
    things: list = field(default_factory=list)
    bus: int = 0                            # address of the device that makes the bus: this one, or the one below


@dataclass
class Found:
    """The answer. `thread` is the address of the k_thread that waits, or None. If not `sure`, the text
    says why, and nobody should build on it."""
    text: str
    thread: int = None
    name: str = None
    registers: str = None
    sure: bool = False
    stack: tuple = None                     # where the stack of this thread is: first, end
    words: bytes = b''                      # its bytes, from the stack pointer on
    device: object = None


class Program:
    """What the ELF file says."""

    def __init__(self, path):
        with open(path, 'rb') as f:
            elf = ELFFile(f)
            self.sections = [(s['sh_addr'], s.data() if s['sh_type'] != 'SHT_NOBITS' else None, s['sh_size'],
                              bool(s['sh_flags'] & 1)) for s in elf.iter_sections() if s['sh_flags'] & 2]
            self.symbols, self.functions, self.objects = {}, [], []
            for s in elf.get_section_by_name('.symtab').iter_symbols():
                kind, where, size = s['st_info']['type'], s['st_value'], s['st_size']
                if kind == 'STT_FILE' or not s.name:
                    continue
                self.symbols.setdefault(s.name, where)
                if kind == 'STT_FUNC' and size:
                    self.functions.append((where, where + size, s.name))
                elif kind == 'STT_OBJECT' and size:
                    self.objects.append((where, where + size, s.name))
            self.functions.sort()
            self.read_types(elf.get_dwarf_info())
        self.find_devices()
        self.find_threads()

    def constant(self, address, size):
        """Bytes that the program cannot change, or None."""
        for start, data, length, writable in self.sections:
            if data and not writable and start <= address and address + size <= start + length:
                return data[address - start:][:size]

    def initial(self, address, size):
        for start, data, length, _ in self.sections:
            if data and start <= address and address + size <= start + length:
                return data[address - start:][:size]
        return bytes(size)

    def covering(self, things, address):
        return next(((first, end, name) for first, end, name in things if first <= address < end), None)

    # The debug information -----------------------------------------------------
    def read_types(self, dwarf):
        wanted = {'device', 'i2c_driver_api', 'k_sem', 'k_mutex', 'k_thread', '_thread_base', '_callee_saved',
                  'arch_esf', '_cpu', 'z_kernel', 'k_event', 'k_condvar'}
        self.structs, self.variables, self.own = {}, {}, []
        units = [(unit.get_top_DIE().attributes['DW_AT_name'].value.decode(), unit) for unit in dwarf.iter_CUs()]
        zephyr = next(file[:-len('kernel/sched.c')] for file, _ in units if file.endswith('/kernel/sched.c'))
        self.frames = [e for e in dwarf.CFI_entries() if isinstance(e, FDE)]
        for file, unit in units:
            top = unit.get_top_DIE()
            ours = not file.startswith((zephyr, '..')) and not GENERATED.search(file)
            for die in top.iter_children():
                name = die.attributes.get('DW_AT_name')
                if die.tag == 'DW_TAG_structure_type' and name and 'DW_AT_declaration' not in die.attributes:
                    self.structs.setdefault(name.value.decode(), die)
                elif die.tag == 'DW_TAG_variable' and 'DW_AT_location' in die.attributes:
                    place = die.attributes['DW_AT_location'].value
                    if isinstance(place, list) and len(place) == 5 and place[0] == 3:      # DW_OP_addr
                        where = word(bytes(place[1:]))
                        die_type = self.real(die if 'DW_AT_type' in die.attributes
                                             else die.get_DIE_from_attribute('DW_AT_specification'))
                        self.variables[where] = die_type
                        if ours and die_type is not None:
                            self.own.append((where, self.size(die_type)))
        self.offsets = {name: dict(self.members(self.structs[name])) for name in wanted if name in self.structs}

    def real(self, die):
        """The type of a variable or member, without const, volatile and typedef."""
        while 'DW_AT_type' in die.attributes:
            die = die.get_DIE_from_attribute('DW_AT_type')
            if die.tag not in ('DW_TAG_typedef', 'DW_TAG_const_type', 'DW_TAG_volatile_type'):
                return die
        return None

    def size(self, die):
        if die is None:
            return 0
        if 'DW_AT_byte_size' in die.attributes:
            return die.attributes['DW_AT_byte_size'].value
        if die.tag == 'DW_TAG_array_type':
            total = self.size(self.real(die))
            for bound in die.iter_children():
                top = bound.attributes.get('DW_AT_upper_bound') or bound.attributes.get('DW_AT_count')
                total *= (top.value if top and isinstance(top.value, int) else 0) + \
                    ('DW_AT_upper_bound' in bound.attributes)
            return total
        return 0

    def members(self, die, offset=0):
        """(name, (offset, type)) of each member. Those of a union or struct without a name count as
        members of the outer one."""
        for m in die.iter_children():
            if m.tag != 'DW_TAG_member':
                continue
            at = m.attributes.get('DW_AT_data_member_location')
            place, kind = offset + (at.value if at else 0), self.real(m)
            if 'DW_AT_name' in m.attributes:
                yield m.attributes['DW_AT_name'].value.decode(), (place, kind)
            elif kind is not None:
                yield from self.members(kind, place)

    def offset(self, struct, *path):
        """offset('k_mutex', 'owner'). A path goes into the members."""
        place, kind = self.offsets[struct][path[0]]
        for name in path[1:]:
            more, kind = dict(self.members(kind))[name]
            place += more
        return place

    # The I2C devices ------------------------------------------------------------
    def find_devices(self):
        """Zephyr puts all devices of one class behind another (include/zephyr/device.h), and the calls
        of every I2C driver between two symbols."""
        self.devices = []
        first, end = (self.symbols.get('_i2c_driver_api_list_' + e, 0) for e in ('start', 'end'))
        for where, _, name in self.objects:
            if not name.startswith('__device_dts_ord_'):
                continue
            get = {m: word(self.initial(where + self.offset('device', m), 4)) for m in ('name', 'api', 'data')}
            if not first <= get['api'] < end:
                continue
            function = word(self.initial(get['api'] + self.offset('i2c_driver_api', 'transfer'), 4))
            covers = self.covering(self.functions, function)
            device = Device(self.text(get['name']), where, get['data'], covers[:2], covers[2])
            if get['data'] in self.variables:
                self.find_things(device, self.variables[get['data']], get['data'], '')
            self.devices.append(device)
        # A lock or a multiplexer in front of a controller has that device in its own configuration
        below = {}
        for device in self.devices:
            config = word(self.initial(device.address + self.offset('device', 'config'), 4))
            _, end, _ = self.covering(self.objects, config) or (config, config + 4, '')
            words = [config] + [word(self.initial(a, 4)) for a in range(config, end, 4)]
            below[device.address] = next((d.address for d in self.devices if d is not device and d.address in words), None)
        for device in self.devices:
            device.bus = device.address
            for _ in self.devices:
                device.bus = below[device.bus] or device.bus

    def find_threads(self):
        self.threads = []
        for where, kind in self.variables.items():
            size, element = self.size(kind), kind
            if kind is not None and kind.tag == 'DW_TAG_array_type':
                element = self.real(kind)
            if element is not None and element.tag == 'DW_TAG_structure_type' and 'DW_AT_name' in \
                    element.attributes and element.attributes['DW_AT_name'].value == b'k_thread':
                self.threads += range(where, where + size, self.size(element))

    def find_things(self, device, kind, address, path):
        for name, (offset, inner) in self.members(kind):
            if inner is None or inner.tag != 'DW_TAG_structure_type':
                continue
            type_name = inner.attributes['DW_AT_name'].value.decode() if 'DW_AT_name' in inner.attributes else ''
            if type_name in WAITS or type_name == 'k_mutex':
                device.things.append(Thing(path + name, type_name, address + offset))
            else:
                self.find_things(device, inner, address + offset, path + name + '.')

    def rules(self, pc):
        """Where the function at pc keeps the registers of its caller: (CFA register, offset, {register:
        offset from the CFA}), or None."""
        for entry in self.frames:
            first = entry['initial_location']
            if first <= pc < first + entry['address_range']:
                best = None
                for row in entry.get_decoded().table:
                    if row['pc'] <= pc:
                        best = row
                if best is None or best['cfa'].reg is None:
                    return None
                return best['cfa'].reg, best['cfa'].offset, {
                    r: rule.arg for r, rule in best.items() if isinstance(r, int) and rule.type == 'OFFSET'}

    def chain(self, registers, stack, start):
        """The addresses in the functions on a call stack, the innermost first. `stack` has the bytes
        from `start` on."""
        value = {n: word(bytes.fromhex(registers[8 * n:8 * n + 8])) for n in range(33)
                 if 'x' not in registers[8 * n:8 * n + 8]}
        found, pc, inside = [], value[PC], 0
        while len(found) < DEEPEST:
            found.append(pc)
            rules = self.rules(pc - inside)     # a call is before the address it returns to
            if not rules or rules[0] not in value:
                break
            cfa = value[rules[0]] + rules[1]
            for register, offset in rules[2].items():
                at = cfa + offset - start
                if not 0 <= at <= len(stack) - 4:
                    return found
                value[register] = word(stack, at)
            value[SP], inside = cfa, 1
            if value.get(RA, 0) == pc or not value.get(RA):
                break
            pc = value[RA]
        return found

    def text(self, address):
        out = b''
        while (b := self.initial(address + len(out), 1)) not in (b'\0', b''):
            out += b
        return out.decode()

    def thread_name(self, address):
        """K_THREAD_DEFINE(name, ...) makes an object _k_thread_obj_name."""
        found = self.covering(self.objects, address)
        return found[2].replace('_k_thread_obj_', '') if found else '0x%x' % address


class Kernel:
    """Reads a halted Zephyr. `read(address, size)` gives bytes, `registers()` GDB's `g`, and
    `nudge()` lets the processor run for a moment."""

    def __init__(self, program, read, registers, nudge):
        self.p, self.read, self.registers, self.nudge = program, read, registers, nudge
        p, self.bus = program, None
        self.cpu = p.symbols['_kernel'] + p.offset('z_kernel', 'cpus')
        self.queue = {kind: p.offset(kind, 'wait_q') for kind in WAITS + ('k_mutex',) if kind in p.offsets}
        self.saved = {name: p.offset('k_thread', 'callee_saved', name)
                      for name in ['sp', 'ra'] + ['s%d' % k for k in range(12)]}
        self.frame = {name: offset for name, (offset, _) in p.offsets['arch_esf'].items()
                      if name in NAMES or name == 'mepc'}
        self.frame_size = p.size(p.structs['arch_esf']) + 15 & ~15
        self.irq_stack = p.covering(p.objects, p.symbols['z_interrupt_stacks'])[1] - p.symbols['z_interrupt_stacks']
        start = p.symbols['_isr_wrapper']
        later = [f for f, _, _ in p.functions if f > start] + [p.symbols['__text_region_start']]
        self.trap = start, min(later)

    def places(self):
        """(address, size) of all that is read each time, for whoever wants to read it at once."""
        first, end = min(self.saved.values()), max(self.saved.values()) + 4
        return [(self.cpu, 12)] + [(thread + first, end - first) for thread in self.p.threads] + [(thing.address, 24) for device in self.p.devices
                                   for thing in device.things]

    async def words(self, address, count):
        data = await self.read(address, 4 * count)
        return [word(data, 4 * k) for k in range(count)]

    async def waiters(self, thing):
        """The threads on the wait queue of this object, the first one first."""
        head = thing.address + self.queue[thing.kind]
        at, last = await self.words(head, 2)
        if at == last:                      # one or none
            return [at] if at not in (head, 0) else []
        found = []
        while at not in (head, 0) and len(found) < MOST:
            found.append(at)
            at = (await self.words(at, 1))[0]
        return found

    async def context(self, thread, current, nested):
        """(registers, what they are). None if it was caught in the middle of a switch."""
        if thread == current:
            mine = await self.registers()
            value = [word(bytes.fromhex(mine[8 * n:8 * n + 8])) if 'x' not in mine[8 * n:8 * n + 8] else 0
                     for n in range(33)]
            stack = self.p.covering(self.p.objects, value[SP])
            trap = self.trap[0] <= value[PC] < self.trap[1]
            if nested:
                return await self.under_interrupt(nested, value[SP])
            if trap or not stack or 'stack' not in stack[2]:
                return None
            return mine, 'it runs', value[SP]
        low = min(self.saved.values())
        data = await self.read(thread + low, max(self.saved.values()) + 4 - low)
        kept = {name: word(data, offset - low) for name, offset in self.saved.items()}
        if self.trap[0] <= kept['ra'] < self.trap[1]:       # an interrupt took the processor from it
            return await self.frame_at(kept['sp'], kept)
        return as_hex(dict(kept, pc=kept['ra'])), 'it sleeps', kept['sp']

    async def frame_at(self, sp, kept):
        """What the start of an interrupt has put on the stack of the thread."""
        frame = await self.read(sp, self.frame_size)
        kept.update({name: word(frame, offset) for name, offset in self.frame.items()})
        kept['pc'] = kept.pop('mepc')
        kept['sp'] = sp + self.frame_size
        return as_hex(kept), 'it was interrupted', kept['sp']

    async def under_interrupt(self, nested, sp):
        """The running thread, while the processor is in an interrupt. Zephyr keeps the thread's stack
        pointer at the top of the interrupt stack. s1 to s11 belong to the interrupt now, so they are
        unknown here."""
        top = (await self.words(self.cpu, 2))[1]
        if nested != 1 or not top - self.irq_stack < sp <= top - 16:    # not there yet
            return None
        return await self.frame_at((await self.words(top - 16, 1))[0], {})

    async def stack(self, registers, sp):
        """((first address, end), bytes from the stack pointer on, call chain)."""
        place = self.p.covering(self.p.objects, sp)
        if not place:
            return None, b'', []
        first = max(sp & ~63, place[0])           # GDB reads blocks of 64 bytes
        words = (await self.read(first, place[1] - first))[(sp & ~3) - first:]
        return place[:2], words, self.p.chain(registers, words, sp & ~3)

    @staticmethod
    def inside(chain, function):
        return any(function[0] <= pc - 1 < function[1] for pc in chain)

    async def interrupted(self, device, current, nested):
        """The threads inside the driver's transfer function that wait for nothing. Another thread got
        the processor before they came to wait."""
        busy = set()
        for thing in device.things:
            busy |= set(await self.waiters(thing))
        found = []
        for thread in self.p.threads:
            if thread in busy:
                continue
            context = await self.context(thread, current, nested)
            if context and context[2]:
                _, _, chain = await self.stack(context[0], context[2])
                if self.inside(chain, device.transfer):
                    found.append(thread)
        return found

    def choose(self, name):
        """Which controller makes the bus that the chip holds? False if there is none of this name."""
        self.bus = next((d.bus for d in self.p.devices if d.name == name), None)
        return self.bus is not None

    async def who(self, stacks=True):
        """The thread that waits for the transfer on the bus."""
        if self.bus is None and len({d.bus for d in self.p.devices}) > 1:
            return Found('This program has more than one I2C bus, and I do not know which one I hold. Say it with '
                         '`monitor bus NAME`: %s.' % ', '.join(d.name for d in self.p.devices))
        for _ in range(40):                 # the start of an interrupt has about that many instructions
            found = await self.look()
            if found:
                return found
            await self.nudge()
        return Found('The processor is in the middle of an interrupt or of a switch each time I look. '
                     'I cannot say who waits.')

    async def table(self):
        """What each thread waits for, in lines of text."""
        nested, _, current = await self.words(self.cpu, 3)
        rows = []
        for device in self.p.devices:
            for thing in device.things:
                waiting = await self.waiters(thing)
                names = ', '.join(self.p.thread_name(t) for t in waiting)
                row = '%s %s.%s' % (thing.kind, device.name, thing.path)
                if thing.lock is False:
                    rows.append('%s, the end of a transfer: %s' % (row, names or 'no thread waits'))
                elif thing.lock:
                    owner = await self.owner(thing)
                    state = 'held by %s, ' % self.p.thread_name(owner) if owner else \
                        'taken, ' if await self.taken(thing) else ''
                    rows.append('%s, the lock of the bus: %sand %s' % (
                        row, state, '%s wait%s for the bus' % (names, 's' * (len(waiting) == 1)) if waiting
                        else 'no thread waits for the bus'))
                else:
                    rows.append('%s, and its name does not say what for: %s' % (row, names or 'no thread waits'))
        rows.append('the processor runs %s%s' % (self.p.thread_name(current), ', in an interrupt' if nested else ''))
        return ''.join(row + '\n' for row in rows)

    async def owner(self, thing):
        return thing.kind == 'k_mutex' and \
            (await self.words(thing.address + self.p.offset('k_mutex', 'owner'), 1))[0]

    async def taken(self, thing):
        return thing.kind == 'k_sem' and not \
            (await self.words(thing.address + self.p.offset('k_sem', 'count'), 1))[0]

    async def look(self):
        nested, _, current = await self.words(self.cpu, 3)
        devices = [d for d in self.p.devices if self.bus in (None, d.bus)]
        ends, holders, taken, unclear = [], [], [], []
        for device in devices:
            for thing in device.things:
                if thing.lock:
                    owner = await self.owner(thing)
                    if owner:
                        holders.append((owner, device, thing))
                    elif await self.taken(thing):
                        taken.append((device, thing))
                else:
                    found = ends if thing.lock is False else unclear
                    found += [(t, device, thing) for t in await self.waiters(thing)]

        def no(text):
            return Found(text)
        if len({t for t, _, _ in ends}) > 1:
            return no('More than one thread waits for the end of a transfer. I cannot say which one it is.')
        if unclear:
            return no('%s waits in the driver, and the name of %s does not say if it waits for this transfer or for '
                      'the bus.' % (self.p.thread_name(unclear[0][0]), unclear[0][2].path))
        if ends:
            thread, device, thing = ends[0]
            how = 'waits for the end of this transfer (%s)' % thing.path
        elif holders:
            thread, device, thing = holders[-1]
            how = 'holds the lock of the bus (%s) and makes this transfer' % thing.path
        elif taken:
            device, thing = taken[0]
            inside = await self.interrupted(device, current, nested)
            if len(inside) != 1:
                return no('No thread waits for this transfer. Somebody took the lock of the bus and did not wait: '
                          'the call that asked for these bytes has returned. Look for a callback in %s.' % device.name)
            thread, how = inside[0], 'makes this transfer and has not come to wait for its end'
        elif any(d.things for d in devices):
            return no('No thread waits for this transfer, and nobody holds the lock of the bus.')
        elif devices:
            thread, device = current, devices[0]
            how = 'runs. The driver has no lock and no semaphore, so it has to poll'
        else:
            return no('This program has no I2C device that I know.')
        context = await self.context(thread, current, nested)
        if not context:
            return None
        registers, state, sp = context
        name = self.p.thread_name(thread)
        place, words, chain = await self.stack(registers, sp)
        found = Found('Thread %s %s. %s.' % (name, how, state[0].upper() + state[1:]), thread, name, registers, True,
                      place, words, device)
        for function, what in WORKERS.items():
            worker = next((f for f in self.p.functions if f[2] == function), None)
            if worker and self.inside(chain, worker):
                found.sure = False
                found.text = ('No thread that asked for this transfer waits for it. %s is %s, and it sends for '
                              'somebody else. Who asked is not on this stack.' % (name, what))
                return found
        if not self.inside(chain, device.transfer):
            found.sure = False
            found.text += ' But %s is not on its stack, so I am not sure.' % device.function
        return found


async def main(path):
    program = Program(path)
    for device in program.devices:
        print(device.name, hex(device.data), device.function, [(t.path, t.kind, t.lock) for t in device.things])


if __name__ == '__main__':
    import sys
    asyncio.run(main(sys.argv[1]))
