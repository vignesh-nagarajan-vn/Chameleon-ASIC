#!/usr/bin/env python3
"""The infrared remote decoders of the Linux kernel as the judge of ir_nec,
ir_rc5, ir_rc6 and ir_sirc, at the real rate.

    python3 test/judges/ir_kernel.py

1. The chip sends (Verilator, real rate). Its pin is recorded.
2. A Linux guest in QEMU gets the recorded pulses through `ir-ctl --send` and
   the kernel's rc-loopback driver. The kernel's decoder names protocol and
   scancode, which `ir-keytable -t` prints.
3. In the same guest `ir-ctl --scancode` makes pulses for random scancodes.
   The chip receives them, and the host words must hold the scancode.

Controls: in step 2 a frame with a wrong mark or a missing edge and a program
with one wrong word, in step 3 a frame with a flipped bit. SEED picks other
messages.
"""

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'realrate')]
from board import Board, build, out, rng, ui  # noqa: E402
import guest  # noqa: E402

LEAD = 10e3          # us of idle line before the first frame the chip receives
COUNT = 5           # random messages for each protocol and direction


# Per protocol: the program, one tick in us, load options, messages as
# (host words, kernel protocol, scancode), and the reverse for received words.
# The scancode layout is the one of the kernel's documentation, rc-protos.

def nec(r):
    result = []
    for k in range(COUNT):
        address, high, command = r.randrange(256), r.randrange(256), r.randrange(256)
        if k % 2 and high != address ^ 0xFF:                    # extended address
            result.append(([address | high << 8 | command << 16], 'necx',
                           address << 16 | high << 8 | command))
        else:
            result.append(([address | (address ^ 0xFF) << 8 | command << 16], 'nec',
                           address << 8 | command))
    return result


def nec_back(words, proto):
    word, = words
    if word >> 24:
        return None
    a, b, c = word & 255, word >> 8 & 255, word >> 16 & 255
    return a << 16 | b << 8 | c if proto == 'necx' else a << 8 | c if a ^ b == 255 else None


def rc5(r):
    result = []
    for k in range(COUNT):
        address, command = r.randrange(32), r.randrange(128)    # 7 bits: extended
        word = command & 63 | address << 6 | (k & 1) << 11 | (~command >> 6 & 1) << 12
        result.append(([word], 'rc5', address << 8 | command))
    return result


def rc5_back(words, proto):
    word, = words
    if word >> 15 & 1:
        return None
    return (word >> 6 & 31) << 8 | word & 63 | (~word >> 12 & 1) << 6


def rc6(r):
    result = []
    for k in range(COUNT):
        if k % 2:                                               # mode 6A, 32 bits
            code = r.randrange(1 << 32)
            while code >> 16 == 0x800F:                         # Media Center remotes
                code = r.randrange(1 << 32)
            result.append(([0x80000000 | 6 << 28 | 31 << 22, code], 'rc6_6a_32', code))
        else:
            code = r.randrange(1 << 16)
            result.append(([0x80000000 | (k >> 1 & 1) << 27 | 15 << 22, code << 16],
                           'rc6_0', code))
    return result


def rc6_back(words, proto):
    code, info = words
    bits, mode = (32, 6) if proto == 'rc6_6a_32' else (16, 0)
    return code if (info >> 8 & 63, info >> 1 & 7, info >> 15) == (bits, mode, 0) else None


def sirc(r):
    result = []
    for k in range(COUNT):
        bits = (12, 15, 20)[k % 3]
        function, device, sub = r.randrange(128), r.randrange(32), r.randrange(256)
        if bits == 15:
            device = r.randrange(256)
        word = function | device << 7 | (sub << 12 if bits == 20 else 0)
        code = device << 16 | (sub << 8 if bits == 20 else 0) | function
        result.append(([word | bits - 1 << 20], f'sony{bits}', code))
    return result


def sirc_back(words, proto):
    word, = words
    if word >> 31 or word >> 24 & 31 != int(proto[4:]):
        return None
    device = word >> 7 & (255 if proto == 'sony15' else 31)
    sub = word >> 12 if proto == 'sony20' else 0
    return device << 16 | (sub & 255) << 8 | word & 127


LEFT = dict(out_right=False, in_right=False)
PROTOCOLS = {
    # name: messages, reverse, folder/tx, folder/rx, tick, options, RX words of
    # a frame, frame period in us
    'nec': (nec, nec_back, 'ir_nec/nec', 562.5 / 16, {}, 1, 108e3),
    'rc5': (rc5, rc5_back, 'ir_rc5/rc5', 889 / 16, LEFT, 1, 113.8e3),
    'rc6': (rc6, rc6_back, 'ir_rc6/ir_rc6', 444.4 / 8, LEFT, 2, 106.7e3),
    'sirc': (sirc, sirc_back, 'ir_sirc/ir_sirc', 600 / 16, {}, 1, 45e3),
}


# One wrong word for the transmitter of each protocol, a count one too small:
# word number, new value.
WRONG = {
    'nec': {4: 0x3002000F},         # out null, 16 -> 15: the inverted command
    'rc5': {6: 0x30020012},         # out null, 19 -> 18: 14 bits after the start
    'rc6': {13: 0x28030002},        # set y, 3 -> 2: a mode bit less
    'sirc': {8: 0x30020013},        # out null, 20 -> 19: the number of bits
}


def frames(pulses, period):
    """The marks and spaces of each frame, without the idle time around it."""
    result = [[]]
    for level, width in pulses[1:]:                 # the first is idle
        if level and width > period * 0.12 and width > 9500:
            result.append([])
        else:
            result[-1].append(round(width))
    return [f for f in result if f]


def send(name, change=None, messages=None):
    make, _, path, tick, options, _, period = PROTOCOLS[name]
    messages = messages or make(rng('ir ' + name))
    with Board() as b:
        b.load(0, path + '_tx.cham', tick, outs=[out(0)], change=change, **options)
        b.start(0)
        b.put(0, [w for words, _, _ in messages for w in words], poll_us=500)
        while b.levels(0)[0]:
            b.wait_us(1000)
        b.wait_us(period * 1.1)             # the last frame
        got = frames(b.pulses(out(0)), period)
    return messages, got


def receive(name, trains):
    """The chip's RX words for each train of pulses [us]."""
    _, _, path, tick, options, count, period = PROTOCOLS[name]
    result = []
    with Board() as b:
        b.drive(ui(0), 1)
        b.load(1, path + '_rx.cham', tick, ins=[ui(0)], **options)
        b.start(1)
        b.wait_us(LEAD)
        for train in trains:
            train = train[:len(train) - 1 + len(train) % 2]     # ends with a mark
            b.play(ui(0), [(k & 1, w) for k, w in enumerate(train)] + [(1, 1)])
            b.wait_us(sum(train))
            result.append(b.get(1, count, 20e3, poll_us=500))
            b.wait_us(5000)
    return result


def first(name):
    return PROTOCOLS[name][0](rng('ir ' + name))[:1]


def damage(name, train):
    """The same frame with a fault that the protocol does not allow."""
    train = list(train)
    if name == 'nec' or name == 'sirc':
        train[10] += round(4 * PROTOCOLS[name][3] * 16)         # a mark 4 T longer
    else:                                                       # two edges are gone
        train[4:7] = [sum(train[4:7])]
    return train


def flip(name, train):
    """The same frame with one bit of its data inverted, still well formed."""
    train = list(train)
    if name == 'nec':
        train[5] = 2250 - train[5]                              # space: T or 3 T
    elif name == 'sirc':
        train[4] = 1800 - train[4]                              # mark: T or 2 T
    else:
        return None
    return train


SCRIPT = r'''
L=/dev/lirc0
echo "+nec +rc-5 +rc-6 +sony" > /sys/class/rc/rc0/protocols
sed 's/^/protocols /' /sys/class/rc/rc0/protocols
ir-keytable -s rc0 -t &
T=$!
sleep 1
for f in $(cat /in/list); do
  echo "SEND $f"; ir-ctl -d $L -s /in/$f || echo "ir-ctl failed"; sleep 0.5; echo
done
kill $T; sleep 0.2
while read s; do
  echo "MAKE $s"
  ir-ctl -d $L -r -1 > /tmp/r & sleep 0.5
  ir-ctl -d $L -S $s || echo "ir-ctl failed"; sleep 0.6
  kill $! 2>/dev/null; cat /tmp/r; echo
done < /in/codes
'''


def main():
    build()
    names = list(PROTOCOLS)
    files, order, expected, codes = {}, [], {}, []
    with ThreadPoolExecutor(8) as pool:
        good = {n: pool.submit(send, n) for n in names}
        bad = {n: pool.submit(send, n, WRONG[n], first(n)) for n in names}
        good = {n: f.result() for n, f in good.items()}
        bad = {n: f.result() for n, f in bad.items()}

    def add(name, train, expect):
        files['/in/' + name] = ''.join(f'{"space" if k & 1 else "pulse"} {w}\n'
                                       for k, w in enumerate(train))
        order.append(name)
        expected[name] = expect
    for n in names:
        messages, trains = good[n]
        assert len(trains) == len(messages), (n, len(trains), 'frames')
        for k, ((_, proto, code), train) in enumerate(zip(messages, trains)):
            add(f'{n}_{k}', train, (proto, code))
        add(f'{n}_damaged', damage(n, trains[0]), None)
        add(f'{n}_wrongword', (bad[n][1] or [[600]])[0], None)
        codes += [(n, proto, code) for _, proto, code in PROTOCOLS[n][0](rng('ir back ' + n))]
    files['/in/list'] = '\n'.join(order) + '\n'
    files['/in/codes'] = '\n'.join(f'{p}:0x{c:x}' for _, p, c in codes) + '\n'
    release, text = guest.run(SCRIPT, files, [
        'rc-core', 'ir-nec-decoder', 'ir-rc5-decoder', 'ir-rc6-decoder', 'ir-sony-decoder',
        'rc-loopback'], ['ir-ctl', 'ir-keytable'])
    if '-v' in sys.argv:
        print(text)
    version = subprocess.run(['ir-ctl', '--version'], capture_output=True, text=True).stdout
    print(f'judge: the decoders of Linux {release}, and {version.strip()}')
    failed = 0

    def line(ok, *words):
        nonlocal failed
        failed += not ok
        print('ok  ' if ok else 'FAIL', *words)
    for block in text.split('SEND ')[1:]:
        name, rest = block.split('MAKE ')[0].split('\n', 1)
        seen = {(p, int(c, 16)) for p, c in re.findall(
            r'lirc protocol\((\w+)\): scancode = (0x[0-9a-f]+)', rest)}
        want = expected.pop(name)
        if want:
            line(seen == {want}, f'chip sends  {name:14} {want[0]:10} {want[1]:#x}: kernel reads',
                 *(f'{p} {c:#x}' for p, c in seen))
        else:                       # it must not read the message that was meant
            meant = good[name.split('_')[0]][0][0][1:]
            line(meant not in seen, f'control     {name:14} not {meant[0]} {meant[1]:#x}: kernel '
                 'reads', *(f'{p} {c:#x}' for p, c in seen) if seen else ['nothing'])
    assert not expected, 'the guest skipped ' + ' '.join(expected)
    made = []
    for block in text.split('MAKE ')[1:]:
        made.append([abs(int(v)) for v in re.findall(r'[+-]\d+', block.split('\n', 1)[1])
                     if int(v) > 0 or abs(int(v)) < 20000])
    assert len(made) == len(codes)

    def back(n):
        mine = [(p, c, t) for (m, p, c), t in zip(codes, made) if m == n]
        extra = flip(n, mine[0][2]) or damage(n, mine[0][2])
        return mine, receive(n, [t for _, _, t in mine] + [extra])
    with ThreadPoolExecutor(4) as pool:
        for n, (mine, words) in zip(names, pool.map(back, names)):
            read = PROTOCOLS[n][1]
            count = PROTOCOLS[n][5]
            values = [read(w, p) if len(w) == count else None
                      for w, (p, _, _) in zip(words, mine + mine[:1])]
            for (proto, code, _), value in zip(mine, values):
                line(value == code, f'ir-ctl sends {proto:10} {code:#x}: chip reads',
                     'nothing' if value is None else f'{value:#x}')
            line(values[-1] != mine[0][1], f'control      {mine[0][0]} {mine[0][1]:#x} with a '
                 'fault: chip reads', 'no frame' if values[-1] is None else f'{values[-1]:#x}')
    print('FAIL' if failed else 'PASS', f'{failed} wrong')
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
