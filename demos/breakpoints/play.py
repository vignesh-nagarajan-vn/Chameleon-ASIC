"""A live bus to try GDB on, without Linux. play.sh starts it.

    python3 play.py HARNESS WAVEFILE LOGFILE PORT GDB [ARGUMENT...]

The bus controller here is a short script, `traffic`. It plays three programs
that share an EEPROM. One keeps a limit of 80 degrees at register 0x20. One
logs the temperature, and writes one entry too many. One reads the limit and
sets the alarm of the sensor.
"""

import asyncio
import os
import signal
import sys

HELP = """
A sensor (device 0x48) and an EEPROM (device 0x50) share an I2C bus with three
programs. The bus stands still until you type `continue`.

Change a reading of the sensor on the wire:

  rwatch *(unsigned char *) 0x480000
  continue                          the sensor sends 21, and the bus waits
  set var *(unsigned char *) 0x480000 = 91
  stepi                             the program at the other end gets 91
  delete                            GDB asks if you are sure: y

Register 0x20 of the EEPROM should hold 80. Somebody will change it. Find out
who:

  rwatch *(char *) 0x500020 if *(char *) 0x500020 != 80
  continue                          a wrong value is on the wire, and waits
  delete
  watch *(char *) 0x500020
  reverse-continue                  back to the write that did it, which is
                                    undone: "New value" is the one before it
  monitor trace                     and what the bus did just before
  reverse-stepi                     one byte further back
  delete
  continue                          forward again, to the live bus. GDB says
                                    "No more reverse-execution history" or
                                    "Reached end of recorded history"
  set var *(char *) 0x500020 = 80   this reader gets 80
  continue                          Ctrl-C stops the bus, quit leaves it

Always write the (char *). Without it GDB watches four bytes, and three fit.
Only watchpoints work here, not `break`. The bus is recorded from the start: do
not type `record`. If GDB loses the bus: target remote 127.0.0.1:%s
"""


async def traffic(bus):
    async def transfer(address, *messages):
        done = asyncio.get_running_loop().create_future()
        bus.transfer(address, messages, lambda ok, data: done.set_result(data))
        return await done

    async def write(address, *data):
        await transfer(address, (False, bytes(data)))

    async def read(address, register, count):
        return await transfer(address, (False, bytes([register])), (True, count))

    entry = 0x1C
    await write(0x50, 0x20, 80)
    while True:
        degrees, _ = await read(0x48, 0, 2)
        if entry <= 0x20:                   # the bug: it should be <
            await write(0x50, entry, degrees)
            entry += 1
        limit, = await read(0x50, 0x20, 1)
        await write(0x48, 3, limit, 0)
        await asyncio.sleep(0.1)


async def main(harness, wave, port, gdb, *arguments):
    from bench import Bus
    bus = Bus(harness, wave)
    server = await asyncio.start_server(bus.stub.serve, '127.0.0.1', int(port))
    port = server.sockets[0].getsockname()[1]
    os.write(TERMINAL, (HELP % port + '\n').encode())
    tasks = [asyncio.create_task(bus.run()), asyncio.create_task(traffic(bus))]
    gdb = await asyncio.create_subprocess_exec(
        gdb, '-nx', '-q', '-ex', 'set architecture i386',
        '-ex', 'target remote 127.0.0.1:%d' % port, *arguments, stdout=TERMINAL)
    await asyncio.wait([asyncio.create_task(gdb.wait()), *tasks],
                       return_when=asyncio.FIRST_COMPLETED)
    for task in tasks:
        if task.done():
            task.result()                   # the bench failed: say why


if __name__ == '__main__':
    harness, wave, logfile, *rest = sys.argv[1:]
    TERMINAL = os.dup(1)
    os.dup2(os.open(logfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC), 1)
    signal.signal(signal.SIGINT, lambda *_: None)       # Ctrl-C is for GDB
    asyncio.run(main(harness, wave, *rest))
