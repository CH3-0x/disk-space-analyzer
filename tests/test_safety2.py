import os, sys, time, json, shutil, queue, tempfile
from _common import da, ROOT
MB = da.MB

# protection rules
for p, want in [("C:\\Users\\Default\\NTUSER.DAT", da.BLOCK), ("C:\\Users\\SomeoneElse", da.BLOCK),
                ("C:\\Users\\SomeoneElse\\big.iso", da.WARN), ("C:\\Users\\Public\\Videos\\a.mp4", da.WARN),
                ("D:\\$Recycle.Bin\\S-1-5\\x", da.BLOCK), ("E:\\System Volume Information\\y", da.BLOCK),
                (os.path.join(os.path.expanduser("~"), "Videos", "a.mp4"), da.SAFE), ("D:\\Games\\a.bin", da.SAFE)]:
    assert da.check_path_safety(p)[0] == want, (p, da.check_path_safety(p))
# Recycle Bin settings
da._recycle_bin_limit.cache_clear()
orig = da._recycle_bin_limit
da._recycle_bin_limit = lambda drive: 0          # bin turned off
assert da.trash_may_be_permanent("C:\\x\\a.bin", 10)
da._recycle_bin_limit = lambda drive: 100 * MB   # small bin
assert da.trash_may_be_permanent("C:\\x\\a.bin", 200 * MB) and not da.trash_may_be_permanent("C:\\x\\a.bin", 50 * MB)
da._recycle_bin_limit = orig
assert orig("C:\\") is None or orig("C:\\") >= 0
print("rules OK")

tmp = tempfile.mkdtemp(prefix="dsa_s2_")
def mk(rel, size, content=None):
    p = os.path.normpath(os.path.join(tmp, rel)); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(content if content is not None else os.urandom(size))
    return p
da.DOWNLOADS_PREFIX = os.path.join(da._norm(os.path.join(tmp, "Downloads")), "")
mk("Downloads/setup.exe", MB); mk("Downloads/platform-tools/adb.exe", MB)
blob = os.urandom(6 * MB)
a = mk("Pictures/IMG_1.jpg", 0, blob); b = mk("Downloads/IMG_1.jpg", 0, blob)
victim = mk("outside_root_victim/keep.txt", 10)  # never part of the scan below

class Auto:
    asked = []
    def __getattr__(self, n): return lambda title, msg="", **kw: (Auto.asked.append(title), True)[1]
da.dialogs = Auto()
app = da.DiskAnalyzerApp(); app.withdraw()
def pump(cond, timeout=30):
    end = time.time() + timeout
    while not cond() and time.time() < end: app.update(); time.sleep(0.02)
root = os.path.join(tmp, "Downloads") if False else tmp
app.path_var.set(tmp); app._start_scan(); pump(lambda: app.busy is None)
names = [os.path.basename(r.path) for r in app.insights["installers"]["rows"]]
assert names == ["setup.exe"], names  # unpacked tools in sub-folders are not "installers"
print("installers OK")

# stale duplicates: the original changes after the check -> the copy is not deleted
app._start_dups(); pump(lambda: app.busy is None)
assert app.dup_groups and len(app.dup_groups[0][1]) == 2
keeper = app._dup_keeper(app.dup_groups[0][1]); copy = a if keeper == b else b
time.sleep(0.05)
with open(keeper, "r+b") as f: f.write(b"edited")
Auto.asked.clear()
app._delete_checked(False, only=[(copy, 6 * MB, False)]); pump(lambda: app.busy is None)
assert os.path.exists(copy) and da.t("dlg_stale_title") in Auto.asked, Auto.asked
assert not app.dup_groups
print("stale duplicates OK")

# the item changed type since the scan -> refused at delete time
q = queue.Queue()
folder_now = mk("was_a_file/x.bin", 10); folder_now = os.path.dirname(folder_now)
da.delete_worker([(folder_now, 10, False)], True, q)
msgs = [q.get() for _ in range(q.qsize())]
done = [m for m in msgs if m[0] == "delete_done"][0]
assert not done[1] and done[2] and os.path.isdir(folder_now), done
print("changed type refused OK")

# a tampered cache file cannot point the one-click clean outside the root
app._save_scan_cache(); time.sleep(0.5)
cache_file = os.path.join(da.app_data_dir(), da.SCAN_CACHE)
data = json.load(open(cache_file, encoding="utf-8"))
data["insights"]["cache"] = {"rows": [[10, os.path.dirname(victim), True, None, 0, 0, False]], "info_col": "col_files"}
data["insights"]["installers"]["rows"].append([10, os.path.join(tmp, "Downloads", "fake.exe"), True, None, 0, 0, False])
json.dump(data, open(cache_file, "w", encoding="utf-8"))
app.destroy()
outside = tempfile.mkdtemp(prefix="dsa_s2_out_")
data["insights"]["dumps"] = {"rows": [[10, outside, False, None, 0, 0, False]], "info_col": "col_type"}
json.dump(data, open(cache_file, "w", encoding="utf-8"))
app = da.DiskAnalyzerApp(); app.withdraw()
assert app.scan_info and "cached" in app.scan_info
assert not app.insights["cache"]["rows"], app.insights["cache"]["rows"]
assert all(not r.is_dir for r in app.insights["installers"]["rows"])
assert not app.insights["dumps"]["rows"]
assert all(not e[0].startswith(outside) for k in da.SAFE_KEYS for e in app._summary_entries(k))
app.destroy()
shutil.rmtree(outside, ignore_errors=True); shutil.rmtree(tmp, ignore_errors=True)
print("ALL SAFETY2 TESTS OK")
