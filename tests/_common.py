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

SANDBOX = tempfile.mkdtemp(prefix="appdata_")
da.app_data_dir = lambda: SANDBOX
atexit.register(shutil.rmtree, SANDBOX, True)


def as_app_data(folder: str) -> None:
    """Treat a test folder like AppData (Windows) or ~/.cache (Linux): a "Cache" folder there is a cache."""
    da.APP_DATA_PATHS.append(da._norm(folder))
