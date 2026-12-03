# Third-party components

The MIT license covers LinkDrop's own code. It does not relicense its dependencies.

The Windows app bundles CPython (Python Software Foundation License), Tcl/Tk (BSD-style terms) and the PyInstaller bootloader (GPL with its bootloader exception). Their original license notices are preserved under the packaged `_internal/licenses` directory. PyInstaller's exception permits distribution of the packaged application under its own license.

These tools are **not distributed in the LinkDrop application archive**. On the user's explicit setup/update action, LinkDrop downloads their public Windows releases directly from the publishers:

| Tool | Publisher and license information |
| --- | --- |
| yt-dlp | https://github.com/yt-dlp/yt-dlp — Unlicense for source; the standalone executable contains additional third-party components; see upstream third-party notices |
| Deno | https://github.com/denoland/deno — MIT and third-party notices |
| FFmpeg / FFprobe (Gyan essentials build) | https://github.com/GyanD/codexffmpeg and https://www.gyan.dev/ffmpeg/builds/ — GPL build, with corresponding license and source/build information provided upstream |

The resolved versions, release URLs and downloaded SHA-256 checksums are recorded in `tools/versions.json`. If you redistribute those binaries yourself, review and fulfill their separate license and source-distribution obligations.
