"""A file with hard links (one file reachable from two folders) is counted once in the totals, in the largest
files and among duplicates; ordinary files are not affected. Windows and Linux."""
import os, queue, shutil, tempfile, threading, time
from _common import da

tmp = tempfile.mkdtemp(prefix="dsa_links_")


def write(rel, size):
    path = os.path.join(tmp, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(os.urandom(size))
    return path


original = write("a/movie.bin", 6 * da.MB)
os.makedirs(os.path.join(tmp, "b"))
linked = os.path.join(tmp, "b", "movie-link.bin")
os.link(original, linked)  # the same file, a second name in another folder
write("c/other.bin", 3 * da.MB)
write("c/small.txt", 1000)
assert os.stat(linked).st_nlink == 2


def scan():
    q, stop = queue.Queue(), threading.Event()
    worker = da.ScanWorker(tmp, q, stop)
    worker.start(); worker.join(60)
    while True:
        kind, *rest = q.get(timeout=5)
        if kind == "done":
            return rest[0]


start = time.monotonic()
done = scan()
assert done["files"] == 3, done["files"]  # movie.bin once, other.bin, small.txt
assert done["bytes"] == 6 * da.MB + 3 * da.MB + 1000, done["bytes"]
listed = [path for _size, path, _mtime in done["results"]["all"]]
assert sum(os.path.basename(p).startswith("movie") for p in listed) == 1, listed
assert 6 * da.MB not in done["dup_sizes"]  # one file under two names is not a duplicate to delete
print(f"hard links: counted once ({done['bytes'] / da.MB:.2f} MB in {time.monotonic() - start:.1f}s)")

# folders without links are counted in full, as before
os.remove(linked)
done = scan()
assert done["files"] == 3 and done["bytes"] == 6 * da.MB + 3 * da.MB + 1000

shutil.rmtree(tmp, ignore_errors=True)
print("HARD LINKS OK")
