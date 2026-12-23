from __future__ import annotations

import json
import subprocess
from pathlib import Path


def _ffmpeg(args: list[str]) -> None:
    result = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise AssertionError(f"ffmpeg failed: {result.stderr[-600:]}")


def make_clip(path: Path, duration: float = 2.0, color: str = "red", size: str = "180x320") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={size}:d={duration}:r=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ]
    )


def make_audio(path: Path, duration: float = 1.0, freq: int = 440) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={freq}:duration={duration}",
            "-c:a",
            "libmp3lame",
            str(path),
        ]
    )


def probe_media(path: Path) -> dict:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height:format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        raise AssertionError(f"ffprobe failed: {result.stderr[-600:]}")
    return json.loads(result.stdout)
