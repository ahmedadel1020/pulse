"""Tries the app on a running emulator: plays videos and links, uses every panel, and updates itself.

Usage: emulator.py [--part=N] OLD.apk NEW.apk FILES SHOTS [SIGNED.apk]. OLD must look for releases at http://10.0.2.2:8123/releases.
FILES is the folder with the test videos, stream.m3u8 with its parts, and loaded.srt.
SIGNED is the app to publish. It is only played, as it looks for updates on GitHub.
Each part from 1 to 3 runs on an emulator of its own, see PARTS at the end. Without one, all of them run in turn.
"""
import hashlib, http.server, os, re, struct, subprocess, sys, threading, time, zlib

part = int(sys.argv.pop(1)[7:]) if sys.argv[1].startswith("--part=") else 0
old, new, files, shots = sys.argv[1:5]
signed = sys.argv[5:]
PKG = "io.github.ahmedadel1020.pulse"
NEW_VERSION = "0.0.2"
os.makedirs(shots, exist_ok=True)


def adb(*args, check=True):
    r = subprocess.run(["adb", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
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


def find(label, xml=None):
    for _ in range(10):
        m = re.search(r'(?:text|content-desc)="%s"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"' % re.escape(label), xml or screen())
        if m:
            a, b, c, d = map(int, m.groups())
            return f"{(a + c) // 2} {(b + d) // 2}"
        time.sleep(1)
    shot("missing")
    raise SystemExit(f"'{label}' is not on the screen")


def tap(label):
    shell(f"input tap {find(label)}")


def reach(label, across=0.5):
    """Scrolls the open panel until something in it can be tapped, and returns the place `across` its width. The
    panel closes 5 seconds after the last touch, so tap there without reading the screen again."""
    global seen
    for _ in range(6):
        seen = screen()
        m = re.search(r'(?:text|content-desc)="%s"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"' % re.escape(label), seen)
        if m and int(m[4]) < 2265:
            return f"{int(int(m[1]) + (int(m[3]) - int(m[1])) * across)} {(int(m[2]) + int(m[4])) // 2}"
        shell("input swipe 800 1700 800 1100 600; sleep 0.4")
    shot("missing")
    raise SystemExit(f"'{label}' is not in the panel")


def quick(at, count):
    """Taps like a fast finger. Android takes two taps within 40 ms for one."""
    return "; sleep 0.07; ".join([f"input tap {at}"] * count)


def pause(by_button=False):
    """While a video plays, reading the screen takes ten seconds, so the button is slow and used only once."""
    for attempt in range(5):
        if by_button and attempt == 0:
            # The controls hide by themselves, so these taps may also hide or show them.
            shell("input tap 300 900; sleep 0.7; input tap " + play)
        else:
            shell("cmd media_session dispatch pause")
        time.sleep(1)
        xml = screen()
        if 'content-desc="Play"' in xml:
            return xml
    shot("missing")
    raise SystemExit("The video does not pause")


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
asked = []  # The files that were asked for as web links.
subtitle_service = []  # What was asked about subtitles.
sums = {"text": f"{'0' * 64}  {apk_name}\n"}  # Wrong at first: it must be refused.


class Releases(http.server.BaseHTTPRequestHandler):
    def web_file(self, name):
        """Like most web servers, sends any part of a file."""
        asked.append(name)
        path = os.path.join(files, os.path.basename(name))
        if not os.path.isfile(path):
            return self.send_error(404)
        data = open(path, "rb").read()
        part = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start = int(part[1]) if part else 0
        end = min(int(part[2] or len(data)), len(data) - 1) if part else len(data) - 1
        self.send_response(206 if part else 200)
        if part:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end + 1 - start))
        self.end_headers()
        try:
            self.wfile.write(data[start:end + 1])
        except OSError:
            pass  # The player has enough.

    def subtitles(self):
        """Answers like the title and subtitle services, with French and, from an add-on, Spanish lines."""
        subtitle_service.append(self.path)
        here = "http://10.0.2.2:8123/releases/"
        def lines(word):
            return "".join(f"{i + 1}\n00:00:{i * 2:02},000 --> 00:00:{i * 2 + 1:02},900\n{word} {i + 1}\n\n" for i in range(25))
        body = {
            "/releases/titles/catalog/series/top/search=Silo.json": '{"metas":[{"id":"tt1","name":"Silo","releaseInfo":"2023-"}]}',
            "/releases/titles/catalog/series/top/search=Page%20Show.json": '{"metas":[{"id":"tt7","name":"Page Show","poster":"%stitles/poster"}]}' % here,
            "/releases/titles/catalog/movie/top/search=Test%20Film.json": '{"metas":[{"id":"tt8","name":"Test Film","releaseInfo":"2021","poster":"%stitles/poster"},'
                '{"id":"tt9","name":"Test Film","releaseInfo":"1999","poster":"%stitles/poster"}]}' % (here, here),
            "/releases/subs/subtitles/series/tt1:1:3.json": '{"subtitles":[{"id":"1","lang":"fre","url":"%ssubs/broken","subtitleFileName":"Silo.S01E03.WEB.1080p.srt"},'
                '{"id":"2","lang":"fre","url":"%ssubs/fr","subtitleFileName":"Silo.S01E03.BluRay.srt"}]}' % (here, here),
            "/releases/titles/catalog/movie/top/search=Voice%20Film.json": '{"metas":[{"id":"tt20","name":"Voice Film","releaseInfo":"2020"}]}',
            "/releases/subs/subtitles/movie/tt20.json": '{"subtitles":[{"id":"9","lang":"spa","url":"%ssubs/voice","subtitleFileName":"Voice.Film.2020.1080p.WEB.srt"}]}' % here,
            "/releases/subs/voice": open(f"{files}/voice.srt").read(),
            "/releases/subs/broken": "<html>",
            "/releases/subs/fr": lines("Ligne en ligne"),
            "/releases/titles/meta/series/tt7.json": '{"meta":{"id":"tt7","imdbRating":"7.5","genres":["Drama"],"description":"A show about pages.","cast":["Ann Actor"],"director":null}}',
            "/releases/titles/meta/movie/tt8.json": '{"meta":{"id":"tt8","imdbRating":"8.1","genres":["Action","Drama"],"description":"A film about tests.","cast":["Ann Actor","Bob Player"],"director":["Dee Rector"]}}',
            "/releases/addon/manifest.json": '{"name":"Test add-on","resources":["subtitles"]}',
            "/releases/addon/subtitles/series/tt1:1:3.json": '{"subtitles":[{"id":"3","lang":"spa","url":"%saddon/es"}]}' % here,
            "/releases/addon/es": lines("Del complemento"),
        }.get(self.path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len((body or "").encode())))
        self.end_headers()
        self.wfile.write((body or "").encode())

    def poster(self):
        """A plain blue picture."""
        subtitle_service.append(self.path)
        def part(name, data):
            return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
        body = (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 200, 300, 8, 2, 0, 0, 0))
                + part(b"IDAT", zlib.compress((b"\0" + b"\x20\x60\xe0" * 200) * 300)) + part(b"IEND", b""))
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/releases/titles/poster":
            return self.poster()
        if self.path.startswith(("/releases/titles/", "/releases/subs/", "/releases/addon/")):
            return self.subtitles()
        if self.path.startswith("/web/"):
            return self.web_file(self.path[5:].split("?")[0])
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

def open_video(name):
    number = re.search(r"_id=(\d+), _display_name=" + re.escape(name), rows)
    expect(f"{name} is on the phone", number)
    return (f"am start -W -a android.intent.action.VIEW -d content://media/external/video/media/{number.group(1)} "
            f"-t video/x-matroska --grant-read-uri-permission -n {PKG}/.MainActivity")


def lines_shown():
    """What the test version drew as subtitles since the log was cleared."""
    return [l.split("PulseCue: ", 1)[1].strip() for l in shell("logcat -d -s PulseCue").splitlines() if "PulseCue: " in l]


def continue_last():
    """Plays the file at the top of the main screen."""
    shell("input tap " + find(re.search(r'content-desc="((?:Continue|Play again) [^"]*)"', screen())[1]))
    time.sleep(1)


# Swiping and tapping on the video, which is paused now.
def seconds():
    found = re.search(r'text="00:(\d+) / 00:50"', screen())
    if not found:
        expect("the clock is on the screen", False)
    return int(found.group(1))


def session():
    """Whether Android thinks that Pulse plays, such as PLAYING or PAUSED."""
    found = re.search(re.escape(PKG) + r"/.*?state=PlaybackState \{state=(\w+)", shell("dumpsys media_session"), re.S)
    return found and found.group(1)


# Double taps on the sides jump, and each further tap once more.
def taps(x, count):
    shell(quick(f"{x} 900", count))
    time.sleep(1.5)
    return seconds()


# Swiping up and down: brightness on the left, volume on the right.
def volume():
    return int(re.search(r"volume is (\d+)", shell("cmd media_session volume --stream 3 --get")).group(1))


def brightness():
    found = re.findall(r"sbrt=([\d.]+)", shell("dumpsys window windows"))
    return float(found[0]) if found else None


def logged(tag):
    return [l.split(tag + ": ", 1)[1].strip() for l in shell(f"logcat -d -s {tag}").splitlines() if tag + ": " in l]


touch = None


def pinch(start, end, y=1200):
    """Moves two fingers from `start` to `end` pixels apart, around the middle of the screen."""
    global touch
    if not touch:
        found = re.findall(r"add device \d+: (\S+)\n((?:  .*\n)*)", shell("getevent -pl").replace("\r", "") + "\n")
        touch = [(path, *(int(re.search(axis + r".*max (\d+)", about)[1]) for axis in ("ABS_MT_POSITION_X", "ABS_MT_POSITION_Y")))
                 for path, about in found if "ABS_MT_POSITION_X" in about]
        # The emulator has one for each display that it can have.
        touch = [t for t in sorted(touch, key=lambda t: int(re.search(r"\d+", t[0])[0]))]
    w, h = 1080, 2400
    for path, across, down in touch:
        shell("logcat -c")
        steps = []
        for i in range(13):
            gap = start + (end - start) * i // 12
            for slot, x in ((0, w // 2 - gap // 2), (1, w // 2 + gap // 2)):
                steps.append((3, 47, slot))
                if i == 0:
                    steps.append((3, 57, 100 + slot))
                steps += [(3, 53, x * across // w), (3, 54, y * down // h), (3, 58, 50)]
            if i == 0:
                steps.append((1, 330, 1))
            steps.append((0, 0, 0))
        for slot in (0, 1):
            steps += [(3, 47, slot), (3, 57, 4294967295)]
        steps += [(1, 330, 0), (0, 0, 0)]
        # Only root may write there, which the emulator allows.
        shell("su 0 sh -c '" + "; ".join(f"sendevent {path} {a} {b} {c}" for a, b, c in steps) + "'", check=False)
        time.sleep(1)
        if logged("PulseZoom"):
            touch = [(path, across, down)]
            return float(logged("PulseZoom")[-1])
    print(shell("getevent -pl", check=False)[:3000])
    return None


# Picture sizes, saved pictures, and subtitle colors. From here on, everything is tried before the test fails.
failed = []


def check(what, ok):
    print(("ok: " if ok else "FAILED: ") + what, flush=True)
    if not ok:
        failed.append(what)
        shot(f"failed-{len(failed)}")
        # Why Pulse closed the last times, such as by itself or by a crash.
        print("\n".join(l.strip() for l in shell(f"dumpsys activity exit-info {PKG}", check=False).splitlines() if "reason=" in l or "timestamp=" in l)[:1500], flush=True)


def pixels():
    """Width of the screen, and its pixels as red, green, blue, and alpha."""
    raw = subprocess.run(["adb", "exec-out", "screencap"], capture_output=True).stdout
    w, h = int.from_bytes(raw[:4], "little"), int.from_bytes(raw[4:8], "little")
    return w, raw[-w * h * 4:]


def example_pixels():
    """Those of the example in the subtitle menu, or nothing when it is not on the screen. Reading the screen again could
    take until the menu closes, so the example must be where the last reading found it."""
    w, raw = pixels()
    m = re.search(r'content-desc="Example of the subtitles"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', seen)
    if not m:
        return b""
    left, top, right, bottom = map(int, m.groups())
    return b"".join(raw[(y * w + left) * 4:(y * w + right) * 4] for y in range(top, bottom))


def is_black(x, y):
    w, raw = pixels()
    return max(raw[(y * w + x) * 4:][:3]) < 12


def pinned():
    return [l for l in shell("dumpsys activity activities").splitlines() if "pinned" in l and "Task{" in l and PKG in l]


def put_videos():
    global rows, OPEN
    adb("push", f"{files}/default.mkv", "/sdcard/Movies/pulse-test.mkv")
    for name in ("plain.mkv", "plain.mp4"):
        adb("push", f"{files}/{name}", "/sdcard/Movies/")
    adb("push", f"{files}/loaded.srt", "/sdcard/Download/")
    shell("content call --uri content://media --method scan_volume --arg external_primary", check=False)
    rows = shell("content query --uri content://media/external/video/media --projection _id:_display_name")
    OPEN = open_video("pulse-test.mkv")


def prepare():
    """What the other parts need of the first one."""
    global play
    adb("install", "-r", new)
    shell("settings put secure immersive_mode_confirmations confirmed")
    # Pulse asks by itself only once, so the question has to be answered and not avoided.
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    tap("ALLOW ALL")
    time.sleep(2)
    put_videos()
    time.sleep(3)
    shell(OPEN)
    time.sleep(6)
    shell("cmd media_session dispatch pause")
    time.sleep(1)
    play = find("Play")


def update_by_hand():
    """An update for somebody who has not yet let Pulse install anything, as after the first download."""
    adb("install", "-r", old)
    shell(f"appops set {PKG} REQUEST_INSTALL_PACKAGES deny")
    sums["text"] = f"{hashlib.sha256(apk).hexdigest()}  {apk_name}\n"
    # It starts without a connection, and has to look again by itself.
    shell("svc wifi disable; svc data disable")
    time.sleep(3)
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    tap("ALLOW ALL")
    time.sleep(1)
    check("without a connection there is no update", "is ready to install" not in screen())
    shell("svc wifi enable; svc data enable")
    for _ in range(12):
        time.sleep(4)
        xml = screen()
        if "is ready to install" in xml:
            break
    shot("2-update-card")
    print("update:", logged("PulseUpdate"))
    check("the main screen says that an update is ready", f"Pulse {NEW_VERSION} is ready to install" in xml)
    shell("input keyevent KEYCODE_HOME")
    time.sleep(5)
    check("Pulse installs nothing that it may not", version() == "0.0.1")
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    tap("Install update")
    time.sleep(3)
    shot("2-update-allow")
    check("Install opens Android's page that allows it", PKG not in shell("dumpsys activity activities | grep -m1 -E 'topResumedActivity|mResumedActivity'", check=False))
    shell(f"appops set {PKG} REQUEST_INSTALL_PACKAGES allow; input keyevent KEYCODE_BACK")
    for _ in range(20):
        if version() == NEW_VERSION:
            break
        time.sleep(1)
    shot("2-update-done")
    check("and then the update installs at once", version() == NEW_VERSION)
    adb("uninstall", PKG)


def first_start():
    """Asks for the videos, plays one, updates itself, and tries everything that a screen with a video offers."""
    global play
    adb("install", "-r", old)
    shell(f"appops set {PKG} REQUEST_INSTALL_PACKAGES allow")
    # Android explains full screen once, over the app.
    shell("settings put secure immersive_mode_confirmations confirmed")
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    shot("1-home")
    xml = screen()
    expect("the first start asks for the videos", "ALLOW ALL" in xml)
    shell("input tap " + find("ALLOW ALL", xml))
    time.sleep(3)
    shot("1-allowed")
    expect("the empty screen offers to open a file", "No videos on this phone yet" in screen())
    put_videos()
    time.sleep(3)
    shot("1-videos")
    xml = screen()
    print(rows, shell("logcat -d -s PulseVideos"))
    expect("the main screen lists the videos", all(f'text="{n}"' in xml for n in ("pulse-test.mkv", "plain.mkv", "plain.mp4")) and 'text="00:50"' in xml)
    print(shell(OPEN))
    time.sleep(8)
    shot("2-playing")
    # The controls stay up while it is paused.
    shell("cmd media_session dispatch pause")
    time.sleep(1)
    play = find("Play")
    xml = pause()
    shot("2-paused")
    clock = re.search(r'text="(\d+):(\d+) / 00:(\d+)"', xml)
    expect(f"the video plays ({clock and clock.group(0)})", clock and int(clock.group(2)) >= 2)
    tap("Subtitles")
    time.sleep(1)
    shot("3-subtitles")
    xml = screen()
    expect("both embedded subtitles are listed", "English" in xml and "Arabic" in xml)
    # Reading the screen is slow, and the panel closes after five seconds.
    shell("input tap " + find("+0.5", xml))
    time.sleep(1)
    expect("the delay changes", "Delay: +0.5 s" in screen())
    time.sleep(8)
    expect("the panel closes by itself", "Delay:" not in screen())
    expect("a download with the wrong checksum is refused", version() == "0.0.1")
    sums["text"] = f"{hashlib.sha256(apk).hexdigest()}  {apk_name}\n"
    tap("Settings")
    time.sleep(1)
    shell("input tap " + reach("Check for updates"))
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
    # The file picker gives lasting access, so the file is there again at the next start, where it was left.
    tap("Open file")
    time.sleep(4)
    shot("6-picker")
    tap("pulse-test.mkv")
    time.sleep(4)
    before = int(clock.group(2))
    clock = re.search(r'text="00:(\d+) / 00:50"', pause())
    expect(f"it continues where it was left ({clock and clock.group(0)}, from {before})", clock and before < int(clock.group(1)) <= before + 15)
    shell("input keyevent KEYCODE_HOME")
    time.sleep(2)
    shell(f"am force-stop {PKG}")
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    shot("7-reopened")
    again = re.search(r'text="00:(\d+) / 00:50"', screen())
    expect(f"the last file waits where it was left ({again and again.group(0)})", again and abs(int(again.group(1)) - int(clock.group(1))) <= 1)
    continue_last()
    pause()
    was = seconds()
    shell("input swipe 300 900 700 900 800")
    time.sleep(1)
    shot("8-swiped")
    now = seconds()
    expect(f"swiping right goes forward ({was} to {now})", now >= was + 8)
    shell("input swipe 800 900 400 900 800")
    time.sleep(1)
    expect("swiping left goes back", abs(seconds() - was) <= 3)
    shell(quick("540 900", 2))
    time.sleep(1.5)
    shell(quick("540 900", 2))
    time.sleep(1)
    xml = screen()
    expect("double taps in the middle play and pause", 'content-desc="Play"' in xml and seconds() > 0)
    was = seconds()
    at = [taps(x, count) - was for x, count in ((930, 2), (150, 2), (930, 3), (150, 4), (930, 2))]
    shot("8-jumped")
    expect(f"double taps on the sides jump 5 seconds ({at})", at == [5, 0, 10, -5, 0])
    expect("they do not start the video", session() == "PAUSED")
    shell("cmd media_session volume --stream 3 --set 5")
    at = seconds()
    shell("input swipe 800 1400 800 900 600")
    shot("8-volume")
    time.sleep(1)
    loud = volume()
    shell("input swipe 800 900 800 1400 600")
    time.sleep(1)
    expect(f"swiping on the right changes the volume (5, {loud}, {volume()})", loud > 7 and volume() < loud - 2)
    shell("input swipe 300 900 300 1700 600")
    time.sleep(1)
    dark = brightness()
    shell("input swipe 300 1700 300 900 600")
    shot("8-brightness")
    time.sleep(1)
    expect(f"swiping on the left changes the brightness ({dark}, {brightness()})", dark is not None and brightness() > dark + 0.2)
    expect("swiping up and down does not seek", abs(seconds() - at) <= 1)
    # A locked screen ignores everything but the unlock button.
    tap("Lock screen")
    time.sleep(4)
    shell("input swipe 300 900 700 900 500; input keyevent KEYCODE_BACK")
    xml = screen()
    shot("8-locked")
    expect("the locked screen shows only the unlock button", 'text="Unlock"' in xml and 'content-desc="Play"' not in xml)
    # The button hides again after three seconds, and any touch shows it.
    shell("input tap 540 600; input tap " + find("Unlock", xml))
    time.sleep(1)
    expect("unlocking brings the controls back, at the same place", 'content-desc="Play"' in screen() and abs(seconds() - at) <= 1)
    # The audio track, delay, and boost.
    shell("logcat -c")
    tap("Audio")
    time.sleep(1)
    shot("8-audio")
    xml = screen()
    expect("both audio tracks are listed", 'text="English"' in xml and 'text="Japanese"' in xml)
    shell("input tap " + find("Japanese", xml))
    time.sleep(1.5)
    expect(f"the other audio track plays ({logged('PulseAudio')})", logged("PulseAudio")[-1:] == ["track Japanese"])
    xml = screen()
    shell("input tap " + find("+250", xml))
    time.sleep(1.5)
    xml = screen()
    expect(f"the audio delay changes ({logged('PulseSound')[-1:]})", "Audio delay: +250 ms" in xml and logged("PulseSound")[-1:] == ["delay 250 boost 1.0"])
    x, y = find("Volume boost", xml).split()
    shell(f"input tap {x} {y}")
    time.sleep(1)
    xml = screen()
    expect("the boost changes", re.search(r"Volume boost: 1[2-8]\d%", xml))
    shot("8-audio-changed")
    time.sleep(7)
    shell("logcat -c")
    shell(open_video("plain.mkv"))
    time.sleep(5)
    expect(f"the next file keeps the language, without the delay ({logged('PulseAudio')}, {logged('PulseSound')[-1:]})",
           logged("PulseAudio")[-1:] == ["track Japanese"] and re.match(r"delay 0 boost 1\.[2-8]", logged("PulseSound")[-1]))
    # Most files do not say which subtitles to show. The phone is in English.
    for name in ("plain.mkv", "plain.mp4"):
        shell("logcat -c")
        shell(open_video(name))
        time.sleep(6)
        shot("9-" + name)
        expect(f"{name} shows subtitles by itself ({[l for l in lines_shown() if l][:2]})", any("English line" in l for l in lines_shown()))
    # A loaded file wins over the subtitles that the video prefers. It is in an old Arabic encoding.
    shell(OPEN)
    time.sleep(2)
    pause()
    tap("Subtitles")
    time.sleep(1)
    shell("input tap " + find("Load subtitle file", screen()))
    time.sleep(4)
    shot("10-subtitle-picker")
    shell("logcat -c")
    tap("loaded.srt")
    time.sleep(4)
    pause()
    tap("Play")
    time.sleep(5)
    shot("11-loaded")
    print(shell("logcat -d -s PulseCue", check=False))
    expect(f"the loaded file shows ({[l for l in lines_shown() if l][-2:]})", any("\u0645\u0646 \u0645\u0644\u0641" in l for l in lines_shown()))
    pause()
    shell("input swipe 1000 900 100 900 800")  # Back to the start.
    time.sleep(1)
    check("the whole picture shows at first", is_black(90, 600))
    tap("Settings")
    time.sleep(1)
    shot("12-settings")
    xml = screen()
    shell("input tap " + find("Fill", xml))
    time.sleep(1)
    check("Fill leaves no black bars", not is_black(90, 600))
    shot("12-fill")
    shell("input tap " + find("Save this picture", xml))
    time.sleep(4)
    saved = shell("content query --uri content://media/external/images/media --projection _display_name:relative_path:width:height")
    check(f"the picture is saved ({saved.strip()})", "relative_path=Pictures/Pulse/" in saved and "width=640, height=360" in saved)
    adb("pull", "/sdcard/Pictures/Pulse", shots, check=False)
    tap("Close menu")
    time.sleep(1)
    tap("Settings")
    time.sleep(1)
    shell("input tap " + reach("Fit"))
    time.sleep(1)
    check("Fit brings the bars back", is_black(90, 600))
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1)
    wide = pinch(460, 960)
    shot("12-zoomed")
    check(f"two fingers zoom in ({wide})", wide and 1.5 < wide < 3 and is_black(90, 300) and not is_black(90, 800))
    tap("Fit to the screen")
    time.sleep(1)
    check("a button brings the whole picture back", is_black(90, 800))
    tap("Fill the screen")
    time.sleep(1)
    check("and fills the screen", not is_black(90, 600))
    back = pinch(900, 100)
    shot("12-zoomed-out")
    check(f"two fingers zoom out to the whole picture ({back})", back == 1 and is_black(90, 800))
    time.sleep(4)
    pause()
    # With this setting, Android draws letters in black or white. It takes a moment until all apps know.
    shell("settings put secure high_text_contrast_enabled 1")
    time.sleep(3)
    tap("Subtitles")
    time.sleep(1)
    looks = {}
    reach("Mono")
    at = {font: re.search(r'text="%s"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"' % font, seen) for font in ("Mono", "Serif", "Normal", "Tajawal", "Amiri", "Cairo")}
    for font, m in at.items():
        shell(f"input tap {(int(m[1]) + int(m[3])) // 2} {(int(m[2]) + int(m[4])) // 2}; sleep 0.5")
        shot(f"13-font-{font.lower()}")
        looks[font] = example_pixels()
    check(f"each font changes the letters {[f for f in looks if not looks[f]]}", all(looks.values()) and len(set(looks.values())) == len(looks))
    shell("input tap " + reach("Yellow text"))
    shell("input tap " + reach("Navy background"))
    time.sleep(1)
    shot("13-subtitle-colors")
    # The color buttons below it have the same colors, so only the example itself counts.
    example = example_pixels().count(bytes([0xFF, 0xE1, 0x4D]))
    at = reach("Background strength", 0.97)
    shell("input tap " + at)
    time.sleep(0.5)
    check("a background color shows at once", "Background strength: 60%" in seen)
    check("the background gets stronger", "Background strength: 100%" in screen())
    time.sleep(6)
    tap("Play")
    lines = []
    for _ in range(4):
        time.sleep(1)
        now = pixels()[1]
        yellow, navy = now.count(bytes([0xFF, 0xE1, 0x4D])), now.count(bytes([0x10, 0x23, 0x5C]))
        # Otherwise there is no subtitle at that moment.
        if navy > 2000:
            lines.append((yellow, navy))
    shot("13-yellow")
    shell("settings put secure high_text_contrast_enabled 0")
    check(f"subtitles are yellow on navy, also with high contrast text ({lines} pixels)", lines and all(yellow > 200 for yellow, navy in lines))
    check(f"the menu shows an example in those colors ({example} pixels)", example > 200)
    # Leaving while it plays: the small window by default.
    shell("input keyevent KEYCODE_HOME")
    time.sleep(3)
    shot("14-small")
    check(f"leaving shows the small window ({session()})", pinned() and session() == "PLAYING")
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(2)
    check("it grows back", not pinned() and session() == "PLAYING")
    pause()
    shot("14-back")
    tap("Settings")
    time.sleep(1)
    shell("input tap " + reach("Sound only"))
    shell("sleep 1; input keyevent KEYCODE_BACK")
    time.sleep(1)
    shell("input swipe 1000 900 100 900 800")
    time.sleep(1)
    was = seconds()
    tap("Play")
    time.sleep(1)
    shell("input keyevent KEYCODE_HOME")
    time.sleep(6)
    shot("15-sound-only")
    check(f"only the sound goes on ({session()})", session() == "PLAYING" and not pinned())
    check("Android lets it go on", "isForeground=true" in shell(f"dumpsys activity services {PKG}"))
    shell("cmd statusbar expand-notifications; sleep 2")
    shot("15-notification")
    shell("cmd statusbar collapse; cmd media_session dispatch pause")
    time.sleep(1)
    check(f"headset buttons pause it ({session()})", session() == "PAUSED")
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    shot("15-back")
    check(f"it went on meanwhile ({was} to {seconds()})", seconds() >= was + 5)
    check("the picture is back", not is_black(150, 1200))
    # Closing the small window ends the sound.
    tap("Settings")
    time.sleep(1)
    shell("input tap " + reach("Small player"))
    shell("sleep 1; input keyevent KEYCODE_BACK")
    time.sleep(1)
    shell("input swipe 1000 900 100 900 800")
    time.sleep(1)
    tap("Play")
    time.sleep(1)
    shell("input keyevent KEYCODE_HOME")
    time.sleep(3)
    lines = pinned()
    print(lines)
    place = re.search(r"(?:mBounds|bounds)=(?:Rect\()?\[?(\d+), ?(\d+)(?:\]\[| - )(\d+), ?(\d+)", "\n".join(lines) + shell("dumpsys activity activities | grep -A12 pinned"))
    if place:
        left, top, right, bottom = map(int, place.groups())
        # A slow emulator can miss a tap on Android's own buttons. Once the window is gone, the check below still wants a pause.
        for _ in range(4):
            shell(f"input tap {(left + right) // 2} {(top + bottom) // 2}; sleep 1")
            shot("16-menu")
            shell(f"input tap {right - 50} {top + 50}")
            time.sleep(3)
            if not pinned():
                break
            time.sleep(4)  # Until the buttons hide again.
    shot("16-closed")
    check(f"closing the small window pauses ({place and place.groups()}, {session()})", place and not pinned() and session() != "PLAYING")


# Web links, a repeated part, and playlists.
def from_panel(button, label):
    """Opens a panel and taps something in it, before it closes by itself."""
    tap(button)
    time.sleep(1)
    shell("input tap " + find(label, screen()))
    time.sleep(1.5)


def type_line(text):
    shell(f"input text '{text}'; sleep 1; input keyevent KEYCODE_ENTER")


def open_link(name):
    shell("logcat -c")
    from_panel("Queue", "Web link")
    type_line(f"http://10.0.2.2:8123/web/{name}")
    time.sleep(9)  # The panel closes meanwhile.


def start_again():
    shell(f"am force-stop {PKG}")
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(4)


def links():
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    from_panel("Queue", "Web link")
    type_line("film")
    time.sleep(1)
    shot("17-wrong-link")
    check("text that is no address is refused", "Use an address like" in screen())
    tap("CANCEL")  # Android writes it so.
    time.sleep(7)
    open_link("plain.mp4?key=1")
    xml = pause()
    shot("17-link")
    check(f"a link plays ({asked[-3:]})", "plain.mp4" in asked and 'text="plain.mp4"' in xml and re.search(r'text="00:(0[2-9]|[1-4]\d) / 00:50"', xml))


def repeated_part():
    shell("input swipe 1000 900 100 900 800")
    time.sleep(1)
    start = seconds()
    from_panel("Queue", "Start here")
    time.sleep(7)
    shell("input swipe 300 900 460 900 800")
    time.sleep(1)
    end = seconds()
    from_panel("Queue", "End here")
    shot("18-loop")
    check(f"a part is chosen ({logged('PulseNotice')[-1:]})", "Repeating" in logged("PulseNotice")[-1] and 'text="Stop repeating"' in screen())
    time.sleep(7)
    shell("logcat -c")
    places = []
    tap("Play")
    time.sleep(17)
    jumps = [int(j.split()[1]) / 1000 for j in logged("PulseLoop")]
    check(f"the controls stay hidden meanwhile ({len(jumps)} jumps)", 'content-desc="Pause"' not in screen())
    for i in range(4):
        pause()
        places.append(seconds())
        tap("Play")
        # Pausing can take as long as the part, which would then always stop at the same place.
        time.sleep(0.5 + 1.5 * i)
    pause(by_button=True)
    shot("18-looped")
    # Stuck at either end, it would jump all the time or never.
    check(f"the part repeats ({start} to {end}, back from {jumps}, then at {places})", end >= start + 4 and 2 <= len(jumps) <= 5
          and all(end - 0.1 <= j <= end + 1.8 for j in jumps) and all(start <= p <= end + 1 for p in places) and len(set(places)) > 1)
    from_panel("Queue", "Stop repeating")
    time.sleep(7)
    shell("input swipe 300 900 460 900 800")
    time.sleep(1)
    check("it stops repeating", logged("PulseNotice").count("Repeat off") == 1 and seconds() >= start + 4)


def playlists():
    from_panel("Queue", "Add files")
    time.sleep(3)
    tap("plain.mkv")
    time.sleep(3)
    xml = screen()
    shot("19-queue")
    check("a file is added to the queue", 'text="plain.mp4"' in xml and 'text="plain.mkv"' in xml and "Added 1 file" in logged("PulseNotice"))
    time.sleep(7)
    from_panel("Queue", "Save as playlist")
    shot("19-name")
    shell("input keyevent KEYCODE_ENTER")
    time.sleep(1.5)
    xml = screen()
    shot("19-playlist")
    check("the queue is saved", "Playlist 1 \u00b7 2 files" in xml)
    time.sleep(7)
    shell("input keyevent KEYCODE_HOME")
    time.sleep(2)
    shell(f"am force-stop {PKG}")
    before = len(asked)
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(4)
    check(f"the last link waits without connecting ({asked[before:]})", re.search(r'content-desc="(Continue|Play again) plain.mp4"', screen()) and len(asked) == before)
    continue_last()
    time.sleep(5)
    xml = pause()
    check("it connects when it plays", len(asked) > before and "00:50" in xml)
    shell(OPEN)
    time.sleep(5)
    pause()
    shell("logcat -c")
    from_panel("Queue", "Playlist 1 \u00b7 2 files")
    time.sleep(7)
    xml = pause()
    check(f"the playlist plays ({session()})", 'text="plain.mp4"' in xml and "00:50" in xml)
    tap("Next")
    time.sleep(3)
    xml = screen()
    shot("19-next")
    check("the next file in it opens", 'text="plain.mkv"' in xml and not any("open" in n for n in logged("PulseNotice")))
    from_panel("Queue", "Delete Playlist 1")
    tap("DELETE")
    time.sleep(1.5)
    check("the playlist is deleted", "Playlist 1" not in screen())
    time.sleep(7)


def streams():
    open_link("none.mp4")
    check(f"a broken link says so ({logged('PulseNotice')})", any("link did not open" in n for n in logged("PulseNotice")))
    open_link("stream.m3u8")
    xml = pause()
    shot("20-stream")
    check(f"a stream plays ({asked[-3:]})", any(n.endswith(".ts") for n in asked) and re.search(r'text="00:(0[2-9]|[1-4]\d) / 00:', xml))


def to_the_end(back=True):
    """Goes to the end of the open video while paused, and then back, past the last 10 seconds, which count as watched."""
    pause()
    for _ in range(4):
        shell("input swipe 100 900 1000 900 500")
    if back:
        shell("input swipe 850 900 490 900 800")
    time.sleep(1)
    return seconds()


def is_open():
    return any("Hist" in l and PKG in l for l in shell("dumpsys activity activities").splitlines())


def subtitle_delay():
    shell(open_video("plain.mkv"))
    time.sleep(4)
    pause()
    shell("input swipe 1000 900 100 900 800")
    # The controls hide while it plays, so find out first where everything is.
    button = find("Subtitles")
    shell(f"input tap {button}; sleep 1")
    later = find("+0.5", screen())
    time.sleep(7)
    shell(f"logcat -c; input tap {play}; sleep 1; input tap {button}; sleep 1; input tap {later}; sleep 0.3; input tap {later}; sleep 0.5")
    check(f"the delay does not jump while playing ({logged('PulseJump')}, {session()})", not logged("PulseJump") and session() == "PLAYING")
    shell("sleep 1; logcat -c")
    time.sleep(8)
    places = [(int(l.split(" ", 1)[0]), l) for l in logged("PulseCueAt") if "line" in l]
    off = [at - ((int(l.rsplit(" ", 1)[1]) - 1) * 2000 + 1000) for at, l in places]
    shot("21-delay")
    check(f"lines come a second later ({places}, {off})", len(off) >= 2 and all(-100 <= o <= 400 for o in off))
    pause()
    shell("logcat -c")
    shell(f"input tap {button}; sleep 1")
    # A whole line further, back to one that has passed, without a jump of the picture.
    shell(f"input tap {later}; " * 3 + f"input tap {later}; sleep 1")
    numbers = [int(l.rsplit(" ", 1)[1]) for l in lines_shown() if "line" in l]
    check(f"paused, the line before shows at once ({numbers})", numbers and numbers[-1] in (int(places[-1][1].rsplit(" ", 1)[1]) - 1, int(places[-1][1].rsplit(" ", 1)[1])))
    check(f"the delay does not jump while paused ({logged('PulseJump')})", not logged("PulseJump"))
    time.sleep(7)


def second_subtitles():
    def second():
        return [l for l in logged("PulseSecond") if l]
    shell(open_video("plain.mkv"))
    time.sleep(4)
    pause()
    tap("Subtitles")
    time.sleep(1)
    shell("input tap " + reach("Choose second subtitles") + "; sleep 0.5")
    shell("input tap " + reach("Second: Arabic"))
    time.sleep(7)
    shell(f"logcat -c; input tap {play}")
    time.sleep(6)
    shot("22-two")
    check(f"two languages show ({lines_shown()[-2:]}, {second()[-2:]})", any("English line" in l for l in lines_shown()) and any("\u0633\u0637\u0631" in l for l in second()))
    check(f"and it plays on ({session()}, {logged('PulseJump')})", session() == "PLAYING" and not logged("PulseJump"))

    # A line that is two after the current one is heard now.
    pause()
    at = seconds()
    tap("Subtitles")
    time.sleep(1)
    shell("input tap " + reach("Match a line I hear"))
    time.sleep(6)
    xml = screen()
    shot("22-match")
    heard = re.findall(r'text="(00:\d+  English line (\d+))"', xml)
    check(f"the panel waits with the lines around the current one ({at}, {heard})", len(heard) >= 4)
    label, number = heard[-1]
    shell("logcat -c; input tap " + find(label, xml))
    time.sleep(1)
    delay = re.search(r'text="Delay: ([-+][\d.]+) s"', screen())
    wanted = at - (int(number) - 1) * 2
    check(f"the line shows at once ({number}, {lines_shown()})", lines_shown()[-1:] == [f"English line {number}"])
    check(f"the delay fits ({delay and delay[1]}, about {wanted})", delay and abs(float(delay[1]) - wanted) < 1.5)

    # The first and the second change places.
    shell("input swipe 800 1100 800 1700 600; sleep 0.4")  # Keeps the panel open, and goes back to its top.
    shell("logcat -c; input tap " + reach("Arabic"))
    time.sleep(3)
    check(f"they change places ({lines_shown()}, {second()})", any("\u0633\u0637\u0631" in l for l in lines_shown()) and any("English line" in l for l in second()))
    time.sleep(5)
    shell("logcat -c")
    shell(OPEN)
    time.sleep(6)
    check(f"another file shows two as well ({lines_shown()[-1:]}, {second()[-1:]})", lines_shown() and any("English line" in l for l in second()))
    pause()
    tap("Subtitles")
    time.sleep(1)
    shell("input tap " + reach("English"))
    shell("sleep 1; input tap " + reach("Choose second subtitles") + "; sleep 0.5")
    shell("input tap " + reach("Second: None"))
    time.sleep(7)
    shell(f"logcat -c; input tap {play}")
    time.sleep(5)
    check(f"without the second, only one shows ({second()})", not second() and any("English line" in l for l in lines_shown()))
    pause()


def online_subtitles():
    adb("push", f"{files}/plain.mkv", "/sdcard/Movies/Silo.S01E03.1080p.WEB.mkv")
    shell("content call --uri content://media --method scan_volume --arg external_primary", check=False)
    time.sleep(2)
    global rows
    rows = shell("content query --uri content://media/external/video/media --projection _id:_display_name")
    silo = open_video("Silo.S01E03.1080p.WEB.mkv")
    shell(silo)
    time.sleep(5)
    check(f"nothing is asked before languages are chosen ({subtitle_service})", not subtitle_service)
    pause()
    from_panel("Subtitles", "Choose your languages")
    shot("23-languages")
    tap("French")
    tap("DONE")
    time.sleep(4)
    shot("23-online")
    check(f"subtitles are found at once ({subtitle_service}, {logged('PulseNotice')[-2:]})", "French subtitles found online" in logged("PulseNotice"))
    check("a broken download is skipped", any(p.endswith("/broken") for p in subtitle_service) and any(p.endswith("/fr") for p in subtitle_service))
    time.sleep(6)
    shell(f"logcat -c; input tap {play}")
    time.sleep(6)
    check(f"they show over the video ({lines_shown()[-3:]})", any("Ligne en ligne" in l for l in lines_shown()) and not any("English line" in l for l in lines_shown()))
    check(f"without opening the file again ({logged('PulseJump')}, {session()})", not logged("PulseJump") and session() == "PLAYING")
    pause()
    shot("23-french")
    tap("Subtitles")
    time.sleep(1)
    shell("input tap " + find("English", screen()))
    time.sleep(7)
    shell(f"logcat -c; input tap {play}")
    time.sleep(5)
    check(f"the file's own can be chosen again ({lines_shown()[-3:]})", any("English line" in l for l in lines_shown()) and not any("Ligne" in l for l in lines_shown()))
    pause()

    # An add-on, and its language first.
    tap("Subtitles")
    time.sleep(1)
    shell("input tap " + reach("Connect SubSource or SubDL"))
    time.sleep(1)
    shot("23-services")
    addon = "am start -a android.intent.action.VIEW -c android.intent.category.BROWSABLE -d stremio://10.0.2.2:8123/releases/addon/manifest.json"
    connected = lambda: "SubSource is connected" in logged("PulseNotice")
    def in_front():
        return PKG in shell("dumpsys activity activities | grep -m1 -E 'topResumedActivity|mResumedActivity'", check=False)
    shell("input tap " + find("Connect SubSource", screen()))
    time.sleep(5)
    shot("23-setup-page")
    check("connecting opens the setup page in a browser", not in_front())
    shell(f"logcat -c; {addon}")
    time.sleep(4)
    xml = screen()
    shot("23-connected")
    check(f"its Install button comes back and connects ({logged('PulseNotice')[-2:]})", in_front() and connected() and 'content-desc="SubSource, connected"' in xml)
    time.sleep(6)
    check("the settings stay open for a while", 'content-desc="SubSource, connected"' in screen())
    time.sleep(12)
    check("and close by themselves", 'content-desc="SubSource, connected"' not in screen())
    shell(f"logcat -c; {addon}")
    time.sleep(3)
    xml = screen()
    shot("23-stray-add-on")
    check("a link that the user did not ask for is not taken by itself", not connected() and "Use this link of SubSource?" in xml)
    tap("CANCEL")
    time.sleep(1)
    shell("logcat -c; " + addon.replace("10.0.2.2:8123/releases/addon", "sub.example/abc"))
    time.sleep(2)
    check(f"links of other services are refused ({logged('PulseNotice')[-1:]})", "Pulse works only with SubSource and SubDL" in logged("PulseNotice"))
    tap("Settings")
    time.sleep(1)
    shell("input tap " + reach("Disconnect SubSource"))
    time.sleep(1)
    xml = screen()
    shot("23-disconnected")
    check("a service can be disconnected, and there are only two", 'content-desc="Connect SubSource"' in xml and 'content-desc="Connect SubDL"' in xml and "another" not in xml)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1)
    # Copies the link in Pulse itself, as the browser of the emulator has no Copy button to press.
    from_panel("Queue", "Web link")
    shell("input text 'http://10.0.2.2:8123/releases/addon/manifest.json'; sleep 1; input keycombination 113 29; sleep 0.5; input keycombination 113 31; sleep 0.5")
    tap("CANCEL")
    time.sleep(1)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1)
    check("a copied link is left alone until the user connects", not connected())
    tap("Settings")
    time.sleep(1)
    shell("input tap " + reach("Connect SubSource"))
    time.sleep(4)
    shell(OPEN)
    time.sleep(4)
    # Otherwise it ends before the next steps, and Pulse closes.
    shell("cmd media_session dispatch pause")
    shot("23-copied")
    check(f"coming back with the copied link connects ({logged('PulseNotice')[-2:]})", connected())
    tap("Close menu")
    time.sleep(1)
    from_panel("Subtitles", "French")
    tap("Spanish")
    tap("French")
    tap("DONE")
    time.sleep(8)
    shell("logcat -c")
    shell(silo)
    time.sleep(8)
    shot("23-add-on")
    check(f"the add-on's subtitles show by themselves ({logged('PulseNotice')}, {lines_shown()[-2:]})", any("Del complemento" in l for l in lines_shown()))
    subtitle_service.clear()
    shell(open_video("plain.mkv"))
    time.sleep(6)
    check(f"nothing is asked for other videos ({subtitle_service})", not subtitle_service)
    pause()
    shell("logcat -c")
    shell(silo)
    time.sleep(6)
    check(f"found subtitles are kept, and nobody is asked again ({lines_shown()[-2:]}, {subtitle_service})", any("Del complemento" in l for l in lines_shown()) and not subtitle_service)
    pause()

    # The lines of this film come 4 seconds after somebody "speaks", and the film has none of its own to compare with.
    adb("push", f"{files}/voice.mkv", "/sdcard/Movies/Voice.Film.2020.1080p.WEB.mkv")
    shell("content call --uri content://media --method scan_volume --arg external_primary", check=False)
    time.sleep(2)
    rows = shell("content query --uri content://media/external/video/media --projection _id:_display_name")
    shell("logcat -c")
    shell(open_video("Voice.Film.2020.1080p.WEB.mkv"))
    moved = lambda: [l for l in logged("PulseNotice") if "to match the speech" in l]
    for _ in range(30):
        if moved():
            break
        time.sleep(2)
    shot("23-speech")
    # Cutting up sound may shift it by a tenth of a second.
    check(f"subtitles move to where the speech is ({logged('PulseNotice')}, {shell('logcat -d -s PulseSpeech')[-300:]})", moved() and re.search(r"by -(3\.9|4\.0|4\.1) s", moved()[-1]))
    pause()
    tap("Subtitles")
    time.sleep(1)
    shell("logcat -c; input tap " + reach("Match the speech"))
    time.sleep(6)
    check(f"and then they are on time ({logged('PulseNotice')})", "The subtitles are on time" in logged("PulseNotice"))


def the_end():
    shell(OPEN)
    time.sleep(4)
    at = to_the_end(back=False)
    check(f"going to the end by hand does not close Pulse ({at})", at >= 49 and is_open())
    at = to_the_end()
    tap("Play")
    time.sleep(56 - at)
    shot("22-closed")
    check(f"Pulse closes after the last video (from {at})", 30 <= at <= 48 and not is_open())
    shell(OPEN)
    time.sleep(4)
    pause()
    from_panel("Queue", "Add files")
    time.sleep(3)
    tap("plain.mkv")
    time.sleep(9)
    at = to_the_end()
    tap("Play")
    time.sleep(56 - at)
    xml = pause()
    check("with another file in the queue it goes on", is_open() and 'text="plain.mkv"' in xml)
    at = to_the_end()
    tap("Play")
    time.sleep(1)  # A video that does not run yet gets no small window.
    shell("input keyevent KEYCODE_HOME")
    time.sleep(3)
    small = bool(pinned())
    time.sleep(53 - at)
    shot("22-small-closed")
    check(f"the small window closes at the end, too ({small}, from {at})", small and not is_open() and not pinned())


def main_screen():
    start_again()
    shell("logcat -c")
    xml = screen()
    # The card above the list has the name, too.
    names = [m for m in re.finditer(r'text="plain.mkv"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', xml)]
    left, top, right, bottom = map(int, names[-1].groups())
    shell(f"input tap {(left + right) // 2} {(top + bottom) // 2}")
    time.sleep(4)
    check(f"a video in the list plays ({session()})", session() == "PLAYING" and any(lines_shown()))
    xml = pause()
    check("it is the one that was tapped", 'text="plain.mkv"' in xml and "/ 00:50" in xml)
    # It opens where it was left, which may be near its end, where Pulse closes.
    shell("input swipe 1000 900 100 900 500; input swipe 1000 900 100 900 500; input swipe 200 900 500 900 800")
    time.sleep(1)
    at = seconds()
    started = time.time()
    tap("Play")
    time.sleep(2)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(3)
    xml = screen()
    shot("23-back-to-list")
    check(f"Back pauses and shows the list ({session()})", session() != "PLAYING" and 'content-desc="Continue plain.mkv"' in xml and 'text="pulse-test.mkv"' in xml)
    shell("input swipe 200 900 800 900 800")
    time.sleep(1)
    check("swiping sideways over the list opens nothing", 'content-desc="Continue plain.mkv"' in screen())
    continue_last()
    pause()
    # It cannot have played for longer than this took, which depends on the speed of the emulator.
    took = time.time() - started
    now = seconds()
    check(f"it continues where it was ({at} to {now} in {took:.0f} s)", at <= now <= at + took)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)
    check("Back in the list leaves Pulse", PKG not in shell("dumpsys activity activities | grep -i topResumed"))
    shell(f"am force-stop {PKG}; pm revoke {PKG} android.permission.READ_MEDIA_VIDEO; pm revoke {PKG} android.permission.READ_MEDIA_VISUAL_USER_SELECTED")
    start_again()
    xml = screen()
    shot("23-not-allowed")
    check("without permission it offers to ask", "Show my videos" in xml and 'text="plain.mkv"' not in xml)
    tap("Show my videos")
    time.sleep(2)
    shot("23-asks")
    tap("ALLOW ALL")
    time.sleep(3)
    check("then the videos are there", 'text="plain.mkv"' in screen())


def add_videos(*names, source="plain.mkv"):
    """Puts copies of a video on the phone, in a folder of their own."""
    global rows
    shell("mkdir -p /sdcard/Movies/Show")
    for name in names:
        adb("push", f"{files}/{source}", f"/sdcard/Movies/Show/{name}")
    shell("content call --uri content://media --method scan_volume --arg external_primary", check=False)
    time.sleep(2)
    rows = shell("content query --uri content://media/external/video/media --projection _id:_display_name")


def next_episode():
    first, second = "Test.Show.S01E01.mkv", "Test.Show.S01E02.mkv"
    add_videos(first, second)

    def play_the_end():
        shell(open_video(first))
        time.sleep(4)
        at = to_the_end()
        tap("Play")
        return at

    def card():
        for _ in range(20):
            xml = screen()
            if "Next episode in" in xml:
                return xml
        return ""

    play_the_end()
    xml = card()
    shot("24-next")
    check("a card names the next episode", f'text="{second}"' in xml)
    shell("input tap " + find("Cancel", xml))
    time.sleep(10)
    xml = screen()
    check("Cancel stays at the end of this one", is_open() and f'text="{first}"' in xml and second not in xml and session() != "PLAYING")
    play_the_end()
    check("the card shows again", card())
    time.sleep(10)
    check(f"the next episode plays by itself ({session()})", session() == "PLAYING" and f'text="{second}"' in pause())
    at = play_the_end()
    time.sleep(1)  # As above, until it runs.
    shell("input keyevent KEYCODE_HOME")
    time.sleep(55 - at)
    check(f"in the small window, too ({session()})", pinned() and session() == "PLAYING")
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(2)
    check("it is the next one there", f'text="{second}"' in pause())
    shell(open_video(first))
    time.sleep(4)
    pause()
    tap("Settings")
    time.sleep(1)
    shell("input tap " + reach("At end"))
    time.sleep(1.5)
    shot("24-sleep")
    check("the sleep timer says when it stops", "Stops when this file ends" in screen())
    tap("Close menu")
    time.sleep(1)
    check("the menu has a button that closes it", "Sleep timer" not in screen())
    at = to_the_end()
    tap("Play")
    time.sleep(56 - at)
    check("with the sleep timer, the next episode does not start", not is_open())


def search_and_equalizer():
    start_again()
    tap("Search your videos")
    time.sleep(1)
    shell("input text 's01e02'")
    time.sleep(1.5)
    xml = screen()
    shot("25-search")
    check("searching shows only what fits", 'text="Test.Show.S01E02.mkv"' in xml and 'text="plain.mkv"' not in xml)
    shell("input text 'zzz'")
    time.sleep(1.5)
    check("it says when nothing fits", "No video is called" in screen())
    tap("Clear search")
    time.sleep(1.5)
    xml = screen()
    check("clearing it shows all videos again", "No video is called" not in xml and 'text="Test.Show.S01E01.mkv"' in xml)
    shell("input keyevent KEYCODE_BACK")
    shell(OPEN)
    time.sleep(4)
    pause()
    from_panel("Audio", "Bass")
    xml = screen()
    shot("25-equalizer")
    check("a preset sets the equalizer", 'text="60 Hz: +7 dB"' in xml)
    shell("input tap " + find("Flat", xml))
    time.sleep(1)
    check("Flat sets it back", 'text="60 Hz: 0 dB"' in screen())


def skip_intro():
    """The video with chapters has its intro from 6 to 36 seconds."""
    add_videos("Chap.Show.S01E01.mkv", source="chapters.mkv")
    add_videos("Mark.Show.S01E01.mkv", "Mark.Show.S01E02.mkv")

    def offered():
        for _ in range(12):
            xml = screen()
            if 'text="Skip intro"' in xml:
                return xml
        return ""

    shell("logcat -c")
    shell(open_video("Chap.Show.S01E01.mkv"))
    xml = offered()
    shot("26-skip")
    check(f"the chapters say where the intro is ({logged('PulseIntro')})", xml)
    shell("input tap " + find("Skip intro", xml))
    time.sleep(1)
    pause()
    at = seconds()
    check(f"the button goes to the end of the intro ({at})", 36 <= at <= 48)
    shell(open_video("Mark.Show.S01E01.mkv"))
    time.sleep(3)
    pause()
    from_panel("Queue", "Intro starts here")
    time.sleep(7)
    shell("input swipe 300 900 700 900 800")
    time.sleep(1)
    from_panel("Queue", "Intro ends here")
    shot("26-marked")
    check(f"an intro can be marked ({logged('PulseNotice')[-1:]})", "Intro from" in logged("PulseNotice")[-1] and "in all episodes" in screen())
    shell(open_video("Mark.Show.S01E02.mkv"))
    check("the next episode has it, too", offered())


def seek_scene():
    shell(OPEN)
    time.sleep(4)
    pause()
    x, y = map(int, find("Position").split())
    shell("logcat -c")
    shell(f"input motionevent DOWN {x - 300} {y}; input motionevent MOVE {x - 100} {y}; input motionevent MOVE {x} {y}; sleep 2; input motionevent MOVE {x + 200} {y}; sleep 2")
    shot("27-scene")
    made = [int(line.split()[1]) / 1000 for line in logged("PulseScene")]
    xml = screen()
    shell(f"input motionevent UP {x + 200} {y}")
    time.sleep(1)
    at = seconds()
    check(f"dragging the bar shows the scene there ({made}, then {at})", 'content-desc="Scene"' in xml and made and abs(made[-1] - at) <= 2)
    check("it goes when the finger lifts", 'content-desc="Scene"' not in screen())


def show_pages():
    add_videos("Page.Show.S02E01.mkv", "Page.Show.S01E02.mkv", "Page.Show.S01E01.mkv")
    start_again()
    before = len(subtitle_service)
    tap("Shows")
    time.sleep(2)
    xml = screen()
    shot("28-shows")
    check("episodes are grouped by show", 'text="Page Show"' in xml and 'text="3 episodes"' in xml and 'text="plain.mkv"' not in xml.split('text="Posters: off"')[-1])
    shell("input tap " + find("Page Show", xml))
    time.sleep(2)
    xml = screen()
    shot("28-show")
    places = [xml.find(f'text="{e}"') for e in ("S1 E1", "S1 E2", "S2 E1")]
    check(f"a show lists its episodes in order ({places})", -1 < places[0] < places[1] < places[2] and 'text="Play S1 E1"' in xml)
    check("the page has only the show", 'content-desc="Continue ' not in xml and "Search your" not in xml)
    at = find("S1 E1", xml)
    shell(f"input swipe {at} {at} 900")
    time.sleep(1.5)
    xml = screen()
    check("holding an episode marks it as watched", 'text="Watched"' in xml and 'text="3 episodes, 1 watched"' in xml and 'text="Play S1 E2"' in xml)
    # Later, the search for subtitles sends the name of the episode that plays.
    check(f"no names are sent while posters are off ({subtitle_service[before:]})", len(subtitle_service) == before)
    shell("input tap " + find("Play S1 E2", xml))
    time.sleep(4)
    at = to_the_end()
    shell("input keyevent KEYCODE_BACK")
    time.sleep(2)
    xml = screen()
    shot("28-left")
    check(f"Back returns to the show, which goes on there (from {at})", 'text="Continue S1 E2"' in xml and 'text="3 episodes, 1 watched"' in xml)
    shell("input tap " + find("Continue S1 E2", xml))
    time.sleep(max(1, 48 - at))
    shell("input keyevent KEYCODE_BACK")
    time.sleep(2)
    xml = screen()
    shot("28-watched")
    check("an episode played to its end is watched", 'text="3 episodes, 2 watched"' in xml and 'text="Play S2 E1"' in xml)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)
    before = len(subtitle_service)
    shell("logcat -c")
    tap("Posters: off")
    time.sleep(1)
    shot("28-ask")
    tap("SHOW POSTERS")
    time.sleep(5)
    shot("28-posters")
    check(f"posters come after asking ({subtitle_service[before:]}, {logged('PulsePoster')})", logged("PulsePoster") == ["tt7 Page Show"] and 'text="Posters: on"' in screen())
    tap("Page Show")
    time.sleep(3)
    xml = screen()
    shot("28-about")
    check("a show says what it is about", all(f'text="{t}"' in xml for t in ("★ 7.5  ·  Drama", "A show about pages.", "With Ann Actor")) and "Directed by" not in xml)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)


def film_pages():
    add_videos("Test.Film.2021.1080p.mkv", "Test.Film.1999.mkv")
    start_again()
    shell("logcat -c")
    tap("Films")
    time.sleep(5)
    xml = screen()
    shot("29-films")
    check("films of the same name are told apart", xml.count('text="Test Film"') == 2 and 'text="2021"' in xml and 'text="1999"' in xml and 'text="Page Show"' not in xml)
    check(f"each has the poster of its year ({logged('PulsePoster')})", sorted(logged("PulsePoster")) == ["tt8 Test Film", "tt9 Test Film"])
    shell("input tap " + find("2021", xml))
    time.sleep(3)
    xml = screen()
    shot("29-film")
    check("a film has its page", all(f'text="{t}"' in xml for t in ("Test Film", "Play", "Mark as watched", "Test.Film.2021.1080p.mkv")) and "Search your" not in xml)
    check("it says what the film is about", all(f'text="{t}"' in xml for t in ("★ 8.1  ·  Action, Drama", "A film about tests.", "With Ann Actor, Bob Player", "Directed by Dee Rector")))
    shell("input tap " + find("Play", xml))
    time.sleep(4)
    at = to_the_end()
    shell("input keyevent KEYCODE_BACK")
    time.sleep(2)
    xml = screen()
    shot("29-left")
    check(f"the page goes on where it was left (from {at})", f'text="Continue at 00:{at:02}"' in xml)
    shell("input tap " + find("Start over", xml))
    time.sleep(3)
    pause()
    check(f"it can start over ({seconds()})", seconds() < 15)
    at = to_the_end()
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)
    tap("1999")
    time.sleep(1.5)
    tap("Play")
    time.sleep(3)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(2)
    xml = screen()
    shot("29-unfinished")
    left = "Go on with Test Film (2021)"
    check("what was not finished is listed", 'text="Continue watching"' in xml and f'content-desc="{left}"' in xml)
    shell("input tap " + find(left, xml))
    time.sleep(2)
    # Not by the button, which takes long enough to reach the end. Then it counts as watched.
    shell("cmd media_session dispatch pause")
    time.sleep(1)
    check(f"it goes on there ({seconds()}, from {at})", at <= seconds() <= at + 12)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)
    tap("2021")
    time.sleep(1.5)
    tap("Mark as watched")
    time.sleep(1.5)
    xml = screen()
    check("a film can be marked as watched", 'text="Mark as not watched"' in xml and 'text="Watch again"' in xml)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(1.5)
    xml = screen()
    shot("29-watched")
    check("the list shows it as watched", 'text="Watched"' in xml)


def private_videos():
    add_videos("Secret.Party.mkv")
    start_again()
    def hold(label):
        at = find(label)
        shell(f"input swipe {at} {at} 900")
        time.sleep(1.5)
    def type_pin(pin):
        shell(f"input text {pin}; sleep 0.5; input keyevent KEYCODE_ENTER")
        time.sleep(2.5)
    hold("Secret.Party.mkv")
    shot("30-hide")
    tap("HIDE")
    time.sleep(1.5)
    type_pin("12")
    check("a short PIN is refused", "Use 4 to 8 digits" in screen())
    type_pin("2468")
    type_pin("2469")
    check("the PIN is asked twice", "The two PINs are not the same" in screen())
    type_pin("2468")
    time.sleep(2)
    xml = screen()
    shot("30-hidden")
    check("a private video leaves the list", "Secret.Party" not in xml and 'text="plain.mkv"' in xml)
    start_again()
    check("also after a new start", "Secret.Party" not in screen())
    tap("Private videos")
    time.sleep(1.5)
    type_pin("1111")
    xml = screen()
    check("a wrong PIN shows nothing", "That is not the PIN" in xml and "Secret.Party" not in xml)
    type_pin("2468")
    xml = screen()
    check("the right one shows it", 'text="Secret.Party.mkv"' in xml and 'text="plain.mkv"' not in xml)
    shell("input tap " + find("Secret.Party.mkv", xml))
    time.sleep(4)
    known = shell("dumpsys media_session")
    check(f"it plays, without its name outside of Pulse ({session()})", session() == "PLAYING" and "Private video" in known and "Secret.Party" not in known)
    shell("cmd media_session dispatch pause; sleep 1; input keyevent KEYCODE_HOME")
    time.sleep(2)
    shell(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    xml = screen()
    shot("30-back")
    check("coming back shows the main screen and not the video", 'text="plain.mkv"' in xml and "Secret.Party" not in xml and "Continue Private" not in xml)
    tap("Private videos")
    time.sleep(1.5)
    type_pin("2468")
    hold("Secret.Party.mkv")
    tap("SHOW")
    time.sleep(3)
    shell("input keyevent KEYCODE_BACK")
    time.sleep(2)
    check("it can be shown in the lists again", 'text="Secret.Party.mkv"' in screen())


# About the same time each. Within a part, some use what the ones before have left: the queue of `links`, the episodes of
# `next_episode`, and the posters of `show_pages`.
PARTS = (
    (first_start, skip_intro, seek_scene, private_videos),
    (links, repeated_part, playlists, streams, subtitle_delay, second_subtitles, the_end),
    (main_screen, next_episode, search_and_equalizer, online_subtitles, show_pages, film_pages),
)
if part == 2:
    update_by_hand()
if part > 1:
    prepare()
for step in PARTS[part - 1] if part else sum(PARTS, ()):
    try:
        step()
    except (SystemExit, IndexError, AttributeError, TypeError) as e:
        if step is first_start:
            raise  # Nothing else works without it.
        check(f"{step.__name__} ({e})", False)
        start_again()

if failed:
    print(shell("logcat -d -t 400", check=False))
    raise SystemExit("FAILED: " + "; ".join(failed))

if signed and part < 2:
    adb("uninstall", PKG)  # The test versions are signed with another key.
    adb("install", signed[0])
    shell(OPEN)
    time.sleep(8)
    clock = re.search(r'text="00:(\d+) / 00:50"', pause())
    expect(f"the signed app plays the video ({clock and clock.group(0)})", clock and int(clock.group(1)) >= 2)
    tap("Subtitles")
    time.sleep(1)
    shot("12-signed")
    expect("the signed app lists the subtitles", "Arabic" in screen())
