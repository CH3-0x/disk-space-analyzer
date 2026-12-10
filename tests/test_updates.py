"""Check for updates: never online unless asked, compares versions correctly, and reports each outcome."""
import io
import json
import time
import urllib.request

from _common import da

# any connection attempt is recorded and answered here: the tests never reach the internet
requests, replies = [], []


def fake_urlopen(request, timeout=None):
    requests.append(request)
    reply = replies.pop(0)
    if isinstance(reply, Exception):
        raise reply
    return io.BytesIO(json.dumps(reply).encode("utf-8"))


urllib.request.urlopen = fake_urlopen
shown, opened = [], []


class Dialogs:
    answer = True

    def showinfo(self, title, message="", **kw):
        shown.append(("info", message))

    def askyesno(self, title, message="", **kw):
        shown.append(("ask", message))
        return self.answer


da.dialogs = Dialogs()
da.webbrowser.open = opened.append

# versions are compared as numbers, not as text
assert da.version_tuple("v1.10.0") > da.version_tuple("1.9.3") > da.version_tuple("V1.2.0")
for bad in ("", "1.2", "v1.2.0-beta", "latest"):
    try:
        da.version_tuple(bad)
        raise AssertionError(bad)
    except ValueError:
        pass

# starting the app, scanning and changing views never connect anywhere
app = da.DiskAnalyzerApp(); app.withdraw(); app._on_language("English")
for view in ("summary", "files", "folders", "map", "dups"):
    app._set_view(view)
app.update()
assert requests == [], requests

# a button always on screen in the side bar, no longer hidden in the More menu
labels = [app.more_menu.entrycget(i, "label") for i in range(app.more_menu.index("end") + 1)
          if app.more_menu.type(i) == "command"]
assert "Check for updates" not in labels, labels
assert app.update_btn.winfo_manager() == "pack" and app.update_btn.cget("text") == "↻  Check for updates"


def check(reply):
    replies.append(reply)
    shown.clear(); opened.clear()
    app.update_btn.invoke()  # the user's click
    end = time.time() + 10
    while not shown and time.time() < end:
        app.update(); time.sleep(0.02)
    assert shown, "no answer shown"
    return shown[-1]


current = da.version_tuple(da.APP_VERSION)

# one request, to GitHub's address for this repository, and only on the user's click
kind, message = check({"tag_name": "v%d.%d.%d" % current})
assert len(requests) == 1 and requests[0].full_url == da.RELEASES_API and requests[0].get_method() == "GET"
assert requests[0].data is None
assert kind == "info" and da.APP_VERSION in message and "latest" in message

# an older release online (e.g. the newest was taken down) is not offered as an update
kind, message = check({"tag_name": "v0.9.0"})
assert kind == "info" and "latest" in message

# a newer release: asked first, and the page opens only on "Yes"
newer = "v%d.%d.%d" % (current[0], current[1], current[2] + 1)
kind, message = check({"tag_name": newer})
assert kind == "ask" and newer[1:] in message and da.APP_VERSION in message and opened == [da.RELEASES_PAGE]
Dialogs.answer = False
kind, message = check({"tag_name": newer})
assert kind == "ask" and opened == []
Dialogs.answer = True

# no connection, or a strange reply: a plain message, nothing opened, the app keeps working
for reply in (OSError("offline"), {"message": "Not Found"}, {"tag_name": "nightly"}, ["not", "a", "dict"]):
    kind, message = check(reply)
    assert kind == "info" and "Could not check" in message and opened == [], (reply, message)
assert str(app.cget("cursor")) == ""
assert app.update_btn.cget("state") == "normal" and app.update_btn.cget("text") == "↻  Check for updates"

# while it is asking, the button says so and can't be pressed twice
replies.append({"tag_name": "v%d.%d.%d" % current})
shown.clear()
real_fetch = da.fetch_latest_release
gate = __import__("threading").Event()
da.fetch_latest_release = lambda: (gate.wait(5), real_fetch())[1]
app.update_btn.invoke()
assert app.update_btn.cget("state") == "disabled" and "Checking" in app.update_btn.cget("text")
app.update_btn.invoke()  # ignored
gate.set()
end = time.time() + 10
while not shown and time.time() < end:
    app.update(); time.sleep(0.02)
da.fetch_latest_release = real_fetch
assert len(shown) == 1 and app.update_btn.cget("state") == "normal"

# Arabic text for the menu entry and the answer
app._on_language("العربية")
assert app.update_btn.cget("text") == da.visual("التحقق من وجود تحديث") + "  ↻"
kind, message = check({"tag_name": "v%d.%d.%d" % current})
assert "لديك أحدث إصدار" in message
app.destroy()
print("UPDATES OK")
