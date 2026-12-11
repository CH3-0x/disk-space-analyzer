"""A file with hard links (one file reachable from two folders) is counted once in the totals, in the largest
files and among duplicates; ordinary files are not affected. On Windows the scan reads folders with _WinDir,
which must give the same entries as os.scandir plus each file's ID. Windows and Linux."""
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
small = write("a/notes.bin", 800)  # small files count once too
os.link(small, os.path.join(tmp, "c", "notes-link.bin"))
assert os.stat(linked).st_nlink == 2
TOTAL = 6 * da.MB + 3 * da.MB + 1000 + 800

if da.IS_WIN:
    assert da._local_ntfs(tmp), "the temp folder is expected on a local NTFS drive"
    for folder in (tmp, os.path.join(tmp, "a"), os.path.join(tmp, "c")):
        ours = {e.name: e for e in da._WinDir(folder)}
        theirs = {e.name: e for e in os.scandir(folder)}
        assert ours.keys() == theirs.keys(), (ours.keys(), theirs.keys())
        for name, e in theirs.items():
            assert ours[name].is_dir(follow_symlinks=False) == e.is_dir(follow_symlinks=False)
            if not e.is_dir():
                a, b = ours[name].stat(), e.stat(follow_symlinks=False)
                assert (a.st_size, a.st_file_attributes) == (b.st_size, b.st_file_attributes)
                assert abs(a.st_mtime - b.st_mtime) < 1e-6
                assert a.st_ino == os.stat(e.path).st_ino  # the file ID, without asking per file
    assert not da._local_ntfs("\\\\server\\share")  # network paths are read as before


def scan():
    q, stop = queue.Queue(), threading.Event()
    worker = da.ScanWorker(tmp, q, stop)
    assert worker.file_ids == da.IS_WIN
    worker.start(); worker.join(60)
    while True:
        kind, *rest = q.get(timeout=5)
        if kind == "done":
            return rest[0]


start = time.monotonic()
done = scan()
assert done["files"] == 4, done["files"]  # movie.bin and notes.bin once each, other.bin, small.txt
assert done["bytes"] == TOTAL, done["bytes"]
listed = [path for _size, path, _mtime in done["results"]["all"]]
assert sum(os.path.basename(p).startswith("movie") for p in listed) == 1, listed
assert 6 * da.MB not in done["dup_sizes"]  # one file under two names is not a duplicate to delete
print(f"hard links: counted once ({done['bytes'] / da.MB:.2f} MB in {time.monotonic() - start:.1f}s)")

# folders without links are counted in full, as before
os.remove(linked)
done = scan()
assert done["files"] == 4 and done["bytes"] == TOTAL

shutil.rmtree(tmp, ignore_errors=True)
print("HARD LINKS OK")
