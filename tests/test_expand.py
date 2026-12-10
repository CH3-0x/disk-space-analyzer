import os, time, shutil, tempfile, types
from _common import da

tmp = tempfile.mkdtemp(prefix="dsa_expand_")
def mk(rel, size):
    p = os.path.normpath(os.path.join(tmp, rel)); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(os.urandom(size))
    return p
mk("big/sub/a.bin", 3 * da.MB); b_bin = mk("big/sub/b.bin", 2 * da.MB)
c_bin = mk("big/c.bin", 4 * da.MB); mk("big/small.txt", 1000)     # under the tree's minimum: a "smaller items" line
mk("big/locked/x.bin", 2 * da.MB); mk("other/d.bin", 2 * da.MB)
big, sub, locked = (os.path.join(tmp, *p) for p in (("big",), ("big", "sub"), ("big", "locked")))

# the sandbox is inside the user's home, where nothing is blocked: mark one child folder as protected
def with_locked(check):
    return lambda p: (da.BLOCK, "reason_system") if p == locked or p.startswith(locked + os.sep) else check(p)
real_safety = da.check_path_safety
da.check_path_safety = with_locked(real_safety)
da.check_path_safety.__wrapped__ = with_locked(real_safety.__wrapped__)  # the delete worker checks again, uncached
class Auto:
    def __getattr__(self, n): return lambda title, msg="", **kw: True
da.dialogs = Auto()
opened = []
da.reveal_in_file_manager = opened.append

app = da.DiskAnalyzerApp(); app.update()
def pump(cond=lambda: False, timeout=20):
    end = time.time() + timeout
    while not cond() and time.time() < end: app.update(); time.sleep(0.02)
app.path_var.set(tmp); app._start_scan(); pump(lambda: app.busy is None)
app._set_view("folders"); pump(timeout=0.3)
tree = app.tree

def iid_of(path, top=False):
    return next(i for i in tree.get_children() if i in app.iid_rows and app.iid_rows[i].path == path
                and (not top or not tree.set(i, "name").startswith(" ")))
def name(iid): return tree.set(iid, "name")
clicks = []
def click(iid, col, dx=None):
    tree.see(iid); app.update()
    x, y, w, h = tree.bbox(iid, col)
    clicks.append(len(clicks))  # each click a second apart, so Tk never pairs two of them into a double-click
    tree.event_generate("<Button-1>", x=x + (w // 2 if dx is None else dx), y=y + h // 2, time=1000 * len(clicks))
    app.update()
def arrow_dx(iid): return da.TREE_CELL_PAD + app._tree_font.measure(app._arrow_pads()["none"] * app._arrow_rows[iid][0]) + 4
def is_open(path): return any(k[1] == path for k in app.expanded)
def key(k):
    tree.focus_force(); app.update(); tree.event_generate(k); app.update()

# a folder row shows the arrow; a click on it expands the folder in place
row_big = iid_of(big, top=True)
assert row_big in app._arrow_rows and name(row_big).startswith("▸"), name(row_big)
rows_before = len(tree.get_children())
click(row_big, "name", arrow_dx(row_big))
assert is_open(big) and not app.checked and not opened
ids = list(tree.get_children()); at = ids.index(iid_of(big, top=True))
kids = [app.iid_rows[i].path for i in ids[at + 1:at + 4]]
assert kids == [sub, c_bin, locked], kids                       # right below, largest first
assert name(iid_of(big, top=True)).startswith("▾")
pads = app._arrow_pads()
assert all(name(i).startswith(pads["none"]) for i in ids[at + 1:at + 5])  # indented
rest = ids[at + 4]
assert rest not in app.iid_rows and "other" in tree.item(rest, "tags") and da.t("map_other") in name(rest)
assert tree.set(rest, "check") == "" and app.iid_rows[ids[at + 2]].info == app._type_label(c_bin)
print("expand OK:", len(tree.get_children()) - rows_before, "rows added")

# a click on the name text itself does not toggle; double-click on the arrow does not open the folder
click(iid_of(big, top=True), "name", tree.bbox(iid_of(big, top=True), "name")[2] - 10)
assert is_open(big)
x, y, w, h = tree.bbox(iid_of(big, top=True), "name")
app._on_tree_double_click(types.SimpleNamespace(x=x + arrow_dx(iid_of(big, top=True)), y=y + h // 2))
assert not opened and not is_open(big)  # the second click of a double click closes it again

# quick clicks on the arrow without moving the mouse: each one opens or closes the folder
x, y, w, h = tree.bbox(iid_of(big, top=True), "name")
for n, when in enumerate(range(200000, 201000, 150)):  # 150 ms apart: Tk pairs them into double clicks
    tree.event_generate("<ButtonPress-1>", x=x + arrow_dx(iid_of(big, top=True)), y=y + h // 2, time=when)
    tree.event_generate("<ButtonRelease-1>", x=x + arrow_dx(iid_of(big, top=True)), y=y + h // 2, time=when + 20)
    app.update()
    assert is_open(big) == (n % 2 == 0), n
assert not opened
if not is_open(big):
    click(iid_of(big, top=True), "name", arrow_dx(iid_of(big, top=True)))
assert is_open(big)

# a child row is checked by its check box, and the expansion survives the re-render
click(iid_of(c_bin), "check")
assert list(app.checked) == [c_bin] and is_open(big) and iid_of(c_bin)
# the summary line can't be checked by click, Space, the menu or "check all"
rest = next(i for i in tree.get_children() if i not in app.iid_rows)
click(rest, "check"); assert list(app.checked) == [c_bin]
tree.selection_set(rest); tree.focus(rest); app._toggle_selected_rows(); assert list(app.checked) == [c_bin]
assert app._current_entry() is None
# a protected child can't be checked, alone or with "check all"
click(iid_of(locked), "check"); assert locked not in app.checked
assert "block" in tree.item(iid_of(locked), "tags")
app._check_all_visible(); assert locked not in app.checked and c_bin in app.checked and sub in app.checked
app._uncheck_all()

# parent + child checked: counted once in the bottom bar and in what would be deleted
shown = []; real_set = app.lbl_selected.set
app.lbl_selected.set = lambda text: (shown.append(text), real_set(text))
app._toggle_entries([(big, app.iid_rows[iid_of(big, top=True)].size, True)])
app._toggle_entries([(c_bin, 4 * da.MB, False)])
size_big = app.checked[big][0]
assert app._dedupe_checked() == [big] and shown[-1] == da.tn("items_fmt", 1, size=da.human_size(size_big)), shown[-1]
app._uncheck_all()
print("checks OK")

# keyboard: Right expands the focused folder, Left collapses it
tree.focus(iid_of(sub)); key("<Right>")
assert is_open(sub) and tree.focus() and app.iid_rows[tree.focus()].path == sub
ids = list(tree.get_children()); at = ids.index(iid_of(sub))
assert app.iid_rows[ids[at + 1]].path == os.path.join(sub, "a.bin")
assert name(ids[at + 1]).startswith(pads["none"] * 2)
key("<Left>"); assert not is_open(sub)
key("<Right>"); assert is_open(sub)
# the same folder is also listed on its own: that copy stays closed, and opens and closes on its own
top_sub = iid_of(sub, top=True)
assert name(top_sub).startswith("▸") and (sub, sub) not in app.expanded and (big, sub) in app.expanded
click(top_sub, "name", arrow_dx(top_sub)); assert {(sub, sub), (big, sub)} <= app.expanded
click(iid_of(sub, top=True), "name", arrow_dx(iid_of(sub, top=True)))
assert (sub, sub) not in app.expanded and (big, sub) in app.expanded

# a checked child file is deleted and its row disappears; the parent stays expanded
click(iid_of(b_bin), "check"); assert list(app.checked) == [b_bin]
app._delete_checked(True); pump(lambda: app.busy is None)
assert not os.path.exists(b_bin) and not app.checked and is_open(sub)
assert all(r.path != b_bin for r in app.iid_rows.values())
# an expanded child folder that is deleted is dropped from the expanded set, with its rows
app._toggle_entries([(sub, app.iid_rows[iid_of(sub)].size, True)])
app._delete_checked(True); pump(lambda: app.busy is None)
assert not os.path.exists(sub) and not is_open(sub)
assert all(not r.path.startswith(sub) for r in app.iid_rows.values())
print("delete OK")

# collapsing removes the children
click(iid_of(big, top=True), "name", arrow_dx(iid_of(big, top=True)))
assert not is_open(big) and len(tree.get_children()) == len(app._view_rows())

# Arabic: the table keeps the English layout, so the same arrow, keys and click target
app._on_language("العربية"); pump(timeout=0.3); tree = app.tree
row_big = iid_of(big, top=True)
assert name(row_big).startswith("▸")
tree.focus(row_big); key("<Right>"); assert is_open(big)
key("<Left>"); assert not is_open(big)
click(iid_of(big, top=True), "name", arrow_dx(iid_of(big, top=True))); assert is_open(big)
app._on_language("English"); pump(timeout=0.3)
assert is_open(big)                                       # kept across the language switch

# a new scan starts with everything collapsed
app._start_scan(); assert not app.expanded
pump(lambda: app.busy is None)
app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("EXPAND OK")
