"""Pure helpers: URL validation and safe yt-dlp argument construction."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
QUALITIES = {"720p": 720, "1080p": 1080, "1440p": 1440, "2160p": 2160}


def normalize_url(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Вставь ссылку на видео YouTube.")
    if len(value) > 4096 or any(ord(c) < 32 for c in value):
        raise ValueError("Эта ссылка выглядит некорректно.")
    if "://" not in value:
        value = "https://" + value
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
            raise ValueError()
        if parsed.port not in {None, 80, 443}:
            raise ValueError()
        host = (parsed.hostname or "").lower()
        parts = parsed.path.strip("/").split("/")
        if host in {"youtu.be", "www.youtu.be"} and len(parts) == 1:
            video_id = parts[0]
        elif host in HOSTS and parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        elif host in HOSTS and len(parts) == 2 and parts[0] in {"shorts", "live", "embed"}:
            video_id = parts[1]
        else:
            raise ValueError()
        if not VIDEO_ID.fullmatch(video_id):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise ValueError("Нужна ссылка на одно видео YouTube, Shorts или youtu.be.") from None
    return "https://www.youtube.com/watch?v=" + video_id


def make_command(tools: Path, url: str, folder: Path, mode: str, quality: str) -> list[str]:
    """Use an argument list, never a shell or interpolated command string."""
    url = normalize_url(url)
    if mode not in {"video", "audio"} or quality not in QUALITIES:
        raise ValueError("Неизвестный формат или качество.")
    command = [
        str(tools / "yt-dlp.exe"), "--ignore-config", "--no-playlist",
        "--no-simulate", "--no-colors", "--newline", "--progress",
        "--progress-delta", "0.3", "--socket-timeout", "20", "--retries", "3",
        "--windows-filenames", "--trim-filenames", "150", "--no-overwrites",
        "--ffmpeg-location", str(tools), "--no-js-runtimes",
        "--js-runtimes", "deno:" + str(tools / "deno.exe"),
        "--paths", str(folder.resolve()),
        "--output", "%(title).140B [%(id)s].%(ext)s",
        "--progress-template",
        "download:LINKDROP_PROGRESS:%(progress.status)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s",
        "--print", "before_dl:LINKDROP_TITLE:%(title)j",
        "--print", "after_move:LINKDROP_FILE:%(filepath)j",
    ]
    if mode == "audio":
        command += ["--format", "bestaudio/best", "--extract-audio", "--audio-format", "mp3", "--audio-quality", "192K"]
    else:
        height = QUALITIES[quality]
        command += ["--format", f"bv[ext=mp4][height<={height}]+ba[ext=m4a]/b[ext=mp4][height<={height}]", "--merge-output-format", "mp4"]
    return command + ["--", url]


def parse_progress(line: str) -> dict | None:
    prefix = "LINKDROP_PROGRESS:"
    if not line.startswith(prefix):
        return None
    fields = line[len(prefix):].split("|")
    if len(fields) != 6:
        return None

    def number(value: str) -> float:
        try:
            result = float(value)
            return result if result >= 0 and result < float("inf") else 0
        except ValueError:
            return 0

    status, downloaded, total, estimated, speed, eta = fields
    size = number(total) or number(estimated)
    return {"status": status, "percent": min(100, number(downloaded) / size * 100) if size else None,
            "speed": number(speed), "eta": number(eta)}


def parse_json_event(line: str, prefix: str) -> str | None:
    if not line.startswith(prefix):
        return None
    try:
        value = json.loads(line[len(prefix):])
        return value if isinstance(value, str) else None
    except (json.JSONDecodeError, TypeError):
        return None


def friendly_error(message: str) -> str:
    text = message.lower()
    if any(s in text for s in ("sign in", "not a bot", "cookies", "po token", "403", "challenge")):
        return "YouTube ограничил загрузку. Попробуй другое доступное видео или обнови компоненты."
    if any(s in text for s in ("private video", "unavailable", "removed", "members-only", "age-restricted")):
        return "Видео недоступно, удалено или требует входа. Такие видео эта версия не скачивает."
    if "requested format is not available" in text:
        return "Этот формат недоступен. Попробуй другое качество или режим MP3."
    if any(s in text for s in ("timed out", "name resolution", "connection", "network", "certificate")):
        return "Не удалось подключиться. Проверь интернет и попробуй ещё раз."
    if any(s in text for s in ("permission denied", "access is denied", "no space", "disk full")):
        return "Не удалось сохранить файл. Проверь свободное место и доступ к выбранной папке."
    return "Загрузка не завершена. Подробности можно посмотреть в журнале."
