"""The one file here that others wrote: Zephyr's LED driver (Apache-2.0), before its fix.
It goes into BUILD_FOLDER/src/lights/before, and is checked by its SHA-256."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'author/exam'))
from first import fetch  # noqa: E402

FILE = ('lights before 97c72de6b890d9f88661464493c837513512d422 '
        'b103588fd6651328e017c406f977c2b38afcaa8ce98ac921afc60cd1cf8646a5 drivers/led/lp50xx.c')
fetch.get((FILE, pathlib.Path(sys.argv[1]), {'lights': fetch.REPOSITORY['zephyr']}))
