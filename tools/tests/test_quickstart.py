"""scripts/quickstart.py runs with the standard library only (-I -S hides
site-packages) and its checks pass."""

import os
import subprocess
import sys

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      '..', '..', 'scripts', 'quickstart.py')


def test_quickstart_passes_without_site_packages():
    r = subprocess.run([sys.executable, '-I', '-S', SCRIPT], text=True,
                       capture_output=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count('   ok ') == 3 and 'FAIL' not in r.stdout
