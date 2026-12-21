"""Serve the chip's USB pins to the usbredir bridge, for Linux in QEMU.

Not part of the default test list. demos/usb/qemu/run.sh with BUS=chip
starts it as

    make -C demos/usb/sim COCOTB_TEST_MODULES=test_usb_linux H1_PORT=4100

The chip runs the device firmware with its MCU (mcu.py), as in
test_usb_device_chip.py. The bridge (usbsim.bridge --bus) sends one
request per line (usbsim.remotebus). The simulation blocks while it waits
for the next one, so the chip's clock stands still in between. When the
bridge closes the connection, the test checks the bus was never driven
from both sides and every reply came within 6.5 bit times.
"""

import json
import os
import socket

import cocotb
import cocotb.utils

from pins import BIT
from test_usb_device_chip import dump, start


@cocotb.test()
async def serve_bus_to_bridge(dut):
    port = int(os.environ.get('H1_PORT', '4100'))
    pair, bus, kb, mcu = await start(dut)
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('127.0.0.1', port))
    server.listen(1)
    ready = os.environ.get('H1_READY')
    if ready:
        with open(ready, 'w') as f:
            f.write('%d\n' % port)
    dut._log.info('serving the bus on port %d', port)
    conn, _ = server.accept()          # blocks: no clocks pass
    stream = conn.makefile('rwb')
    requests = 0
    while True:
        line = stream.readline()       # blocks too
        if not line:
            break
        req = json.loads(line)
        answer = {}
        if req['op'] == 'send':
            await bus.send(req['packet'])
        elif req['op'] == 'receive':
            answer['packet'] = await bus.receive()
        elif req['op'] == 'reset':
            await bus.reset()
        elif req['op'] == 'type':
            kb.type_text(req['text'])
        requests += 1
        stream.write((json.dumps(answer) + '\n').encode())
        stream.flush()
    conn.close()
    server.close()
    ms = cocotb.utils.get_sim_time('ns') / 1e6
    worst = max(pair.turnarounds) / BIT + 1 if pair.turnarounds else 0
    dut._log.info('%d requests, %.1f ms of bus time, %d bus resets, %d replies '
                  '(turnaround up to %.2f bit times), LEDs %#04x',
                  requests, ms, mcu.resets, len(pair.turnarounds), worst, kb.leds)
    dut._log.info('MCU %s', mcu.cost())
    for line in kb.log:
        dut._log.info('device: %s', line)
    dump(dut, bus, mcu, last=40)       # the end of the bus, for a failed run
    assert pair.conflicts == 0, '%d clocks with host and chip both driving' % pair.conflicts
    assert worst <= 6.5, worst
