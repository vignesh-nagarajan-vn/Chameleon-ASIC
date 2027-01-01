"""Two I2C controllers in one program. The chip holds the first, and its transfer has a callback, so nobody
waits. A thread sleeps in a transfer on the other one. It must not be named.

    python3 demos/i2c-block/test_two_buses.py

There is no simulation here: kernel.py reads a memory that this file makes up, over the real ELF file.
"""

import asyncio
import os
import subprocess

from kernel import NUMBER, Kernel, Program

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.environ.get('B', os.path.join(HERE, 'build'))


def scene(path):
    """(kernel, name of the held device, name of the other)"""
    p = Program(path)
    dma = next(d for d in p.devices if d.function == 'i2c_dma_transfer')
    lite = next(d for d in p.devices if d.function == 'i2c_litex_transfer')
    threads = {p.thread_name(t): t for t in p.threads}
    runs, sleeps = threads['worker_thread'], threads['second_thread']
    memory = {}

    async def read(address, size):
        words = range(address & ~3, address + size, 4)
        data = b''.join(memory[a].to_bytes(4, 'little') if a in memory else p.initial(a, 4) for a in words)
        return data[address & 3:][:size]

    def stack_of(name):
        return p.symbols['_k_thread_stack_' + name] + 512

    async def registers():
        values = ['0' * 8] * 33
        values[NUMBER['pc']] = p.symbols['worker'].to_bytes(4, 'little').hex()
        values[NUMBER['sp']] = stack_of('worker_thread').to_bytes(4, 'little').hex()
        return ''.join(values)

    async def nudge():
        pass
    k = Kernel(p, read, registers, nudge)
    memory[k.cpu], memory[k.cpu + 8] = 0, runs                      # not in an interrupt
    for thing in dma.things:                                        # the lock is taken, and nobody waits
        memory[thing.address + p.offset('k_sem', 'count')] = 0
    for thing in lite.things:
        if thing.lock:
            memory[thing.address + p.offset('k_mutex', 'owner')] = sleeps
        else:
            head = thing.address + k.queue[thing.kind]
            memory[head] = memory[head + 4] = sleeps
    memory[sleeps + k.saved['ra']] = lite.transfer[0] + 16          # it sleeps in the transfer of the other one
    memory[sleeps + k.saved['sp']] = stack_of('second_thread')
    return k, dma.name, lite.name


def check(path):
    k, held, other = scene(path)
    said = asyncio.run(k.who())
    assert not said.sure and 'second_thread' not in said.text, said.text
    assert k.choose(other)
    said = asyncio.run(k.who())
    assert said.sure and said.name == 'second_thread', said.text    # right, if that were the bus
    assert k.choose(held)
    said = asyncio.run(k.who())
    assert not said.sure and said.text.startswith('No thread waits'), said.text
    print('two buses: it asks which one, and then names nobody for the one with the callback')


if __name__ == '__main__':
    out = os.path.join(BUILD, 'two')
    subprocess.run(['bash', os.path.join(HERE, 'build.sh')], check=True)     # fetches Zephyr
    subprocess.run(['bash', os.path.join(HERE, 'build.sh'), 'app', 'two', out, 'programs/callback.c',
                    '-DCONFIG_I2C_CALLBACK=y'], check=True)
    check(os.path.join(out, 'zephyr', 'zephyr.elf'))
