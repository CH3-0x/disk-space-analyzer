"""Linux: Arabic display layer and the in-use warning (run under xvfb in Docker)."""
import os, sys, time, shutil, tempfile, subprocess
from _common import da, ROOT

assert da._BIDI is not None, "arabic-reshaper / python-bidi not loaded"

# ---------- Arabic text layer ----------
da.set_language("ar")
assert da.is_rtl()
plain = "Free up space 28 GB"
assert da.visual(plain) == plain, "English must pass through untouched"
v = da.visual("يمكنك توفير ما يصل إلى 28.06 GB")
assert "28.06 GB" in v, v                      # numbers + unit stay one left-to-right block
assert v.index("28.06 GB") < 5, v              # ...at the visual left end of a right-to-left line
v = da.visual("نطاق الفحص (المتاح / الإجمالي)")
assert v[0] == "(" and ")" in v, v   # brackets face the right way: "(" drawn at the left end
assert "\u202a" not in v and "\u202c" not in v
v = da.visual("تم التصدير: /home/demo/report.csv")
assert v.startswith("/home/demo/report.csv"), v   # the path keeps its leading slash, at the left end
assert da.visual(None) is None and da.visual(5) == 5
lines = da.wrap_for_display("كلمة " * 40, 30).split("\n")
assert len(lines) > 3 and all(len(l) <= 30 for l in lines)
print("bidi layer OK")

da.set_language("en")

# ---------- Linux protection ----------
for path, level in [("/mnt/c/Windows/System32", da.BLOCK), ("/media/me/DISK/Windows", da.BLOCK),
                    ("/mnt/c/Program Files/App", da.WARN), ("/mnt/usb/Photos/a.jpg", da.SAFE),
                    ("/tmp", da.BLOCK), ("/root", da.BLOCK), ("/snap/core", da.BLOCK), ("/home", da.BLOCK),
                    ("/run/media/me/USB/a.jpg", da.SAFE)]:
    assert da.check_path_safety(path)[0] == level, (path, da.check_path_safety(path), level)
assert da._mounts_inside("/") and da._mounts_inside("/proc")       # other file systems inside
assert not da._mounts_inside(os.path.dirname(os.path.abspath(__file__)))
# as root every user's folder would look like your own: the app refuses to start
if os.geteuid() == 0:
    run = subprocess.run([sys.executable, "-c", "import disk_analyzer as d; d.main()"], cwd=ROOT,
                         capture_output=True, text=True)
    assert run.returncode != 0 and "not as root" in run.stderr, run.stderr
print("linux protection OK")

# ---------- in-use check ----------
tmp = tempfile.mkdtemp(prefix="dsa_inuse_")
held = os.path.join(tmp, "folder", "open.bin")
free = os.path.join(tmp, "other", "free.bin")
for p in (held, free):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(b"x" * 4096)
holder = subprocess.Popen([sys.executable, "-c",
                           f"f = open({held!r}, 'rb'); import time; print('ready', flush=True); time.sleep(60)"],
                          stdout=subprocess.PIPE, text=True)
assert holder.stdout.readline().strip() == "ready"
# a program started from a file in the folder (like an AppImage in Downloads)
prog = os.path.join(tmp, "apps", "myplayer")
os.makedirs(os.path.dirname(prog)); shutil.copy2(os.path.realpath(sys.executable), prog)
runner = subprocess.Popen([prog, "-c", "import time; print('ready', flush=True); time.sleep(60)"],
                          stdout=subprocess.PIPE, text=True)
assert runner.stdout.readline().strip() == "ready"
try:
    t0 = time.perf_counter()
    apps = da.programs_blocking([(os.path.dirname(held), 4096, True)])
    print("found:", apps, f"in {(time.perf_counter() - t0) * 1000:.0f} ms")
    assert apps and apps[0].startswith("python"), apps
    assert da.programs_blocking([(free, 4096, False)]) == []
    running = da.programs_blocking([(os.path.dirname(prog), 1, True)])
    print("running program:", running); assert running == ["myplayer"], running
    # a link to the folder still finds it (paths compared after resolving links)
    link = os.path.join(tmp, "link"); os.symlink(os.path.dirname(held), link)
    assert da.programs_blocking([(os.path.join(link, "open.bin"), 4096, False)]) == apps

    asked = []
    class Auto:
        answer = False
        def __getattr__(self, name):
            def dialog(title, msg="", **kw):
                asked.append((title, msg)); return Auto.answer if title == da.t("dlg_inuse_title") else True
            return dialog
    da.dialogs = Auto()
    app = da.DiskAnalyzerApp(); app.withdraw()
    app._delete_checked(True, only=(os.path.dirname(held), 4096, True)); app.update()
    titles = [a[0] for a in asked]
    assert da.t("dlg_inuse_title") in titles and app.busy is None and os.path.exists(held), titles
    msg = [m for t_, m in asked if t_ == da.t("dlg_inuse_title")][0]
    assert apps[0] in msg and msg == da.t("dlg_inuse_msg_linux", apps=f"• {apps[0]}"), msg
    asked.clear()
    app._delete_checked(True, only=(free, 4096, False))
    end = time.time() + 10
    while app.busy and time.time() < end: app.update(); time.sleep(0.02)
    assert da.t("dlg_inuse_title") not in [a[0] for a in asked] and not os.path.exists(free)
    app.destroy()
finally:
    for p in (holder, runner):
        p.kill(); p.wait()

# speed: every process on the machine is read once
t0 = time.perf_counter(); da.programs_blocking([("/usr", 0, True)])
print(f"/usr checked in {(time.perf_counter() - t0) * 1000:.0f} ms")
shutil.rmtree(tmp, ignore_errors=True)
print("LINUX OK")
