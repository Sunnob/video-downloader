# Video Downloader — LinkDrop

A small Windows desktop application for downloading video and audio as MP4 or MP3. Built with Python and Tkinter, using yt-dlp and FFmpeg for media processing.

**Neon Edition 0.3** supports public YouTube videos/Shorts, Instagram video posts/Reels, and TikTok videos/share links through yt-dlp. The application name is **LinkDrop**.

The original sunset, palm silhouettes and neon cards are drawn locally with Tkinter. No external UI assets or online translation services are required.

## Windows application

Ready-to-run Windows builds are available from the latest successful [GitHub Actions run](https://github.com/Sunnob/video-downloader/actions). Open the run and download its **LinkDrop-Windows** artifact (GitHub sign-in is required). Extract the complete ZIP; its `LinkDrop.exe` and `_internal` folder must stay together.

1. Extract the **entire** `LinkDrop-Windows-v0.3.0.zip` archive into a regular folder, such as a folder on your desktop.
2. Open `LinkDrop.exe`. Keep the `_internal` folder next to it: the application needs it to run.
3. On first launch, click **Prepare app**. This downloads yt-dlp, Deno and FFmpeg from their official GitHub releases. An internet connection and several hundred MB of free space are required.
4. Paste a supported video link and click **Check video** to load its title and available quality options. Choose **MP4** for video or **MP3** for audio and select an output folder.
5. Start the download with the green button. Once the application confirms that the file has been saved, use the bottom-left button to open the output folder.

Python does not need to be installed. Component setup is normally required only once. **Update** downloads the latest components again. If a download fails, open **Log** to see the details.

## Interface language

The app starts in **English** by default. Use the sidebar selector to switch between **English**, **Русский**, **Español**, **Français** and **Deutsch** immediately. The selected language is remembered after closing and reopening the app.

You can switch languages during a download or component setup. The current link, format, folder, progress and running operation are preserved. App controls, status messages, validation errors and the log-window title update immediately; raw downloader diagnostics and video titles keep their original text. System file-picker controls follow your Windows language.

## Features

- Five interface languages, with live switching and a saved language preference.
- No accounts or API keys.
- Public YouTube videos/Shorts, Instagram Reels/video posts, and TikTok video/share links. Only the first entry of a multi-clip post is processed.
- Source quality discovery, including vertical-video resolutions. A vertical 1080 x 1920 clip is listed as 1080p.
- Optional phone-compatible MP4 creation and conversion of existing local videos.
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

The original download implementation was verified with complete MP4/MP3 downloads of the Blender Foundation's public Big Buck Bunny video and FFprobe inspection. Version 0.3 adds tests for multi-site URL validation, portrait quality discovery, real 10-bit-to-8-bit conversion, H.264/AAC output, fast-start MP4 layout, silent video, HDR tone mapping, preservation of originals, five-language switching and minimum-window layout. This is a point-in-time check, not a guarantee of future platform availability.

To run the real FFmpeg tests after preparing the components, also set `$env:LINKDROP_MEDIA_TEST = '1'`. They generate small synthetic clips locally and do not download social-media posts.

## Quality and phone compatibility

**Check video** populates the quality selector from source metadata. A source may offer only one quality. **Best available** selects the best reported source; a numbered option prefers that short-edge resolution or lower. If source formats change between inspection and download, yt-dlp can select another available format. There is no upscaling. Different selected qualities have different filenames to avoid reusing a lower-quality download.

Enable **Phone-compatible MP4** to create a separate `… [phone].mp4` file after downloading video. It uses H.264 video, 8-bit yuv420p pixels, AAC audio when present, MP4 fast-start layout and a 60-fps cap. Tagged PQ/HLG HDR is tone-mapped to SDR. This is real re-encoding, takes extra processing time and can change file size and image detail. Resolution is preserved apart from rounding odd dimensions down by one pixel. Device-specific resolution and codec-level limits still apply.

For files you already downloaded, open **Phone-ready file** in the sidebar, select a video and output folder, and click **Create compatible MP4**. Originals are never overwritten or deleted. Existing output names receive a numbered suffix; incomplete conversion files are removed on cancellation/failure. Corrupted or incomplete sources cannot always be repaired.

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
| `linkdrop/jobs.py` | Cancellable processes, safe output copies and phone MP4 conversion |
| `linkdrop/i18n.py` | English and Russian messages and language fallback |
| `linkdrop/locales.py` | Offline Spanish, French and German translations |
| `linkdrop/setup_tools.py` | Portable tool downloads from official releases |
| `tests/` | Unit and application integration tests |
| `build.ps1` | Reproducible Windows build steps |

## Limits

Platform changes can break downloads or require a tool update; network and regional restrictions can also affect availability. A public URL is not a guarantee that extraction will work. Private, paid, member-only and login-restricted videos are not supported. The app does not import cookies or bypass authentication or DRM. Profiles, photo-only posts and bulk playlists are outside this version's scope. Progress refers to the current stream; a video may download video and audio separately before merging. Cancelled downloads can leave `.part` files for a later retry.

Downloads are saved to the chosen folder (default `Downloads/LinkDrop`). Folder, language and phone-profile preferences are persisted in `%LOCALAPPDATA%/LinkDrop/settings.json`; the diagnostic log stays in memory. Older settings remain compatible. Tool version and checksum records are saved in `tools/versions.json`. For isolated tests, use `LINKDROP_DATA_DIR` and `LINKDROP_DOWNLOAD_DIR`.

Use the app only for content you are authorized to download, and respect YouTube's terms and applicable rights. See [YouTube's terms](https://www.youtube.com/static?template=terms).

## License

The LinkDrop code is MIT-licensed. Downloaded tools have their own licenses; see [THIRD_PARTY.md](THIRD_PARTY.md).
