import os, sys, time, shutil, tempfile
from _common import da, ROOT

MB = da.MB
home = os.path.expanduser("~")
local = os.environ["LOCALAPPDATA"]

# junk detection
assert da.junk_kind(os.path.join(home, "Documents", "cache"), "cache") is None
assert da.junk_kind(os.path.join(local, "SomeApp", "Cache"), "Cache") == "cache"
assert da.junk_kind(os.path.join(local, "Py", "site-packages", "django", "core", "cache"), "cache") is None
assert da.junk_kind(os.path.join("D:\\", "Games", "x", "shadercache"), "shadercache") == "cache"  # specific names stay
assert da.junk_kind(os.path.join(local, "NVIDIA", "DXCache"), "DXCache") == "cache"  # graphics driver shader caches
assert da.junk_kind(os.path.join(local, "NVIDIA", "GLCache"), "GLCache") == "cache"
assert da.junk_kind(os.path.join(home, ".gradle"), ".gradle") is None
assert da.junk_kind(os.path.join(home, "proj", ".gradle"), ".gradle") == "dev"
assert "bak" not in da.LOG_EXTS and "old" not in da.LOG_EXTS
# well-known folders: whole names only
for p, d in [("C:\\Users\\u\\Documents\\Zoomed photos", True), ("C:\\Users\\u\\Videos\\Captures from Japan", True),
             ("D:\\Code\\whatsapp-clone", True), ("D:\\Work\\android\\sdkdocs", True)]:
    assert da.identify(p, d) is None, p
for p, d, k in [("C:\\Users\\u\\Documents\\Zoom", True, "zoom"), ("C:\\Users\\u\\Videos\\Captures", True, "captures"),
                ("C:\\Users\\u\\AppData\\Local\\Android\\Sdk", True, "android"),
                ("C:\\Users\\u\\AppData\\Local\\Packages\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm", True, "whatsapp")]:
    assert da.identify(p, d) == k, (p, da.identify(p, d))
print("detection OK")

# app flow
da.HISTORY_MIN, da.GROWTH_MIN = 1 * MB, 1 * MB
tmp = tempfile.mkdtemp(prefix="dsa_acc_")
def mk(rel, size, content=None):
    p = os.path.normpath(os.path.join(tmp, rel)); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(content if content is not None else os.urandom(size))
    return p
da.DOWNLOADS_PREFIX = os.path.join(da._norm(os.path.join(tmp, "Downloads")), "")
blob = os.urandom(6 * MB)
mk("Downloads/setup.exe", 0, blob); mk("Downloads/setup (1).exe", 0, blob)   # installers AND duplicates
mk("app/Cache/crash.dmp", 2 * MB)                                            # cache AND dump
mk("Documents/db_backup.bak", 60 * MB)                                       # must not be a "dump"
mk("keep/a.bin", 2 * MB); mk("small/s.bin", MB // 2)

class Auto:
    asked = []
    def __getattr__(self, n): return lambda title, msg="", **kw: (Auto.asked.append(title), True)[1]
da.dialogs = Auto()
app = da.DiskAnalyzerApp(); app.withdraw()
def pump(cond, timeout=30):
    end = time.time() + timeout
    while not cond() and time.time() < end: app.update(); time.sleep(0.02)
app.path_var.set(tmp); app._start_scan(); pump(lambda: app.busy is None)
assert not any(r.path.endswith(".bak") for r in app.insights["dumps"]["rows"])
app._start_dups(); pump(lambda: app.busy is None)
assert app.dup_groups
everything = app._summary_selection(da.SAFE_KEYS)
paths = [e[0] for e in everything]
assert len(paths) == len(set(paths)), "a path counted twice"
assert sum(os.path.basename(p).startswith("setup") for p in paths) == 1, "one installer copy must stay"
assert not any(p.endswith("crash.dmp") for p in paths), "the dump is already inside the chosen cache folder"
for v in app._summary_vars.values(): v.set(True)
app._render_summary(); app.update()
total = sum(e[1] for e in everything)
assert app.clean_btn.cget("text") == da.t("sum_clean", size=da.human_size(total))
print("summary totals OK:", da.human_size(total))

# growth: a new folder right under the root shows; a folder that crossed the history threshold isn't overstated
mk("NewGame/data.pak", 5 * MB); mk("small/s2.bin", MB)
app._start_scan(); pump(lambda: app.busy is None)
growth = app.insights.get("growth")
assert growth, "no growth insight"
by_name = {os.path.basename(r.path): r for r in growth["rows"]}
assert "NewGame" in by_name, by_name.keys()
assert "small" not in by_name, "under-threshold folder overstated"
assert growth["delta"] == 4 * MB, da.human_size(growth["delta"])
# its line on "Free up space" and its explanation name the day of the scan it is compared with
app._set_view("summary"); app.update()
texts, todo = [], list(app.summary_view.winfo_children())
while todo:
    widget = todo.pop(); todo.extend(widget.winfo_children())
    texts.append(getattr(widget, "_text", None) or (widget.cget("text") if "text" in widget.keys() else ""))
day = da.fmt_day(growth["since"])
assert day.split()[0] == str(time.localtime(growth["since"]).tm_mday), day
assert da.t("ins_growth_d", date=day) in texts, [x for x in texts if x][:12]
app._set_view("insight:growth"); app.update()
assert any(day in str(getattr(w, "_text", "")) or day in str(w.cget("text")) for w in app.explain.winfo_children()
           for w in [w, *w.winfo_children()] if "text" in w.keys() or hasattr(w, "_text")), "no date in the explanation"
assert da.fmt_day(time.mktime((2020, 3, 5, 12, 0, 0, 0, 0, -1))) in ("5 Mar 2020", "5 مارس 2020")
# deleting the grown folder removes its growth
row = by_name["NewGame"]
app._delete_checked(True, only=(row.path, row.size, True)); pump(lambda: app.busy is None)
assert not app.insights["growth"]["rows"] and app.insights["growth"]["delta"] == 0, app.insights["growth"]
print("growth OK")
app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("ALL ACCURACY TESTS OK")
