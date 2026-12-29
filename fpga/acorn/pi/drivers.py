"""Linux's own drivers, with the chip as the device they were written for. Runs on the Raspberry
Pi of the card, as root.

    sudo python3 drivers.py [NAME...]     without a name: all of them. One line of JSON each

The drivers come from the Pi's stock kernel and are not changed. They reach the chip over the
wires from the Pi's header to the FPGA. The programs of the chip are those of programs/.
What must happen for a pass is written in ../README.md. It was pushed before the first run."""

import datetime
import errno
import fcntl
import glob
import json
import os
import random
import select
import struct
import subprocess
import sys
import termios
import threading
import time
import tty

import acorn
from acorn import MHZ, Acorn, ui, uio, uo
from chameleon import host, serialbreak

A, B = 3, 4                                 # the two wires of a bus, by GPIO of the Pi
serialbreak.CLOCK = MHZ * 1000000


def sh(*command, check=True):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if check and done.returncode:
        raise RuntimeError('%s: %s' % (' '.join(command), done.stdout.strip()))
    return done.stdout.strip()


def wait_for(find, seconds=8):
    end = time.time() + seconds
    while True:
        found = find()
        if found or time.time() > end:
            assert found, 'the kernel made no device'
            return found
        time.sleep(0.05)


def overlays():
    return [line.split()[1] for line in sh('dtoverlay', '-l').splitlines() if line[:1].isdigit()]


class Overlay:
    """A device tree overlay while a test runs. The name can differ from the one asked for: the
    Pi 5 has versions of its own. The overlays that were there before stay."""

    def __init__(self, *words):
        self.words = words

    def __enter__(self):
        self.before = overlays()
        sh('dtoverlay', *self.words)

    def __exit__(self, *_):
        for name in [n for n in overlays() if n not in self.before]:
            sh('dtoverlay', '-r', name)
        time.sleep(0.2)


def read(path):
    with open(path) as f:
        return f.read().strip()


def write(path, text):
    with open(path, 'w') as f:
        f.write(text)


# I2C: a software controller of the kernel on two wires -------------------------------------------
BUS = 22
SCL, SDA = uio(0), uio(1)


FILTER = int(os.environ.get('FILTER', 4))


def filters(board, pins):
    """The glitch filter of the chip, 4 clocks. I2C asks for one of 50 ns, and one of the five
    boards does have spikes on its wires (README.md)."""
    board.write(host.X_FILTER_UI, list(host.filter_words({host.in_pin_uio(k): FILTER for k in pins})))


def bus_wires(board):
    """SCL and SDA to the two wires."""
    filters(board, (0, 1))
    board.wires(gpio3=SCL, gpio4=SDA)


def i2c_overlay(delay=2):
    sh('modprobe', 'i2c-dev')
    return Overlay('i2c-gpio', 'i2c_gpio_scl=%d' % A, 'i2c_gpio_sda=%d' % B, 'i2c_gpio_delay_us=%d' % delay, 'bus=%d' % BUS)


def arrives(get, want, what):
    """The last byte of a transfer is still on its way through the chip when Linux is done."""
    end = time.time() + 0.5
    while get() != want and time.time() < end:
        time.sleep(0.005)
    assert get() == want, '%s: %s, not %s' % (what, get(), want)


class Device:
    """A driver of the kernel bound to an address."""

    def __init__(self, name, address):
        self.root = '/sys/bus/i2c/devices/i2c-%d' % BUS
        self.name, self.address = name, address

    def __enter__(self):
        wait_for(lambda: os.path.exists(self.root))
        write(self.root + '/new_device', '%s 0x%02x' % (self.name, self.address))
        path = '/sys/bus/i2c/devices/%d-%04x' % (BUS, self.address)
        wait_for(lambda: os.path.exists(path + '/driver'))
        self.driver = os.path.basename(os.readlink(path + '/driver'))
        return path

    def __exit__(self, *_):
        write(self.root + '/delete_device', '0x%02x' % self.address)


class Registers:
    """The registers of a device on `i2c_target`, which the host of the chip keeps."""
    def __init__(self, values=()):
        self.values, self.pointer = dict(values), 0

    def point(self, pointer):               # the first byte that a controller writes
        self.pointer = pointer

    def begin(self):                        # a read starts
        pass

    def get(self):
        value = self.values.get(self.pointer, 0)
        self.pointer += 1
        return value

    def put(self, value):
        self.values[self.pointer] = value
        self.pointer += 1


class Target:
    """programs/i2c_target answers at `address`. It holds SCL low until the host of the chip,
    which is this thread, has the next byte."""

    def __init__(self, board, address, registers, engine=0, pins=None):
        self.board, self.registers, self.engine, self.reading = board, registers, engine, False
        scl, sda = pins or (SCL, SDA)
        self.prog = board.load(engine, 'i2c_target/i2c_target.cham', 1, outs=(scl, sda), ins=(scl, sda), open_drain=(scl, sda),
                               patch=(('0xa0', '0x%02x' % (address << 1)), ('0xa1', '0x%02x' % (address << 1 | 1))),
                               in_base=1, in_right=False, out_base=1, out_right=False, pull_bits=8)
        if not pins:
            bus_wires(board)
        board.start(engine)
        self.stop = False
        self.thread = threading.Thread(target=self.serve, daemon=True)

    def serve(self):
        while not self.stop:
            self.step()

    def step(self):
        # First where the program is, then the FIFO. The other way round, a new pointer that comes
        # between the two is missed, and the read gets a byte of the register before (first run)
        board, engine = self.board, self.engine
        asks = board.pc(engine) == self.prog.labels['read_empty'] + 1
        sending, waiting = board.level(engine)
        if waiting:
            word = board.read(host.engine_addr(engine, host.RX_FIFO))[0]
            self.reading = word == host.I2C_TARGET_READ
            if self.reading:
                self.registers.begin()
            elif word & 0x100:
                self.registers.point(word & 0xFF)
            else:
                self.registers.put(word & 0xFF)
        elif asks and self.reading and not sending:
            board.write(host.engine_addr(engine, host.TX_FIFO), [self.registers.get()])

    def __enter__(self):
        self.thread.start()
        return self.registers

    def __exit__(self, *_):
        self.stop = True
        self.thread.join()


def eeprom(board, r):
    prog = board.load(0, 'eeprom24xx/eeprom24xx.cham', 1, outs=(SCL, SDA), ins=(SCL, SDA), open_drain=(SCL, SDA), room=256,
                      out_right=False, in_right=False, out_base=1, in_base=1)
    board.write(prog.labels['busy'], [75000])       # 5 ms, as the data sheet has it
    old = bytes(r.randrange(256) for _ in range(256))
    board.write(prog.labels['mem'], [v << 24 for v in old])
    bus_wires(board)
    board.start(0)
    with i2c_overlay(), Device('24c02', 0x50) as path:
        with open(path + '/eeprom', 'rb') as f:
            assert f.read() == old, 'the first read'
        new = bytes(r.randrange(256) for _ in range(256))
        with open(path + '/eeprom', 'wb', buffering=0) as f:
            assert f.write(new) == 256
        time.sleep(0.02)
        assert bytes(w >> 24 for w in board.read(prog.labels['mem'], 256)) == new, 'the memory of the chip'
        with open(path + '/eeprom', 'rb') as f:
            assert f.read() == new, 'the second read'
    return dict(driver='at24', bytes_read=512, bytes_written=256)


class Clock(Registers):
    """Seconds, minutes, hours, weekday, day, month, year in BCD. It runs."""
    def __init__(self):
        super().__init__()
        self.time, self.at = datetime.datetime(2024, 1, 1), time.monotonic()

    def begin(self):                        # a read takes the time once, as the part does
        t = self.time + datetime.timedelta(seconds=int(time.monotonic() - self.at))
        for k, n in enumerate((t.second, t.minute, t.hour, t.isoweekday(), t.day, t.month, t.year % 100)):
            self.values[k] = n // 10 << 4 | n % 10

    def put(self, value):
        at = self.pointer
        super().put(value)
        if at == 6:
            s, m, h, _, d, mo, y = ((v >> 4) * 10 + (v & 15) for v in (self.values[k] for k in range(7)))
            self.time, self.at = datetime.datetime(2000 + y, mo, d, h, m, s), time.monotonic()


def clock(board, r):
    before = set(glob.glob('/dev/rtc?'))
    with Target(board, 0x68, Clock()) as inside, i2c_overlay(), Device('ds1307', 0x68):
        path, = wait_for(lambda: set(glob.glob('/dev/rtc?')) - before)
        want = datetime.datetime(2027, r.randrange(1, 13), r.randrange(1, 29), r.randrange(24), r.randrange(60), r.randrange(60))
        with open(path, 'rb', buffering=0) as f:
            fcntl.ioctl(f, 0x4024700A, struct.pack('9i', want.second, want.minute, want.hour, want.day, want.month - 1,
                                                   want.year - 1900, 0, 0, 0))              # RTC_SET_TIME
            began = time.monotonic()
            arrives(lambda: inside.time, want, 'the time in the chip')
            time.sleep(3.2)
            s, m, h, d, mo, y = struct.unpack('9i', fcntl.ioctl(f, 0x80247009, bytes(36)))[:6]     # RTC_RD_TIME
        got = datetime.datetime(y + 1900, mo + 1, d, h, m, s)
        late = (got - want).total_seconds() - (time.monotonic() - began)
        assert abs(late) <= 1.1, 'Linux read %s' % got
    return dict(driver='rtc-ds1307', set=str(want), read=str(got))


class Thermometer(Registers):
    """The pointer picks a register of two bytes, and does not count up."""
    def point(self, pointer):
        self.pointer, self.half = pointer, 0

    def begin(self):
        self.half = 0

    def get(self):
        value = self.values.get(self.pointer, 0xFFFF)       # Linux asks for others, to tell parts apart
        if self.pointer != 1:
            value = value >> (0 if self.half & 1 else 8) & 0xFF
        self.half += 1
        return value

    def put(self, value):
        if self.pointer == 1:
            self.values[1] = value
        else:
            shift = 0 if self.half & 1 else 8
            self.values[self.pointer] = self.values.get(self.pointer, 0) & ~(0xFF << shift) | value << shift
            self.half += 1


def thermometer(board, r):
    degrees = r.randrange(-80, 200) / 2                     # one step of the part is half a degree
    with Target(board, 0x48, Thermometer({0: int(degrees * 256) & 0xFFFF, 1: 0, 2: 75 << 8, 3: 80 << 8})) as inside:
        with i2c_overlay(), Device('lm75', 0x48) as path:
            folder, = wait_for(lambda: glob.glob(path + '/hwmon/hwmon*'))
            time.sleep(0.3)
            got = int(read(folder + '/temp1_input')) / 1000
            assert got == degrees, 'Linux read %s, not %s' % (got, degrees)
            limit = r.randrange(40, 120)
            write(folder + '/temp1_max', str(limit * 1000))
            arrives(lambda: inside.values[3], limit << 8, 'the limit in the chip')
    return dict(driver='lm75', degrees=got, limit=limit)


class Expander(Registers):
    """0 inputs, 1 outputs, 2 polarity, 3 directions (1 is an input). An output reads back."""
    def get(self):
        v = self.values
        if self.pointer == 0:
            return (self.outside & v[3] | v[1] & ~v[3]) ^ v[2]
        return v.get(self.pointer, 0)

    def put(self, value):
        self.values[self.pointer] = value


def expander(board, r):
    registers = Expander({0: 0, 1: 0xFF, 2: 0, 3: 0xFF})
    registers.outside = r.randrange(256)
    with Target(board, 0x20, registers) as inside, i2c_overlay(), Device('tca6408', 0x20) as path:
        chip = os.path.basename(wait_for(lambda: glob.glob(path + '/gpiochip*'))[0])
        got = [int(v) for v in sh('gpioget', chip, *map(str, range(8))).split()]
        assert got == [inside.outside >> k & 1 for k in range(8)], 'inputs %s' % got
        level = r.randrange(16)
        sh('gpioset', chip, *('%d=%d' % (k, level >> k & 1) for k in range(4)))
        arrives(lambda: (inside.values[1] & 15, inside.values[3] & 15), (level, 0), 'the outputs')
    return dict(driver='pca953x', inputs=got, outputs=level)


# One wire ----------------------------------------------------------------------------------------
def crc8(data):
    crc = 0
    for byte in data:
        for k in range(8):
            crc = crc >> 1 ^ (0x8C if (crc ^ byte >> k) & 1 else 0)
    return crc


def onewire(board, r):
    prog = board.load(0, 'onewire_network/onewire_device.cham', MHZ / 4, outs=(SDA,), ins=(SDA,), open_drain=(SDA,),
                      out_right=True, in_right=False)
    rom = [0x42] + [r.randrange(256) for _ in range(6)]
    rom.append(crc8(rom))
    sixteenths = r.randrange(-40 * 16, 100 * 16)
    pad = [sixteenths & 0xFF, sixteenths >> 8 & 0xFF, 0, 0, 0x7F, 0xFF, 0x0C, 0x10]
    pad.append(crc8(pad))
    board.write(prog.labels['rom'], [int.from_bytes(bytes(rom[k:k + 4]), 'little') for k in (0, 4)])
    board.write(prog.labels['scratch'], [int.from_bytes(bytes(pad[k:k + 4]), 'little') for k in (0, 4)] + [0xFFFFFF00 | pad[8]])
    board.wires(gpio4=SDA)
    board.start(0)
    sh('modprobe', 'w1-gpio')
    sh('modprobe', 'w1_therm')
    name = '42-' + bytes(rom[6:0:-1]).hex()
    with Overlay('w1-gpio', 'gpiopin=%d' % B):
        folder = '/sys/bus/w1/devices/' + name
        wait_for(lambda: os.path.exists(folder + '/w1_slave'), 60)          # Linux searches every 10 s
        good, got = 0, None
        for _ in range(5):
            text = read(folder + '/w1_slave')
            if 'YES' in text:
                good, got = good + 1, int(text.split('t=')[1])
                assert abs(got - sixteenths * 62.5) <= 1, 'Linux read %d, not %.1f' % (got, sixteenths * 62.5)
        assert good >= 4, '%d of 5 reads with a good CRC' % good
    return dict(driver='w1_therm', rom=name, thousandths=got, good_reads='%d of 5' % good)


def humidity(board, r):
    board.load(0, 'am230x/am230x_sensor.cham', MHZ / 4, outs=(SDA,), ins=(SDA,), open_drain=(SDA,), out_right=False, in_right=False)
    damp, warm = r.randrange(200, 1000), r.randrange(-300, 600)
    board.wires(gpio4=SDA)
    board.start(0)
    board.put(0, [damp << 16 | (0x8000 if warm < 0 else 0) | abs(warm)])
    with Overlay('dht11', 'gpiopin=%d' % B):
        folder, = wait_for(lambda: [os.path.dirname(p) for p in glob.glob('/sys/bus/iio/devices/*/in_humidityrelative_input')])
        tries, good = 10, 0
        for _ in range(tries):
            time.sleep(2.1)                                 # the driver keeps a reading for 2 s
            try:
                got = int(read(folder + '/in_humidityrelative_input')), int(read(folder + '/in_temp_input'))
            except OSError as e:                            # the driver missed an edge: it says so
                if e.errno not in (errno.EIO, errno.ETIMEDOUT):
                    raise
                continue
            assert got == (damp * 100, warm * 100), 'Linux read %s, not %s' % (got, (damp * 100, warm * 100))
            good += 1
        assert good >= 5, '%d of %d readings' % (good, tries)
    return dict(driver='dht11', humidity=damp / 10, degrees=warm / 10, good_reads='%d of %d' % (good, tries))


# Infrared, demodulated ---------------------------------------------------------------------------
def infrared(board, r):
    done = {}
    with Overlay('gpio-ir', 'gpio_pin=%d' % B):
        rc = wait_for(lambda: [p for p in glob.glob('/sys/class/rc/rc*') if 'gpio' in read(p + '/uevent')])[0]
        event = '/dev/input/' + os.path.basename(wait_for(lambda: glob.glob(rc + '/input*/event*'))[0])
        size = struct.calcsize('llHHi')
        with open(event, 'rb', buffering=0) as f:
            for protocol, path, tick_us, right, words in ir_frames(r):
                board.clear()
                board.load(0, path, MHZ * tick_us / 4, outs=(SDA,), out_right=right, in_right=right)
                board.wires(gpio4=NOWIRE)
                write(rc + '/protocols', 'none')
                write(rc + '/protocols', protocol)
                board.start(0)
                time.sleep(0.05)
                board.wires(gpio4=SDA)
                time.sleep(0.2)
                while select.select([f], [], [], 0)[0]:
                    f.read(size)
                for word, want in words:
                    board.put(0, word)
                    end, got = time.time() + 2, None
                    while got is None and time.time() < end:
                        if select.select([f], [], [], 0.1)[0]:
                            _, _, kind, code, value = struct.unpack('llHHi', f.read(size))
                            if (kind, code) == (4, 4):      # EV_MSC, MSC_SCAN: what the decoder found
                                got = value & 0xFFFFFFFF
                    assert got == want, '%s: Linux decoded %s, not %x' % (protocol, got if got is None else '%x' % got, want)
                    time.sleep(0.3)
                done[protocol] = len(words)
    return dict(driver='gpio-ir-recv', keys=done)


def ir_frames(r):
    nec, rc5, sony, rc6 = [], [], [], []
    for k in range(4):
        address, command = r.randrange(256), r.randrange(128)
        nec.append(([address | (address ^ 0xFF) << 8 | command << 16], address << 8 | command))
        device, key = r.randrange(32), r.randrange(64)
        rc5.append(([1 << 12 | (k & 1) << 11 | device << 6 | key], device << 8 | key))
        sony.append(([11 << 20 | device << 7 | command], device << 16 | command))
        rc6.append(([1 << 31 | (k & 1) << 27 | 15 << 22, address << 24 | command << 16], address << 8 | command))
    return (('nec', 'ir_nec/nec_tx.cham', 562.5 / 16, True, nec), ('rc-5', 'ir_rc5/rc5_tx.cham', 889 / 16, False, rc5),
            ('sony', 'ir_sirc/ir_sirc_tx.cham', 600 / 16, True, sony), ('rc-6', 'ir_rc6/ir_rc6_tx.cham', 444.4 / 8, False, rc6))


# SPI: a flash memory -----------------------------------------------------------------------------
FLASH = """/dts-v1/; /plugin/;
/ { compatible = "brcm,bcm2712";
  fragment@0 { target-path = "/"; __overlay__ {
    chameleon_spi: chameleon-spi { compatible = "spi-gpio"; #address-cells = <1>; #size-cells = <0>;
      sck-gpios = <&gpio 14 0>; mosi-gpios = <&gpio 15 0>; miso-gpios = <&gpio 3 0>; cs-gpios = <&gpio 4 1>;
      num-chipselects = <1>;
      flash@0 { compatible = "winbond,w25q80", "jedec,spi-nor"; reg = <0>; spi-max-frequency = <100000>; };
    }; }; }; };
"""


def flash(board, r):
    sck, mosi, miso, cs = uio(0), uio(1), uio(2), uio(3)
    prog = board.load(0, 'spiflash/spiflash.cham', 1, outs=(None, None, miso), ins=(sck, mosi, miso, cs), room=256,
                      in_base=1, in_right=False, out_base=2, out_right=False)
    inside = bytes(r.randrange(256) for _ in range(256))
    board.write(prog.labels['mem'], list(inside))
    with open('/tmp/chameleon-flash.dts', 'w') as f:
        f.write(FLASH)
    sh('dtc', '-q', '-@', '-I', 'dts', '-O', 'dtb', '-o', '/tmp/chameleon-flash.dtbo', '/tmp/chameleon-flash.dts')
    sh('modprobe', 'spi-nor')
    sh('modprobe', 'mtdblock')
    filters(board, (0, 1, 3))
    board.wires(gpio14=sck, gpio15=mosi, gpio3=miso, gpio4=cs)
    board.start(0)
    try:
        with Overlay('/tmp/chameleon-flash.dtbo'):
            wait_for(lambda: os.path.exists('/dev/mtd0'))
            size = int(read('/sys/class/mtd/mtd0/size'))
            with open('/dev/mtd0', 'rb', buffering=0) as f:
                assert f.read(256) == inside, 'the first page'
    finally:
        sh('pinctrl', 'set', '14', 'a4', 'pn')
        sh('pinctrl', 'set', '15', 'a4', 'pu')
    return dict(driver='spi-nor', size=size, bytes_read=256)


# The serial port ---------------------------------------------------------------------------------
def serial(board, r):
    """programs/uart_break without a breakpoint: every byte goes into the memory of the chip and
    out again. Linux sends and receives at the same time."""
    prog = board.load(1, 'uart_break/uart_break.cham', 1, outs=(uo(0), uo(1)), ins=(ui(0),))
    rates = {}
    for baud in (9600, 115200, 230400, 460800):
        board.ask('ctrl 1')
        board.ask('ctrl 0')
        serial_line(board, prog, baud)
        data = bytes(r.randrange(256) for _ in range(min(baud // 10, 8192)))
        fd = open_port(baud)
        try:
            got, sent = b'', 0
            end = time.time() + len(data) * 10 / baud + 3
            while len(got) < len(data) and time.time() < end:
                can_read, can_write, _ = select.select([fd], [fd] if sent < len(data) else [], [], 0.2)
                if can_write:
                    sent += os.write(fd, data[sent:sent + 256])
                if can_read:
                    got += os.read(fd, 4096)
            assert got == data, '%d baud: %d of %d bytes, the first difference at %s' % (
                baud, len(got), len(data), next((k for k, (x, y) in enumerate(zip(got, data)) if x != y), None))
        finally:
            os.close(fd)
        rates[baud] = len(data)
    return dict(driver='pl011', bytes=rates)


def serial_line(board, prog, baud):
    """Engine 1 takes the bytes of GPIO 14 in, engine 2 sends them to GPIO 15."""
    board.write(prog.base, prog.words)
    board.write(host.xbar_out_addr(0), [host.route(host.src_engine(2, 0))])
    board.write(host.xbar_out_addr(1), [host.route(host.src_engine(2, 1))])
    for engine, pin, words in zip((1, 2), (0, 1), serialbreak.configs(prog, baud)):
        board.write(host.xbar_in_addr(engine), [host.input_selects([host.in_pin_ui(pin)])])
        board.write(host.engine_addr(engine, host.CFG0), words)
    board.write(host.X_FILTER_UI, list(host.filter_words({0: 8, 1: 8})))
    board.wires(gpio14=ui(0), gpio15=uo(0))
    board.start(1, 2)


def open_port(baud):
    fd = os.open('/dev/ttyAMA0', os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    tty.setraw(fd)
    mode = termios.tcgetattr(fd)
    mode[2] = mode[2] & ~termios.CRTSCTS | termios.CLOCAL | termios.CREAD
    mode[4] = mode[5] = getattr(termios, 'B%d' % baud)
    termios.tcsetattr(fd, termios.TCSANOW, mode)
    time.sleep(0.05)
    termios.tcflush(fd, termios.TCIOFLUSH)
    return fd


TESTS = dict(serial=serial, eeprom=eeprom, clock=clock, thermometer=thermometer, expander=expander, onewire=onewire,
             humidity=humidity, infrared=infrared, flash=flash)
NOWIRE = acorn.NOWHERE


def main(names):
    board, failed = Acorn(), 0
    seed = os.environ.get('SEED', '20270118')
    for name in names or TESTS:
        began, row = time.time(), dict(test=name)
        try:
            board.clear()
            row.update(TESTS[name](board, random.Random(seed + name)))
            row['result'] = 'pass'
        except Exception as e:                              # a test that fails does not stop the others
            row.update(result='FAIL', error='%s: %s' % (type(e).__name__, e))
            failed += 1
        row['seconds'] = round(time.time() - began, 1)
        print(json.dumps(row), flush=True)
        if board.p.poll() is not None:
            board = Acorn()
    board.clear()
    board.close()
    return failed


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
