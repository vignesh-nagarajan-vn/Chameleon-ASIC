"""A small Linux guest in QEMU: Ubuntu's kernel and its modules, busybox, and
a shell script that runs as init. Needs apt-get, qemu-system-x86_64, busybox
(static), zstd and cpio (scripts/setup_cloud.sh installs them)."""

import os
import re
import shutil
import subprocess
import tempfile

CACHE = os.path.join(os.path.expanduser('~'), '.cache', 'chameleon', 'judges')


def kernel():
    """(vmlinuz, module folder) of Ubuntu's current generic kernel, unpacked
    into the cache, not installed."""
    depends = subprocess.run(['apt-cache', 'depends', 'linux-image-generic'], check=True,
                             capture_output=True, text=True, env={**os.environ, 'LC_ALL': 'C'})
    version = re.search(r'linux-image-(\d\S*-generic)', depends.stdout)[1]
    root = os.path.join(CACHE, 'kernel')
    image = f'{root}/boot/vmlinuz-{version}'
    os.makedirs(CACHE, exist_ok=True)
    if not os.path.exists(image):
        for package in ('image', 'modules', 'modules-extra'):
            name = f'linux-{package}-{version}'
            subprocess.run(['apt-get', 'download', name], cwd=CACHE, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deb = next(f for f in os.listdir(CACHE) if f.startswith(name + '_'))
            subprocess.run(['dpkg-deb', '-x', deb, 'kernel'], cwd=CACHE, check=True)
    for lib in ('lib', 'usr/lib'):
        if os.path.isdir(f'{root}/{lib}/modules/{version}'):
            return image, f'{root}/{lib}/modules/{version}'
    raise RuntimeError('no modules for ' + version)


def run(script, files, modules, tools=(), timeout=240):
    """Boot, load `modules` in order, run `script` (busybox sh) and power off.
    `files` maps guest paths to text, `tools` are host programs that the guest
    gets with their libraries. Returns the text of the console after 'BEGIN'."""
    image, folder = kernel()
    with tempfile.TemporaryDirectory() as work:
        root = work + '/root'
        for d in ('bin', 'mod', 'proc', 'sys', 'dev', 'in', 'tmp'):
            os.makedirs(f'{root}/{d}')
        shutil.copy(shutil.which('busybox'), root + '/bin/busybox')
        for tool in tools:
            tool = shutil.which(tool)
            shutil.copy(tool, root + '/bin/')
            text = subprocess.run(['ldd', tool], capture_output=True, text=True).stdout
            for lib in re.findall(r'(/\S+) \(0x', text):
                os.makedirs(root + os.path.dirname(lib), exist_ok=True)
                shutil.copy(lib, root + lib)
        load = ''
        for m in modules:
            path = next(os.path.join(d, f) for d, _, names in os.walk(folder)
                        for f in names if f.split('.ko')[0] == m)
            subprocess.run(['zstd', '-dqf', path, '-o', f'{root}/mod/{m}.ko'], check=True)
            load += f'insmod /mod/{m}.ko || echo "no module {m}"\n'
        for name, text in files.items():
            with open(root + name, 'w') as f:
                f.write(text)
        with open(root + '/init', 'w') as f:
            f.write('#!/bin/busybox sh\n/bin/busybox --install -s /bin\nexport PATH=/bin\n'
                    'mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev\n'
                    f'{load}uname -r\necho BEGIN\n{script}\necho END\npoweroff -f\n')
        os.chmod(root + '/init', 0o755)
        subprocess.run('find . | cpio -o -H newc --quiet | gzip -1 > ../initramfs.gz',
                       shell=True, cwd=root, check=True)
        done = subprocess.run(
            ['qemu-system-x86_64', '-m', '512', '-nographic', '-no-reboot', '-net', 'none',
             '-kernel', image, '-initrd', work + '/initramfs.gz',
             '-append', 'console=ttyS0 quiet panic=-1'],
            capture_output=True, text=True, errors='replace', timeout=timeout,
            stdin=subprocess.DEVNULL)
    text = done.stdout.replace('\r', '')
    if '\nEND' not in text:
        raise RuntimeError('the guest did not finish:\n' + text[-3000:] + done.stderr[-500:])
    head, body = text.split('BEGIN\n', 1)
    return re.findall(r'^(\d+\.\d+\.\S+)$', head, re.M)[-1], body.split('\nEND')[0]
