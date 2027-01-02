"""What the kit asks the Raspberry Pi 5, and what it changes there.

`look` changes nothing. `take` gives GPIO 14 and 15 to the I2C controller i2c3 of the RP1. Each change goes
into a journal before it is made, and `back` undoes what the journal says, last change first. So the next
`back` works also after a run that was killed.

CHAMELEON_TREE is empty on a board. The test in simulation puts a folder there, with files that look
like the ones of Linux. Everything else is the same code."""

import glob
import json
import os
import re
import shutil
import signal
import subprocess
import time

TREE = os.environ.get('CHAMELEON_TREE', '')
SDA, SCL = 14, 15                               # of i2c3, with pins_14_15 (pinctrl-rp1.c)
USUAL = 6, 7                                    # where the device tree puts i2c3, if nobody asks for other pins
# The overlay `i2c3-pi5,pins_14_15` of the Pi is not for us: the UART holds these pins, and its driver cannot be
# unbound (results/p47-first). This one only turns i2c3 on. Then `pinctrl` connects it to the two pins.
OVERLAY, LABEL = 'chameleon-i2c3', '/proc/device-tree/__symbols__/i2c3'
SOURCE = '''/dts-v1/; /plugin/;
/ { compatible = "brcm,bcm2712"; fragment@0 { target = <&i2c3>; __overlay__ { status = "okay"; clock-frequency = <100000>; }; }; };
'''
CONTROLLER, UART = '1f0007c000.i2c', '1f00030000.serial'        # i2c3 and uart0 on the RP1 (rp1.dtsi)
DRIVER = 'i2c_designware'
JOURNAL = TREE + '/run/chameleon-controller.json'
BUILD = os.environ.get('CHAMELEON_BUILD', '/tmp/chameleon-controller')
TOOLS = 'dtoverlay', 'pinctrl', 'dtc', 'modprobe', 'gcc', 'gdb-multiarch', 'who', 'ps', 'dmesg'
# Programs that use the card, its JTAG pins or the two wires
USERS = re.compile(r'\b(chamhost|openFPGALoader|openocd|xc3sprog|vivado|hw_server|minicom|picocom|'
                   r'(replay|drivers|sealed|who|debug|learn|flash|play|controller/run)\.py)\b')


class Stop(Exception):
    """The kit cannot go on. The text says why."""


def sh(*command, check=True):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL)
    if check and done.returncode:
        raise Stop('%s: %s' % (' '.join(command), done.stdout.strip()[-300:] or 'failed'))
    return done.stdout


def read(path):
    try:
        with open(TREE + path, errors='replace') as f:
            return f.read().strip('\0\n ')
    except OSError:
        return ''


def wait_for(find, seconds):
    end = time.monotonic() + seconds
    while not find() and time.monotonic() < end:
        time.sleep(0.05)
    return find()


def driver_of(path):
    """The platform device above `path` and the folder of its driver. Since Linux 6.6 a serial port has
    devices of its own between the two, with drivers that are no platform drivers."""
    at = os.path.realpath(TREE + path)
    while len(at) > len(TREE) + 1:
        driver = os.path.realpath(at + '/driver')
        if re.search(r'/sys/bus/(platform|amba)/drivers/', driver):
            return os.path.basename(at), driver[len(os.path.realpath(TREE)) if TREE else 0:]
        at = os.path.dirname(at)
    return None, None


def buses():
    """The I2C adapters: number, platform device, driver."""
    found = {}
    for path in glob.glob(TREE + '/sys/bus/i2c/devices/i2c-*'):
        n = int(path.rsplit('-', 1)[1])
        found[n] = driver_of('/sys/bus/i2c/devices/i2c-%d' % n)
    return found


def overlays():
    return [line.split()[1] for line in sh('dtoverlay', '-l').splitlines() if line[:1].isdigit()]


def pins(which=(SDA, SCL)):
    """What `pinctrl` says: {GPIO: (function, level, text)}."""
    found = {}
    for line in sh('pinctrl', 'get', '%d,%d' % which).splitlines():
        if m := re.match(r'\s*(\d+):\s*(\S+)[^|]*\|\s*(\S+)\s*//\s*(.*)', line):
            found[int(m[1])] = m[2], m[3], m[4].split('=')[-1].strip()
    return found


def holders(path):
    """The processes that have a file open."""
    found = set()
    for link in glob.glob('/proc/[0-9]*/fd/*'):
        try:
            if os.readlink(link) == TREE + path:
                found.add(int(link.split('/')[2]))
        except OSError:
            pass
    return sorted(found)


def name(pid):
    try:
        with open('/proc/%d/comm' % pid) as f:
            return f.read().strip()
    except OSError:
        return '?'


def timeouts():
    """How often the driver has said that a transfer took too long."""
    return len(re.findall(DRIVER + r'.*(?:controller timed out|lost arbitration)', sh('dmesg', check=False)))


# Look ------------------------------------------------------------------------------------------------
def uart():
    """The UART of GPIO 14 and 15: its tty, whether a login waits there, whether the kernel writes there."""
    for path in glob.glob(TREE + '/sys/class/tty/ttyAMA*'):
        tty = os.path.basename(path)
        device, driver = driver_of('/sys/class/tty/' + tty)
        if device == UART:
            unit = 'serial-getty@%s.service' % tty
            return dict(tty=tty, driver=driver, unit=unit, getty=sh('systemctl', 'is-active', unit, check=False).strip() == 'active',
                        console=tty in read('/sys/class/tty/console/active').split())


def look():
    """Facts about the Pi, and the reasons not to start. Names of other people stay out of the facts."""
    facts, no = {}, []
    facts['model'], facts['kernel'] = read('/proc/device-tree/model'), ' '.join(os.uname()[2:5:2])
    if 'Raspberry Pi 5' not in facts['model'] and 'Compute Module 5' not in facts['model']:
        no.append('this is not a Raspberry Pi 5: %s' % (facts['model'] or 'no /proc/device-tree/model'))
    missing = [t for t in TOOLS if not shutil.which(t)]
    if missing:
        return facts, no + ['missing programs: %s' % ', '.join(missing)]

    # Who else is here?
    rows = [line.split() for line in sh('who').splitlines()]
    places = {re.sub(r'[():].*', '', row[-1].strip('()')) for row in rows if row[-1].startswith('(') and 'tmux' not in row[-1]} - {''}
    facts['sessions'], facts['places'] = len(rows), len(places)
    if len(places) > 1 and os.environ.get('OTHERS') != 'ok':
        no.append('people are logged in from %d places (see `who`). If all of them are you, start again with OTHERS=ok' % len(places))
    mine = set()
    pid = os.getpid()
    while pid > 1:
        mine.add(pid)
        with open('/proc/%d/stat' % pid) as f:
            pid = int(f.read().rsplit(')', 1)[1].split()[1])
    busy = [line.split(None, 1) for line in sh('ps', '-eo', 'pid,args').splitlines()[1:]]
    busy = ['%s %s' % (p, a[:60]) for p, a in (b for b in busy if len(b) == 2) if int(p) not in mine and USERS.search(a)]
    if busy:
        no.append('a program uses the card or its wires: %s' % '; '.join(busy))

    # The overlay and the controller
    if not os.path.exists(TREE + LABEL):
        no.append('the device tree of this Pi has no i2c3')
    facts['overlays'] = overlays()
    taken = [n for n, (device, _) in buses().items() if device == CONTROLLER]
    if taken:
        no.append('the controller i2c3 is in use already, as /dev/i2c-%d' % taken[0])
    facts['pins'] = {str(k): v for k, v in pins().items()}
    for pin, (function, _, text) in sorted(pins().items()):
        if function not in ('ip', 'no', 'a4'):      # an input, nothing, or uart0
            no.append('GPIO %d is used for something else: %s' % (pin, text))
    for pin, (function, _, text) in sorted(pins(USUAL).items()):
        if function not in ('ip', 'no'):            # i2c3 gets them for a moment
            no.append('GPIO %d is used for something else: %s' % (pin, text))

    # The UART on the same pins
    port = facts['uart'] = uart()
    if port:
        others = [p for p in holders('/dev/' + port['tty']) if not re.match('agetty|login|systemd', name(p))]
        if others:
            no.append('/dev/%s on GPIO 14 and 15 is open in %s' % (port['tty'], ', '.join('%s (%d)' % (name(p), p) for p in others)))
    facts['names'] = 'stack' if os.access(TREE + '/proc/self/stack', os.R_OK) else 'wchan' if os.path.exists(TREE + '/proc/self/wchan') else None
    if not facts['names']:
        no.append('this kernel does not say where a process waits (no /proc/PID/stack and no wchan)')
    if os.path.exists(JOURNAL):
        no.append('an earlier run did not clean up. Run: bash run.sh clean')
    return facts, no


# Take the pins, and give them back ---------------------------------------------------------------------
def note(what, *words):
    """One more change, written down before it is made."""
    rows = journal() + [[what, *words]]
    with open(JOURNAL + '.new', 'w') as f:
        json.dump(rows, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(JOURNAL + '.new', JOURNAL)


def journal():
    try:
        with open(JOURNAL) as f:
            return json.load(f)
    except OSError:
        return []


def take():
    """Returns the number of the new bus."""
    port = uart()
    if port:
        if port['getty']:
            note('getty', port['unit'])
            sh('systemctl', 'stop', port['unit'])
    said = len(sh('dmesg', check=False).splitlines())
    sh('modprobe', 'i2c-dev')
    note('overlay', OVERLAY)
    os.makedirs(BUILD, exist_ok=True)
    with open('%s/%s.dts' % (BUILD, OVERLAY), 'w') as f:
        f.write(SOURCE)
    sh('dtc', '-q', '-@', '-I', 'dts', '-O', 'dtb', '-o', '%s/%s.dtbo' % (BUILD, OVERLAY), '%s/%s.dts' % (BUILD, OVERLAY))
    sh('dtoverlay', '-d', BUILD, OVERLAY)
    new = wait_for(lambda: {n: d for n, d in buses().items() if d[0] == CONTROLLER}, 8)
    if not new:
        raise Stop('the overlay is loaded, but there is no new bus. The kernel says: %s' % (
            ' | '.join(sh('dmesg', check=False).splitlines()[said:][-5:]) or 'nothing'))
    (number, (_, driver)), = new.items()
    if os.path.basename(driver) != DRIVER:
        raise Stop('the driver of the new bus is %s, not %s' % (os.path.basename(driver), DRIVER))
    # The UART stays as it is, but its signals no longer reach the pins
    note('mux', 'a4' if port else 'no')
    sh('pinctrl', 'set', '%d,%d' % USUAL, 'no')
    sh('pinctrl', 'set', '%d,%d' % (SDA, SCL), 'a3', 'pu')
    now = pins()
    if [now[p][2] for p in (SDA, SCL)] != ['SDA3', 'SCL3']:
        raise Stop('the bus is there, but the pins are not: %s' % now)
    if not wait_for(lambda: os.path.exists(TREE + '/dev/i2c-%d' % number), 5):
        raise Stop('there is no /dev/i2c-%d' % number)
    return number


def ours(pid):
    """A program that this kit built, or its i2c.py."""
    with open('/proc/%d/cmdline' % pid) as f:
        return os.path.realpath('/proc/%d/exe' % pid).startswith(os.path.realpath(BUILD) + '/') or '/controller/i2c.py' in f.read()


def leave(device):
    """End the programs of this kit that still use the bus. The wires are free already, so a transfer that
    waited for the clock has ended or ends at its timeout. Returns those that stay."""
    end = time.monotonic() + 20
    while time.monotonic() < end:
        for p in holders(device):
            try:
                if ours(p):
                    os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        if not holders(device):
            break
        time.sleep(0.2)
    return holders(device)


def back():
    """Undo what the journal says. The wires have to be free before. Returns what could not be undone."""
    bad = []
    for what, *words in reversed(journal()):
        try:
            if what == 'overlay' and words[0] in overlays():
                stuck = [p for n, (device, _) in buses().items() if device == CONTROLLER for p in leave('/dev/i2c-%d' % n)]
                if stuck:
                    # Taking the bus away under a transfer would hang too
                    bad.append('the overlay stays, because these processes do not end: %s' % stuck)
                    break
                sh('dtoverlay', '-r', words[0])
                time.sleep(0.2)
            elif what == 'mux':                 # TXD has no pull-up and RXD has one, as the Pi starts
                sh('pinctrl', 'set', str(SDA), words[0], 'pn')
                sh('pinctrl', 'set', str(SCL), words[0], 'pu')
            elif what == 'getty':
                sh('systemctl', 'start', words[0])
        except (Stop, OSError) as e:
            bad.append('%s: %s' % (what, e))
    if not bad and os.path.exists(JOURNAL):
        os.remove(JOURNAL)
    return bad


# Who is inside a transfer? -----------------------------------------------------------------------------
def inside(pid):
    """This process waits in the driver of the controller. The others wait for the lock of the bus, or sleep."""
    return 'i2c_dw_' in (read('/proc/%d/stack' % pid) or read('/proc/%d/wchan' % pid))


def owner(device):
    """The process inside the transfer that the chip holds. With `i2c-gpio` it ran, because that driver
    looks at the clock line again and again. Here the hardware does that, and the process sleeps."""
    for _ in range(200):
        rows = [[pid for pid in holders(device) if inside(pid)] for _ in range(3)]
        if len(rows[0]) == 1 and rows[1] == rows[2] == rows[0]:
            return rows[0][0]
        time.sleep(0.002)
