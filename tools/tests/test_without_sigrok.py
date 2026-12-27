"""Every test file can be loaded where sigrok and cocotb are missing, as in the workflow
`proofs`: it skips, or it imports them inside the tests that need them."""
import subprocess
import sys
from pathlib import Path

BLOCK = """
import sys
for name in ('sigrokdecode', 'cocotb'):
    sys.modules[name] = None
import pytest
sys.exit(pytest.main(['--collect-only', '-q', '-p', 'no:cacheprovider', sys.argv[1]]))
"""


def test_test_files_load():
    out = subprocess.run([sys.executable, '-c', BLOCK, str(Path(__file__).parent)], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout[-3000:] + out.stderr[-1000:]
