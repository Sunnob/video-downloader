"""Download portable tools directly from their publishers (no system installation)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from .i18n import translate
from . import __version__

RELEASES = (
    ("yt-dlp/yt-dlp", lambda name: name == "yt-dlp.exe", ("yt-dlp.exe",)),
    ("denoland/deno", lambda name: name == "deno-x86_64-pc-windows-msvc.zip", ("deno.exe",)),
    ("GyanD/codexffmpeg", lambda name: name.endswith("essentials_build.zip"), ("ffmpeg.exe", "ffprobe.exe")),
)


class SetupCancelled(Exception):
    pass


def request(url: str):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "LinkDrop/" + __version__}), timeout=30)


def install_tools(destination: Path, cancelled: threading.Event, notify: Callable[..., None]):
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    with tempfile.TemporaryDirectory(prefix=".setup-", dir=destination) as temporary:
        temporary = Path(temporary)
        stage = temporary / "ready"
        stage.mkdir()
        for repository, matches, filenames in RELEASES:
            if cancelled.is_set():
                raise SetupCancelled()
            notify("setup_checking", repository=repository)
            with request("https://api.github.com/repos/" + repository + "/releases/latest") as response:
                release = json.load(response)
            asset = next((item for item in release.get("assets", []) if matches(item["name"])), None)
            if not asset:
                raise RuntimeError(translate("en", "setup_no_asset", repository=repository))
            archive = temporary / asset["name"]
            digest = hashlib.sha256()
            downloaded = 0
            with request(asset["browser_download_url"]) as response, archive.open("wb") as output:
                total = int(response.headers.get("Content-Length", 0))
                while True:
                    if cancelled.is_set():
                        raise SetupCancelled()
                    chunk = response.read(1024 * 512)
                    if not chunk:
                        break
                    output.write(chunk)
                    digest.update(chunk)
                    downloaded += len(chunk)
                    size = f"{downloaded / 1048576:.0f}"
                    if total:
                        size += f" / {total / 1048576:.0f}"
                    notify("setup_size", repository=repository, size=size)
            expected = asset.get("digest") or ""
            if expected.startswith("sha256:") and digest.hexdigest() != expected[7:]:
                raise RuntimeError(translate("en", "setup_checksum", asset=asset["name"]))
            if archive.suffix == ".exe":
                shutil.copyfile(archive, stage / filenames[0])
            else:
                with zipfile.ZipFile(archive) as source:
                    for filename in filenames:
                        member = next((n for n in source.namelist() if Path(n).name == filename), None)
                        if member is None:
                            raise RuntimeError(translate("en", "setup_missing_file", filename=filename))
                        with source.open(member) as original, (stage / filename).open("wb") as output:
                            shutil.copyfileobj(original, output)
            records.append({"repository": repository, "version": release["tag_name"],
                            "asset": asset["name"], "url": asset["browser_download_url"],
                            "sha256": digest.hexdigest()})
        if cancelled.is_set():
            raise SetupCancelled()
        notify("setup_saving")
        for file in stage.iterdir():
            os.replace(file, destination / file.name)
        (destination / "versions.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
