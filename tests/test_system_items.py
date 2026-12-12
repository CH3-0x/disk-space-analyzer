"""Big Windows system files and WSL / Docker disks are named and explained when picked in the list: the
hibernation file, virtual memory, the component store, the installer cache. A WSL disk shows its Linux distro's
name, Docker's own WSL disk counts as Docker, and a button copies the steps to shrink the disk (the app runs
none of them). Windows and Linux."""
import time, types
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
    ("C:\\Users\\x\\AppData\\Local\\Docker\\wsl\\main\\ext4.vhdx", False, "docker"),  # Docker's, not a distro of yours
    ("C:\\Users\\x\\AppData\\Local\\Docker\\wsl\\disk\\docker_data.vhdx", False, "docker"),
    ("C:\\Users\\x\\AppData\\Local\\Packages\\CanonicalGroup\\LocalState\\ext4.vhdx", False, "wsl"),
]
real_disks = da.wsl_disks
ubuntu, docker_disk = "D:\\WSL\\Ubuntu\\linux.vhdx", "D:\\WSL\\DD\\ext4.vhdx"
da.wsl_disks = lambda: {da._known_form(ubuntu): "Ubuntu-24.04", da._known_form(docker_disk): "docker-desktop"}
cases += [(ubuntu, False, "wsl"), (docker_disk, False, "docker")]  # from the registry, whatever the file is called
for path, is_dir, want in cases:
    assert da.identify(path, is_dir) == want, (path, da.identify(path, is_dir), want)
for lang in ("ar", "en"):
    da.set_language(lang)
    for key in ("hiberfil", "pagefile", "winsxs", "win_installer"):
        assert da.t(f"kf_{key}_t") and da.t(f"kf_{key}_d"), key
    assert "powercfg /h /type reduced" in da.t("kf_hiberfil_d")
print("identify OK:", len(cases), "cases")

# 2) the steps name the distro and the disk; a disk that shrinks by itself (sparse) needs no diskpart
da.set_language("en")
steps = da.vhd_steps(ubuntu, "wsl")
assert "Ubuntu-24.04" in steps and f'select vdisk file="{ubuntu}"' in steps and "wsl --shutdown" in steps, steps
assert "wsl --export Ubuntu-24.04" in steps
assert f'select vdisk file="{docker_disk}"' in da.vhd_steps(docker_disk, "docker")
assert "docker system prune" in da.vhd_steps(docker_disk, "docker")
real_stat = da.os.stat
da.os.stat = lambda path, *a, **k: types.SimpleNamespace(st_file_attributes=0x200)
try:
    sparse = da.vhd_steps(ubuntu, "wsl")
finally:
    da.os.stat = real_stat
assert "diskpart" not in sparse and "fstrim" in sparse and "wsl --shutdown" in sparse, sparse
print("steps OK")

# 3) in the app: picking the disk shows its distro and the copy button; a system file has no button
app = da.DiskAnalyzerApp(); app.update()


def pump(seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.update(); time.sleep(0.02)


for lang in ("English", "العربية"):
    app._on_language(lang); pump()
    app._about_key, app._about_path = "wsl", ubuntu
    app._update_legend(); pump()
    assert app.about_title._text == f"{da.t('kf_wsl_t')}: Ubuntu-24.04", app.about_title._text
    shown = app.about_steps.cget("text")  # on Linux, Arabic is stored already reordered for display
    assert app.about_steps.winfo_manager() == "pack" and shown in (da.t("about_steps"), da.visual(da.t("about_steps")))
    app.about_steps.invoke()
    assert app.clipboard_get() == da.vhd_steps(ubuntu, "wsl")
    assert app._status[0] == "status_steps"
    app._about_key, app._about_path = "hiberfil", "C:\\hiberfil.sys"
    app._update_legend(); pump()
    assert app.about_title._text == da.t("kf_hiberfil_t") and app.about_steps.winfo_manager() == ""
    print(f"{lang}: about line OK")
# 4) every known item's line (title, text, button) fits the list at the smallest window size
w, h = app.tk.splitlist(app.tk.call("wm", "minsize", app._w))
app.geometry(f"{w}x{h}"); app._set_view("files"); pump(0.6)
for lang in ("English", "العربية"):
    app._on_language(lang); pump()
    room = app.legend.master.winfo_width() - 2 * 12
    for key, _ in da.KNOWN_ITEMS:
        app._about_key, app._about_path = key, ubuntu
        app._update_legend(); app.update_idletasks()
        need = app.about_title.winfo_reqwidth() + app.about_desc.winfo_reqwidth() + 20
        if app.about_steps.winfo_manager():
            need += app.about_steps.winfo_reqwidth() + 8
        assert need <= room, (lang, key, need, room)
    print(f"{lang}: {len(da.KNOWN_ITEMS)} known items fit in {room}px")
app.destroy()
da.wsl_disks = real_disks
print("SYSTEM ITEMS OK")
