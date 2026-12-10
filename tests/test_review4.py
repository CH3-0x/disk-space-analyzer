"""Fixes from the fourth review: a drive that does not answer, a renamed exe, WSL advice. Windows and Linux."""
import hashlib, io, os, shutil, tempfile, threading, time, zipfile
from _common import da

tmp = tempfile.mkdtemp(prefix="dsa_rev4_")

# 1) a drive that takes long to answer (a disconnected network drive) does not hold up the window
real_usage = da.shutil.disk_usage
first = da.list_drives()[0][1]
release = threading.Event()


def slow_usage(path):
    if path == first:
        release.wait(30)  # never answers while the list is made
    return real_usage(path)


da.shutil.disk_usage = slow_usage
start = time.monotonic()
drives = da.list_drives()
took = time.monotonic() - start
release.set()
da.shutil.disk_usage = real_usage
assert took < 5, took
assert (first, first) in drives, drives  # still listed, without its sizes
print(f"drives: listed in {took:.1f}s although one did not answer")

# 2) an update keeps a renamed exe's name, so shortcuts and the restart open the new version
NEW = {"DiskSpaceAnalyzer.exe": b"new exe", "_internal/a.dll": b"new a"}
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    for rel, data in NEW.items():
        z.writestr("DiskSpaceAnalyzer\\" + rel.replace("/", "\\"), data)
zip_path = os.path.join(tmp, "update.zip")
open(zip_path, "wb").write(buf.getvalue())
app_dir = os.path.join(tmp, "app")
os.makedirs(os.path.join(app_dir, "_internal"))
open(os.path.join(app_dir, "Disk Tool.exe"), "wb").write(b"old exe")
open(os.path.join(app_dir, "_internal", "a.dll"), "wb").write(b"old a")
da.apply_update(zip_path, app_dir, "Disk Tool.exe")
assert open(os.path.join(app_dir, "Disk Tool.exe"), "rb").read() == b"new exe"
assert not os.path.exists(os.path.join(app_dir, "DiskSpaceAnalyzer.exe"))
assert da.finish_update(app_dir) == 0
assert sorted(os.listdir(app_dir)) == ["Disk Tool.exe", "_internal"], os.listdir(app_dir)
assert da._running_exe_name() == "DiskSpaceAnalyzer.exe"  # from the source code: the usual name
print("update: a renamed exe keeps its name")

# 3) the WSL and Docker notes say the disk file does not shrink by itself
for lang in ("ar", "en"):
    da.set_language(lang)
    assert "wsl --shutdown" in da.t("kf_wsl_d") and "compact" in da.t("kf_wsl_d").lower()
    assert "docker system prune" in da.t("kf_docker_d")
da.set_language("en")
assert "compacted" in da.t("kf_docker_d")

shutil.rmtree(tmp, ignore_errors=True)
print("REVIEW 4 OK")
