"""The other end of the cable: the USB Ethernet adapter of the Raspberry Pi, in a network namespace of
its own, so nothing of these tests reaches another network. Needs root.

A Raspberry Pi here boots over its own network port, so that port must not be touched. `Adapter` refuses
any interface that has an address or a route, that is not on USB, or whose driver is one of the ports
that a Raspberry Pi has on its board."""

import json
import os
import subprocess
import time

SPACE = 'chameleon'
MAC, IP = '02:00:00:00:00:01', '192.168.0.1'
ON_BOARD = ('smsc95xx', 'lan78xx', 'bcmgenet', 'macb')


def sh(*args, check=True, **more):
    return subprocess.run(args, check=check, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **more).stdout


def refuse(name):
    """Why this interface is not ours, or None."""
    device = os.path.realpath('/sys/class/net/%s/device' % name)
    if '/usb' not in device:
        return 'it is not on USB'
    driver = os.path.basename(os.path.realpath(device + '/driver'))
    if driver in ON_BOARD:
        return 'its driver is %s, a port on the Raspberry Pi itself' % driver
    addresses = [a['local'] for i in json.loads(sh('ip', '-j', 'addr', 'show', 'dev', name) or '[]')
                 for a in i.get('addr_info', []) if a.get('scope') == 'global']
    if addresses:
        return 'it has the address ' + addresses[0]
    if any(r.get('dev') == name for r in json.loads(sh('ip', '-j', 'route') or '[]')):
        return 'a route uses it'
    return None


class Adapter:
    def __init__(self, name, check=True):
        why = refuse(name) if check else None
        if why:
            raise SystemExit('not touching %s: %s' % (name, why))
        self.name, self.dumper = name, None
        self.was_up = 'UP' in sh('ip', '-brief', 'link', 'show', 'dev', name).split()[1:2]
        if SPACE in sh('ip', 'netns', 'list'):
            raise SystemExit('the namespace %s exists: a run is going on, or `ip netns del %s`' % (SPACE, SPACE))
        sh('ip', 'netns', 'add', SPACE)
        try:
            sh('ip', 'link', 'set', name, 'down')
            sh('ip', 'link', 'set', name, 'netns', SPACE)
            for family in ('all', 'default'):
                self.run('sysctl', '-qw', 'net.ipv6.conf.%s.disable_ipv6=1' % family, check=False)
            # `ping` of root listens on a raw socket and counts an answer with a wrong ICMP checksum as
            # received. With this it takes a ping socket, and the kernel checks the sum first.
            self.run('sysctl', '-qw', 'net.ipv4.ping_group_range=0 2147483647')
            self.run('ip', 'addr', 'add', IP + '/24', 'dev', name)
            self.run('ip', 'link', 'set', name, 'up')
        except BaseException:
            self.close()
            raise

    def run(self, *args, check=True, **more):
        return sh('ip', 'netns', 'exec', SPACE, *args, check=check, **more)

    def link(self):
        """(cable up, speed in Mbit/s) as Linux says."""
        up = 'LOWER_UP' in self.run('ip', 'link', 'show', 'dev', self.name)
        # `ip netns exec` shows the /sys of the namespace. The Pis have no ethtool.
        speed = self.run('cat', '/sys/class/net/%s/speed' % self.name, check=False).strip()
        return up, speed + 'Mb/s' if speed.isdigit() else '?'

    def wait(self, up=True, seconds=10):
        end = time.time() + seconds
        while self.link()[0] != up:
            if time.time() > end:
                return False
            time.sleep(0.05)
        return True

    def capture(self, path):
        self.dumper = subprocess.Popen(['ip', 'netns', 'exec', SPACE, 'tcpdump', '-i', self.name, '-U', '-s', '0', '-w', path],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.dumper.stderr.readline()       # "listening on"

    def ping(self, address, count, size, pattern='', wait=1):
        """(sent, received, what ping says). -A: the next request goes out when the answer is there."""
        text = self.run('ping', '-n', '-q', '-A', '-c', str(count), '-s', str(size), '-M', 'do', '-W', str(wait),
                        *(['-p', pattern] if pattern else []), address, check=False)
        line = next((x for x in text.splitlines() if 'packets transmitted' in x), '0 packets transmitted, 0 received')
        words = line.replace(',', '').split()
        extra = [x for x in words if x.startswith(('+', 'errors', 'corrupted', 'duplicates'))]
        return int(words[0]), int(words[3]), text if extra or 'wrong data' in text else line

    def close(self):
        if self.dumper:
            time.sleep(0.5)
            self.dumper.terminate()
            self.dumper.wait()
            self.dumper = None
        # A network device of the hardware goes back to the first namespace when this one ends, a moment later.
        sh('ip', 'netns', 'del', SPACE, check=False)
        end = time.time() + 5
        while not os.path.exists('/sys/class/net/' + self.name) and time.time() < end:
            time.sleep(0.05)
        if not self.was_up:
            sh('ip', 'link', 'set', self.name, 'down', check=False)
