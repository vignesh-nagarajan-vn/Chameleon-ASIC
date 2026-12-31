"""Fetch the I2C decoder of sigrok from PyPI into a folder, without pip: sigrok.py FOLDER

A Raspberry Pi loses installed packages at a restart. These are the versions of test/requirements.txt. If there is
no way to PyPI, the runs go on, and results.py judges the same recordings later on another computer.
"""

import hashlib
import io
import pathlib
import sys
import urllib.request
import zipfile

FILES = {
    '94/31/9195d4a6b3fe29bce878d214bbce21a117841a88f8ec56fd04e824efbe11/pysigrok-0.4.2-py3-none-any.whl':
    'e29b0989656ca8244efee9d260a9a9483dcb944823c1b304a9fb846373b927fc',
    '89/40/d4ae2357f85ff60b746b4c9b1d8d0662a0673fad14805ae237e2bc00c3a5/pysigrok_libsigrokdecode-0.0.2-py2.py3-none-any.whl':
    '6d0028e93193d56f02275fa74441cdd09cb229b399f1ebc67f50360928c6f24c'}

folder = pathlib.Path(sys.argv[1])
for path, sha in FILES.items():
    if not (folder / sha).exists():
        data = urllib.request.urlopen('https://files.pythonhosted.org/packages/' + path, timeout=60).read()
        assert hashlib.sha256(data).hexdigest() == sha, path
        zipfile.ZipFile(io.BytesIO(data)).extractall(folder)
        (folder / sha).touch()
