import os, sys, time, shutil, tempfile
from _common import da, ROOT

# 1) nothing ticked by default
assert da.SAFE_DEFAULTS == set()
# 2) a generic "Cache" folder in system-wide ProgramData is not offered; the user's own app data still is
pd = os.environ.get("ProgramData", r"C:\ProgramData")
assert da.junk_kind(os.path.join(pd, "SomeVendor", "Cache"), "Cache") is None
assert da.junk_kind(os.path.join(os.environ["LOCALAPPDATA"], "SomeApp", "Cache"), "Cache") == "cache"
# 3) emptying a cache keeps what was used in the last day
tmp = tempfile.mkdtemp(prefix="dsa_caut_")
cache = os.path.join(tmp, "Cache"); os.makedirs(os.path.join(cache, "old_dir"))
old_f, new_f = os.path.join(cache, "old.bin"), os.path.join(cache, "fresh.bin")
for p in (old_f, new_f, os.path.join(cache, "old_dir", "x.bin")):
    open(p, "wb").write(b"x" * 1000)
two_days = time.time() - 2 * da.DAY
for p in (old_f, os.path.join(cache, "old_dir", "x.bin"), os.path.join(cache, "old_dir")):
    os.utime(p, (two_days, two_days))
remaining, errors = da._empty_folder(cache, True)
assert errors == 0 and os.path.isdir(cache)
assert os.path.exists(new_f) and not os.path.exists(old_f) and not os.path.exists(os.path.join(cache, "old_dir"))
assert remaining == 1000, remaining
# 3b) the system temp folder keeps the last 7 days: an install may still need its files
temp = os.path.join(tmp, "Temp"); os.makedirs(temp)
da.TEMP_PATHS.append(da._norm(temp))
week_old, days_old = os.path.join(temp, "setup_part.bin"), os.path.join(temp, "left_over.bin")
for p, age in ((week_old, 3), (days_old, 8)):
    open(p, "wb").write(b"x" * 1000)
    when = time.time() - age * da.DAY
    os.utime(p, (when, when))
remaining, errors = da._empty_folder(temp, True)
assert errors == 0 and os.path.exists(week_old) and not os.path.exists(days_old), os.listdir(temp)
da.TEMP_PATHS.remove(da._norm(temp))
shutil.rmtree(tmp, ignore_errors=True)
# 4) no text anywhere promises that deleting is "safe" (only the app's own handling of odd names says it)
import re
for key, (ar, en) in da.STRINGS.items():
    if key == "err_odd_name":
        continue
    assert not re.search(r"بأمان|آمن", ar) and not re.search(r"\bsafe", en, re.I), (key, ar, en)
print("CAUTION OK")
