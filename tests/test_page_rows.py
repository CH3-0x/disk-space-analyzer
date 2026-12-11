"""What a suggestion page lists, and what its sidebar total counts, are the same rows:
- a search stays on the page it was typed on, and says so when it hides every row;
- "Big old files" lists the user's own files only: not files of installed programs, not files whose date is the
  1 Jan 1980 placeholder some programs and zip files write;
- empty files are not suggested (crash reports of 0 bytes);
- a cache folder inside a program's data has no warning mark: only its contents are emptied;
- a cache's size is what emptying it removes: what was used in the last day (in Temp, the last 7 days) stays.
Windows and Linux."""
import os, shutil, tempfile, time
from _common import da, as_app_data

MB = da.MB
tmp = tempfile.mkdtemp(prefix="dsa_rows_")


def mk(rel, size, when=None):
    path = os.path.normpath(os.path.join(tmp, rel))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"\1" * size)
    if when is not None:
        os.utime(path, (when, when))
    return path


three_years_ago = time.time() - 3 * 365 * da.DAY
placeholder = time.mktime((1980, 1, 1, 12, 0, 0, 0, 0, -1))
mine = mk("Docs/holiday.mp4", 101 * MB, three_years_ago)
mk("Docs/model.bin", 101 * MB, placeholder)                    # a placeholder date, not an old file
mk("Programs/Game/track.kn5", 101 * MB, three_years_ago)       # an installed program's file
two_days_ago, eight_days_ago = time.time() - 2 * da.DAY, time.time() - 8 * da.DAY
mk("Programs/Game/Cache/shader.bin", 2 * MB, two_days_ago)     # a cache inside a program's folder
mk("Programs/Game/Cache/in_use/today.bin", 1 * MB)             # used today: emptying keeps it
mk("Temp/left_over.bin", 3 * MB, eight_days_ago)               # the system temp folder keeps a week
mk("Temp/setup_part.bin", 1 * MB, two_days_ago)
temp = da._norm(os.path.join(tmp, "Temp"))
da.TEMP_PATHS.append(temp)
mk("Docs/crashes/empty.dmp", 0)                                # nothing to gain
real_dump = mk("Docs/crashes/real.dmp", 4096)
programs = da._norm(os.path.join(tmp, "Programs"))
da.SENSITIVE_PATHS.append(programs)                            # like C:\Program Files or AppData
as_app_data(programs)
assert da.check_path_safety(os.path.join(programs, "Game", "track.kn5"))[0] == da.WARN

app = da.DiskAnalyzerApp(); app.update()


def pump(seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.update(); time.sleep(0.02)


app.path_var.set(tmp); app._start_scan()
while app.busy:
    pump(0.1)

old = [r.path for r in app.insights["old"]["rows"]]
assert old == [mine], old
dumps = [r.path for r in app.insights["dumps"]["rows"]]
assert dumps == [real_dump], dumps
print("old files and crash reports: the user's own, non-empty files only")


def table():
    return [(app.tree.item(iid, "values"), app.tree.item(iid, "tags")) for iid in app.tree.get_children()]


cache = os.path.join(programs, "Game", "Cache")
sizes = {da._norm(r.path): r.size for r in app.insights["cache"]["rows"]}
cache = da._norm(cache)
assert set(sizes) == {cache, temp}, sizes
assert da.MB * 2 <= sizes[cache] < da.MB * 2 + 65536 and da.MB * 3 <= sizes[temp] < da.MB * 3 + 65536, sizes
before = da._tree_size(temp)
assert before - da._empty_folder(temp, True)[0] == sizes[temp]  # the page said what emptying it frees
print("cache size: what emptying it removes")

app._set_view("insight:cache"); pump()
rows = [row for row in table() if "Cache" in row[0][1]]
assert len(rows) == 1 and "warn" not in rows[0][1] and "⚠" not in rows[0][0][1], rows
print("cache folder inside a program's data: no warning mark")

# the list and the sidebar agree: the old-files page lists exactly what its total counts
app._set_view("insight:old"); pump()
listed = sum(app.iid_rows[iid].size for iid in app.tree.get_children() if iid in app.iid_rows)
assert listed == sum(r.size for r in app.insights["old"]["rows"]) == 101 * MB

# a search that hides every row says so; it is cleared on the next page
app.search_entry.insert(0, "zzz-no-such-file"); app._on_search_key(); pump(0.5)
rows = table()
assert len(rows) == 1 and "other" in rows[0][1] and "zzz-no-such-file" in rows[0][0][1], rows
assert not app.iid_rows
app._set_view("files"); pump()
assert app.search_entry.get() == "" and app._search_text == ""
assert any(app.iid_rows[i].path == mine for i in app.tree.get_children() if i in app.iid_rows)
print("search: says when it hides everything, stays on its own page")

app.destroy()
da.SENSITIVE_PATHS.remove(programs)
da.TEMP_PATHS.remove(temp)
shutil.rmtree(tmp, ignore_errors=True)
print("PAGE ROWS OK")
