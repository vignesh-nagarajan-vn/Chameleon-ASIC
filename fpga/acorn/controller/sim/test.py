"""The kit without a board. run.py runs as it does on the Pi, with the chip and top.v in Verilator
behind the same host program. Stand-ins are only what belongs to the Pi: the controller (sim.cpp),
/dev/i2c-3 (i2cdev.c), the files of /sys and /proc/PID/stack, and programs such as `pinctrl` (fake.py).

    python3 test.py [NAME...]       without a name all cases. One line for each

It builds the model first, if it is not there. Each case puts one thing wrong, and the kit has to say which."""

import concurrent.futures
import itertools
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
BUILT = os.environ.get('CONTROLLER_SIM', os.path.expanduser('~/.cache/chameleon/acorn-controller'))
RP1 = '/sys/devices/platform/axi/1000120000.pcie/'
SHORT = dict(HOLDS='0.1,1.6', SHORT='0.5', HOLDS_SHORT='0.02,1', HOLDS_LONG='2.2', SEEDS='9001', FREE='9001', HOW='2', SLOW='6')
PORTS = itertools.count(9731)


class Pi:
    """A folder with what the kit reads of Linux. A thread does what the kernel does when the kit writes
    `bind` or `unbind`."""

    def __init__(self, **env):
        self.tree = tempfile.mkdtemp(prefix='controller-')
        self.out = self.tree + '/out'
        for n in 'dtoverlay', 'pinctrl', 'systemctl', 'modprobe', 'dmesg', 'who', 'ps', 'sudo', 'bash':
            self.make('/bin/', None)
            os.symlink(os.path.join(HERE, 'fake.py'), self.tree + '/bin/' + n)
        self.make('/proc/device-tree/model', 'Raspberry Pi 5 Model B Rev 1.0\0')
        self.make('/proc/self/stack', '')
        self.make('/boot/firmware/overlays/i2c3-pi5.dtbo', 'pins_6_7 pins_14_15 pins_22_23')
        self.make('/sys/class/tty/console/active', 'tty1 ttyAMA0\n')
        self.make('/sys/bus/i2c/devices/', None)
        self.make('/sys/devices/platform/hdmi/i2c-13/', None)       # a bus of somebody else
        os.symlink(self.tree + '/sys/devices/platform/hdmi/i2c-13', self.tree + '/sys/bus/i2c/devices/i2c-13')
        self.make('/sys/bus/platform/drivers/i2c_designware/', None)
        for n in 'bind', 'unbind':
            self.make('/sys/bus/platform/drivers/pl011-axi/' + n, '')
        self.make('/who', 'pi       pts/0        2027-01-02 10:00 (192.0.2.1)\npi       pts/1        2027-01-02 10:00 (tmux(811).%0)\n')
        self.make('/ps', '    PID COMMAND\n      1 /sbin/init\n    700 sshd: pi@pts/0\n')
        self.make('/getty', 'active')
        self.make('/dev/ttyAMA0', '')
        self.make('/run/', None)
        self.uart(True)
        self.env = dict(os.environ, CHAMELEON_TREE=self.tree, CHAMELEON_BUILD=self.tree + '/build', CHAMHOST=BUILT + '/sim',
                        LD_PRELOAD=BUILT + '/i2cdev.so', PATH=self.tree + '/bin:' + os.environ['PATH'], PORT=str(next(PORTS)), **dict(SHORT, **env))
        self.on = True
        threading.Thread(target=self.kernel, daemon=True).start()

    def make(self, path, text):
        os.makedirs(os.path.dirname(self.tree + path), exist_ok=True)
        if text is not None:
            with open(self.tree + path, 'w') as f:
                f.write(text)

    def uart(self, on):
        device, link = self.tree + RP1 + '1f00030000.serial', self.tree + '/sys/class/tty/ttyAMA0'
        if on:
            port = device + '/1f00030000.serial:0/1f00030000.serial:0.0'
            os.makedirs(port + '/tty/ttyAMA0')
            self.make('/sys/bus/serial-base/drivers/port/', None)
            os.symlink(self.tree + '/sys/bus/serial-base/drivers/port', port + '/driver')
            os.symlink(self.tree + '/sys/bus/platform/drivers/pl011-axi', device + '/driver')
            os.symlink(port + '/tty/ttyAMA0', link)
        else:
            os.remove(link)
            shutil.rmtree(device)

    def kernel(self):
        while self.on:
            for n in 'bind', 'unbind':
                path = self.tree + '/sys/bus/platform/drivers/pl011-axi/' + n
                with open(path) as f:
                    if f.read() == '1f00030000.serial':
                        self.make('/sys/bus/platform/drivers/pl011-axi/' + n, '')
                        self.uart(n == 'bind')
            time.sleep(0.01)

    def run(self, what='all', *words, **more):
        """Returns the exit code, the text and result.json. `what` is an argument of run.py, or run.sh itself."""
        log = open(self.tree + '/log-' + what, 'w')
        command = [sys.executable, KIT + '/run.py', what, *(words or ([self.out] if what != 'clean' else []))]
        if what == 'run.sh':                    # the command of RUN.md. It writes to ~/controller
            command, self.out = ['/bin/bash', KIT + '/run.sh'], self.tree + '/home/controller'
        p = subprocess.Popen(command, env=dict(self.env, HOME=self.tree + '/home'), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            if more.get('kill'):
                end = time.time() + 120
                while more['kill'] not in open(log.name).read() and p.poll() is None and time.time() < end:
                    time.sleep(0.1)
                time.sleep(more.get('later', 1))
                os.kill(p.pid, signal.SIGKILL)          # only run.py. What it started stays, as on a Pi
            code = p.wait(400)
        finally:
            if p.poll() is None:
                p.kill()
        try:
            with open(self.out + '/result.json') as f:
                result = json.load(f)
        except OSError:
            result = None
        return code, open(log.name).read(), result

    def clean(self):
        """Is the Pi as it was? Returns what is not."""
        wrong = []
        if not os.path.lexists(self.tree + '/sys/class/tty/ttyAMA0'):
            wrong.append('the UART is away')
        if open(self.tree + '/getty').read() != 'active':
            wrong.append('nobody waits for a login')
        if os.path.exists(self.tree + '/loaded') and 'i2c3' in open(self.tree + '/loaded').read():
            wrong.append('the overlay is loaded')
        for path in '/run/chameleon-controller.json', '/build', '/dev/i2c-3':
            if os.path.exists(self.tree + path):
                wrong.append(path + ' is there')
        for p in subprocess.run(['pgrep', '-f', self.tree], stdout=subprocess.PIPE, text=True).stdout.split():
            wrong.append('process %s runs' % p)
        return wrong

    def end(self):
        self.on = False
        time.sleep(0.05)
        if 'KEEP_TREE' not in os.environ:
            shutil.rmtree(self.tree, ignore_errors=True)


def good():
    """Everything works, a login waits on the UART, and the lines need 0.4 us to rise. By run.sh."""
    pi = Pi(LOADED='1')
    yield pi
    code, text, r = pi.run('run.sh')
    s = r['steps']
    assert code == 0 and r['stopped_at'] is None and r['simulation'] is True, r['why']
    assert open(pi.tree + '/systemctl').read().split('\n')[:2] == ['stop serial-getty@ttyAMA0.service', 'start serial-getty@ttyAMA0.service']
    for ns in s['rise']['ns'].values():
        assert abs(ns['middle'] - 400) <= 67, ns
    holds = {(h['timeout'], h['kind'], h['hold']): h['result'] for h in s['measure']['rows']}
    for kind in 'write', 'read':
        assert holds['as the driver sets it', kind, 0.1] == 'waited' and holds['as the driver sets it', kind, 1.6] == 'gave up', holds
        assert holds[0.5, kind, 0.02] == 'waited' and holds[0.5, kind, 1] == 'gave up' and holds[10, kind, 2.2] == 'waited', holds
    assert all(h['next'] == 'right' for h in s['measure']['rows'] if 'next' in h)
    assert all(h['levels'] == 'SCL 0, SDA 1' for h in s['measure']['rows'])
    assert s['exam']['bytes'] == s['exam']['pid'] == s['exam']['line'] == 2, s['exam']
    assert s['free']['bytes'] == 2 and s['free']['line'] == 0, s['free']
    assert s['thermostat']['result'] == 'pass'
    return 'holds as expected, %(line)d of %(bytes)d lines, ' % s['exam'] + 'control %(line)d of %(bytes)d' % s['free'] + ', thermostat pass'


def says(where, what, text, pi, r, code):
    assert code == 1 and r['stopped_at'] == where and what in r['why'], (code, r['stopped_at'], r['why'])
    assert 'STOP at step "%s"' % where in text and r['finished']
    return 'stops at "%s": %s' % (where, r['why'][:150])


def no_overlay():
    """The overlay is not on the Pi."""
    pi = Pi()
    yield pi
    os.remove(pi.tree + '/boot/firmware/overlays/i2c3-pi5.dtbo')
    code, text, r = pi.run()
    return says('look', 'the overlay i2c3-pi5 is not on this Pi', text, pi, r, code)


def no_option():
    """An old overlay, without the option for GPIO 14 and 15."""
    pi = Pi()
    yield pi
    pi.make('/boot/firmware/overlays/i2c3-pi5.dtbo', 'pins_6_7')
    code, text, r = pi.run()
    return says('look', 'has no option pins_14_15', text, pi, r, code)


def uart_in_use():
    """A program of somebody has the serial port open."""
    pi = Pi()
    yield pi
    with open(pi.tree + '/dev/ttyAMA0') as f:
        p = subprocess.Popen(['sleep', '100'], stdin=f)
    try:
        code, text, r = pi.run()
    finally:
        p.kill()
        p.wait()
    return says('look', '/dev/ttyAMA0 on GPIO 14 and 15 is open in sleep', text, pi, r, code)


def somebody_else():
    """Another person is logged in, and a program uses the JTAG pins."""
    pi = Pi()
    yield pi
    pi.make('/who', open(pi.tree + '/who').read() + 'pi       pts/3        2027-01-02 10:00 (198.51.100.7)\n')
    pi.make('/ps', open(pi.tree + '/ps').read() + '   4711 openFPGALoader -b acornCle215 x.bit\n')
    code, text, r = pi.run('look')
    assert '198.51' not in json.dumps(r)
    return says('look', 'logged in from 2 places', text, pi, r, code) and says('look', 'openFPGALoader', text, pi, r, code)


def no_card():
    """run.sh finds no FPGA. That is so on this computer."""
    pi = Pi()
    yield pi
    code, text, r = pi.run('run.sh')
    return says('load', 'the FPGA was not loaded', text, pi, r, code)


def no_pins():
    """The overlay loads, but Linux does not get the pins. That happened on a board once."""
    pi = Pi(NOPINS='1')
    yield pi
    code, text, r = pi.run()
    return says('bus', 'already requested', text, pi, r, code)


def gives_up():
    """The controller gives up after 100 ms, whatever I2C_TIMEOUT says."""
    pi = Pi(GIVE_UP='100', HOLDS='0.02,0.5', HOLDS_SHORT='0.02', HOLDS_LONG='0.5')
    yield pi
    code, text, r = pi.run()
    assert r['steps']['measure']['plain'] == 'right' and 'exam' not in r['steps']
    for h in r['steps']['measure']['rows']:
        assert h['hold'] < 0.1 or h['result'] == 'gave up' and h['after_stop'] < 0.4, h      # the model is slow, so a short hold may be too long too
    return says('measure', 'the controller gives up after', text, pi, r, code)


def ignores():
    """The controller does not look at the clock line."""
    pi = Pi(IGNORE='1', HOLDS='0.5', HOLDS_SHORT='0.5', HOLDS_LONG='0.5')
    yield pi
    code, text, r = pi.run()
    m = r['steps']['measure']
    assert m['direct'] == 'right' and m['plain'] != 'right' and 'exam' not in r['steps'], m
    return says('measure', 'does not wait for a held clock', text, pi, r, code)


QUICK = dict(HOLDS='0.02', HOLDS_SHORT='0.02', HOLDS_LONG='2.2', SEEDS='9001', FREE='')


def dies():
    """Each program of the exam dies in its first transfer. This kernel has no /proc/PID/stack, only wchan."""
    pi = Pi(DIE='program:1', NOSTACK='1', **QUICK)
    yield pi
    os.remove(pi.tree + '/proc/self/stack')
    pi.make('/proc/self/wchan', '0')
    code, text, r = pi.run()
    exam = r['steps']['exam']
    assert exam['bytes'] == 2 and exam['line'] == 0 and exam['misses'] == {'the program died (signal 9)': 2}, exam
    assert r['stopped_at'] in (None, 'thermostat'), r['why']
    return 'misses: %s' % exam['misses']


def killed():
    """kill -9 for run.py while the chip holds the wire. Then `clean`."""
    pi = Pi(**dict(QUICK, HOLDS_LONG='30'))
    yield pi
    code, text, r = pi.run(kill='"timeout": 0.5, "kind": "read"', later=8)
    assert code == -signal.SIGKILL and pi.clean() and not r['finished'], (code, pi.clean())
    code, text, _ = pi.run('clean')
    assert code == 0 and 'Everything is given back' in text, text
    return 'clean gives everything back'


CASES = good, no_overlay, no_option, uart_in_use, somebody_else, no_card, no_pins, gives_up, ignores, dies, killed


def judge(case):
    began, steps, pi = time.time(), case(), None
    try:
        pi = next(steps)
        said = ''
        try:
            next(steps)
        except StopIteration as e:
            said = e.value
        left = pi.clean()
        assert not left, 'not given back: %s' % left
        word = 'pass'
        pi.end()
    except Exception as e:
        word, said = 'FAIL', '%s %s %s' % (type(e).__name__, e, pi.tree)
        pi.on = False                           # its folder stays
    print('%-4s %-13s %5.0f s  %s' % (word, case.__name__, time.time() - began, said), flush=True)
    return word == 'pass'


def main(names):
    if not os.path.exists(BUILT + '/sim') or not os.path.exists(BUILT + '/i2cdev.so'):
        subprocess.run(['bash', HERE + '/build.sh', BUILT], check=True)
    began = time.time()
    with concurrent.futures.ThreadPoolExecutor(int(os.environ.get('JOBS', 2))) as pool:
        good = list(pool.map(judge, [c for c in CASES if not names or c.__name__ in names]))
    print('%d of %d cases as expected, in %.0f s. This was a simulation' % (sum(good), len(good), time.time() - began))
    return not all(good)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
