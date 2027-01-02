# Pulse

A free, pure-black media player for Windows 10 and 11 (64-bit). It plays your video and music files with hardware acceleration, subtitles, three themes, and a playlist. There is also a smaller version for [Android](#android).

## Install

1. Open the **[latest release](https://github.com/ahmedadel1020/pulse/releases/latest)** and download `pulse-vX.Y.Z-setup.exe`.
2. Run it. It installs for your account only, so it needs no administrator rights.
3. Open **Pulse** from the Start menu.

**If Windows shows "Windows protected your PC":** the installer isn't code-signed yet, so SmartScreen doesn't recognize it. If you downloaded it from the release page above, choose **More info → Run anyway**. To verify the file first, compare the output of `Get-FileHash .\pulse-vX.Y.Z-setup.exe` with `SHA256SUMS.txt` on the release page.

**No install:** download `pulse-vX.Y.Z-windows-x86_64.zip` instead, unzip it, and run `pulse.exe`. Keep `vcruntime140.dll` in the same folder.

**4K / HEVC video:** if an HEVC (H.265) file won't play smoothly, install **HEVC Video Extensions** from the Microsoft Store.

**Uninstall:** go to Settings → Apps → Installed apps → Pulse. Your settings stay in `%APPDATA%\Pulse`; delete that folder to remove them too.

### Updates

Pulse asks GitHub for a newer version when it starts, and once a day while it is open. If there is one, it downloads the installer, compares it with the published checksum, and installs it when you close Pulse. To install it at once, choose **Settings → Restart to update**. When an update is ready, the start screen says so, too. Nothing about you or your files is sent with that.

Turn this off with **Settings → Automatic: off**; **Check for updates** still works. A copy from the portable zip downloads the installer, too, but runs it only when you press **Install**; that puts Pulse in its usual place and leaves the portable copy as it is. Versions before 0.5.0 cannot update themselves, so install a newer one by hand once.

## Android

For Android 7 and later. The main screen shows the videos on your phone, and the one you watched last. Pulse plays video and music, shows embedded and loaded subtitles, also in two languages at once, with delay, colors, background, font (Cairo, Tajawal, and Amiri come with Pulse), size, and position, and continues where you stopped. At the end of an episode, it goes on with the next one; after the last video, it closes by itself. It also plays web links, including `.m3u8` streams. Anime4K and the color sliders are only on Windows.

When you go to another app while a video plays, it goes on in a small window. **Settings → When you leave Pulse** can change that to sound only, which also plays with the screen off, or to a pause. Move two fingers apart on the video to zoom in, up to four times, and drag with both to see another part. Close to the size of the screen, the picture snaps to **Fill**, and when all of it shows, to **Fit**. The button beside **Rotate screen** switches between the two. Settings also saves the picture that shows.

1. On your phone, open the **[latest release](https://github.com/ahmedadel1020/pulse/releases/latest)** and download `pulse-vX.Y.Z-android.apk`.
2. Open it and allow your browser to install apps when Android asks.

| Gesture on the picture | Effect |
| --- | --- |
| **Tap** | Show or hide the controls |
| **Drag the seek bar** | Show the scene and the time under your finger |
| **Double-tap** in the middle | Play / Pause |
| **Double-tap** on the left or right side | 5 seconds back or forward, and 5 more for each further tap |
| **Swipe left or right**, also after holding | Seek back or forward |
| **Swipe up or down** on the left half | Screen brightness |
| **Swipe up or down** on the right half | Volume |

The main screen lists the videos on your phone, the newest first, with a line that shows how far you watched each. Android asks once whether Pulse may see them. **Back** returns from a video to this list. Type a few words of the name or folder in the search field to find a video.

The list button has the queue, where you add files and web links, repeat a part of a video, and save the queue as a playlist. Playlists keep the files that you opened in Pulse itself; Android does not let Pulse open files again that came from another app.

The lock button ignores all touches, until you touch the screen and then **Unlock**. The note button has the audio tracks, a volume boost of up to 200%, the equalizer with its presets, and the audio delay.

Subtitles in a file show by themselves, in your languages for online subtitles, the one you chose last, or else the phone's language. Pulse finds others on the internet; see [Online subtitles](#online-subtitles).

Pulse checks for updates when it starts and when you come back to it, and downloads them. The main screen shows when one is ready. The first time you press **Install** there or in Settings, Android asks you to allow Pulse to install apps. After that, on Android 12 and later, updates can install by themselves when you leave Pulse.

## Play something

Use **Open file** or **Open folder** on the start screen, click one of your recent files there, or drop files, folders, or subtitles on the window. You can also right-click a file in File Explorer and choose **Open with → Pulse** (you may need **Choose another app** the first time).

**Web link** plays a video or music file from the web. Use the address of the file itself, such as `https://example.com/film.mp4`, not of the page that shows it. Streams that end in `.m3u8` play only on Android.

Pulse opens these file types; what plays also depends on the codecs installed in Windows:

- **Video:** `.mp4` `.mkv` `.avi` `.wmv` `.mov` `.webm`
- **Audio:** `.mp3` `.flac` `.wav` `.m4a` `.aac` `.wma` `.ogg` `.opus`
- **Subtitles:** `.srt`, `.vtt`, `.ass`, and `.ssa` files, plus text subtitles embedded in MKV/WebM and MP4, and Blu-ray picture subtitles (PGS) in MKV. Those from DVDs (VobSub) show only on the phone.

### Next episode and sleep timer

When a file such as `Silo.S01E03.mkv` ends and nothing else is in the queue, Pulse plays `Silo.S01E04.mkv` from the same folder. A card shows it for 8 seconds first, with **Cancel** and **Play now**. The **Next** button goes there at once. Turn this off with **Settings → Play the next episode**.

**Settings → Sleep timer** pauses after 15, 30, or 60 minutes, or stops when the file ends. Both work on Windows and Android. On Android, Pulse finds the next episode only when it may see your videos.

### Skip the intro

While the intro of an episode plays, **Skip intro** goes to where the episode starts. On Windows, `K` does the same. Pulse knows the place from files that name their chapters, such as "Opening". For other files, mark it once: open **Queue**, press **Start here** beside **Intro of** the show where the intro starts, and **End here** where it ends. All episodes of that show then have the button. This works on Windows and Android.

### Shows, films, and what you have not finished

Episodes are grouped by show, and films have a page of their own, where you can go on, start over, or mark the film as watched. An episode or a film counts as watched once you have played nine tenths of it. **Continue watching** lists everything you began and did not finish, the last one first.

- **Windows:** open **Library** in the side panel. Pulse looks in the folders of the files you have played; **Add a folder** adds others, with the folders inside them. Click the check mark of an episode to change whether it was watched. The start screen shows what you have not finished, too; **×** in the Library takes a file off that list.
- **Android:** choose **Shows** or **Films** on the main screen. Hold an episode to change whether it was watched, or hold a video under **Continue watching** to take it off the list.
- **Posters and details** are off at first. When you turn them on, Pulse sends the names of your shows and films, and nothing else, to Cinemeta, a public service that Pulse does not run. The page of a film or show then also says what it is about, how it is rated, and who is in it. Pulse keeps all of that on your device.

Films are found by a year or release words in the name, such as `Dune.2021.mkv`, or because they are at least 40 minutes long. Shows are found by file names such as `Silo.S01E03.mkv`, or by the folder when the file is only named `S01E03`.

### Private videos

Private videos leave every list in Pulse: the library, the recent files, **Continue watching**, and the search. Only a page behind a PIN of 4 to 8 digits shows them.

- **Windows:** press the lock beside a file under **Recent**, or **Keep this film private** on the page of a film. **Library → Private videos** opens the page, where you can also add files and folders. **Lock** closes it together with a private video that is open.
- **Android:** hold a video, show, or film on the main screen and choose to hide it or its whole folder. The lock at the top opens the page. Pulse locks it again when you leave the app, and the notification only says "Private video".

Pulse hides these files, but does not encrypt or move them, so other programs can still open them. It never looks up their names on the internet by itself. Pulse cannot bring back a forgotten PIN: only removing its settings does, which are `%APPDATA%\Pulse\state.json` on Windows and the app's storage on Android.

## Online subtitles

Open the subtitles panel, and choose your languages under **Online**, the preferred one first. From then on, when you open a film or an episode without subtitles in that language, Pulse finds them and shows the ones that fit your file best. The panel lists the others. Pulse keeps them for the last 200 videos, so the next time they show at once, also without a connection. This works on Windows and Android.

Pulse downloads a few results and compares when their lines start with the subtitles that are inside your file, in any language. It shows the closest match, moves lines that are early or late to the right time, and marks results with **fits**. When your file has no subtitles inside, Pulse goes by the release name and by which results agree with each other, which is less exact.

- **The title comes from the file name**, such as `Silo.S01E03.1080p.mkv` or `Dune (2021).mkv`, or from the folder when the file is only named `S01E03`. If Pulse takes the wrong one, choose **Wrong title?** and type it, such as `Silo S1E3`.
- **Where they come from:** Pulse asks Cinemeta and OpenSubtitles through the public services of [Stremio](https://www.stremio.com/), which need no account. They are not run by Pulse, so they may change or stop.
- **SubSource and SubDL:** open **Settings**, and click one under **Online subtitles**. Its setup page opens in your browser. Enter your free key from that service there, and choose your languages. At the end, press **Copy**, and Pulse connects by itself. On Android, **Install** works too.
- **Your key:** the link holds it, so Pulse keeps the link only on your device and never shows it. Pulse looks at what you copy only while you connect a service, and for half an hour at most.
- **What is sent:** only the title, year, and episode, never the file. Pulse does not search by itself for videos that do not look like a film or an episode, such as your own recordings. Until you choose a language, nothing is sent for subtitles. Turn off **Search when a video opens** to search only when you press the button.

## Features

- **Native Pure Black UI** — Built with Blood's GPU `ui` + `ui.kit` stack (Direct3D 12 / DirectWrite), hairline dark borders, rounded control deck, and zero background console window (`/SUBSYSTEM:WINDOWS`).
- **Themes & Accent Colors** — Three frameless themes and eight accents (Crimson, Scarlet, Blood, Rose, Amber, Ice, Emerald, Violet), switched live from **Settings** and saved between sessions:
  - **Obsidian Cinema** — edge-to-edge video under a slim title bar, with a floating transport bar
  - **Studio Deck** — icon rail, dark gray panels, and large controls docked under the video
  - **Crimson Minimal** — full-bleed video inside a hairline rim, with a corner badge and one compact capsule; window buttons appear when the pointer nears the top edge
- **Hardware-Accelerated Playback** — Windows **Media Foundation + EVR** backend isolated behind Blood's `MediaEngine` service boundary, preserving native picture & pixel aspect ratio with pure-black letterboxing.
- **Pure-Blood `smear` Media Libraries** — Integrates vendored pure-Blood packages from [alecharmon/smear](https://github.com/alecharmon/smear) (`mp4`, `subs`, `mkv`, `loud`, `ac3`, `hevc`):
  - Instant header-only MKV/WebM codec probing (safe for multi-GB 4K movies)
  - Embedded SRT / WebVTT / ASS / SSA subtitles from files of any size, read in the background through the file's index when it has one
  - Bounded `2 MB` streaming MKV cluster reader with persistent `ac3` (AC-3 / E-AC-3 / DDP 5.1) → **WASAPI** PCM playback
  - Background `scope` / `fork` HEVC decoder & BT.709 8-bit/10-bit YUV 4:2:0 → BGRA32 converter
- **DTS Sound** — Plays DTS, DTS-ES, DTS 96/24, and DTS-HD tracks of MKV files, which Windows cannot, in stereo with [dcadec](https://github.com/foo86/dcadec).
- **Anime4K** — Click **A4K** beside **CC** to sharpen and upscale anime with [Anime4K](https://github.com/bloc97/Anime4K) on the graphics card. **Picture** has its modes A, B, and C, and Fast or High quality. It does not run on HDR video.
- **Picture Size & Saved Pictures** — **Picture** shows the whole video (**Fit**), removes black bars by cutting off the edges (**Fill**), or stretches it. **Save this picture** puts a PNG, without subtitles, in the folder `Pulse` of your pictures.
- **Small Player** — The button beside fullscreen keeps the video in front of other apps. Drag it, or resize it at its edges. Point at it for its buttons; double-click to go back.
- **Picture Colors** — Set brightness, contrast, and saturation in **Picture**. They do not work on HDR video.
- **Sound Panel** — Choose the audio track, make quiet movies up to twice as loud, and play sound earlier or later when it does not match the picture, by up to 5 seconds. Other files start in the language you chose last when they have it. The delay applies to the current file only.
- **Repeat a Part** — Press `L` where a part starts and again where it ends, and it repeats until you press `L` once more. **Queue** has a button for it too, and white marks on the seek bar show the part.
- **Playlists** — **Queue → Playlists** saves the queue under a name and plays it again later. Deleting a playlist leaves your files alone.
- **Equalizer** — In **Sound**, raise or lower five bands, from 60 Hz to 14 kHz, by up to 12 dB, or pick a preset: Bass, Voice, Treble, Music, or Night. A limiter keeps raised bands from distorting.
- **Subtitle Timing** — When subtitles are early or late, choose **Match a line I hear** in the subtitles panel and press the line at the moment you hear it. **Match the speech** does it by itself: Pulse listens to parts of the film and moves the lines to where somebody speaks. It also does that for subtitles from the internet when the film has none of its own to compare with. Also on Android, for subtitles from the internet.
- **Two Languages at Once** — Add **Second subtitles** in the same panel, such as English below and Arabic above. Each has a delay of its own. Other files with both languages then show both. Also on Android.
- **Subtitles Panel** — Click **CC** to switch between embedded tracks and subtitle files, load another file, shift the timing by 0.1 or 0.5 seconds, and choose the color, background, font, size, position, weight, and edge. The text style is saved; the delay applies to the current file only. The panel also opens in fullscreen, beside the video. Like **Settings**, it closes after 5 seconds without use. Subtitle files next to the video load automatically, including Arabic and Cyrillic files in older Windows encodings.
- **True Borderless Fullscreen** — Strips the Windows title bar and expands to the full monitor rectangle. Top and bottom bars appear **only when touching the top or bottom edges** and hide immediately when moving back over the video.
- **Playlist, EQ & Color Controls, Persistence** — Collapsible side panel with **Queue**, **Sound**, **Picture**, **Subtitles**, **Library**, **Recent**, and **Settings** (theme, accent, frame step, updates) tabs. Queue and Recent show a picture of each file and how much of it you watched. Positions are saved to `%APPDATA%\Pulse\state.json`. Pulse starts with the file you opened last, paused where you stopped.
- **Pure-Blood `flac` Support** — Uses Blood's built-in `flac` package for header probing and PCM → WASAPI decoding.

## Controls

### Mouse (on video)
| Action | Effect |
| --- | --- |
| **Left-click** | Play / Pause |
| **Double left-click** | Toggle Fullscreen |
| **Right-click** | Open / Toggle Settings |
| **Wheel** | Volume ±5% |
| **Point at the seek bar** | Show the scene and the time there |
| **Drop files, a folder, or subtitles** | Play or load them |
| **Top / Bottom edge hover** | Reveal fullscreen controls |

### Keyboard & Global Media Keys
| Key | Effect |
| --- | --- |
| `Space` / Media Play-Pause | Play / Pause |
| `F` / `Esc` | Toggle / Exit Fullscreen |
| `Left` / `Right` | Seek ±5 seconds; hold to go on |
| `Up` / `Down` | Volume ±5%; hold to go on |
| `M` | Mute |
| `I` | Small player, and back |
| `C` | Picture size: Fit, Fill, Stretch |
| `P` | Save the picture |
| `L` | Repeat a part: set its start, then its end, then stop |
| `K` | Skip the intro |
| `S` | Toggle Subtitles |
| `,` / `.` | Frame step back / forward |
| `[` / `]` | Slower / Faster (`0.25x–4x`) |

## Build from source

You only need this to work on Pulse itself. On Windows 10/11 x86-64, install:

- **Blood `0.0.28`** (`blood.exe`)
- **LLVM 16+** (`clang.exe`, `lld-link.exe`)
- **Visual Studio Build Tools** (MSVC C++ workload + Windows 10/11 SDK)

```powershell
blood check
blood test
blood build kineto.main -o pulse.exe
.\pulse.exe
```

You can also open a file directly from the command line:

```powershell
.\pulse.exe "C:\path\to\movie.mp4"
```

### Build the Android app

The app is in `android/`. With JDK 17, Gradle 8.13, and the Android SDK (platform 36) installed:

```powershell
cd android
gradle assembleDebug
```

`gradle testDebugUnitTest` checks the audio delay and boost. `android/test/emulator.py` tries the app on an emulator; the release workflow runs it. Published files are signed with the key in the repository secrets `ANDROID_KEYSTORE_B64` and `ANDROID_KEYSTORE_PASSWORD`. Phones refuse an update signed with any other key, so keep a backup of it.

### Build the installer

With [Inno Setup 6](https://jrsoftware.org/isinfo.php) installed, build `pulse.exe`, copy `vcruntime140.dll` next to it from `VC\Redist\MSVC\<version>\x64\Microsoft.VC*.CRT` in your Visual Studio folder, then run:

```powershell
ISCC.exe /DAppVersion=0.9.0 installer\pulse.iss
```

The installer is written to `dist\`. Blood builds for CPUs with AVX2 by default; set `$env:BLOOD_CPU = "x86-64-v2"` before `blood build` if you'll share the result.

### Publish a release

Raise `version` in `package.blood` and merge it to `main`.

The [Release workflow](.github/workflows/release.yml) then tests, builds, and test-installs Pulse, creates the matching tag, and publishes the installer, zip, Android app, and checksums. If that version already has a tag, it builds without publishing. Run it manually from the Actions tab to do the same without publishing.

## Project Layout

| Path | Purpose |
| --- | --- |
| `package.blood` / `workspace.blood` | Dependencies, Windows FFI config, and workspace members |
| `main.blood` | Opens the window and runs the `Runner` event loop |
| `app/` | What happens on each message or tick: `Msg`, the pure reducer, native dispatch, opening files, hotkeys, saved session |
| `model/` | Plain data and rules with no I/O: player state, queue, themes, formatting, and window geometry (`chrome.blood`) |
| `media/` | Decoding and parsing: the `MediaEngine` service, subtitles, FLAC, MKV, AC-3, DTS, HEVC, and the `smear` fallback player |
| `platform/` | The Windows side of Blood: `KinetoWinSys` bindings, `MediaEngine.Windows`, dialogs, and `state.json` storage |
| `ui/` | One file per theme (`theme_obsidian`, `theme_studio`, `theme_minimal`), plus the shared shell, panel, transport, and widgets |
| `win/` | C behind `KinetoWinSys`, one file per job: media session, video window, subtitle overlay, WASAPI, equalizer with boost and delay, input, files, thumbnails, posters, updater, and the filter and held picture that make Anime4K switch smoothly |
| `android/` | The Android app (Kotlin and Media3) and its emulator test |
| `tools/` | `anime4k.py`, which converts the Anime4K shaders into `win/anime4k_shaders.h` |
| `installer/` | Inno Setup script, app icon, and third-party license notices |
| `*_tests.blood` | Unit tests, next to the code they cover |
| `vendor/` | Vendored pure-Blood `mp4`, `subs`, `mkv`, `loud`, `ac3`, `hevc` from `smear`, and the C library `dcadec` |

## Credits

- Built with **[Blood](https://github.com/anomalyco/blood)** (`v0.0.28`)
- Upscaling by **[Anime4K](https://github.com/bloc97/Anime4K)** (MIT)
- DTS decoding by **[dcadec](https://github.com/foo86/dcadec)** (LGPL 2.1 or later), unchanged in `vendor/dcadec`
- Android playback by **[AndroidX Media3](https://github.com/androidx/media)** (Apache 2.0)
- Pure-Blood media libraries vendored from **[alecharmon/smear](https://github.com/alecharmon/smear)**

## License

MIT

The subtitle fonts in the Android app, Cairo, Tajawal, and Amiri, are under the SIL Open Font License. Their licenses are beside them in `android/app/src/main/assets/fonts`.
