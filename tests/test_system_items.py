"""Big Windows system files are named and explained when picked in the list: the hibernation file, virtual
memory, the component store, the installer cache, and their lines fit the window. Windows and Linux."""
import time
from _common import da

# 1) what each path is
cases = [
    ("C:\\hiberfil.sys", False, "hiberfil"),
    ("C:\\pagefile.sys", False, "pagefile"),
    ("C:\\swapfile.sys", False, "pagefile"),
    ("D:\\Backup\\hiberfil.sys", False, None),  # only at the root of a drive
    ("C:\\Windows\\WinSxS", True, "winsxs"),
    ("C:\\Windows\\Installer", True, "win_installer"),
    ("C:\\Windows\\WinSxS\\amd64_something", True, None),
]
for path, is_dir, want in cases:
    assert da.identify(path, is_dir) == want, (path, da.identify(path, is_dir), want)
SYSTEM = ("hiberfil", "pagefile", "winsxs", "win_installer")
for lang in ("ar", "en"):
    da.set_language(lang)
    for key in SYSTEM:
        assert da.t(f"kf_{key}_t") and da.t(f"kf_{key}_d"), key
    assert "powercfg /h /type reduced" in da.t("kf_hiberfil_d")
print("identify OK:", len(cases), "cases")

# 2) each line (title and text) fits the list at the smallest window size
app = da.DiskAnalyzerApp(); app.update()


def pump(seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.update(); time.sleep(0.02)


w, h = app.tk.splitlist(app.tk.call("wm", "minsize", app._w))
app.geometry(f"{w}x{h}"); app._set_view("files"); pump(0.6)
for lang in ("English", "العربية"):
    app._on_language(lang); pump()
    room = app.legend.master.winfo_width() - 2 * 12
    for key in SYSTEM:
        app._about_key = key
        app._update_legend(); app.update_idletasks()
        assert app.about_title._text == da.t(f"kf_{key}_t")
        need = app.about_title.winfo_reqwidth() + app.about_desc.winfo_reqwidth() + 20
        assert need <= room, (lang, key, need, room)
    print(f"{lang}: {len(SYSTEM)} system items fit in {room}px")
app.destroy()
print("SYSTEM ITEMS OK")
