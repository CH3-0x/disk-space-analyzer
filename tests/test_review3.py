"""Fixes from the third review (scan, delete and window), Windows and Linux."""
import os, queue, shutil, tempfile, threading, time
from _common import da

IS_WIN = os.name == "nt"
tmp = tempfile.mkdtemp(prefix="dsa_rev3_")


def mk(rel, size=1000, content=None):
    p = os.path.normpath(os.path.join(tmp, rel))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(content if content is not None else os.urandom(size))
    return p


# 1) a recycle bin or trash is never searched for duplicates, and a protected copy is never "the original"
for name in ("$RECYCLE.BIN", "System Volume Information", "Trash", ".Trash-1000", ".Trash"):
    assert da._no_dup_name(name), name
    assert da._dup_excluded(os.path.join(tmp, name, "files", "a.mp4")), name
assert not da._no_dup_name("Videos") and not da._dup_excluded(os.path.join(tmp, "Videos", "a.mp4"))
live, protected = os.path.join(tmp, "Backup", "a.mp4"), os.path.join(tmp, "Locked", "a.mp4")
real_safety = da.check_path_safety
da.check_path_safety = lambda p: (da.BLOCK, "reason_system") if p == protected else real_safety(p)
assert da.DiskAnalyzerApp._dup_keeper([(protected, 1, 1), (live, 2, 2)]) == live  # older, but can't be deleted
da.check_path_safety = real_safety
print("duplicates: no bins, no protected original")

# 2) a scan stopped half way does not call a folder "unchanged for over a year"
mk("Photos/2016/old.jpg", 2000)
old = time.time() - 900 * da.DAY
os.utime(os.path.join(tmp, "Photos", "2016", "old.jpg"), (old, old))
mk("Photos/2024/today.jpg", 2000)
da.STALE_MIN = 1
stop = threading.Event()
real_open = da.ScanWorker._open


def stop_at_2024(self, path, name, *args, **kwargs):
    if name == "2024":
        stop.set()
    return real_open(self, path, name, *args, **kwargs)


da.ScanWorker._open = stop_at_2024
q = queue.Queue()
da.ScanWorker(os.path.join(tmp, "Photos"), q, stop).run()
da.ScanWorker._open = real_open
msgs = []
while not q.empty():
    msgs.append(q.get_nowait())
done = next(m[1] for m in msgs if m[0] == "done")
assert done["stopped"]
assert not any(p.endswith("Photos") for _, p, *_ in done["stale"]), done["stale"]
da.STALE_MIN = 1 * da.GB
print("stopped scan: no false 'unchanged' folders")

# 3) Linux: a Windows partition mounted at /mnt itself, and the swap file, are protected
if not IS_WIN:
    for path in ("/mnt/Windows", "/mnt/Windows/System32", "/mnt/pagefile.sys", "/media/me/D/Windows",
                 "/swapfile", "/swap.img"):
        assert da.check_path_safety(path)[0] == da.BLOCK, path
    assert da.check_path_safety("/mnt/Program Files")[0] == da.WARN  # programs: a warning, as on Windows
    assert da.check_path_safety("/mnt/data/photos")[0] != da.BLOCK

# 4) Linux: a hard-linked file frees nothing while its other link stays
if not IS_WIN:
    store = mk("store/pkg.js", 50000)
    os.makedirs(os.path.join(tmp, "proj", "node_modules"))
    os.link(store, os.path.join(tmp, "proj", "node_modules", "pkg.js"))
    mk("proj/node_modules/own.js", 3000)
    size = da._tree_size(os.path.join(tmp, "proj", "node_modules"))
    assert 0 < size < 50000, size
print("protected paths and hard links OK")

# ---- the window -------------------------------------------------------------------------------------
shown = []


class Dialogs:
    def __getattr__(self, name):
        return lambda title, msg="", **kw: shown.append(name) or True


da.dialogs = Dialogs()
data = os.path.join(tmp, "data")
blob = os.urandom(6 * da.MB)
original, copy = mk("data/Videos/movie.mp4", content=blob), mk("data/Backup/movie.mp4", content=blob)
mk("data/notes.txt", 4000)
app = da.DiskAnalyzerApp(); app.update(); app._on_language("English")


def pump(cond=lambda: False, timeout=30):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        app.update(); time.sleep(0.02)


# 5) the Duplicates page opened during a scan fills in once the scan is done
app.path_var.set(data); app._start_scan(); app._set_view("dups")
pump(lambda: app.busy is None and app.dup_groups is not None)
assert app.dup_groups and len(app.dup_groups[0][1]) == 2, app.dup_groups

# 6) a stopped duplicate search can be started again
app._on_msg_dup_done([], True)
assert app.dup_groups is None
app._set_view("summary"); app._set_view("dups"); pump(lambda: app.busy is None and app.dup_groups is not None)
assert app.dup_groups

# 7) headings on the Duplicates page don't pretend to sort, and the search box is not shown on the map
before = (app.sort_col, app.sort_reverse)
app._on_heading_click("path"); assert (app.sort_col, app.sort_reverse) == before
app._set_view("map"); app.update()
assert app.search_entry.winfo_manager() == "" and app.select_all_btn.winfo_manager() == ""

# 8) keys never act on the table while it is hidden
app._set_view("files"); app.update()
first = app.tree.get_children()[0]
app.tree.focus_set(); app.tree.focus(first); app.tree.selection_set(first); app.update()
for view in ("summary", "map"):
    app._set_view(view); app.update()
    assert app.focus_get() is not app.tree, view
    app.tree.event_generate("<Control-a>"); app.tree.event_generate("<space>"); app.update()
    assert not app.checked, (view, app.checked)
app._set_view("summary")
assert app._current_entry() is None  # nothing ticked, no hidden row: "Show in folder" has nothing to open

# 9) deleting the original on its own unticks the last copy, so it can't go next by accident
app._set_view("dups"); pump(lambda: app.busy is None)
app._smart_select()
keeper = app._dup_keeper(app.dup_groups[0][1]); other = copy if keeper == original else original
assert list(app.checked) == [other]
app._delete_checked(True, only=(keeper, 6 * da.MB, False)); pump(lambda: app.busy is None)
assert not os.path.exists(keeper) and os.path.exists(other)
assert other not in app.checked and not app.dup_groups, (app.checked, app.dup_groups)

# 10) a new scan disables Back, and a scan error refreshes the page
app._set_view("folders"); app._set_view("files")
assert str(app.back_btn.cget("state")) == "normal"
app._start_scan(); pump(lambda: app.busy is None)
assert str(app.back_btn.cget("state")) == "disabled"
refreshed = []
real_refresh = app._refresh_view
app._refresh_view = lambda: (refreshed.append(1), real_refresh())
app._on_msg_scan_error("denied")
assert refreshed and "showerror" in shown

app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("REVIEW 3 OK")
