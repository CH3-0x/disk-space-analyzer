import os, sys, queue, threading, tempfile, shutil
from _common import da, ROOT
tmp = tempfile.mkdtemp(prefix="dsa_dl_")
moved = os.path.join(tmp, "Moved Downloads")
os.makedirs(moved)
for name in ("setup.exe", "tool.msi"):
    open(os.path.join(moved, name), "wb").write(os.urandom(1024))
os.makedirs(os.path.join(tmp, "other")); open(os.path.join(tmp, "other", "x.exe"), "wb").write(b"1")
da.DOWNLOADS_PREFIX = os.path.join(da._norm(moved), "")
q = queue.Queue(); w = da.ScanWorker(tmp, q, threading.Event()); w.start(); w.join()
info = [m for m in iter(q.get_nowait, None) if m[0] == "done"][0][1] if False else None
while True:
    m = q.get()
    if m[0] == "done": info = m[1]; break
found = sorted(os.path.basename(p) for _, p, _ in info["installers"])
assert found == ["setup.exe", "tool.msi"], found
assert da.identify(moved, True) == "downloads"
assert da.identify(os.path.join(tmp, "other"), True) is None
# drive-root Downloads keeps a single separator
da.DOWNLOADS_PREFIX = os.path.join(da._norm("D:\\"), "")
assert da.DOWNLOADS_PREFIX == "d:\\", da.DOWNLOADS_PREFIX
shutil.rmtree(tmp)
print("MOVED DOWNLOADS OK:", found)
