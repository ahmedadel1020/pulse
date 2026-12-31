# Pulse

A modern pure-black native desktop media player written in **[Blood](https://github.com/anomalyco/blood)** for Windows 10/11 (x86-64).

## Download

Grab the latest prebuilt Windows binary (`pulse-vX.Y.Z-windows-x86_64.zip`) and `SHA256SUMS.txt` from the **GitHub Releases** page, unzip, and run `pulse.exe`.

> For 4K 10-bit HEVC `.mkv` hardware playback via Media Foundation, install the **HEVC Video Extensions** from the Microsoft Store.

## Features

- **Native Pure Black UI** — Built with Blood's GPU `ui` + `ui.kit` stack (Direct3D 12 / DirectWrite), hairline dark borders, rounded control deck, and zero background console window (`/SUBSYSTEM:WINDOWS`).
- **Themes & Accent Colors** — Three frameless themes and eight accents (Crimson, Scarlet, Blood, Rose, Amber, Ice, Emerald, Violet), switched live from **Settings** and saved between sessions:
  - **Obsidian Cinema** — edge-to-edge video under a slim title bar, with a floating transport bar
  - **Studio Deck** — icon rail, docked transport with level bars, and queue cards with file thumbnails
  - **Crimson Minimal** — full-bleed video inside a hairline rim, with a corner badge and one compact capsule; window buttons appear when the pointer nears the top edge
- **Hardware-Accelerated Playback** — Windows **Media Foundation + EVR** backend isolated behind Blood's `MediaEngine` service boundary, preserving native picture & pixel aspect ratio with pure-black letterboxing.
- **Pure-Blood `smear` Media Libraries** — Integrates vendored pure-Blood packages from [alecharmon/smear](https://github.com/alecharmon/smear) (`mp4`, `subs`, `mkv`, `loud`, `ac3`, `hevc`):
  - Instant header-only MKV/WebM codec probing (safe for multi-GB 4K movies)
  - Automatic extraction of embedded SRT / WebVTT / ASS / SSA subtitles
  - Bounded `2 MB` streaming MKV cluster reader with persistent `ac3` (AC-3 / E-AC-3 / DDP 5.1) → **WASAPI** PCM playback
  - Background `scope` / `fork` HEVC decoder & BT.709 8-bit/10-bit YUV 4:2:0 → BGRA32 converter
- **Floating Zero-Blink Subtitles** — Supports external `.srt` / `.vtt` (with UTF-8 BOM handling and sibling auto-load) plus embedded MKV/WebM subtitles rendered transparently via double-buffered Win32 `LWA_COLORKEY` outlined text with no background box.
- **True Borderless Fullscreen** — Strips the Windows title bar and expands to the full monitor rectangle. Top and bottom bars appear **only when touching the top or bottom edges** and hide immediately when moving back over the video.
- **Playlist, EQ & Color Controls, Persistence** — Collapsible side panel with **Queue**, **Equalizer**, **Color**, **Recent**, and **Settings** (theme, accent, frame step, subtitles) tabs, with resume positions saved to `%APPDATA%\Pulse\state.json`.
- **Pure-Blood `flac` Support** — Uses Blood's built-in `flac` package for header probing and PCM → WASAPI decoding.

## Controls

### Mouse (on video)
| Action | Effect |
| --- | --- |
| **Left-click** | Play / Pause |
| **Double left-click** | Toggle Fullscreen |
| **Right-click** | Open / Toggle Settings |
| **Top / Bottom edge hover** | Reveal fullscreen controls |

### Keyboard & Global Media Keys
| Key | Effect |
| --- | --- |
| `Space` / Media Play-Pause | Play / Pause |
| `F` / `Esc` | Toggle / Exit Fullscreen |
| `Left` / `Right` | Seek ±5 seconds |
| `Up` / `Down` | Volume ±5% |
| `M` | Mute |
| `S` | Toggle Subtitles |
| `,` / `.` | Frame step back / forward |
| `[` / `]` | Cycle playback speed (`0.25x–4x`) |

## Prerequisites (Windows 10/11 x86-64)

- **Blood `0.0.28`** (`blood.exe`)
- **LLVM 16+** (`clang.exe`, `lld-link.exe`)
- **Visual Studio Build Tools** (MSVC C++ workload + Windows 10/11 SDK)

> For 4K 10-bit HEVC `.mkv` playback through Media Foundation, install the **HEVC Video Extensions** from the Microsoft Store.

## Build & Test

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

## Project Layout

| Path | Purpose |
| --- | --- |
| `package.blood` / `workspace.blood` | Dependencies, Windows FFI config, and workspace members |
| `main.blood` | Opens the window and runs the `Runner` event loop |
| `app/` | What happens on each message or tick: `Msg`, the pure reducer, native dispatch, opening files, hotkeys, saved session |
| `model/` | Plain data and rules with no I/O: player state, queue, themes, formatting, and window geometry (`chrome.blood`) |
| `media/` | Decoding and parsing: the `MediaEngine` service, subtitles, FLAC, MKV, AC-3, HEVC, and the `smear` fallback player |
| `platform/` | The Windows side of Blood: `KinetoWinSys` bindings, `MediaEngine.Windows`, dialogs, and `state.json` storage |
| `ui/` | One file per theme (`theme_obsidian`, `theme_studio`, `theme_minimal`), plus the shared shell, panel, transport, and widgets |
| `win/` | C behind `KinetoWinSys`, one file per job: media session, video window, subtitle overlay, WASAPI, input, files, thumbnails |
| `*_tests.blood` | Unit tests, next to the code they cover |
| `vendor/` | Vendored pure-Blood `mp4`, `subs`, `mkv`, `loud`, `ac3`, `hevc` from `smear` |

## Credits

- Built with **[Blood](https://github.com/anomalyco/blood)** (`v0.0.28`)
- Pure-Blood media libraries vendored from **[alecharmon/smear](https://github.com/alecharmon/smear)**

## License

MIT
