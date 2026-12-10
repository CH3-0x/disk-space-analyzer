import os, sys, time
from _common import da, WORK

block = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "notepad.exe") if da.IS_WIN else "/root/.bashrc"
assert da.check_path_safety(block)[0] == da.BLOCK, block
base = os.path.join(WORK, "select_all")
f1, f2, f3 = (os.path.join(base, n) for n in ("a.bin", "b.bin", "c.log"))
folder = os.path.join(base, "old_folder")
now = time.time()

app = da.DiskAnalyzerApp(); app.withdraw()
app._on_language("English")
app.results = app._empty_results()
app.results["all"] = [(300, f1, now), (200, f2, now), (150, f3, now), (100, block, now)]
app.results["folders"] = [(900, folder, 3, now), (850, base, 5, now), (800, os.path.dirname(block), 9, now)]
original, copy = os.path.join(base, "orig.mov"), os.path.join(base, "copy.mov")
app.dup_groups = [(500, [(original, now - 100, now - 100), (copy, now, now)])]
btn = app.select_all_btn


def shown() -> bool:
    return btn.winfo_manager() == "grid"


def label() -> str:
    return btn.cget("text")


# 1) hidden on "Free up space" and the map, shown on every table page
for view, visible in (("summary", False), ("files", True), ("map", False), ("folders", True), ("dups", True),
                      ("insight:cache", True), ("summary", False)):
    app._set_view(view)
    assert shown() == visible, (view, btn.winfo_manager())
# an empty table: nothing to select, the button is disabled
app._set_view("insight:cache")
assert str(btn.cget("state")) == "disabled"

# 2) nothing is ticked until the user clicks; select-all skips protected paths
app._set_view("files")
assert app.checked == {} and label() == "Select all" and str(btn.cget("state")) == "normal"
btn.invoke()
assert set(app.checked) == {f1, f2, f3}, app.checked
assert label() == "Unselect all"
app._uncheck_visible()

# 2b) on Largest files too, the original of a duplicate group is skipped
app.results["all"].append((500, original, now))
app._refresh_table()
btn.invoke()
assert original not in app.checked and f1 in app.checked, app.checked
app._uncheck_visible()
app.results["all"].pop()
app._refresh_table()
btn.invoke()

# 3) duplicates: the original (keeper) is never selected
app._set_view("dups")
assert label() == "Select all"
btn.invoke()
assert copy in app.checked and original not in app.checked
assert label() == "Unselect all"

# 4) a check on another page survives "Unselect all" here
app._set_view("folders")
app._toggle_entries([(folder, 900, True)])
assert folder in app.checked and label() == "Select all"
app._set_view("files")
assert label() == "Unselect all"
btn.invoke()
assert not {f1, f2, f3} & set(app.checked)
assert folder in app.checked and copy in app.checked, app.checked
assert label() == "Select all"

# 5) one row checked by hand: the button still selects (it does not toggle that row off)
app._toggle_entries([(f1, 300, False)])
assert label() == "Select all"
btn.invoke()
assert {f1, f2, f3} <= set(app.checked) and label() == "Unselect all"

# 6) "visible" means the rows the search leaves on screen
app.search_entry.insert(0, ".log"); app._on_search_key(); app._refresh_view()
assert [r.path for r in app.iid_rows.values()] == [f3]
assert label() == "Unselect all"
btn.invoke()
assert f3 not in app.checked and {f1, f2} <= set(app.checked)
assert label() == "Select all"
app.search_entry.delete(0, "end"); app._on_search_key(); app._refresh_view()
assert label() == "Select all"  # f3 is unchecked again among the full list

# 7) Arabic labels, and the More menu and Ctrl+A entries are still there
app._on_language("العربية")
btn = app.select_all_btn
assert label() == da.visual("تحديد الكل") and shown()  # Linux draws Arabic in visual order
app._check_all_visible()
assert label() == da.visual("إلغاء تحديد الكل")
labels = [app.more_menu.entrycget(i, "label") for i in (1, 2)]
assert labels == [da.visual(da.t("btn_check_all")), da.visual(da.t("btn_clear"))], labels
assert app.bind("<Control-a>")

# 8) the header fits at the smallest window size, in both languages
app.deiconify()
scale = da.ctk.ScalingTracker.get_window_scaling(app)
min_w, min_h = (int(v / scale) for v in app.wm_minsize())
for lang in ("العربية", "English"):
    app._on_language(lang)
    app.geometry(f"{min_w}x{min_h}")
    app._set_view("files")
    for _ in range(10):
        app.update()
    head = app.search_entry.master
    assert head.winfo_reqwidth() <= head.winfo_width(), (lang, head.winfo_reqwidth(), head.winfo_width())
    assert app.page_title.winfo_width() >= app.page_title.winfo_reqwidth()
    assert app.search_entry.winfo_ismapped()  # on its own line if it had to move
app.destroy(); print("SELECT ALL OK")
