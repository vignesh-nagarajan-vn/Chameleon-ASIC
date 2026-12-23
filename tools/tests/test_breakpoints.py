"""The host side of the bus breakpoints: the instructions a breakpoint
becomes, and the GDB stub of demos/breakpoints against a stand-in bus."""

import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

from chameleon import asm, wirebreak

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(ROOT, 'demos', 'breakpoints'))
from gdbstub import Stub  # noqa: E402

PROGRAM = asm.assemble_file(os.path.join(ROOT, 'programs', 'i2c_break', 'i2c_break.cham'))[0]


@pytest.mark.parametrize('slot', range(wirebreak.SLOTS))
def test_empty_slot_is_what_the_program_ships_with(slot):
    base, words = wirebreak.empty(PROGRAM, slot)
    at = base - PROGRAM.base
    assert PROGRAM.words[at:at + 4] == words


def test_a_slot_is_armed_last():
    base, words = wirebreak.breakpoint(PROGRAM, 1, 0x48, 0, True)
    memory = dict(enumerate(PROGRAM.words, PROGRAM.base))
    skip = memory[base]
    for address, part in wirebreak.writes(base, words):
        # Until the last write the slot still jumps over itself.
        assert memory[base] == skip
        memory.update(enumerate(part, address))
    assert [memory[base + k] for k in range(4)] == words


class Bus:
    """Two watch slots and one byte in flight."""

    def __init__(self):
        self.pending = None
        self.watches, self.stepping, self.released = [], None, 0

    def step(self, on):
        self.stepping = on

    def set_watches(self, wanted):
        if len(wanted) > 2:
            return False
        self.watches = wanted
        return True

    def look(self, address):
        if self.pending and self.pending.address == address:
            return self.pending.value
        return {0x480001: 7}.get(address)

    def change(self, address, data):
        if len(data) != 1 or not self.pending or self.pending.address != address:
            return False
        self.pending.value = data[0]
        return True

    def release(self):
        self.pending, self.released = None, self.released + 1

    def monitor(self, command):
        return command


def talk(steps):
    """Runs (action, expected answer) pairs; an action is a packet, a raw byte
    or a function of the bus and stub."""
    async def main():
        bus = Bus()
        stub = Stub(bus, lambda text: None)
        server = await asyncio.start_server(stub.serve, '127.0.0.1', 0)
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        for action, want in steps:
            if callable(action):
                action(bus, stub)
            elif action == '\x03':
                writer.write(b'\x03')
            else:
                writer.write(b'$%s#%02x' % (action.encode(), sum(action.encode()) & 255))
            if want is not None:
                raw = await asyncio.wait_for(reader.readuntil(b'#'), 5)
                await reader.readexactly(2)
                assert raw.lstrip(b'+')[1:-1].decode() == want, action
            else:
                await asyncio.sleep(0.05)
        writer.close()
        server.close()
        return bus
    return asyncio.run(main())


def arrives(address, value, read=True):
    def act(bus, stub):
        bus.pending = SimpleNamespace(
            address=address, value=value, shown=False,
            matches=lambda a, directions: a == address and read in directions)
        stub.frozen()
    return act


def test_watch_edit_continue():
    bus = talk([('?', 'T05'), ('Z3,480000,1', 'OK'), ('c', None),
                (arrives(0x480000, 21), 'T05rwatch:480000;'),
                ('m480000,1', '15'), ('m480001,1', '07'), ('m490000,1', 'E01'),
                ('M480001,1:5b', 'E01'), ('M480000,1:5b', 'OK'), ('m480000,1', '5b'),
                ('c', None)])
    assert bus.released and bus.stepping is False and bus.pending is None


def test_a_byte_that_came_while_halted_is_not_lost():
    """GDB sets the watchpoint after the byte is already waiting."""
    talk([('?', 'T05'), (arrives(0x500005, 50, read=False), None),
          ('Z2,500005,1', 'OK'), ('c', 'T05watch:500005;')])


def test_directions_slots_and_interrupt():
    bus = talk([('Z4,480000,1', 'OK'), ('Z3,500001,1', 'E02'), ('z4,480000,1', 'OK'),
                ('Z3,500001,1', 'OK'), ('vCont?', ''), ('c', None), ('\x03', 'T02'),
                ('s', None), (arrives(0x500000, 1, read=False), 'T05')])
    assert bus.watches == [(0x500001, True)]
