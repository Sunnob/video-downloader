# Video Downloader — LinkDrop

A small Windows desktop application for downloading video and audio as MP4 or MP3. Built with Python and Tkinter, using yt-dlp and FFmpeg for media processing.

Currently supports public YouTube video links and Shorts. The application name is **LinkDrop**.

## Windows application

1. Extract the **entire** `LinkDrop-Windows.zip` archive into a regular folder, such as a folder on your desktop.
2. Open `LinkDrop.exe`. Keep the `_internal` folder next to it: the application needs it to run.
3. On first launch, click the large green preparation button. This downloads yt-dlp, Deno and FFmpeg from their official GitHub releases. An internet connection and several hundred MB of free space are required.
4. Paste a supported video link, choose **MP4** for video or **MP3** for audio, and select an output folder.
5. Start the download with the green button. Once the application confirms that the file has been saved, use the bottom-left button to open the output folder.

Python does not need to be installed. Component setup is normally required only once. The update control downloads the latest components again. If a download fails, open the session log using the bottom-right button to see the details.

## Features

- Russian desktop interface; no accounts or API keys.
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

The initial Windows build was verified with 20 passing tests, an actual first-run component setup, and complete MP4/MP3 downloads of the Blender Foundation's public Big Buck Bunny video. FFprobe was used to inspect the resulting media streams. This is a point-in-time check, not a guarantee of future YouTube availability.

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
| `linkdrop/setup_tools.py` | Portable tool downloads from official releases |
| `tests/` | Unit and application integration tests |
| `build.ps1` | Reproducible Windows build steps |

## Limits

This is a first version. YouTube changes can break downloads or require a tool update; network and regional restrictions can also affect availability. The app does not guarantee every link will work. Private, paid, member-only and login-restricted videos are not supported. It does not import cookies or bypass authentication or DRM. Some videos do not offer the requested MP4 resolution. Progress refers to the current stream; a video may download video and audio separately before merging. Cancelled downloads can leave `.part` files for a later retry.

Downloads are saved to the chosen folder (default `Downloads/LinkDrop`). Only the selected folder is persisted in `%LOCALAPPDATA%/LinkDrop/settings.json`; the diagnostic log stays in memory. Tool version and checksum records are saved in `tools/versions.json`. For isolated tests, use `LINKDROP_DATA_DIR` and `LINKDROP_DOWNLOAD_DIR`.

Use the app only for content you are authorized to download, and respect YouTube's terms and applicable rights. See [YouTube's terms](https://www.youtube.com/static?template=terms).

## License

The LinkDrop code is MIT-licensed. Downloaded tools have their own licenses; see [THIRD_PARTY.md](THIRD_PARTY.md).
