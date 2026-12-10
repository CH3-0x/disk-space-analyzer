"""Folder rows show the app's folder icon: in place on every visible folder row, lighter on a selected row,
following the rows when they scroll, and a click on the icon acts on the row under it. Windows and Linux."""
import os, shutil, tempfile, time
from _common import da

tmp = tempfile.mkdtemp(prefix="dsa_icons_")
for i in range(40):  # enough folders to scroll
    p = os.path.join(tmp, f"folder{i:02d}", "inner", "f.bin")
    os.makedirs(os.path.dirname(p))
    open(p, "wb").write(os.urandom(da.MB + i * 1000))
open(os.path.join(tmp, "loose.bin"), "wb").write(os.urandom(3 * da.MB))


class Auto:
    def __getattr__(self, n):
        return lambda title, msg="", **kw: True


da.dialogs = Auto()
opened = []
da.reveal_in_file_manager = opened.append
app = da.DiskAnalyzerApp(); app.geometry("1200x700"); app.update()
app._on_language("English")


def pump(seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.update(); time.sleep(0.02)


app.path_var.set(tmp); app._start_scan()
while app.busy:
    pump(0.1)
app._set_view("folders"); pump()
tree = app.tree
normal, selected, size = app._folder_images()


def shown():
    """{row: label} for every icon on screen, found by where it sits."""
    out = {}
    for label in app._icon_labels:
        if label.winfo_manager() != "place":
            continue
        x, y = label.winfo_x(), label.winfo_y()
        out[tree.identify_row(y + size // 2)] = label
    return out


def visible_folder_rows():
    return [i for i in tree.get_children() if i in app._icon_rows and tree.bbox(i, "name")]


# 1) every visible folder row has its icon, inside the name cell, before the name
icons = shown()
assert icons and set(icons) == set(visible_folder_rows()), (len(icons), len(visible_folder_rows()))
for iid, label in icons.items():
    x, y, w, h = tree.bbox(iid, "name")
    assert x <= label.winfo_x() and label.winfo_x() + size <= x + w
    assert str(label.cget("image")) == str(normal)
    assert app.iid_rows[iid].is_dir
assert tree.set(next(iter(icons)), "name").strip()  # the name is still there, after the icon's blank

# 2) a selected row shows the lighter icon on the selection colour; a ticked row keeps the tick colour
colors = da.TREE_COLORS[da.ctk.get_appearance_mode()]
first = next(iter(icons))
tree.selection_set(first); pump()
label = shown()[first]
assert str(label.cget("image")) == str(selected) and label.cget("bg") == colors["sel"]
tree.selection_set(()); pump()
app._toggle_entries([(app.iid_rows[first].path, app.iid_rows[first].size, True)]); pump()
ticked = next(i for i in tree.get_children() if i in app.iid_rows and app.iid_rows[i].path in app.checked)
assert shown()[ticked].cget("bg") == colors["checked"]
app._uncheck_all(); pump()

# 3) scrolling moves the icons with the rows
tree.yview_moveto(1.0); pump()
icons = shown()
assert icons and set(icons) == set(visible_folder_rows())
assert first not in icons  # the first row scrolled out of sight, and its icon with it
tree.yview_moveto(0.0); pump()

# 4) the icon acts like its row: a click selects it, a double click opens its folder, a right click its menu
target = next(iter(shown()))
label = shown()[target]
label.event_generate("<ButtonPress-1>", x=2, y=2); pump()
assert tree.selection() == (target,), tree.selection()
popped = []
app.context_menu.tk_popup = lambda *a: popped.append(a)
label.event_generate("<Button-3>", x=2, y=2, rootx=10, rooty=10); pump()
assert popped
for when in (50000, 50100):  # two presses close together: Tk makes them a double click
    label.event_generate("<ButtonPress-1>", x=2, y=2, time=when)
    label.event_generate("<ButtonRelease-1>", x=2, y=2, time=when + 10)
pump()
assert opened, "double click on the icon did not open the folder"

# 5) the light theme recolours the icons' background
app.theme_switch.deselect(); app._toggle_theme(); pump()
light = da.TREE_COLORS["Light"]
tree.selection_set(()); pump()
assert all(l.cget("bg") in (light["bg"], light["odd"], light["grp_b"]) for l in shown().values())

# 6) no icons where there are no folder rows, and none when the column is too narrow for them
app._set_view("files"); app.filter_seg.set(app.filter_seg.cget("values")[0]); pump()
assert all(app.iid_rows[i].is_dir is False for i in shown()) and not any(
    i in app._icon_rows for i in shown())
app._set_view("folders"); pump()
tree.column("name", width=12, stretch=False)
tree.event_generate("<ButtonRelease-1>", x=1, y=1); pump()  # as after dragging the column's edge
assert not shown()

app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("FOLDER ICONS OK")
