"""A whole-drive scan says how much used space it could not see (protected folders, restore points...), under the
drive bar of "Free up space", from 1 GB up, in both languages, with a link to Windows' storage settings on Windows.
A folder scan says nothing. Windows and Linux."""
import os, queue, shutil, tempfile, threading, time
from _common import da

tmp = tempfile.mkdtemp(prefix="dsa_unseen_")
with open(os.path.join(tmp, "data.bin"), "wb") as fh:
    fh.write(os.urandom(2 * da.MB))


def scan_info():
    q, stop = queue.Queue(), threading.Event()
    worker = da.ScanWorker(tmp, q, stop)
    worker.start(); worker.join(60)
    while True:
        kind, *rest = q.get(timeout=5)
        if kind == "done":
            return rest[0]


assert scan_info()["unseen"] == 0  # a folder, not a drive

# pretend the folder is a whole drive whose used space is larger than what the scan finds
real_usage, real_root = shutil.disk_usage, da.is_drive_root
extra = {"bytes": 3 * da.GB}


def fake_usage(path):
    found = 2 * da.MB
    return real_usage(path)._replace(total=100 * da.GB, used=found + extra["bytes"], free=50 * da.GB)


shutil.disk_usage, da.is_drive_root = fake_usage, (lambda path: True)
try:
    assert scan_info()["unseen"] == 3 * da.GB

    app = da.DiskAnalyzerApp(); app.update()
    w, h = app.tk.splitlist(app.tk.call("wm", "minsize", app._w))  # it fits the smallest window too
    app.geometry(f"{w}x{h}")

    def pump(seconds=0.4):
        end = time.time() + seconds
        while time.time() < end:
            app.update(); time.sleep(0.02)

    def notes():
        found, todo = [], list(app.summary_view.winfo_children())
        while todo:
            widget = todo.pop()
            todo.extend(widget.winfo_children())
            if isinstance(widget, da.RtlText):
                found.append(widget)
        return found

    for lang in ("English", "العربية"):
        app._on_language(lang); pump()
        app.path_var.set(tmp); app._start_scan()
        while app.busy:
            pump(0.1)
        app._set_view("summary"); pump(0.6)
        expected = da.t("bar_unseen" if da.IS_WIN else "bar_unseen_linux", size=da.human_size(3 * da.GB))
        shown = [w for w in notes() if w._text == expected]
        assert len(shown) == 1, [w._text for w in notes()][:8]
        assert shown[0].winfo_reqwidth() <= app.summary_view.winfo_width(), lang
        # Windows: a link under it opens Settings → Storage, which breaks this space down without admin rights
        links = [w for w in shown[0].master.winfo_children()
                 if isinstance(w, da.ctk.CTkButton) and w.cget("text") == da.t("bar_unseen_link")]
        assert len(links) == (1 if da.IS_WIN else 0), lang
        if links:
            opened = []
            real_open, da.os.startfile = da.os.startfile, opened.append
            try:
                links[0].invoke()
            finally:
                da.os.startfile = real_open
            assert opened == ["ms-settings:storagesense"], opened
        print(f"{lang}: {shown[0].winfo_reqwidth()}px of {app.summary_view.winfo_width()}px, link {len(links)}")

    extra["bytes"] = da.GB // 2  # under UNSEEN_MIN: not worth a line
    app.path_var.set(tmp); app._start_scan()
    while app.busy:
        pump(0.1)
    app._set_view("summary"); pump(0.6)
    assert app.scan_info["unseen"] == da.GB // 2
    start = da.t("bar_unseen" if da.IS_WIN else "bar_unseen_linux", size="")[:12]
    assert not any(w._text.startswith(start) for w in notes()), [w._text for w in notes()]
    app.destroy()
finally:
    shutil.disk_usage, da.is_drive_root = real_usage, real_root

shutil.rmtree(tmp, ignore_errors=True)
print("UNSEEN SPACE OK")
