# Pulse

A modern pure-black & crimson red native desktop media player written in **[Blood](https://github.com/anomalyco/blood)** for Windows 10/11 (x86-64).

## Download

Grab the latest prebuilt Windows binary (`pulse-vX.Y.Z-windows-x86_64.zip`) and `SHA256SUMS.txt` from the **GitHub Releases** page, unzip, and run `pulse.exe`.

> For 4K 10-bit HEVC `.mkv` hardware playback via Media Foundation, install the **HEVC Video Extensions** from the Microsoft Store.

## Features

- **Native Pure Black & Crimson Red UI** — Built with Blood's GPU `ui` + `ui.kit` stack (Direct3D 12 / DirectWrite), hairline dark borders, rounded control deck, and zero background console window (`/SUBSYSTEM:WINDOWS`).
- **Hardware-Accelerated Playback** — Windows **Media Foundation + EVR** backend isolated behind Blood's `MediaEngine` service boundary, preserving native picture & pixel aspect ratio with pure-black letterboxing.
- **Pure-Blood `smear` Media Libraries** — Integrates vendored pure-Blood packages from [alecharmon/smear](https://github.com/alecharmon/smear) (`mp4`, `subs`, `mkv`, `loud`, `ac3`, `hevc`):
  - Instant header-only MKV/WebM codec probing (safe for multi-GB 4K movies)
  - Automatic extraction of embedded SRT / WebVTT / ASS / SSA subtitles
  - Bounded `2 MB` streaming MKV cluster reader with persistent `ac3` (AC-3 / E-AC-3 / DDP 5.1) → **WASAPI** PCM playback
  - Background `scope` / `fork` HEVC decoder & BT.709 8-bit/10-bit YUV 4:2:0 → BGRA32 converter
- **Floating Zero-Blink Subtitles** — Supports external `.srt` / `.vtt` (with UTF-8 BOM handling and sibling auto-load) plus embedded MKV/WebM subtitles rendered transparently via double-buffered Win32 `LWA_COLORKEY` outlined text with no background box.
- **True Borderless Fullscreen** — Strips the Windows title bar and expands to the full monitor rectangle. Top and bottom bars appear **only when touching the top or bottom edges** and hide immediately when moving back over the video.
- **Playlist, EQ & Color Controls, Persistence** — Collapsible side drawer with **Queue**, **EQ & Color** (5-band EQ + brightness/contrast/saturation), and **Recent** tabs with resume positions saved to `%APPDATA%\Pulse\state.json`.
- **Pure-Blood `flac` Support** — Uses Blood's built-in `flac` package for header probing and PCM → WASAPI decoding.

## Controls

### Mouse (on video)
| Action | Effect |
| --- | --- |
| **Left-click** | Play / Pause |
| **Double left-click** | Toggle Fullscreen |
| **Right-click** | Open / Toggle Settings (EQ & Color) |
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

| File | Purpose |
| --- | --- |
| `package.blood` / `workspace.blood` | Dependencies, Windows FFI config, and workspace members |
| `main.blood` | `Runner` event loop, reducer, hotkeys, fullscreen edge reveal, persistence |
| `ui_shell.blood` | Pure-black & crimson red native `ui` layout |
| `model.blood` | Domain state, queue helpers, formatting, resume & recent history |
| `subtitle.blood` | External `.srt` / `.vtt` parser with UTF-8 BOM stripping |
| `storage.blood` | `std.json` persistence (`load_state` / `save_state`) |
| `engine.blood` | Platform-agnostic `MediaEngine` service + `Memory` mock layer |
| `win_backend.blood` | `KinetoWinSys` extern service & `MediaEngine.Windows` layer |
| `win/kineto_win.c` | Media Foundation, EVR, WASAPI, borderless fullscreen, subtitle overlay, dialogs |
| `smear_bridge.blood` / `smear_player.blood` | `smear` MKV probing, embedded subtitles, persistent `ac3`→WASAPI, `hevc` YUV→BGRA |
| `kineto_tests.blood` | Unit test suite (`17` tests) |
| `vendor/` | Vendored pure-Blood `mp4`, `subs`, `mkv`, `loud`, `ac3`, `hevc` from `smear` |

## Credits

- Built with **[Blood](https://github.com/anomalyco/blood)** (`v0.0.28`)
- Pure-Blood media libraries vendored from **[alecharmon/smear](https://github.com/alecharmon/smear)**

## License

MIT
