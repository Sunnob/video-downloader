"""Cancellable subprocess execution and non-destructive mobile MP4 conversion."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Callable

from .core import ValidationError, make_media_probe_command, make_phone_command

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class JobCancelled(Exception):
    pass


class ProcessRunner:
    def __init__(self, cancelled: threading.Event):
        self.cancelled = cancelled
        self.lock = threading.Lock()
        self.process: subprocess.Popen | None = None

    def run(self, command: list[str], folder: Path, on_line: Callable[[str], None]) -> int:
        with self.lock:
            if self.cancelled.is_set():
                raise JobCancelled()
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                                       creationflags=NO_WINDOW, cwd=folder,
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            self.process = process
        try:
            assert process.stdout is not None
            with process.stdout:
                for line in process.stdout:
                    on_line(line.rstrip())
            code = process.wait()
            if self.cancelled.is_set():
                raise JobCancelled()
            return code
        except BaseException:
            self.stop()
            process.wait(timeout=12)
            raise
        finally:
            with self.lock:
                if self.process is process:
                    self.process = None

    def capture(self, command: list[str], folder: Path) -> str:
        lines, size = [], 0
        def append(line):
            nonlocal size
            size += len(line)
            if size > 24 * 1024 * 1024:
                raise RuntimeError("The metadata response is too large")
            lines.append(line)
        code = self.run(command, folder, append)
        output = "\n".join(lines)
        if code:
            raise RuntimeError(output[-6000:] or f"Process exited with code {code}")
        return output

    def stop(self):
        with self.lock:
            process = self.process
        if process and process.poll() is None:
            try:
                if os.name == "nt":
                    result = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            creationflags=NO_WINDOW, timeout=8, check=False)
                    if result.returncode == 0:
                        return
                if process.poll() is None:
                    process.kill()
            except (OSError, subprocess.TimeoutExpired):
                if process.poll() is None:
                    process.kill()


def unique_phone_path(source: Path, folder: Path) -> Path:
    stem = source.stem[:150] + " [phone]"
    candidate, index = folder / (stem + ".mp4"), 2
    while candidate.exists():
        candidate = folder / f"{stem} ({index}).mp4"
        index += 1
    return candidate


def phone_convert(runner: ProcessRunner, tools: Path, source: Path, folder: Path,
                  notify: Callable[[str, object], None]) -> Path:
    source, folder = source.resolve(), folder.resolve()
    metadata = json.loads(runner.capture(make_media_probe_command(tools, source), folder))
    streams = metadata.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    if not video:
        raise ValidationError("error_no_video")
    try:
        duration = max(0, float(metadata.get("format", {}).get("duration", 0)))
    except (TypeError, ValueError):
        duration = 0
    hdr = video.get("color_transfer") in {"smpte2084", "arib-std-b67"}
    target = unique_phone_path(source, folder)
    temporary = folder / (".linkdrop-" + uuid.uuid4().hex + ".mp4")
    notify("conversion_start", source.name)
    def progress(line):
        if line.startswith("out_time_us=") and duration:
            try:
                value = min(99, max(0, int(line.split("=", 1)[1]) / 1_000_000 / duration * 100))
                notify("conversion_progress", value)
            except ValueError:
                pass
        elif line.startswith(("[", "Error", "error")) or "Invalid" in line:
            notify("line", line)
    try:
        code = runner.run(make_phone_command(tools, source, temporary, hdr), folder, progress)
        if code or not temporary.is_file():
            raise RuntimeError("Phone conversion failed; the original file has been kept")
        output = json.loads(runner.capture(make_media_probe_command(tools, temporary), folder))
        output_streams = output.get("streams", [])
        if not any(item.get("codec_name") == "h264" and item.get("pix_fmt") == "yuv420p" for item in output_streams):
            raise RuntimeError("The converted video did not pass the compatibility check")
        if any(item.get("codec_type") == "audio" and item.get("codec_name") != "aac" for item in output_streams):
            raise RuntimeError("The converted audio did not pass the compatibility check")
        if runner.cancelled.is_set():
            raise JobCancelled()
        # Windows rename fails if the destination appeared in the meantime.
        temporary.rename(target)
        return target
    finally:
        if temporary.exists():
            temporary.unlink()
