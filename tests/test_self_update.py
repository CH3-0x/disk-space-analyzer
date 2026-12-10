"""The Windows app updating itself: only the published file is installed, the files are swapped in place
(or all put back), the old version's files go once the new one has started, and nothing else is touched.
Runs on a fake app folder; the internet is never reached."""
import hashlib, io, json, os, shutil, sys, tempfile, time, urllib.request, zipfile
from _common import da

IS_WIN = os.name == "nt"
tmp = tempfile.mkdtemp(prefix="dsa_upd_")
DL = da.RELEASES_DOWNLOAD + "v9.0.0/DiskSpaceAnalyzer-v9.0.0-windows.zip"


def release_zip(files: dict, root="DiskSpaceAnalyzer", sep="\\") -> bytes:
    """A release zip as Windows PowerShell makes it: backslashes in the names."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for rel, data in files.items():
            z.writestr(root + sep + rel.replace("/", sep), data)
    return buf.getvalue()


NEW = {"DiskSpaceAnalyzer.exe": b"new exe", "_internal/a.dll": b"new a", "_internal/new/b.dll": b"new b"}
OLD = {"DiskSpaceAnalyzer.exe": b"old exe", "_internal/a.dll": b"old a", "_internal/gone/c.pyd": b"old c"}
ZIP = release_zip(NEW)
ASSET = {"url": DL, "size": len(ZIP), "sha256": hashlib.sha256(ZIP).hexdigest()}


def make_app(name="app") -> str:
    folder = os.path.join(tmp, name)
    for rel, data in OLD.items():
        os.makedirs(os.path.dirname(os.path.join(folder, rel)), exist_ok=True)
        open(os.path.join(folder, rel), "wb").write(data)
    open(os.path.join(folder, "my notes.txt"), "wb").write(b"mine")  # not the app's: never touched
    return folder


def contents(folder) -> dict:
    out = {}
    for root, _d, names in os.walk(folder):
        for n in names:
            p = os.path.join(root, n)
            out[os.path.relpath(p, folder).replace("\\", "/")] = open(p, "rb").read()
    return out


# fake internet: answers are queued here; any other address fails the test
answers, asked = [], []


def fake_urlopen(request, timeout=None):
    url = request.full_url
    asked.append(url)
    assert url in (da.RELEASES_API, DL), url
    answer = answers.pop(0)
    if isinstance(answer, Exception):
        raise answer
    return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())


urllib.request.urlopen = fake_urlopen


def api(tag="v9.0.0", **asset):
    item = {"name": "DiskSpaceAnalyzer-v9.0.0-windows.zip", "browser_download_url": DL, "size": len(ZIP),
            "digest": "sha256:" + ASSET["sha256"]}
    item.update(asset)
    return {"tag_name": tag, "assets": [item]}


# 1) only a file that can be checked, from this project's releases, is offered for installing
answers.append(api())
assert da.fetch_latest_release() == ("v9.0.0", ASSET)
for bad in ({"digest": None}, {"digest": "md5:abc"}, {"browser_download_url": "https://evil.example/x.zip"},
            {"size": da.UPDATE_MAX + 1}, {"name": "DiskSpaceAnalyzer-v9.0.0-linux.tar.gz"}):
    answers.append(api(**bad))
    assert da.fetch_latest_release() == ("v9.0.0", None), bad
print("release: only a checkable Windows file")

# 2) the download must be exactly the published file
dest = os.path.join(tmp, "dl.zip")
answers.append(ZIP)
da.download_update(ASSET, dest)
assert open(dest, "rb").read() == ZIP
for wrong in (ZIP[:-1] + b"x", ZIP + b"extra", ZIP[:100]):
    answers.append(wrong)
    try:
        da.download_update(ASSET, dest)
        raise AssertionError("accepted a wrong file")
    except da.UpdateError as exc:
        assert exc.key == "upd_err_hash"
print("download: checked against the published SHA-256")

# 3) the swap: new files in place, old ones renamed and listed, nothing else touched
app_dir = make_app()
open(dest, "wb").write(ZIP)
da.apply_update(dest, app_dir)
now = contents(app_dir)
for rel, data in NEW.items():
    assert now[rel] == data, rel
assert now["my notes.txt"] == b"mine"
assert now["DiskSpaceAnalyzer.exe.old"] == b"old exe" and now["_internal/gone/c.pyd.old"] == b"old c"
listed = json.load(open(da._update_journal(app_dir)))
assert sorted(p.replace("\\", "/") for p in listed) == sorted(rel + ".old" for rel in OLD), listed

# ...and once the new version has started, the old files and the folders they leave empty are gone
assert da.finish_update(app_dir) == 0
assert contents(app_dir) == {**NEW, "my notes.txt": b"mine"}, contents(app_dir)
assert not os.path.exists(os.path.join(app_dir, "_internal", "gone"))
assert not os.path.exists(os.path.join(app_dir, da.UPDATE_DIR))
print("swap: new files in place, old ones deleted after the start")

# 4) a failure half way puts everything back as it was
app_dir = make_app("app2")
before = contents(app_dir)
real_replace, calls = os.replace, []


def failing_replace(a, b):
    calls.append(a)
    if len(calls) == 2:
        raise PermissionError("in use")
    return real_replace(a, b)


da.os.replace = failing_replace
try:
    da.apply_update(dest, app_dir)
    raise AssertionError("no error")
except da.UpdateError as exc:
    assert exc.key == "upd_err_files"
finally:
    da.os.replace = real_replace
after = {k: v for k, v in contents(app_dir).items() if not k.startswith(da.UPDATE_DIR)}
assert after == before, after

# a damaged or tampered package changes nothing either
for bad in (b"not a zip", release_zip({"../../evil.exe": b"x", **NEW}), release_zip({"readme.txt": b"x"})):
    open(dest, "wb").write(bad)
    try:
        da.apply_update(dest, app_dir)
        raise AssertionError("accepted a bad package")
    except da.UpdateError as exc:
        assert exc.key == "upd_err_bad", exc.key
    assert {k: v for k, v in contents(app_dir).items() if not k.startswith(da.UPDATE_DIR)} == before
assert not os.path.exists(os.path.join(tmp, "evil.exe"))
print("failures: everything put back")

# 5) an old file still in use is deleted at a later start; only files the update renamed are ever deleted
if IS_WIN:
    app_dir = make_app("app3")
    open(dest, "wb").write(ZIP)
    da.apply_update(dest, app_dir)
    held = open(os.path.join(app_dir, "DiskSpaceAnalyzer.exe.old"), "rb")  # the old app is still closing
    assert da.finish_update(app_dir) == 1
    held.close()
    assert da.finish_update(app_dir) == 0 and "DiskSpaceAnalyzer.exe.old" not in contents(app_dir)
os.makedirs(os.path.join(app_dir, da.UPDATE_DIR), exist_ok=True)
da._save_journal(app_dir, ["my notes.txt", "../outside.old", "_internal/a.dll"])
open(os.path.join(tmp, "outside.old"), "wb").write(b"x")
da.finish_update(app_dir)
assert os.path.exists(os.path.join(app_dir, "my notes.txt")) and os.path.exists(os.path.join(tmp, "outside.old"))
assert os.path.exists(os.path.join(app_dir, "_internal", "a.dll"))
print("clean-up: retried later, never outside what the update renamed")

# ---- in the window ----------------------------------------------------------------------------------
shown, opened, restarts, started = [], [], [], []


class Dialogs:
    answer = True

    def showinfo(self, title, message="", **kw):
        shown.append(("info", message))

    def askyesno(self, title, message="", **kw):
        shown.append(("ask", message))
        return self.answer


da.dialogs = Dialogs()
da.webbrowser.open = opened.append
app_dir = make_app("app4")
da.self_update_dir = lambda: app_dir  # as if this were the Windows app in app4
app = da.DiskAnalyzerApp(); app.withdraw(); app._on_language("English")
app._ask_restart = lambda new: restarts.append(new) or False  # "Later"


def pump(cond, timeout=20):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        app.update(); time.sleep(0.02)
    assert cond()


# 6) "Yes": downloaded, checked, installed; then «completed successfully» with Restart / Later
answers[:] = [api(), ZIP]
asked.clear()
app.update_btn.invoke()
pump(lambda: restarts)
assert shown[-1][0] == "ask" and "Download and install" in shown[-1][1]
assert asked == [da.RELEASES_API, DL] and restarts == ["9.0.0"] and app.busy is None
assert contents(app_dir)["DiskSpaceAnalyzer.exe"] == b"new exe"
assert app._status == ("status_upd_done", {"new": "9.0.0"})
assert not os.path.exists(os.path.join(app_dir, da.UPDATE_DIR, "update.zip"))

# pressing the button again offers the restart without going online
asked.clear()
app.update_btn.invoke(); app.update()
assert asked == [] and restarts == ["9.0.0", "9.0.0"]

# 7) a download that does not match: nothing changes, and the page is offered instead
app_dir = make_app("app5")
before = contents(app_dir)
app._updated_to = None
shown.clear()
answers[:] = [api(), ZIP[:-1] + b"x"]
Dialogs.answer = False
app.update_btn.invoke()
pump(lambda: len(shown) == 1)
Dialogs.answer = True
app._start_update("9.0.0", ASSET, app_dir)  # the user said "Yes" to installing
pump(lambda: app.busy is None and len(shown) == 2)
assert shown[-1][0] == "ask" and "did not complete" in shown[-1][1] and "does not match" in shown[-1][1]
assert opened == [da.RELEASES_PAGE] and app._updated_to is None
assert {k: v for k, v in contents(app_dir).items() if not k.startswith(da.UPDATE_DIR)} == before

# 8) the real «completed successfully» window: Later / Escape answers False
real_ask = da.DiskAnalyzerApp._ask_restart
seen = []


def press(label):
    """Click the dialog's button with this text once the dialog is on screen."""
    wins = [w for w in app.winfo_children() if isinstance(w, da.ctk.CTkToplevel) and w.winfo_viewable()]
    if not wins:
        app.after(100, lambda: press(label))
        return
    def buttons(w):
        for c in w.winfo_children():
            yield from ([c] if isinstance(c, da.ctk.CTkButton) else buttons(c))
    texts = [b.cget("text") for b in buttons(wins[0])]
    seen.append(texts)
    next(b for b in buttons(wins[0]) if b.cget("text") == label).invoke()


app.deiconify()
app.after(100, lambda: press("Later"))
assert real_ask(app, "9.0.0") is False
app.after(100, lambda: press("Restart the app"))
assert real_ask(app, "9.0.0") is True
assert seen[0] == ["Restart the app", "Later"], seen

# 9) Restart starts the app again as a fresh program and closes this one
da.subprocess.Popen = lambda args, **kw: started.append((args, kw))
app._updated_to = "9.0.0"
app._restart()
assert started[0][0] == [sys.executable] and started[0][1]["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
try:
    app.winfo_exists()
    raise AssertionError("the old app is still open")
except Exception as exc:
    assert "destroyed" in str(exc) or "application has been destroyed" in str(exc), exc

shutil.rmtree(tmp, ignore_errors=True)
print("SELF UPDATE OK")
