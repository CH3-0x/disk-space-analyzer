"""Tests for the 9 audit fixes. Uses a private APPDATA and permanent deletes of its own temp files only."""
import os, sys, time, tempfile, subprocess, shutil
work = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".work"); os.makedirs(work, exist_ok=True)
sandbox = tempfile.mkdtemp(prefix="dsa_fix_", dir=work)
os.environ["APPDATA"] = os.path.join(sandbox, "appdata")  # keep the real %APPDATA% clean
from _common import da, ROOT, as_app_data, SYSTEM_TEMP
as_app_data(sandbox)  # its "Cache" folders are app caches
da.RECENT_KEEP = 0  # these files were just made; the 1-day rule has its own test

win = os.environ.get("SystemRoot", r"C:\Windows")
drive = win[0].lower()

# --- #3 aliases -------------------------------------------------------------
for alias in (win, rf"\\localhost\{drive}$\Windows\System32", rf"\\?\{win}\System32\drivers",
              rf"\\127.0.0.1\{drive}$\Windows", rf"\\?\UNC\localhost\{drive}$\Windows\notepad.exe"):
    assert da.check_path_safety(alias)[0] == da.BLOCK, (alias, da.check_path_safety(alias))
assert da.check_path_safety(rf"\\localhost\{drive}$")[0] == da.BLOCK
link = os.path.join(sandbox, "winlink")
subprocess.run(["cmd", "/c", "mklink", "/J", link, win], check=True, capture_output=True)
assert da.check_path_safety(link)[0] == da.BLOCK, "junction to Windows must be blocked"
assert da.check_path_safety(os.path.join(link, "System32"))[0] == da.BLOCK
os.rmdir(link)
assert da.check_path_safety(os.path.join(da.TEMP_PATHS[0], "x.bin"))[0] == da.SAFE
assert da.check_path_safety(os.path.join(sandbox, "plain.bin"))[0] == da.SAFE
print("#3 aliases OK")

# --- #7 temp/tmp only for the system temp folder ------------------------------
assert da.junk_kind(os.path.join(sandbox, "proj", "tmp"), "tmp") is None
assert da.junk_kind(os.path.join(sandbox, "Temp"), "Temp") is None
assert da.junk_kind(SYSTEM_TEMP, os.path.basename(SYSTEM_TEMP)) == "cache"
assert da.junk_kind(os.path.join(sandbox, "Cache"), "Cache") == "cache"
assert not da.is_cache_dir(os.path.join(sandbox, "tmp"))
print("#7 temp names OK")

# --- #8 CSV ------------------------------------------------------------------
assert da._csv_safe("=HYPERLINK(1)") == "'=HYPERLINK(1)" and da._csv_safe("@x") == "'@x"
assert da._csv_safe("-x") == "'-x" and da._csv_safe("movie.mp4") == "movie.mp4"
print("#8 csv OK")

# --- #9 corrupt history ----------------------------------------------------------
os.makedirs(da.app_data_dir(), exist_ok=True)
with open(os.path.join(da.app_data_dir(), "history.json"), "w", encoding="utf-8") as fh:
    fh.write('{"a": 5, "b": [1], "c": {"time": "x"}' + "".join(f', "r{i}": {{"time": {i}, "folders": {{}}}}' for i in range(20)) + "}")
da.save_history(sandbox, {"x": 1})
assert da.load_history(sandbox)["folders"] == {"x": 1}
print("#9 history OK")

# --- #6 retry handler --------------------------------------------------------------
try:
    da._make_writable_and_retry(os.open, "nothing", FileNotFoundError("x"))
    raise SystemExit("should re-raise")
except FileNotFoundError:
    pass
try:
    da._make_writable_and_retry(os.scandir, "nothing", (OSError, OSError("y"), None))
    raise SystemExit("should re-raise")
except OSError:
    pass
ro = os.path.join(sandbox, "ro.txt"); open(ro, "w").close(); os.chmod(ro, 0o444)
da._make_writable_and_retry(os.remove, ro, PermissionError("ro"))
assert not os.path.exists(ro)
print("#6 retry OK")

# --- #5 junction inside a cache folder is unlinked, target untouched ----------------
target = os.path.join(sandbox, "precious"); os.makedirs(target)
with open(os.path.join(target, "keep.bin"), "wb") as fh: fh.write(b"k" * 5000)
cache = os.path.join(sandbox, "app", "Cache"); os.makedirs(cache)
with open(os.path.join(cache, "junk.bin"), "wb") as fh: fh.write(b"j" * 7000)
subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(cache, "jn"), target], check=True, capture_output=True)
assert da._tree_size(cache) == 7000, da._tree_size(cache)  # junction not followed
remaining, errors = da._empty_folder(cache, permanent=True)
assert (remaining, errors) == (0, 0), (remaining, errors)
assert os.path.exists(os.path.join(target, "keep.bin")) and os.listdir(cache) == []
print("#5 junction OK")

# --- #2 trash reliability ------------------------------------------------------------
assert da.trash_may_be_permanent(r"\\server\share\f.bin", 10)
assert not da.trash_may_be_permanent(os.path.join(sandbox, "f.bin"), 10)
assert da.trash_may_be_permanent(os.path.join(sandbox, "f.bin"), shutil.disk_usage(sandbox).total // 10)
print("#2 trash check OK")

# --- #1 / #4 in the app ------------------------------------------------------------
asked = []
class Auto:
    def __getattr__(self, n): return lambda title, msg="", **kw: (asked.append((n, title)), True)[1]
da.dialogs = Auto()
data = os.path.join(sandbox, "data")
blob = os.urandom(6 * da.MB)
for rel in ("a/orig.mp4", "b/copy.mp4", "c/copy2.mp4"):
    os.makedirs(os.path.dirname(os.path.join(data, rel)), exist_ok=True)
    with open(os.path.join(data, rel), "wb") as fh: fh.write(blob)
for i in range(3):
    with open(os.path.join(data, f"big{i}.bin"), "wb") as fh: fh.write(os.urandom((7 + i) * da.MB))

app = da.DiskAnalyzerApp(); app.withdraw()
def pump(cond, timeout=30):
    end = time.time() + timeout
    while not cond() and time.time() < end: app.update(); time.sleep(0.02)
app.path_var.set(data); app._start_scan(); pump(lambda: app.busy is None)
app._set_view("dups"); pump(lambda: app.busy is None)
files = app.dup_groups[0][1]; keeper = app._dup_keeper(files)
app._check_all_visible()
assert keeper not in app.checked and len(app.checked) == 2, app.checked
print("#1 check-all skips keeper OK")

# all three checked manually -> keeper spared, others deleted permanently
app._uncheck_all()
for p, _, _ in files: app.checked[p] = [6 * da.MB, False]
asked.clear(); app._delete_checked(permanent=True); pump(lambda: app.busy is None)
assert os.path.exists(keeper) and sum(os.path.exists(p) for p, _, _ in files) == 1
assert any(t == da.t("dlg_lastcopy_title") for _, t in asked), asked
print("#1 last copy kept OK")

# #4 context-menu delete only removes the focused row, other checks untouched
app._set_view("files"); app.update()
rows = {r.path: iid for iid, r in app.iid_rows.items()}
bigs = [os.path.join(data, f"big{i}.bin") for i in range(3)]
app.checked.clear(); app.checked[bigs[0]] = [7 * da.MB, False]; app.checked[bigs[1]] = [8 * da.MB, False]
app.tree.focus(rows[bigs[2]]); app.tree.selection_set(rows[bigs[2]])
app._delete_current(permanent=True); pump(lambda: app.busy is None)
assert not os.path.exists(bigs[2]) and os.path.exists(bigs[0]) and os.path.exists(bigs[1])
assert set(app.checked) == {bigs[0], bigs[1]}, app.checked
print("#4 context delete only one OK")
app.destroy()
shutil.rmtree(sandbox, ignore_errors=True)
print("ALL FIX TESTS OK")
