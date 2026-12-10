"""The "Free up space" headline fits the page at the smallest window size, also when there is nothing to clean,
in both languages. Windows and Linux."""
import os, shutil, tempfile, time
from _common import da

tmp = tempfile.mkdtemp(prefix="dsa_head_")
open(os.path.join(tmp, "note.txt"), "w").write("hello")  # nothing in here to suggest cleaning
app = da.DiskAnalyzerApp(); app.update()
w, h = app.tk.splitlist(app.tk.call("wm", "minsize", app._w))  # the smallest the window can be
app.geometry(f"{w}x{h}")


def pump(seconds=0.4):
    end = time.time() + seconds
    while time.time() < end:
        app.update(); time.sleep(0.02)


for lang in ("English", "العربية"):
    app._on_language(lang); pump()
    app.path_var.set(tmp); app._start_scan()
    while app.busy:
        pump(0.1)
    app._set_view("summary"); pump(0.6)
    page = app.summary_view
    head = next(w for w in page.winfo_children() if isinstance(w, da.RtlText))
    assert head._text == da.t("sum_nothing"), head._text
    width, room = head.winfo_reqwidth(), page.winfo_width() - 2 * 18
    assert width <= room, (lang, width, room)
    print(f"{lang}: headline {width}px, room {room}px")

app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("SUMMARY HEAD OK")
