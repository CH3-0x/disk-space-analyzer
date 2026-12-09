import os, sys, time
from _common import da, ROOT
app = da.DiskAnalyzerApp(); app.withdraw()
assert str(app.back_btn.cget("state")) == "disabled"
start = app.view
for v in ("files", "folders", "insight:cache", "map"):
    app._set_view(v)
assert app._history == [start, "files", "folders", "insight:cache"]
app._go_back(); app._go_back()
assert app.view == "folders" and app._future == ["map", "insight:cache"]
app._go_forward(); assert app.view == "insight:cache"
app._set_view("dups") if False else app._set_view("files")   # a new step clears "forward"
assert app._future == [] and str(app.forward_btn.cget("state")) == "disabled"
app._set_view("files"); assert app._history[-1] == "insight:cache"  # same view twice is not a step
app._on_language("العربية"); app.update()
assert app.back_btn.cget("text") == "→" and app.view == "files"
app._go_back(); assert app.view == "insight:cache"
app._on_language("English")
for _ in range(10): app._go_back()
assert app.view == start and str(app.back_btn.cget("state")) == "disabled"
app.destroy(); print("NAV OK")
