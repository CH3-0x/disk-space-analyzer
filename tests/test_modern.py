import os, sys, time, shutil, tempfile
from _common import da, ROOT, as_app_data

class Auto:
    def __getattr__(self, n): return lambda *a, **kw: True
da.dialogs = Auto()
tmp = tempfile.mkdtemp(prefix="dsa_mod_")
as_app_data(os.path.join(tmp, "app"))
for i in range(3):
    os.makedirs(os.path.join(tmp, "app", "Cache"), exist_ok=True)
    open(os.path.join(tmp, "app", "Cache", f"f{i}.bin"), "wb").write(os.urandom(2 * da.MB))
    two_days = time.time() - 2 * da.DAY  # a cache counts only what emptying it removes: not today's files
    os.utime(os.path.join(tmp, "app", "Cache", f"f{i}.bin"), (two_days, two_days))

app = da.DiskAnalyzerApp(); app.update()
def pump(cond, timeout=30):
    end = time.time() + timeout
    while not cond() and time.time() < end: app.update(); time.sleep(0.02)

# icon: the window uses the shipped .ico
assert app._iconbitmap_method_called and os.path.isfile(da.resource_path("icon.ico"))
assert app._logo is not None
# before a scan the sidebar explains what to do
assert not app._insight_rows
app.path_var.set(tmp); app._start_scan(); pump(lambda: app.busy is None)
assert "insight:cache" in app._insight_rows, app._insight_rows.keys()

# clicking a sidebar page opens it and highlights only that entry
item = app._nav_rows["files"]
item["row"]._canvas.event_generate("<Button-1>"); app.update()
assert app.view == "files" and item["active"] and not app._nav_rows["summary"]["active"]
assert app.filter_seg.winfo_ismapped() and app.page_title._text == da.t("view_files")
# clicking a suggestion opens its list
app._insight_rows["insight:cache"]["size"]._label.event_generate("<Button-1>"); app.update()
assert app.view == "insight:cache" and app._insight_rows["insight:cache"]["active"]
assert not app.filter_seg.winfo_ismapped() and app.explain.winfo_ismapped()
app._go_back(); app.update()
assert app.view == "files"
app._set_view("summary"); app.update()
assert not app.search_entry.winfo_ismapped()

# theme and language switches keep working
app.theme_switch.toggle(); app.update()
app._on_language("العربية"); app.update()
assert da.is_rtl() and app.page_title._text == da.t("view_summary") and "insight:cache" in app._insight_rows
app._on_language("English"); app.update()
assert not da.is_rtl()
app.theme_switch.toggle(); app.update()
app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("MODERN UI OK")
