"""Run every test for this system: python tests/run_tests.py

Each test is a plain script that builds its own files in a temporary folder, deletes only those, and
keeps the app's settings and history in a throwaway folder (see _common.py). On Linux the tests that
open windows need a display; on a server, run them with xvfb-run."""
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WINDOWS = ["test_v2", "test_fixes", "test_phase1", "test_accuracy", "test_safety2", "test_downloads",
           "test_modern", "test_caution", "test_inuse", "test_expand"]
LINUX = ["test_linux"]
BOTH = ["test_cfa", "test_folder_icons", "test_hardlinks", "test_locked_places", "test_nav", "test_page_rows", "test_review", "test_review3", "test_review4", "test_select_all", "test_self_update", "test_summary_head", "test_system_items", "test_unseen_space", "test_updates"]


def main() -> int:
    names = (WINDOWS if sys.platform.startswith("win") else LINUX) + BOTH
    failed = []
    for name in names:
        start = time.monotonic()
        result = subprocess.run([sys.executable, os.path.join(HERE, name + ".py")], capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        seconds = time.monotonic() - start
        if result.returncode == 0:
            print(f"ok    {name}  ({seconds:.1f}s)")
        else:
            failed.append(name)
            print(f"FAIL  {name}  ({seconds:.1f}s)")
            print("\n".join("      " + line for line in (result.stdout + result.stderr).strip().splitlines()[-15:]))
    shutil.rmtree(os.path.join(HERE, ".work"), ignore_errors=True)
    print(f"\n{len(names) - len(failed)} of {len(names)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
