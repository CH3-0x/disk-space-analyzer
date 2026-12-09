"""A file held open by another process is reported with that program's name, and the delete asks first."""
import os, sys, time, shutil, tempfile, subprocess
from _common import da, ROOT

tmp = tempfile.mkdtemp(prefix="dsa_inuse_")
held = os.path.join(tmp, "folder", "open.bin")
free = os.path.join(tmp, "other", "free.bin")
for p in (held, free):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(b"x" * 4096)

# another process keeps the file open, like a player or a browser would
holder = subprocess.Popen([sys.executable, "-c",
                           f"f = open(r'{held}', 'rb'); import time; print('ready', flush=True); time.sleep(60)"],
                          stdout=subprocess.PIPE, text=True)
assert holder.stdout.readline().strip() == "ready"
try:
    t0 = time.perf_counter()
    apps = da.programs_using([held])
    print("found:", apps, f"in {(time.perf_counter() - t0) * 1000:.0f} ms")
    assert apps, "the open file was not detected"
    assert da.programs_using([free]) == [], "a free file was reported as in use"
    # a folder: its files are found inside it
    assert held in da.files_to_check([(os.path.dirname(held), 4096, True)])
    assert da.programs_blocking([(os.path.dirname(held), 4096, True)]) == apps
    assert da.programs_blocking([(free, 4096, False)]) == []
    # a running program's own file opens fine, yet still cannot be deleted: it is named too
    running = da.programs_blocking([(sys.executable, 1, False)])
    print("running exe:", running); assert running

    # the app asks before deleting, and "No" deletes nothing
    asked = []
    class Auto:
        answer = False
        def __getattr__(self, name):
            def dialog(title, msg="", **kw):
                asked.append((title, msg)); return Auto.answer if title == da.t("dlg_inuse_title") else True
            return dialog
    da.dialogs = Auto()
    app = da.DiskAnalyzerApp(); app.withdraw()
    app._delete_checked(True, only=(os.path.dirname(held), 4096, True)); app.update()
    titles = [a[0] for a in asked]
    assert da.t("dlg_inuse_title") in titles and app.busy is None and os.path.exists(held), titles
    assert any(apps[0] in m for _, m in asked)
    # a file nobody uses: no in-use question
    asked.clear()
    app._delete_checked(True, only=(free, 4096, False))
    end = time.time() + 10
    while app.busy and time.time() < end: app.update(); time.sleep(0.02)
    assert da.t("dlg_inuse_title") not in [a[0] for a in asked] and not os.path.exists(free)
    app.destroy()
finally:
    holder.kill(); holder.wait()

# speed on a big real folder (read only: nothing is deleted)
big = os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "Edge", "User Data")
if os.path.isdir(big):
    t0 = time.perf_counter(); found = da.programs_blocking([(big, 0, True)])
    print(f"Edge profile checked in {(time.perf_counter() - t0) * 1000:.0f} ms -> {found}")
shutil.rmtree(tmp, ignore_errors=True)
print("IN-USE OK")
