"""Tries the app on a running emulator: plays a video with subtitles, opens both panels, and updates itself.

Usage: emulator.py OLD.apk NEW.apk VIDEO SHOTS. OLD must look for releases at http://10.0.2.2:8123/releases.
"""
import hashlib, http.server, os, re, subprocess, sys, threading, time

old, new, video, shots = sys.argv[1:]
PKG = "io.github.ahmedadel1020.pulse"
NEW_VERSION = "0.0.2"
os.makedirs(shots, exist_ok=True)


def adb(*args, check=True):
    r = subprocess.run(["adb", *args], capture_output=True, text=True, timeout=120)
    if check and r.returncode:
        raise SystemExit(f"adb {args} failed: {r.stdout}{r.stderr}")
    return r.stdout


def shell(cmd, check=True):
    return adb("shell", cmd, check=check)


def shot(name):
    with open(f"{shots}/{name}.png", "wb") as f:
        f.write(subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True).stdout)


def screen():
    for _ in range(5):
        shell("uiautomator dump /data/local/tmp/ui.xml", check=False)
        xml = shell("cat /data/local/tmp/ui.xml", check=False)
        if "<hierarchy" in xml:
            return xml
        time.sleep(1)
    return ""


def tap(label):
    for _ in range(10):
        m = re.search(r'(?:text|content-desc)="%s"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"' % re.escape(label), screen())
        if m:
            a, b, c, d = map(int, m.groups())
            return shell(f"input tap {(a + c) // 2} {(b + d) // 2}")
        time.sleep(1)
    shot("missing")
    raise SystemExit(f"'{label}' is not on the screen")


def expect(what, ok):
    print(("ok: " if ok else "FAILED: ") + what, flush=True)
    if not ok:
        shot("failed")
        print(shell("logcat -d -t 300", check=False))
        raise SystemExit(1)


def version():
    m = re.search(r"versionName=(\S+)", shell(f"dumpsys package {PKG}"))
    return m and m.group(1)


apk = open(new, "rb").read()
apk_name = f"pulse-v{NEW_VERSION}-android.apk"
sums = {"text": f"{'0' * 64}  {apk_name}\n"}  # Wrong at first: it must be refused.


class Releases(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        release = f"/releases/download/v{NEW_VERSION}/"
        if self.path == "/releases/latest":
            self.send_response(302)
            self.send_header("Location", f"http://10.0.2.2:8123/releases/tag/v{NEW_VERSION}")
            self.end_headers()
            return
        body = {release + "SHA256SUMS.txt": sums["text"].encode(), release + apk_name: apk}.get(self.path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")


threading.Thread(target=http.server.ThreadingHTTPServer(("", 8123), Releases).serve_forever, daemon=True).start()

adb("install", "-r", old)
shell(f"appops set {PKG} REQUEST_INSTALL_PACKAGES allow")
shell(f"am start -W -n {PKG}/.MainActivity")
time.sleep(3)
shot("1-home")
expect("the empty screen offers to open a file", "Open a file to start watching" in screen())

adb("push", video, "/sdcard/Movies/pulse-test.mkv")
shell("content call --uri content://media --method scan_volume --arg external_primary", check=False)
row = shell("content query --uri content://media/external/video/media --projection _id:_display_name")
media_id = re.search(r"_id=(\d+), _display_name=pulse-test", row)
expect("the test video is on the phone", media_id)
print(shell(f"am start -W -a android.intent.action.VIEW -d content://media/external/video/media/{media_id.group(1)} "
            f"-t video/x-matroska --grant-read-uri-permission -n {PKG}/.MainActivity"))
time.sleep(4)
shot("2-playing")
shell("input tap 300 900")
time.sleep(1)
xml = screen()
clock = re.search(r'text="(\d+):(\d+) / 00:(\d+)"', xml)
expect(f"the video plays ({clock and clock.group(0)})", clock and int(clock.group(2)) >= 2)
tap("Subtitles")
time.sleep(1)
shot("3-subtitles")
xml = screen()
expect("both embedded subtitles are listed", "English" in xml and "Arabic" in xml)
tap("+0.5")
time.sleep(1)
expect("the delay changes", "Delay: +0.5 s" in screen())
time.sleep(8)
expect("the panel closes by itself", "Delay:" not in screen())
expect("a download with the wrong checksum is refused", version() == "0.0.1")

sums["text"] = f"{hashlib.sha256(apk).hexdigest()}  {apk_name}\n"
shell("input tap 300 900")
time.sleep(1)
if 'content-desc="Settings"' not in screen():
    shell("input tap 300 900")
tap("Settings")
tap("Check for updates")
time.sleep(5)
shot("4-settings")
expect("nothing is installed while Pulse is open", version() == "0.0.1")
shell("input keyevent KEYCODE_HOME")
for _ in range(30):
    if version() == NEW_VERSION:
        break
    time.sleep(2)
expect("the update installs by itself after leaving Pulse", version() == NEW_VERSION)
shell(f"am start -W -n {PKG}/.MainActivity")
time.sleep(3)
shot("5-updated")
expect("the new version starts", PKG in shell("dumpsys activity activities | grep -i resumed"))
