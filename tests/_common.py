"""Shared test setup: import the app from this repository, keep its settings, scan history and last scan
in a throwaway folder instead of the real one, and build test files where a user's own files would be."""
import atexit
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import disk_analyzer as da  # noqa: E402

# the system temp folder has rules of its own (no duplicates there, it is emptied as a cache), so test files
# are made in tests/.work instead, like files in a user's own folders
SYSTEM_TEMP = tempfile.gettempdir()
WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".work")
os.makedirs(WORK, exist_ok=True)
tempfile.tempdir = WORK

# the tests may live in a folder Windows Security's controlled folder access guards (Desktop, Documents): the
# machine's own setting must not change what they see, so test_cfa simulates it instead
da._cfa_enabled = lambda: False

SANDBOX = tempfile.mkdtemp(prefix="appdata_")
da.app_data_dir = lambda: SANDBOX
atexit.register(shutil.rmtree, SANDBOX, True)


def as_app_data(folder: str) -> None:
    """Treat a test folder like AppData (Windows) or ~/.cache (Linux): a "Cache" folder there is a cache."""
    da.APP_DATA_PATHS.append(da._norm(folder))


# Tests make a file "old" with os.utime, which only moves its modified date. Emptying a cache also looks at
# when a file arrived (created on Windows, changed on Linux), which can't be moved back, so a file a test
# aged is treated as having arrived at that date too. real_utime ages a file WITHOUT this, like a file
# just extracted from an old archive.
real_utime = os.utime
_aged: dict[str, float] = {}


def _utime(path, times=None, *args, **kwargs):
    real_utime(path, times, *args, **kwargs)
    if isinstance(path, str) and times:
        _aged[os.path.normcase(os.path.abspath(path))] = times[1]


os.utime = _utime
_real_arrived = da._arrived
da._arrived = lambda path, st: _aged.get(os.path.normcase(os.path.abspath(path)), _real_arrived(path, st))
