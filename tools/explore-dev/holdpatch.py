# Test only: keep OpenCode Desktop patched with the hub build (helper on 41994) until OpenCode is opened.
# The 3.8.1 keeper puts its own build back every ~2 min while OpenCode is closed; this re-applies ours.
import os, sys, time
os.environ["OUC_EXTRAS_PORT"] = "41994"
sys.path.insert(0, r"C:\Users\bernat\Documents\42 - openhop\openhop\src")
import desktop_brand as d
import opencode_extras_js as x

asar = d.desktop_dir() / "resources" / "app.asar"
want = x.version()
end = time.time() + 20 * 60
while time.time() < end:
    if d.desktop_running():
        info = d._inspect(asar)
        if info["extras"] == want:
            print(time.strftime("%H:%M:%S"), "OpenCode opened with our build", flush=True)
            break
        time.sleep(2)   # still open with the old build: wait for the owner to close it
        continue
    try:
        info = d._inspect(asar)
        if info["extras"] != want:
            print(time.strftime("%H:%M:%S"), "re-patch", d._set_state(wordmark=None, banner=None, extras=True), flush=True)
    except Exception as exc:
        print("error", exc, flush=True)
    time.sleep(2)
