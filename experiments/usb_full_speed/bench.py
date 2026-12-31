"""The chip in Verilator, and a USB full-speed line whose edges can be anywhere in time."""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'demos/usb')]
from chameleon import asm, host  # noqa: E402
from usbsim import link  # noqa: E402

BUILD = Path(os.environ.get('USB_FS_BUILD', Path.home() / '.cache/chameleon/usb_fs'))
CLOCK_NS = 1e3 / 60
BIT_NS = 1e3 / 12
J, K, SE0, SE1 = 2, 1, 0, 3                 # D+ * 2 + D-. Full speed: J is D+ high


def build():
    exe = BUILD / 'Vchip'
    parts = [ROOT / 'src/chameleon.v', ROOT / 'demos/jtag-gdb/rtl/sram_macro.v', HERE / 'harness.cpp']
    if exe.exists() and all(p.stat().st_mtime < exe.stat().st_mtime for p in parts):
        return exe
    BUILD.mkdir(parents=True, exist_ok=True)
    subprocess.run(['verilator', '--cc', '--exe', '--build', '-j', '4', '-O3', '--x-assign', 'fast', '--x-initial', 'fast',
                    '-Wno-fatal', '-Wno-lint', '-Wno-style', '-Wno-TIMESCALEMOD', '-Wno-MULTIDRIVEN', '--prefix', 'Vchip',
                    '--top-module', 'tt_um_vignesh_nagarajan_vn_chameleon', '-Mdir', str(BUILD), '-CFLAGS', '-O3',
                    *map(str, parts)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return exe


def place(source):
    """`.at N` before a line: the next word goes to address N of the program. The gap is filled with halt."""
    out, at, seen = [], 0, {}
    for number, line in enumerate(source.splitlines(), 1):
        code = line.split(';')[0].strip()
        if code.startswith('.at'):
            to = int(code.split()[1], 0)
            assert to >= at, f'line {number}: address {at:#x} is past {to:#x}'
            out += ['    halt'] * (to - at)
            at = to
            continue
        out.append(line)
        if code.startswith('.program'):
            at = 0
        elif code and not code.endswith(':') and not (code.startswith('.') and not code.startswith('.word')):
            at += 1
    return '\n'.join(out)


def assemble(name, base=0):
    return asm.assemble(place((HERE / name).read_text()), base)


class Chip:
    def __init__(self):
        self.sim = subprocess.Popen([build()], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.clock = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.sim.stdin.close()
        self.sim.wait()
        self.sim.stdout.close()

    def ask(self, line):
        print(line, file=self.sim.stdin, flush=True)
        answer = self.sim.stdout.readline()
        if not answer:
            raise RuntimeError('the simulation stopped')
        clock, _, data = answer.strip().partition(' ')
        self.clock = int(clock)
        return data

    def idle(self, clocks):
        self.ask(f'i {clocks}')

    def write(self, addr, words):
        self.ask('s ' + bytes(host.write_frame(addr, words)).hex())

    def read(self, addr, count=1):
        return host.parse_read(bytes.fromhex(self.ask('s ' + bytes(host.read_frame(addr, count)).hex())), count)

    def play(self, line):
        self.ask('t ' + ''.join(map(str, line)))


def symbols(packet, bits=None):
    """The levels of one packet, J or K, without the end. Stuffing and NRZI come from the judge of the low-speed demo,
    which shares no code with the chip."""
    level, out = J, []
    for b in link.stuff(link.to_bits(packet) if bits is None else bits):
        level = level if b else J + K - level
        out.append(level)
    return out


class Wire:
    """Where the edges of one sender are. All times in ns.

    rate: parts per million. edge: each edge moves by up to this much. pull: J to K edges come later by this much and
    K to J earlier. skew: D- moves up to this much against D+. se0: length of the end of packet."""

    def __init__(self, rng, rate=0, edge=0, pull=0, skew=0, se0=(160, 175), worst=True):
        self.rng, self.rate, self.edge, self.pull, self.skew, self.se0, self.worst = rng, rate, edge, pull, skew, se0, worst

    def move(self, most):
        return self.rng.choice((-most, most)) if self.worst else self.rng.uniform(-most, most)

    def clocks(self, levels, after=0, se0=True):
        """One digit for each clock, from random time inside a clock on. `after`: J at the end, in bits."""
        bit, start = BIT_NS * (1 - self.rate / 1e6), self.rng.uniform(0, CLOCK_NS) + 2 * CLOCK_NS
        dp, dm, was = [(0, 1)], [(0, 0)], J
        for n, level in enumerate(levels):
            if level != was:
                at = start + n * bit + self.move(self.edge) + (self.pull if level == K else -self.pull)
                dp.append((at, level >> 1))
                dm.append((at + self.rng.uniform(-self.skew, self.skew), level & 1))
                was = level
        end = start + len(levels) * bit
        if se0:
            at = end + self.move(self.edge)
            (dp if was == J else dm).append((at, 0))
            end = at + self.rng.uniform(*self.se0)
            dp.append((end, 1))
        total = int((end + after * bit) / CLOCK_NS) + 1
        out, i, k = [], 0, 0
        for n in range(total):
            now = n * CLOCK_NS
            while i + 1 < len(dp) and dp[i + 1][0] <= now:
                i += 1
            while k + 1 < len(dm) and dm[k + 1][0] <= now:
                k += 1
            out.append(dp[i][1] * 2 + dm[k][1])
        return out


def crc_before(pid, target=0xFFFF, poly=0x8005):
    """The CRC16 register that becomes `target` once the 8 bits of this PID have been fed, first bit first."""
    reg = target
    for i in reversed(range(8)):
        bit, low = pid >> i & 1, reg & 1        # the polynomial ends in 1, so bit 0 after the step is the feedback
        reg = (reg ^ (poly if low else 0)) >> 1 | (low ^ bit) << 15
    return reg
