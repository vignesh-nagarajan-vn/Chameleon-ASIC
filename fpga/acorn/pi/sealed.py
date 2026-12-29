"""More protocols of the sealed list on a real wire, with software of others at the other end
(README.md, "What counts for Modbus and for keys from Linux"):

    sudo python3 sealed.py modbus     pymodbus reads and writes registers. The chip is the server
    sudo python3 sealed.py remote     Linux sends infrared keys with `ir-ctl`, and the chip reads them

These came after the tests of drivers.py. They need the packages python3-pymodbus and v4l-utils."""

import glob
import json
import os
import random
import sys
import tempfile
import threading
import time

from acorn import MHZ, Acorn, ui, uio, uo
from chameleon import host
from drivers import B, Overlay, read, sh, wait_for

# Modbus RTU --------------------------------------------------------------------------------------
UNIT, SIZE, RX, TX = 0x11, 200, 1, 2
REQUESTS = 100                              # at each speed


class Server:
    """The register map of a device. The chip does the characters, the parity, the CRC and the
    silences (programs/modbus), and this thread is its host."""

    def __init__(self, board, baud, r):
        self.board = board
        self.values = [r.randrange(1 << 16) for _ in range(SIZE)]
        div = MHZ * 1e6 / 64 / baud
        prog = board.load(RX, 'modbus/modbus_rx.cham', div, ins=(ui(0),), room=128)
        self.buffers = [prog.base + len(prog.words), prog.base + len(prog.words) + 64]
        prog = board.load(TX, 'modbus/modbus_tx.cham', div, outs=(uo(0),), room=64)
        self.out = prog.base + len(prog.words)
        board.wires(gpio14=ui(0), gpio15=uo(0))
        board.start(TX, RX)
        self.frames, self.bad, self.stop = 0, [], False
        board.write(host.engine_addr(RX, host.TX_FIFO), [self.buffers[0]])
        self.thread = threading.Thread(target=self.serve, daemon=True)

    def serve(self):
        k = 0
        while not self.stop:
            if not self.board.level(RX)[1]:
                continue
            word = self.board.read(host.engine_addr(RX, host.RX_FIFO))[0]
            n, status = word & 0xFFFF, word >> 16
            data = b''.join(w.to_bytes(4, 'little') for w in self.board.read(self.buffers[k], (n + 3) // 4))[:n]
            k ^= 1
            self.board.write(host.engine_addr(RX, host.TX_FIFO), [self.buffers[k]])
            self.frames += 1
            if status:
                self.bad.append((status, data.hex()))
            elif data[0] == UNIT:
                answer = bytes([UNIT]) + self.answer(data[1:-2])
                words = [int.from_bytes(answer[k:k + 4], 'little') for k in range(0, len(answer), 4)]
                self.board.write(self.out, words)
                self.board.write(host.engine_addr(TX, host.TX_FIFO), [self.out | len(answer) << 16])

    def answer(self, ask):
        code, at, n = ask[0], ask[1] << 8 | ask[2], ask[3] << 8 | ask[4]
        if code == 3 and at + n <= SIZE:
            return bytes([3, 2 * n]) + b''.join(v.to_bytes(2, 'big') for v in self.values[at:at + n])
        if code == 6 and at < SIZE:
            self.values[at] = n
            return ask
        if code == 16 and at + n <= SIZE:
            self.values[at:at + n] = [ask[6 + 2 * k] << 8 | ask[7 + 2 * k] for k in range(n)]
            return ask[:5]
        return bytes([code | 0x80, 2 if code in (3, 6, 16) else 1])         # no such address, no such function


def modbus(board, r):
    from pymodbus.client import ModbusSerialClient
    done = {}
    for baud in (9600, 19200):
        board.clear()
        server = Server(board, baud, r)
        server.thread.start()
        client = ModbusSerialClient('/dev/ttyAMA0', baudrate=baud, parity='E', bytesize=8, stopbits=1,
                                    timeout=1, retries=0, retry_on_empty=False)
        try:
            assert client.connect()
            time.sleep(0.05)
            for k in range(REQUESTS):
                what, n = k % 5, r.randrange(1, 30)
                at = r.randrange(SIZE - n)
                before = list(server.values)
                if what in (0, 1):
                    said = client.read_holding_registers(at, n, slave=UNIT)
                    assert not said.isError() and said.registers == before[at:at + n], '%s: %s' % (what, said)
                    continue
                if what == 2:
                    value = r.randrange(1 << 16)
                    said, before[at] = client.write_register(at, value, slave=UNIT), value
                elif what == 3:
                    values = [r.randrange(1 << 16) for _ in range(n)]
                    said, before[at:at + n] = client.write_registers(at, values, slave=UNIT), values
                else:
                    said = client.read_holding_registers(SIZE - n + 1, n, slave=UNIT)
                    assert getattr(said, 'exception_code', None) == 2, 'an address that is not there: %s' % said
                    continue
                assert not said.isError(), said
                assert server.values == before, 'the registers in the chip\'s host'
        finally:
            client.close()
            server.stop = True
            server.thread.join()
        assert not server.bad and server.frames == REQUESTS, '%d frames, bad ones: %s' % (server.frames, server.bad)
        done[baud] = server.frames
    return dict(driver='pymodbus', requests=done)


# Infrared, from Linux to the chip ----------------------------------------------------------------
KEYS = 16                                   # of each remote


def keys(r):
    nec, rc5, sony, rc6 = [], [], [], []
    for k in range(KEYS):
        address, command = r.randrange(256), r.randrange(128)
        nec.append(('nec:0x%x' % (address << 8 | command), [address | (address ^ 0xFF) << 8 | command << 16]))
        device, key = r.randrange(32), r.randrange(64)
        rc5.append(('rc5:0x%x' % (device << 8 | key), [1 << 13 | 1 << 12 | device << 6 | key]))
        sony.append(('sony12:0x%x' % (device << 16 | command), [12 << 24 | device << 7 | command]))
        rc6.append(('rc6_0:0x%x' % (address << 8 | command), [address << 8 | command, 16 << 8]))
    return (('ir_nec/nec_rx.cham', 562.5 / 16, True, nec), ('ir_rc5/rc5_rx.cham', 889 / 16, False, rc5),
            ('ir_sirc/ir_sirc_rx.cham', 600 / 16, True, sony), ('ir_rc6/ir_rc6_rx.cham', 444.4 / 8, False, rc6))


def timings(lirc, scan):
    """The marks and spaces that `ir-ctl` makes of a key, in us. It prints them when it sends the key,
    and then the carrier is always on. The chip reads the line behind a receiver module, which has
    no carrier, so the same times go out again without one. The wire is not connected here."""
    said = ir_ctl(lirc, 'scancode ' + scan, '-v')
    times = [int(w) for w in said.split('Sending:')[1].splitlines()[0].split()]
    assert len(times) > 10 and all((t > 0) == (k % 2 == 0) for k, t in enumerate(times)), said
    return '\n'.join(['carrier 0'] + ['%s %d' % ('pulse' if t > 0 else 'space', abs(t)) for t in times])


def ir_ctl(lirc, text, *words):
    with tempfile.NamedTemporaryFile('w', suffix='.txt') as f:
        f.write(text + '\n')
        f.flush()
        return sh('ir-ctl', *words, '-d', lirc, '--send=' + f.name)


def remote(board, r):
    done = {}
    sh('pinctrl', 'set', str(B), 'op', 'dh')
    with Overlay('gpio-ir-tx', 'gpio_pin=%d' % B, 'invert=1'):
        rc = wait_for(lambda: [p for p in glob.glob('/sys/class/rc/rc*') if 'gpio-ir-tx' in read(p + '/uevent')])[0]
        lirc = '/dev/' + os.path.basename(wait_for(lambda: glob.glob(rc + '/lirc*'))[0])
        for path, tick_us, right, frames in keys(r):
            board.clear()
            frames = [(scan, timings(lirc, scan), want) for scan, want in frames]
            board.load(0, path, MHZ * tick_us / 4, ins=(uio(0),), out_right=right, in_right=right)
            board.wires(gpio4=uio(0))
            board.start(0)
            time.sleep(0.2)
            while board.level(0)[1]:
                board.get(0)
            for scan, times, want in frames:
                ir_ctl(lirc, times)
                got = board.get(0, len(want), timeout=2)
                assert got == want, '%s: the chip read %s, not %s' % (scan, ['%x' % w for w in got], ['%x' % w for w in want])
                time.sleep(0.15)
            done[frames[0][0].split(':')[0]] = len(frames)
    return dict(driver='gpio-ir-tx', keys=done)


TESTS = dict(modbus=modbus, remote=remote)


def main(names):
    board, failed = Acorn(), 0
    seed = os.environ.get('SEED', '20270116')
    for name in names or TESTS:
        began, row = time.time(), dict(test=name)
        try:
            board.clear()
            row.update(TESTS[name](board, random.Random(seed + name)))
            row['result'] = 'pass'
        except Exception as e:
            row.update(result='FAIL', error='%s: %s' % (type(e).__name__, e))
            failed += 1
        row['seconds'] = round(time.time() - began, 1)
        print(json.dumps(row), flush=True)
    board.clear()
    board.close()
    return failed


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
