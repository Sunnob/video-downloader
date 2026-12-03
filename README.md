# Video Downloader — LinkDrop

A small Windows desktop application for downloading video and audio as MP4 or MP3. Built with Python and Tkinter, using yt-dlp and FFmpeg for media processing.

Currently supports public YouTube video links and Shorts. The application name is **LinkDrop**.

## Windows application

1. Extract the **entire** `LinkDrop-Windows.zip` archive into a regular folder, such as a folder on your desktop.
2. Open `LinkDrop.exe`. Keep the `_internal` folder next to it: the application needs it to run.
3. On first launch, click **Prepare app**. This downloads yt-dlp, Deno and FFmpeg from their official GitHub releases. An internet connection and several hundred MB of free space are required.
4. Paste a supported video link, choose **MP4** for video or **MP3** for audio, and select an output folder.
5. Start the download with the green button. Once the application confirms that the file has been saved, use the bottom-left button to open the output folder.

Python does not need to be installed. Component setup is normally required only once. **Update** downloads the latest components again. If a download fails, open **Log** to see the details.

## Interface language

The app starts in **English** by default. Use the language selector in the top-right corner to switch between **English** and **Russian** immediately. The selected language is remembered after closing and reopening the app.

You can switch languages during a download or component setup. The current link, format, folder, progress and running operation are preserved. App controls, status messages, validation errors and the log-window title update immediately; raw downloader diagnostics and video titles keep their original text. System file-picker controls follow your Windows language.

## Features

- English and Russian desktop interface, with live switching and a saved language preference.
- No accounts or API keys.
- Single videos, Shorts and `youtu.be` links; playlist parameters are discarded.
- MP4 with sound, up to 720p / 1080p / 1440p / 2160p when available in the source.
- MP3 conversion at 192 kbps (does not improve the original audio quality).
- Progress, cancellation, output-folder selection and session diagnostics.
- Portable component setup with release SHA-256 verification when provided by GitHub.
- No shell interpolation, no browser-cookie collection and no telemetry.

## Run from source

Windows 10/11 x64, Python 3.11+ with Tkinter. Runtime Python packages are not required: the UI uses the standard library and launches the portable tools as subprocesses.

```powershell
python main.py
```

Use the preparation button on first launch, or download the tools from the command line:

```powershell
python scripts/fetch_tools.py
```

## Tests

```powershell
python -m unittest discover -s tests -v
```

Optional UI and subprocess integration tests (require a Windows desktop and Tk):

```powershell
$env:LINKDROP_UI_TEST = '1'
python -m unittest discover -s tests -v
```

Tests cover supported and malicious URL inputs, argument construction, progress events, tool checksums, safe extraction, UI validation, process completion and cancellation. They do not download media from YouTube.

The original download implementation was verified with complete MP4/MP3 downloads of the Blender Foundation's public Big Buck Bunny video and FFprobe inspection. Version 0.2 adds tests for live language switching during downloads and setup, persisted preferences, translated errors and compatibility with older settings. This is a point-in-time check, not a guarantee of future YouTube availability.

## Build a Windows application

```powershell
.\build.ps1
```

Output: `dist/LinkDrop/LinkDrop.exe`. Distribute the **whole** `dist/LinkDrop` folder. Third-party media tools are downloaded on the recipient's machine during setup and are not included in the application release.

## Project layout

| File | Purpose |
| --- | --- |
| `main.py` | Application entry point |
| `linkdrop/app.py` | Window, background worker and UI events |
| `linkdrop/core.py` | URL validation, command options and progress parsing |
| `linkdrop/i18n.py` | English and Russian messages and language fallback |
| `linkdrop/setup_tools.py` | Portable tool downloads from official releases |
| `tests/` | Unit and application integration tests |
| `build.ps1` | Reproducible Windows build steps |

## Limits

This is a first version. YouTube changes can break downloads or require a tool update; network and regional restrictions can also affect availability. The app does not guarantee every link will work. Private, paid, member-only and login-restricted videos are not supported. It does not import cookies or bypass authentication or DRM. Some videos do not offer the requested MP4 resolution. Progress refers to the current stream; a video may download video and audio separately before merging. Cancelled downloads can leave `.part` files for a later retry.

Downloads are saved to the chosen folder (default `Downloads/LinkDrop`). The selected folder and interface language are persisted in `%LOCALAPPDATA%/LinkDrop/settings.json`; the diagnostic log stays in memory. Settings created by version 0.1 remain compatible and default to English. Tool version and checksum records are saved in `tools/versions.json`. For isolated tests, use `LINKDROP_DATA_DIR` and `LINKDROP_DOWNLOAD_DIR`.

Use the app only for content you are authorized to download, and respect YouTube's terms and applicable rights. See [YouTube's terms](https://www.youtube.com/static?template=terms).

## License

The LinkDrop code is MIT-licensed. Downloaded tools have their own licenses; see [THIRD_PARTY.md](THIRD_PARTY.md).
