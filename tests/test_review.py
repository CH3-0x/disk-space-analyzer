"""Fixes from the independent review of the delete path (Windows and Linux)."""
import os, time, queue, shutil, tempfile, threading
from _common import da, as_app_data

tmp = tempfile.mkdtemp(prefix="dsa_rev_")
DAY = 86400


def mk(rel, size=1000, age_days=0, content=None):
    p = os.path.normpath(os.path.join(tmp, rel))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(content if content is not None else os.urandom(size))
    if age_days:
        old = time.time() - age_days * DAY
        os.utime(p, (old, old))
    return p


def age(path, days):
    old = time.time() - days * DAY
    os.utime(path, (old, old))


# 1) emptying a cache keeps recent files even deep inside old subfolders
cache = os.path.join(tmp, "apps", "Some", "Cache")
fresh = mk("apps/Some/Cache/sub/deep/fresh.txt")                   # written just now
stale = mk("apps/Some/Cache/sub/old.bin", age_days=5)
whole = mk("apps/Some/Cache/gone/a.bin", age_days=5)
for folder in ("sub/deep", "sub", "gone"):
    age(os.path.join(cache, folder), 5)                             # the folders themselves look old
children = da._cache_children(cache)
assert stale in children and os.path.join(cache, "gone") in children, children
assert not any(fresh == c or fresh.startswith(c + os.sep) for c in children), children
da._empty_folder(cache, permanent=True)
assert os.path.exists(fresh) and not os.path.exists(stale) and not os.path.exists(os.path.join(cache, "gone"))
print("cache: recent files deep inside are kept")

# 1b) a file that just arrived with an old modified date (extracted from an archive, copied) is kept too
from _common import real_utime
extracted = mk("apps/Some/Cache/Temp1_report.zip/report.docx")
long_ago = time.time() - 30 * DAY
real_utime(extracted, (long_ago, long_ago))                       # old date, but the file is new here
children = da._cache_children(cache)
assert not any(extracted == c or extracted.startswith(c + os.sep) for c in children), children
da._empty_folder(cache, permanent=True)
assert os.path.exists(extracted)
print("cache: a file just extracted with an old date is kept")

# 2) crash dumps and big logs only where programs keep them
as_app_data(os.path.join(tmp, "appdata"))
assert da._diagnostic_place(os.path.join(tmp, "appdata", "App", "logs", "x.log"))
assert da._diagnostic_place(os.path.join(tmp, "Crash Reports", "x.dmp"))
assert not da._diagnostic_place(os.path.join(tmp, "Backups", "prod_2024.dmp"))      # a database export
assert not da._diagnostic_place(os.path.join(tmp, "Documents", "Research", "run.log"))
print("dumps: only in app data and crash folders")

# 3) no duplicate candidates inside repositories, packages or junk; the kept copy is not the Downloads one
for name in (".git", "site-packages", "node_modules", "steamapps"):
    assert da._dup_excluded(os.path.join(tmp, "x", name, "f.bin")), name
assert not da._dup_excluded(os.path.join(tmp, "Documents", "contract.pdf"))
blob = os.urandom(da.DUP_MIN + 10)
mk("repo1/.git/objects/pack.bin", content=blob)
mk("repo2/.git/objects/pack.bin", content=blob)
mk("photos/a.jpg", content=blob)
mk("backup/a.jpg", content=blob)
q = queue.Queue()
w = da.ScanWorker(tmp, q, threading.Event()); w.start(); w.join()
msgs = []
while not q.empty():
    msgs.append(q.get())
info = [m for m in msgs if m[0] == "done"][0][1]
candidates = [p for ps in info["dup_sizes"].values() for p in ps]
assert sorted(os.path.basename(os.path.dirname(p)) for p in candidates) == ["backup", "photos"], candidates
downloads = os.path.join(tmp, "Downloads")
old_prefix, da.DOWNLOADS_PREFIX = da.DOWNLOADS_PREFIX, os.path.join(da._norm(downloads), "")
files = [(os.path.join(downloads, "contract.pdf"), 0, 100.0), (os.path.join(tmp, "Documents", "contract.pdf"), 0, 200.0)]
assert da.DiskAnalyzerApp._dup_keeper(files) == files[1][0], "the Downloads copy must not be the one kept"
da.DOWNLOADS_PREFIX = old_prefix
print("duplicates: programs and repositories left out, Downloads copy not kept")

# 4) node_modules: a project's own only
proj = os.path.join(tmp, "proj", "node_modules")
os.makedirs(proj)
assert da.junk_kind(proj, "node_modules") is None                    # no package.json next to it
mk("proj/package.json", 50)
assert da.junk_kind(proj, "node_modules") == "dev"
ext = os.path.join(tmp, "home", ".vscode", "extensions", "some.ext", "node_modules")
os.makedirs(ext); mk("home/.vscode/extensions/some.ext/package.json", 50)
assert da.junk_kind(ext, "node_modules") is None, "an installed VS Code extension is not a leftover"
print("node_modules: projects only")

# 5) the delete re-measures: a file that changed, or a folder that grew, is not deleted
out = queue.Queue()
changed = mk("work/report.bin", 5000)
grown = os.path.join(tmp, "work", "project")
mk("work/project/a.bin", 4096)
shrunk = os.path.join(tmp, "work", "shrunk")
mk("work/shrunk/a.bin", 2000)
old_allow, da.FOLDER_GROWTH_ALLOWED = da.FOLDER_GROWTH_ALLOWED, 0
mk("work/project/new_work.bin", 50_000)                               # added after the "scan"
da.delete_worker([(changed, 1000, False), (grown, 4096, True), (shrunk, 9000, True)], True, out)
da.FOLDER_GROWTH_ALLOWED = old_allow
msgs = []
while not out.empty():
    msgs.append(out.get())
_, entries, failed, _ = [m for m in msgs if m[0] == "delete_done"][0]
assert os.path.exists(changed) and os.path.exists(grown), "changed items must be left alone"
assert sorted(p for p, _ in failed) == sorted([changed, grown]) and all(e == da.t("err_changed") for _, e in failed)
assert not os.path.exists(shrunk) and entries == [(shrunk, 2000, True, True)], entries   # real size reported
print("delete: changed items skipped, real sizes reported")

# 6) the app: ticks start empty, the confirmation names what goes, the last copy survives ticked folders
asked = []


class Auto:
    def __getattr__(self, name):
        def dialog(title, msg="", **kw):
            asked.append((title, msg))
            return False if title in (da.t("dlg_trash_title"), da.t("dlg_perm_title")) else True
        return dialog


da.dialogs = Auto()
app = da.DiskAnalyzerApp(); app.withdraw()
scan_root = os.path.join(tmp, "scanme")
mk("scanme/a.bin", 3000); mk("scanme/b.bin", 3000)


def pump(cond, timeout=20):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        app.update(); time.sleep(0.02)


app.path_var.set(scan_root); app._start_scan(); pump(lambda: app.busy is None)
app._summary_vars["cache"] = da.tk.BooleanVar(value=True)
app._start_scan(); pump(lambda: app.busy is None)
assert not any(v.get() for v in app._summary_vars.values()), "ticks must not carry over to a new scan"

app._set_view("files"); app.update()
elsewhere = mk("elsewhere/hidden.bin", 777)
shown = os.path.join(scan_root, "a.bin")
app.checked = {shown: [3000, False], elsewhere: [777, False]}
app._delete_checked(False); app.update()
confirm = [m for title, m in asked if title == da.t("dlg_trash_title")]
assert confirm and "hidden.bin" in confirm[0] and "a.bin" in confirm[0], confirm
assert da.t("dlg_hidden_note", n=1).strip() in confirm[0], confirm[0]
assert os.path.exists(elsewhere) and os.path.exists(shown), "the answer was No"

folder_a, folder_b = os.path.join(tmp, "A"), os.path.join(tmp, "B")
app.dup_groups = [(3000, [(os.path.join(folder_a, "x.bin"), 0, 1.0), (os.path.join(folder_b, "x.bin"), 0, 2.0)])]
assert app._protect_last_copies([folder_a, folder_b]) == [folder_a], "the folder with the original is spared"

app._on_msg_delete_done([(shown, 3000, False, True)], [], False)
assert app._status[0] == "status_trashed", app._status    # the trash frees nothing until it is emptied
app.destroy()
print("app: no carried-over ticks, names listed, last copy kept, honest trash message")

# --- second review: a folder above the item swapped for a link sends nothing elsewhere ------------------------
root = os.path.join(tmp, "scan")
victim = os.path.join(tmp, "victim")
mk("victim/Documents/keep.txt", 100)
os.makedirs(root)
if da.IS_WIN:
    import subprocess
    subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(root, "evil"), victim], check=True, capture_output=True)
else:
    os.symlink(victim, os.path.join(root, "evil"))
out = queue.Queue()
da.delete_worker([(os.path.join(root, "evil", "Documents"), 100, True),
                  (os.path.join(victim, "Documents", "keep.txt"), 100, False)], True, out, root)
while not out.empty():
    msg = out.get()
assert not msg[1] and len(msg[2]) == 2 and os.path.exists(os.path.join(victim, "Documents", "keep.txt")), msg
os.rmdir(os.path.join(root, "evil")) if da.IS_WIN else os.remove(os.path.join(root, "evil"))
if da.IS_WIN:
    assert da._odd_windows_name("D:\\Backup \\x.txt") and not da._odd_windows_name("D:\\Backup\\x.txt")

# a saved scan that was edited: map names stay plain names
assert da._valid_tree([5, "root", [[3, "a", None], [2, "b", [[1, "c", None]]]]])
assert not da._valid_tree([5, "root", [[3, "..", None]]]) and not da._valid_tree([5, "root", [["3", "a", None]]])

# names never add lines or reverse text in a dialog
assert da.shorten_middle("a\nb\u202ec") == "a?b?c"

# a name that is not valid UTF-8 (possible on Linux) no longer stops settings and history from being saved
da._write_json("t.json", {"p": "/x/\udce9"})
assert da._read_json("t.json") == {"p": "/x/\udce9"}
print("second review: links above the item, edited saved scan, odd names")

shutil.rmtree(tmp, ignore_errors=True)
print("REVIEW FIXES OK")
