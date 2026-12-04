"""URL validation, source inspection and safe subprocess argument builders."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .i18n import translate

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
IG_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
TT_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}
SHORT_TT_HOSTS = {"vm.tiktok.com", "vt.tiktok.com"}
QUALITIES = {"best": 0, **{f"{n}p": n for n in (144, 240, 360, 480, 540, 576, 720, 1080, 1440, 2160, 4320)}}


class ValidationError(ValueError):
    def __init__(self, message_key: str):
        self.message_key = message_key
        super().__init__(translate("en", message_key))


def normalize_url(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValidationError("empty_url")
    if len(value) > 4096 or any(ord(c) < 32 for c in value) or "\\" in value:
        raise ValidationError("bad_url")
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
        elif host in IG_HOSTS and len(parts) == 2 and parts[0] in {"p", "reel", "reels", "tv"}:
            if not re.fullmatch(r"[A-Za-z0-9_-]{5,64}", parts[1]):
                raise ValueError()
            kind = "reel" if parts[0] == "reels" else parts[0]
            return f"https://www.instagram.com/{kind}/{parts[1]}/"
        elif host in TT_HOSTS and len(parts) == 3 and parts[0].startswith("@") and parts[1] == "video":
            if not re.fullmatch(r"@[A-Za-z0-9_.-]{1,64}", parts[0]) or not re.fullmatch(r"\d{10,25}", parts[2]):
                raise ValueError()
            return f"https://www.tiktok.com/{parts[0]}/video/{parts[2]}"
        elif host in SHORT_TT_HOSTS and len(parts) == 1:
            if not re.fullmatch(r"[A-Za-z0-9_-]{4,80}", parts[0]):
                raise ValueError()
            return f"https://{host}/{parts[0]}/"
        elif host in TT_HOSTS and len(parts) == 2 and parts[0] == "t":
            if not re.fullmatch(r"[A-Za-z0-9_-]{4,80}", parts[1]):
                raise ValueError()
            return f"https://www.tiktok.com/t/{parts[1]}/"
        else:
            raise ValueError()
        if not VIDEO_ID.fullmatch(video_id):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise ValidationError("unsupported_url") from None
    return "https://www.youtube.com/watch?v=" + video_id


def platform_name(value: str) -> str:
    try:
        host = urlsplit(normalize_url(value)).hostname or ""
    except ValueError:
        return ""
    return "Instagram" if "instagram" in host else "TikTok" if "tiktok" in host else "YouTube"


def common_options(tools: Path) -> list[str]:
    return [
        str(tools / "yt-dlp.exe"), "--ignore-config", "--no-playlist", "--playlist-items", "1",
        "--no-colors", "--encoding", "utf-8", "--socket-timeout", "20", "--retries", "3",
        "--ffmpeg-location", str(tools), "--no-js-runtimes",
        "--js-runtimes", "deno:" + str(tools / "deno.exe"),
    ]


def make_probe_command(tools: Path, url: str) -> list[str]:
    return common_options(tools) + ["--skip-download", "--dump-single-json", "--", normalize_url(url)]


def quality_options(info: dict) -> list[str]:
    """Resolution uses the short edge: vertical 1080x1920 is 1080p."""
    choices = set()
    for item in info.get("formats") or []:
        if item.get("vcodec") == "none" or item.get("has_drm"):
            continue
        width, height = item.get("width"), item.get("height")
        dimensions = [int(x) for x in (width, height) if isinstance(x, (int, float)) and 0 < x <= 32768]
        if dimensions:
            choices.add(min(dimensions))
    if not choices:
        dimensions = [int(info[k]) for k in ("width", "height") if isinstance(info.get(k), (int, float)) and 0 < info[k] <= 32768]
        if dimensions:
            choices.add(min(dimensions))
    return ["best"] + [f"{n}p" for n in sorted(choices, reverse=True)]


def single_video_info(info: dict) -> dict:
    if not isinstance(info, dict):
        raise ValidationError("error_no_video")
    entries = info.get("entries")
    if entries is not None:
        first = next((entry for entry in entries if isinstance(entry, dict)), None)
        if first is None:
            raise ValidationError("error_no_video")
        info = first
    if not isinstance(info, dict) or not any(
        item.get("vcodec") != "none" for item in info.get("formats") or []
    ) and not info.get("url"):
        raise ValidationError("error_no_video")
    return info


def make_command(tools: Path, url: str, folder: Path, mode: str, quality: str) -> list[str]:
    url = normalize_url(url)
    if mode not in {"video", "audio"} or not re.fullmatch(r"(best|[1-9]\d{1,4}p)", quality):
        raise ValidationError("invalid_format")
    command = common_options(tools) + [
        "--no-simulate", "--newline", "--progress", "--progress-delta", "0.3",
        "--windows-filenames", "--trim-filenames", "150", "--no-overwrites",
        "--paths", str(folder.resolve()), "--output", "%(title).100B [%(id)s] [" + (quality if mode == "video" else "audio") + "].%(ext)s",
        "--progress-template",
        "download:LINKDROP_PROGRESS:%(progress.status)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s",
        "--print", "before_dl:LINKDROP_TITLE:%(title)j",
        "--print", "after_move:LINKDROP_FILE:%(filepath)j",
    ]
    if mode == "audio":
        command += ["--format", "bestaudio/best", "--extract-audio", "--audio-format", "mp3", "--audio-quality", "192K"]
    else:
        sorting = "res,vcodec:h264,acodec:aac" if quality == "best" else f"res:{quality[:-1]},vcodec:h264,acodec:aac"
        command += ["--format", "bv*+ba/b", "--format-sort-force", "--format-sort", sorting,
                    "--merge-output-format", "mp4", "--remux-video", "mp4"]
    return command + ["--", url]


def make_media_probe_command(tools: Path, source: Path) -> list[str]:
    return [str(tools / "ffprobe.exe"), "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,pix_fmt,width,height,color_transfer,color_primaries,color_space",
            "-of", "json", str(source.resolve())]


def make_phone_command(tools: Path, source: Path, target: Path, hdr: bool = False) -> list[str]:
    filters = "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1,format=yuv420p"
    if hdr:
        filters = "zscale=t=linear:npl=100,format=gbrpf32le,tonemap=tonemap=hable:desat=0,zscale=p=bt709:t=bt709:m=bt709:r=tv," + filters
    color_options = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                     "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709"] if hdr else []
    return [str(tools / "ffmpeg.exe"), "-hide_banner", "-nostdin", "-loglevel", "warning", "-n",
            "-i", str(source.resolve()), "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
            "-vf", filters, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high",
            "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-fpsmax", "60", "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats"] + color_options + [str(target.resolve())]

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


def friendly_error_key(message: str) -> str:
    text = message.lower()
    if any(s in text for s in ("sign in", "not a bot", "cookies", "po token", "403", "challenge", "login required", "log in")):
        return "error_restricted"
    if any(s in text for s in ("private video", "unavailable", "removed", "members-only", "age-restricted")):
        return "error_unavailable"
    if "requested format is not available" in text:
        return "error_format"
    if any(s in text for s in ("timed out", "name resolution", "connection", "network", "certificate")):
        return "error_network"
    if any(s in text for s in ("permission denied", "access is denied", "no space", "disk full")):
        return "error_folder"
    return "error_generic"


def friendly_error(message: str, language: str = "en") -> str:
    return translate(language, friendly_error_key(message))
