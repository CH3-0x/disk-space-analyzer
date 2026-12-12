"""Under the unseen-space note, a whole-drive scan names, in a card, the known places it was not allowed to open
(restore points, the search index...): those the user can shrink first, then after a gap those to leave, each with
what it is and what to do, the texts in one column. It counts the other folders. A folder it could not open for another
reason is not listed. Every line fits the smallest window, in both languages. Windows and Linux."""
import os, queue, shutil, tempfile, threading, time
from _common import da

# 1) what each folder is
paths = [r"C:\System Volume Information", r"C:\ProgramData\Microsoft\Search\Data", r"C:\Program Files\WindowsApps",
         r"C:\Windows\ServiceProfiles\NetworkService", r"C:\$Recycle.Bin\S-1-5-18", r"C:\Users\Guest", r"C:\Recovery",
         r"C:\ProgramData\Microsoft\Windows\WER\ReportArchive\AppCrash_1", r"C:\ProgramData\Microsoft\Windows\WER\x",
         r"C:\Config.Msi", r"C:\Users\Guest\AppData\Local\x", r"D:\Data\System Volume Information"]
places, others = da.locked_places(paths)
assert places == [k for k, _ in da.LOCKED_PLACES], places  # all of them, once each, in the list's order
assert others == 3, others  # Config.Msi, a folder inside a user's home, a folder named like one deeper down
assert da.locked_places([]) == ([], 0)
for lang in ("ar", "en"):
    da.set_language(lang)
    for key, _ in da.LOCKED_PLACES:
        assert da.t(f"locked_{key}_t") and da.t(f"locked_{key}_d"), key
print("places OK")

# 2) the scan keeps the folders it was not allowed to open, and only those
tmp = tempfile.mkdtemp(prefix="dsa_locked_")
for name in ("open", "locked", "gone"):
    os.makedirs(os.path.join(tmp, name))
    with open(os.path.join(tmp, name, "data.bin"), "wb") as fh:
        fh.write(os.urandom(64 * 1024))
real_scandir, real_windir = da.os.scandir, da._WinDir


def guarded(real):
    def opener(path, *args, **kwargs):
        name = os.path.basename(str(path))
        if name == "locked":
            raise PermissionError(13, "Access is denied", str(path))
        if name == "gone":
            raise FileNotFoundError(2, "No such folder", str(path))
        return real(path, *args, **kwargs)
    return opener


def scan_info():
    q, stop = queue.Queue(), threading.Event()
    worker = da.ScanWorker(tmp, q, stop)
    worker.start(); worker.join(60)
    while True:
        kind, *rest = q.get(timeout=5)
        if kind == "done":
            return rest[0]


da.os.scandir, da._WinDir = guarded(real_scandir), guarded(real_windir)
try:
    info = scan_info()
finally:
    da.os.scandir, da._WinDir = real_scandir, real_windir
assert info["denied"] == [os.path.join(tmp, "locked")], info["denied"]
assert info["errors"] == 2, info["errors"]
print("scan OK")

# 3) the lines under the note, at the smallest window size
real_usage, real_root = shutil.disk_usage, da.is_drive_root
shutil.disk_usage = lambda path: real_usage(path)._replace(total=100 * da.GB, used=20 * da.GB, free=80 * da.GB)
da.is_drive_root = lambda path: True
try:
    app = da.DiskAnalyzerApp(); app.update()
    w, h = app.tk.splitlist(app.tk.call("wm", "minsize", app._w))
    app.geometry(f"{w}x{h}")

    def pump(seconds=0.4):
        end = time.time() + seconds
        while time.time() < end:
            app.update(); time.sleep(0.02)

    def texts():
        found, todo = [], list(app.summary_view.winfo_children())
        while todo:
            widget = todo.pop()
            todo.extend(widget.winfo_children())
            if isinstance(widget, da.RtlText):
                found.append(widget)
        return found

    app.path_var.set(tmp); app._start_scan()
    while app.busy:
        pump(0.1)
    for lang in ("English", "العربية"):
        app._on_language(lang); pump()
        app.scan_info["denied"] = paths
        app._set_view("summary"); app._render_summary(); pump(0.6)
        shown = {x._text: x for x in texts()}
        room = app.summary_view.winfo_width()
        for key, _ in da.LOCKED_PLACES:
            title = shown[da.t(f"locked_{key}_t")]
            assert da.t(f"locked_{key}_d") in shown, (lang, key)
            assert title.master.winfo_reqwidth() <= room, (lang, key, title.master.winfo_reqwidth(), room)
        # a card with a heading, what the user can shrink first, then after a gap what to leave, in one column
        assert da.t("locked_head") in shown, lang
        rows = {key: int(shown[da.t(f"locked_{key}_t")].grid_info()["row"]) for key, _ in da.LOCKED_PLACES}
        first_leave = min(r for k, r in rows.items() if k not in da.LOCKED_SHRINK)
        assert all((rows[k] < first_leave) == (k in da.LOCKED_SHRINK) for k in rows), (lang, rows)
        gaps = {k: str(shown[da.t(f"locked_{k}_t")].grid_info()["pady"]) for k in rows}
        assert [k for k, g in gaps.items() if g not in ("0", "0 0")] == \
            [k for k in rows if rows[k] == first_leave], (lang, gaps)
        starts = {shown[da.t(f"locked_{k}_d")].winfo_x() + (shown[da.t(f"locked_{k}_d")].winfo_width()
                                                            if da.is_rtl() else 0) for k, _ in da.LOCKED_PLACES}
        assert len(starts) == 1, (lang, starts)
        more = shown[da.t("locked_more", n="3")]
        assert more.winfo_reqwidth() <= room, lang
        widest = max(shown[da.t(f"locked_{k}_t")].master.winfo_reqwidth() for k, _ in da.LOCKED_PLACES)
        print(f"{lang}: {len(da.LOCKED_PLACES)} places, widest {widest}px of {room}px")

        # only unknown folders: a count, no names
        app.scan_info["denied"] = [r"C:\Config.Msi", r"C:\Users\Guest\AppData\Local\x"]
        app._render_summary(); pump(0.3)
        shown = [x._text for x in texts()]
        assert da.t("locked_count", n="2") in shown, shown
        assert not any(da.t(f"locked_{k}_t") in shown for k, _ in da.LOCKED_PLACES)

        # nothing it could not open, or results from before (no list kept): no lines
        app.scan_info["denied"] = []
        app._render_summary(); pump(0.3)
        none = sorted(x._text for x in texts())
        del app.scan_info["denied"]
        app._render_summary(); pump(0.3)
        assert sorted(x._text for x in texts()) == none, none
        assert len(none) == len(shown) - 1, (none, shown)
    app.destroy()
finally:
    shutil.disk_usage, da.is_drive_root = real_usage, real_root

shutil.rmtree(tmp, ignore_errors=True)
print("LOCKED PLACES OK")
