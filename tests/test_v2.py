import os, sys, re, time, queue, threading, tempfile, shutil
from _common import da, ROOT, as_app_data
da.RECENT_KEEP = 0  # these files were just made; the 1-day rule has its own test

# 1) every t("key") used in code exists, both languages, same format placeholders
src = open(os.path.join(ROOT, "disk_analyzer.py"), encoding="utf-8").read()
used = set(re.findall(r'\bt\(\s*"([a-z0-9_]+)"', src))
used |= {f"view_{k}" for k in da.VIEW_KEYS} | {f"cat_{k}" for k in da.FILTER_KEYS} | {f"ins_{k}_t" for k in da.INSIGHT_ORDER}
used |= {f"ins_{k}_d" for k in da.INSIGHT_ORDER if k != "dups"} | {"stage_quick", "stage_full"}
missing = sorted(k for k in used if k not in da.STRINGS and not k.endswith("_"))
assert not missing, missing
for k, (ar, en) in da.STRINGS.items():
    assert set(re.findall(r"{(\w+)}", ar)) == set(re.findall(r"{(\w+)}", en)), k
print("i18n OK:", len(da.STRINGS), "keys")

# 2) scanner on a synthetic tree
tmp = tempfile.mkdtemp(prefix="dsa_v2_")
def mk(rel, size, age_days=0, content=None):
    p = os.path.normpath(os.path.join(tmp, rel)); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(content if content is not None else os.urandom(size))
    if age_days: t0 = time.time() - age_days * 86400; os.utime(p, (t0, t0))
    return p
blob = os.urandom(6 * da.MB)
d1 = mk("media/movie.mp4", 0, content=blob)
d2 = mk("backup/movie copy.mp4", 0, content=blob)
d3 = mk("backup/deep/movie (2).mp4", 0, content=blob)
mk("media/other.mp4", 6 * da.MB)                          # same size, different content
mk("proj/package.json", 100)
mk("proj/node_modules/a/b.js", 2 * da.MB)
mk("proj/node_modules/a/node_modules/c.js", 1 * da.MB)    # nested — must not be listed separately
mk("app/Cache/data_1", 3 * da.MB)
mk("app/Cache/data_2", 1 * da.MB)
mk("Crash Reports/x.dmp", 1000)
as_app_data(os.path.join(tmp, "app"))
q, ev = queue.Queue(), threading.Event()
w = da.ScanWorker(tmp, q, ev); w.start(); w.join()
info = [m for m in iter(q.get_nowait, None) if m[0] == "done"][0][1] if False else None
msgs = []
while not q.empty(): msgs.append(q.get())
info = [m for m in msgs if m[0] == "done"][0][1]
print("scan:", info["files"], "files", da.human_size(info["bytes"]), "errors", info["errors"])
assert info["files"] == 10
assert [os.path.basename(p) for _, p, _, _ in info["junk"]["dev"]] == ["node_modules"]
assert info["junk"]["dev"][0][0] == 3 * da.MB
assert [os.path.basename(p) for _, p, _, _ in info["junk"]["cache"]] == ["Cache"]
assert len(info["dumps"]) == 1
assert list(info["dup_sizes"].keys()) == [6 * da.MB] and len(info["dup_sizes"][6 * da.MB]) == 4
assert info["tree"][0] == info["bytes"]
print("tree root children:", [(c[1], da.human_size(c[0])) for c in info["tree"][2]])

# 3) duplicate worker
q2 = queue.Queue()
da.duplicate_worker(info["dup_sizes"], q2, threading.Event())
groups = [m for m in iter(lambda: q2.get() if not q2.empty() else None, None) if m[0] == "dup_done"][0][1]
assert len(groups) == 1 and len(groups[0][1]) == 3, groups
print("dups:", [os.path.basename(f[0]) for f in groups[0][1]])

# 4) squarify fills the area exactly
rects = da.squarify([50, 30, 10, 5, 5], 0, 0, 400, 300)
assert abs(sum(r[2] * r[3] for r in rects) - 120000) < 1e-6
# 5) bidi helpers
da.set_language("ar")
assert da.split_bidi_segments("الملفات: 245  •  C:\\x y") == [("الملفات:", 1), ("245", 2), ("•", 2), ("C:\\x y", 0)]
da.set_language("en"); assert da.rtl("abc ملف 3") == "abc ملف 3"

# 6) full app flow in both languages (dialogs auto-confirmed)
asked = []
class Auto:
    def __getattr__(self, n): return lambda title, msg="", **kw: (asked.append(title), True)[1]
da.dialogs = Auto()
app = da.DiskAnalyzerApp(); app.withdraw()
def pump(cond, timeout=20):
    end = time.time() + timeout
    while not cond() and time.time() < end: app.update(); time.sleep(0.02)
app.path_var.set(tmp); app._start_scan(); pump(lambda: app.busy is None)
assert app.scan_info and app.tree_root
print("insights:", {k: len(v["rows"]) for k, v in app.insights.items()})
assert len(app.insights["dev"]["rows"]) == 1 and len(app.insights["cache"]["rows"]) == 1

# duplicates view -> hashing -> smart select keeps exactly one
app._set_view("dups"); pump(lambda: app.busy is None)
assert app.dup_groups and len(app.dup_groups[0][1]) == 3
app._smart_select(); assert len(app.checked) == 2, app.checked
keeper = app._dup_keeper(app.dup_groups[0][1]); assert keeper not in app.checked
app._delete_checked(False); pump(lambda: app.busy is None)
assert app.dup_groups == [] and os.path.exists(keeper) and app.freed_bytes == 12 * da.MB, app.freed_bytes
print("dups trashed, kept:", os.path.basename(keeper))

# cache insight: emptied, folder kept
cache_row = app.insights["cache"]["rows"][0]
app._set_view("insight:cache"); app._check_all_visible(); app._delete_checked(True); pump(lambda: app.busy is None)
assert os.path.isdir(cache_row.path) and not os.listdir(cache_row.path)
assert not app.insights["cache"]["rows"] and app.freed_bytes == 16 * da.MB, app.freed_bytes

# dev junk: removed entirely; parent folder size + treemap update
app._set_view("insight:dev"); app._check_all_visible(); app._delete_checked(True); pump(lambda: app.busy is None)
assert not os.path.exists(os.path.join(tmp, "proj", "node_modules"))
assert app.tree_root[0] == app.scanned_bytes, (app.tree_root[0], app.scanned_bytes)
assert all("node_modules" not in p for _, p, *_ in app.results["folders"])

# language switch keeps state, map view renders, export works
app._set_view("map"); app._on_language("العربية"); app.update()
assert da.LANG == "ar" and app.view == "map" and app.scanned_bytes > 0
app.deiconify(); app.update(); time.sleep(0.3); app.update(); app.map_view.redraw(); assert app.map_view.tiles, "treemap drew nothing"
app._on_language("English"); app._set_view("folders")
out_csv = os.path.join(tmp, "r.csv")
import tkinter.filedialog as fd; fd.asksaveasfilename = lambda **kw: out_csv; da.filedialog = fd
app._export_csv(); assert os.path.getsize(out_csv) > 50
# protected path cannot be checked
app._toggle_entries([(os.environ["SystemRoot"] + "\\explorer.exe", 1, False)]); assert os.environ["SystemRoot"] + "\\explorer.exe" not in app.checked
print("dialogs:", asked)
app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("ALL V2 TESTS OK")
