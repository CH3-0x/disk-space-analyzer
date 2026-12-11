import os, sys, time, json, shutil, tempfile
from _common import da, ROOT, as_app_data
da.RECENT_KEEP = 0  # these files were just made; the 1-day rule has its own test

# 1) folder dictionary
cases = [
    ("C:\\Windows.old", True, "windows_old"),
    ("C:\\$WINDOWS.~BT", True, "win_upgrade"),
    ("D:\\Games\\Steam\\steamapps\\common", True, "steam"),
    ("C:\\Users\\x\\AppData\\Local\\Packages\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm", True, "whatsapp"),
    ("C:\\Users\\x\\AppData\\Roaming\\Apple Computer\\MobileSync\\Backup", True, "iphone"),
    ("C:\\Users\\x\\AppData\\Local\\Packages\\CanonicalGroup\\LocalState\\ext4.vhdx", False, "wsl"),
    ("D:\\VMs\\win.vmdk", False, "vm"),
    ("C:\\Users\\x\\OneDrive - Contoso", True, "cloud"),
    ("C:\\Users\\x\\Videos\\big.iso", False, "iso"),
    ("C:\\AMD", True, "drivers"),
    ("C:\\Users\\x\\Documents\\report.docx", False, None),
    ("C:\\Program Files\\Something", True, None),
]
for path, is_dir, want in cases:
    got = da.identify(path, is_dir)
    assert got == want, (path, got, want)
    if want:
        assert f"kf_{want}_t" in da.STRINGS and f"kf_{want}_d" in da.STRINGS, want
for key, _ in da.KNOWN_ITEMS:
    assert f"kf_{key}_t" in da.STRINGS and f"kf_{key}_d" in da.STRINGS, key
print("identify OK:", len(cases), "cases")

# 2) app flow: summary is the default view, one button cleans the safe categories
tmp = tempfile.mkdtemp(prefix="dsa_p1_")
def mk(rel, size, content=None):
    p = os.path.normpath(os.path.join(tmp, rel)); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(content if content is not None else os.urandom(size))
    return p
blob = os.urandom(6 * da.MB)
a = mk("media/movie.mp4", 0, content=blob)
b = mk("backup/movie copy.mp4", 0, content=blob)
mk("app/Cache/data_1", 3 * da.MB)
mk("proj/package.json", 100)
mk("proj/node_modules/x.js", 2 * da.MB)
mk("Crash Reports/x.dmp", 4000)
as_app_data(os.path.join(tmp, "app"))
mk("keep/report.bin", 2 * da.MB)

asked = []
class Auto:
    def __getattr__(self, n): return lambda title, msg="", **kw: (asked.append(title), True)[1]
da.dialogs = Auto()
app = da.DiskAnalyzerApp(); app.withdraw()
def pump(cond, timeout=20):
    end = time.time() + timeout
    while not cond() and time.time() < end: app.update(); time.sleep(0.02)
assert app.view == "summary", app.view
app.path_var.set(tmp); app._start_scan(); pump(lambda: app.busy is None)
assert app.view == "summary" and app.scan_info

for key in da.INSIGHT_ORDER:  # every group has a full explanation in both languages
    for n in (1, 2, 3):
        assert all(da.STRINGS[f"exp_{key}_{n}"]), (key, n)
for view in ("insight:cache", "insight:growth"):
    app._set_view(view); app.update()
    if view != "insight:growth":
        assert app.explain.grid_info() and len(app.explain.winfo_children()) == 3, view
app._set_view("files"); assert not app.explain.grid_info()
app._set_view("summary")
da.set_language("ar")
for key, (ar, en) in da.STRINGS.items():  # one line each: longer ones are cut off at the window's width
    if key.startswith("exp_"):
        assert len(ar) <= 140 and len(en) <= 140, (key, len(ar), len(en))
for text in [da.t(f"exp_{k}_{n}") for k in da.INSIGHT_ORDER for n in (1, 2, 3)]:  # no piece ends up too long
    segs = da.split_bidi_segments(text)
    assert all(len(s) < 70 for s, _ in segs if da._ARABIC_RE.search(s)), segs
da.set_language("en")
print("explanations OK")

sizes = {k: sum(e[1] for e in app._summary_entries(k)) for k in da.SAFE_KEYS}
print("summary sizes:", sizes)
assert sizes["cache"] == 3 * da.MB and sizes["dev"] == 2 * da.MB and sizes["dumps"] == 4000
assert not any(v.get() for v in app._summary_vars.values()), "nothing may be ticked before the user chooses"
assert app.clean_btn.cget("state") == "disabled"
for k in ("cache", "dumps", "installers"): app._summary_vars[k].set(True)
app._update_clean_button()
labels = []
def walk(w):
    for c in w.winfo_children():
        try: labels.append(c.cget("text"))
        except Exception: pass
        walk(c)
walk(app.summary_view)
assert any(da.t("sum_find_dups") == l for l in labels), "find-duplicates button missing"
# selection: cache, dumps and installers ticked by hand, dev left off
chosen = app._summary_selection()
assert sum(e[1] for e in chosen) == 3 * da.MB + 4000, chosen
assert app.clean_btn.cget("text") == da.t("sum_clean", size=da.human_size(3 * da.MB + 4000))

# find duplicates from the summary, then tick them too
app._start_dups(); pump(lambda: app.busy is None)
assert app.dup_groups and sum(e[1] for e in app._summary_entries("dups")) == 6 * da.MB
app._set_view("dups"); assert app.explain.grid_info() and len(app.explain.winfo_children()) == 3
app._set_view("summary")
app._summary_vars["dups"].set(True); app._update_clean_button()
asked.clear()
app._clean_summary(); pump(lambda: app.busy is None)
print("dialogs:", asked)
assert len(asked) == 1, asked  # just the one confirmation (the cache folder needs no extra warning)
assert os.path.isdir(os.path.join(tmp, "app", "Cache")) and not os.listdir(os.path.join(tmp, "app", "Cache"))
assert not os.path.exists(os.path.join(tmp, "Crash Reports", "x.dmp"))
assert os.path.exists(a) != os.path.exists(b), "exactly one copy must remain"
assert os.path.exists(os.path.join(tmp, "proj", "node_modules")), "dev was not ticked"
assert app.freed_bytes == 3 * da.MB + 4000 + 6 * da.MB, app.freed_bytes
assert sum(e[1] for e in app._summary_selection()) == 0
print("one-button clean OK, freed", da.human_size(app.freed_bytes))

# nested selection is counted once
app._summary_vars["dev"].set(True)
fake = [(os.path.join(tmp, "proj"), 5, True), (os.path.join(tmp, "proj", "node_modules"), 3, True)]
orig = app._summary_entries
app._summary_entries = lambda k: fake if k == "dev" else []
assert app._summary_selection() == [fake[0]]
app._summary_entries = orig

# 3) the cache: written after the scan, read by a new window at once
pump(lambda: os.path.exists(os.path.join(da.app_data_dir(), da.SCAN_CACHE)), 5)
time.sleep(0.3)
cache_file = os.path.join(da.app_data_dir(), da.SCAN_CACHE)
data = json.load(open(cache_file, encoding="utf-8"))
assert data["root"] == da._norm(tmp)
scanned, results_n = app.scanned_bytes, len(app.results["all"])
app.destroy()

# a file deleted outside the app since the last run disappears from the cached results
outside = os.path.join(tmp, "keep", "report.bin")
os.remove(outside)
app = da.DiskAnalyzerApp(); app.withdraw()
assert app.scan_info and "cached" in app.scan_info, "cache was not loaded"
assert app.status_label and app._status[0] == "status_cached"
assert app.tree_root is not None and app.insights
pump(lambda: all(it[1] != outside for it in app.results["all"]), 5)
assert all(it[1] != outside for it in app.results["all"]), "missing file still listed"
assert app.scanned_bytes == scanned - 2 * da.MB, (app.scanned_bytes, scanned)
print("cache load OK:", len(app.results["all"]), "files (was", results_n, ")")

# other views still work with cached data; a different root is not loaded
for v in ("files", "folders", "map", "insight:cache", "summary"):
    app._set_view(v); app.update()
app._on_language("العربية"); app.update(); app._on_language("English"); app.update()
app.destroy()
settings = da.load_settings(); settings["last_path"] = os.path.dirname(tmp); da.save_settings(settings)
app = da.DiskAnalyzerApp(); app.withdraw()
assert app.scan_info is None, "cache of another folder must not load"
app.destroy()
# results saved by another version wait for a new scan: its rules may differ
settings = da.load_settings(); settings["last_path"] = tmp; da.save_settings(settings)
data = json.load(open(cache_file, encoding="utf-8"))
assert data["version"] == da.APP_VERSION
data["version"] = "1.0.0"; json.dump(data, open(cache_file, "w", encoding="utf-8"))
app = da.DiskAnalyzerApp(); app.withdraw()
assert app.scan_info is None, "cache of another version must not load"
app.destroy()

# a corrupt cache file is ignored
open(cache_file, "w", encoding="utf-8").write('{"root": "x", "results": 5')
settings["last_path"] = tmp; da.save_settings(settings)
app = da.DiskAnalyzerApp(); app.withdraw(); assert app.scan_info is None; app.destroy()
json.dump({"root": da._norm(tmp), "results": 5}, open(cache_file, "w", encoding="utf-8"))
app = da.DiskAnalyzerApp(); app.withdraw(); assert app.scan_info is None; app.destroy()
print("bad cache ignored OK")

shutil.rmtree(tmp, ignore_errors=True)
print("ALL PHASE 1 TESTS OK")
