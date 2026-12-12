"""Windows Security's controlled folder access (ransomware protection) blocks unknown apps from changing files in
Documents, Pictures and the other protected folders, and shows a notice each time. With it on:
- no cache, developer leftover or crash report inside those folders is suggested;
- deleting something there first says Windows will block it, and skips it unless the user says to try;
- a delete that Windows blocked is reported as such, not as "in use".
The protection is simulated, so this runs on Windows and Linux."""
import os, shutil, tempfile, time
from _common import da, as_app_data

tmp = tempfile.mkdtemp(prefix="dsa_cfa_")


def mk(rel, size=2 * da.MB, age_days=3):
    path = os.path.join(tmp, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * size)
    when = time.time() - age_days * da.DAY
    os.utime(path, (when, when))
    return path


guarded_cache = mk("Documents/Game/DawnCache/data_0")
guarded_dump = mk("Documents/Game/crashes/crash.dmp", 4096)
video = mk("Documents/holiday.mp4")
as_app_data(os.path.join(tmp, "app"))
open_cache = mk("app/Cache/data_0")
other = mk("work/notes.bin")

da.CFA_PATHS = [da._norm(os.path.join(tmp, "Documents"))]
da._cfa_enabled = lambda: True
assert da.cfa_blocks(video) and not da.cfa_blocks(other)
assert da._describe_error(PermissionError(), video) == da.t("err_cfa")
assert da._describe_error(PermissionError(), other) == da.t("err_in_use")


class Dialogs:
    answer, asked = False, []

    def askyesno(self, title, *a, **kw):
        if title == da.t("dlg_cfa_title"):
            self.asked.append(title)
            return self.answer
        return True

    def __getattr__(self, name):
        return lambda *a, **kw: True


dialogs = da.dialogs = Dialogs()
app = da.DiskAnalyzerApp(); app.withdraw()


def pump(cond, seconds=60):
    end = time.time() + seconds
    while not cond() and time.time() < end:
        app.update(); time.sleep(0.02)


app.path_var.set(tmp); app._start_scan(); pump(lambda: app.busy is None)
cache_rows = [da._norm(r.path) for r in app.insights["cache"]["rows"]]
assert cache_rows == [da._norm(os.path.dirname(open_cache))], cache_rows
assert all(da._norm(r.path) != da._norm(guarded_dump) for r in app.insights["dumps"]["rows"])
print("nothing Windows would block is suggested")


def delete(paths):
    for path in paths:
        app.checked[path] = [da._on_disk_size(path, os.stat(path)), False]
    app._after_check_change(); app.update()
    app.perm_btn.invoke()
    pump(lambda: app.busy is None)


delete([video, other])
assert dialogs.asked and os.path.exists(video) and not os.path.exists(other)
print("deleting there: the user is told first, and the item is skipped")

dialogs.answer, dialogs.asked = True, []
delete([video])
assert dialogs.asked and not os.path.exists(video)
print("the user can still choose to try (an app they allowed in Windows Security is not blocked)")

app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("CFA OK")
