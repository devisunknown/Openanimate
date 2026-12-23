from __future__ import annotations

import json
import logging
import math
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont

from openanimate.models import ComposeResult
from openanimate.projects import (
    ProjectError,
    get_project,
    load_music,
    load_shots,
    project_dir,
    resolve_inside,
)

logger = logging.getLogger(__name__)

OUTPUT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,40}$")
TARGET_SIZES: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
}
FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


class ComposeError(Exception):
    pass


@dataclass(frozen=True)
class SubtitleCue:
    start: float
    end: float
    text: str


def target_size(aspect_ratio: str) -> tuple[int, int]:
    if aspect_ratio not in TARGET_SIZES:
        raise ComposeError(
            f"Unsupported aspect ratio {aspect_ratio!r}. Use one of {', '.join(TARGET_SIZES)}."
        )
    return TARGET_SIZES[aspect_ratio]


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            timeout=600,
        )
    except FileNotFoundError as exc:
        raise ComposeError(
            f"{cmd[0]} was not found on PATH. Install FFmpeg, for example with 'brew install ffmpeg', then call compose_video again."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ComposeError(f"{cmd[0]} took longer than 10 minutes and was stopped. Check the clips, then call compose_video again.") from exc


def probe_duration(path: Path) -> float:
    result = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ]
    )
    if result.returncode != 0:
        raise ComposeError(
            f"Could not read the media file {path.name}: {result.stderr.strip()[-300:]}. "
            "Regenerate the file, then call compose_video again."
        )
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise ComposeError(
            f"Could not read the duration of {path.name}. Regenerate the file, then call compose_video again."
        ) from exc
    if not math.isfinite(duration) or duration <= 0:
        raise ComposeError(
            f"Media file {path.name} has no usable duration. Regenerate the file, then call compose_video again."
        )
    return duration


def probe_video_info(path: Path) -> tuple[float, int, int]:
    result = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height:format=duration",
            "-of",
            "json",
            str(path),
        ]
    )
    if result.returncode != 0:
        raise ComposeError(f"Could not read the exported video {path.name}: {result.stderr.strip()[-300:]}.")
    try:
        data = json.loads(result.stdout)
        stream = data["streams"][0]
        return float(data["format"]["duration"]), int(stream["width"]), int(stream["height"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ComposeError(
            f"Could not read the size of the exported video {path.name}. Call compose_video again."
        ) from exc


def format_srt_time(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def build_srt(cues: list[SubtitleCue]) -> str:
    blocks: list[str] = []
    for index, cue in enumerate(cues, start=1):
        blocks.append(
            f"{index}\n{format_srt_time(cue.start)} --> {format_srt_time(cue.end)}\n{cue.text}\n"
        )
    return "\n".join(blocks)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        path = Path(candidate)
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap_text(text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont, max_width: int) -> list[str]:
    scratch = PILImage.new("RGBA", (8, 8))
    draw = ImageDraw.Draw(scratch)
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if not current or draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def render_subtitle_png(text: str, width: int, height: int, destination: Path) -> None:
    image = PILImage.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font_size = max(28, int(width * 0.05))
    font = _load_font(font_size)
    lines = _wrap_text(text, font, int(width * 0.84))
    if not lines:
        raise ComposeError("A subtitle line is empty. Call generate_voice with text, then compose_video again.")
    line_height = int(font_size * 1.3)
    bottom_margin = int(height * 0.12)
    y = height - bottom_margin - (len(lines) - 1) * line_height
    stroke = max(3, font_size // 10)
    for line in lines:
        draw.text(
            (width // 2, y),
            line,
            font=font,
            fill=(255, 255, 255, 255),
            stroke_width=stroke,
            stroke_fill=(0, 0, 0, 255),
            anchor="ms",
        )
        y += line_height
    image.save(destination, "PNG")


def compose_project(
    project_id: str,
    output_name: str = "final",
    burn_subtitles: bool = True,
    voice_volume: float = 1.0,
    music_volume: float = 0.25,
) -> ComposeResult:
    if not isinstance(output_name, str) or not OUTPUT_NAME_PATTERN.match(output_name):
        raise ComposeError(
            "output_name must be one name with letters, digits, '-' or '_', for example 'final'. Do not add a folder or extension."
        )
    for label, value in (("voice_volume", voice_volume), ("music_volume", music_volume)):
        if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ComposeError(f"{label} must be a number at or above 0, for example 1.0 or 0.25.")

    try:
        project = get_project(project_id)
        shots = load_shots(project_id)
    except ProjectError as exc:
        raise ComposeError(str(exc)) from exc
    if not shots:
        raise ComposeError(
            f"Project {project_id!r} has no storyboard. Call save_storyboard first, then generate_keyframe, animate_shot, get_job and compose_video."
        )

    problems: list[str] = []
    for shot in shots:
        if not shot.clip:
            problems.append(f"{shot.id} has no clip (call animate_shot, then get_job until completed)")
            continue
        try:
            clip_path = resolve_inside(project_id, shot.clip)
        except ProjectError as exc:
            problems.append(f"{shot.id} clip path is invalid ({exc})")
            continue
        if not clip_path.is_file():
            problems.append(
                f"{shot.id} clip file {shot.clip!r} is missing (call get_job for the animation job, or animate_shot with regenerate=True)"
            )
    if problems:
        raise ComposeError("Cannot compose: " + "; ".join(problems) + ".")

    root = project_dir(project_id)
    base_path = resolve_inside(project_id, ".")
    clip_rels: list[str] = []
    clip_durations: list[float] = []
    for shot in shots:
        clip_rels.append(shot.clip)
        clip_durations.append(probe_duration(root / shot.clip))

    voice_entries: list[tuple[str, float, str, str, float]] = []
    offset = 0.0
    for shot, clip_duration in zip(shots, clip_durations):
        if shot.voice:
            try:
                voice_path = resolve_inside(project_id, shot.voice)
            except ProjectError as exc:
                raise ComposeError(str(exc)) from exc
            if not voice_path.is_file():
                raise ComposeError(
                    f"Voice file {shot.voice!r} for shot {shot.id!r} is missing. "
                    "Call generate_voice for that shot with regenerate=True, then compose_video."
                )
            voice_duration = probe_duration(voice_path)
            voice_entries.append((shot.id, offset, shot.voice, shot.voice_text or "", voice_duration))
        offset += clip_duration

    music_rel: str | None = None
    try:
        track = load_music(project_id)
    except ProjectError as exc:
        raise ComposeError(str(exc)) from exc
    if track is not None:
        try:
            music_path = resolve_inside(project_id, track.path)
        except ProjectError as exc:
            raise ComposeError(str(exc)) from exc
        if not music_path.is_file():
            raise ComposeError(
                f"Music file {track.path!r} is missing. Call add_music with regenerate=True, then compose_video."
            )
        music_rel = track.path

    total = sum(clip_durations)
    width, height = target_size(project.aspect_ratio)

    cues: list[SubtitleCue] = []
    shot_starts: dict[str, float] = {}
    cursor = 0.0
    for shot, clip_duration in zip(shots, clip_durations):
        shot_starts[shot.id] = cursor
        cursor += clip_duration
    for shot_id, start, _, voice_text, voice_duration in voice_entries:
        if not voice_text.strip():
            continue
        clip_end = min(
            total,
            start + next(duration for shot, duration in zip(shots, clip_durations) if shot.id == shot_id),
        )
        end = min(clip_end, start + max(voice_duration, 0.5))
        if end <= start + 0.05:
            end = min(total, start + 0.5)
        cues.append(SubtitleCue(start=start, end=end, text=voice_text.strip()))

    srt_rel = f"exports/{output_name}.srt"
    video_rel = f"exports/{output_name}.mp4"
    srt_path = root / srt_rel
    srt_path.write_text(build_srt(cues), encoding="utf-8")

    subtitle_dir_rel = f"exports/.subs_{output_name}"
    subtitle_dir = root / subtitle_dir_rel
    if subtitle_dir.exists():
        shutil.rmtree(subtitle_dir)
    subtitle_dir.mkdir(parents=True, exist_ok=True)

    input_args: list[str] = []
    for clip_rel in clip_rels:
        input_args += ["-i", clip_rel]
    for _, _, voice_rel, _, _ in voice_entries:
        input_args += ["-i", voice_rel]
    if music_rel is not None:
        input_args += ["-i", music_rel]

    sub_input_start = len(clip_rels) + len(voice_entries) + (1 if music_rel is not None else 0)
    subtitle_pngs: list[Path] = []
    if burn_subtitles:
        for index, cue in enumerate(cues):
            png_rel = f"{subtitle_dir_rel}/cue_{index:02d}.png"
            render_subtitle_png(cue.text, width, height, root / png_rel)
            subtitle_pngs.append(root / png_rel)
            input_args += ["-loop", "1", "-framerate", "30", "-t", f"{total:.3f}", "-i", png_rel]

    try:
        filter_parts: list[str] = []
        for index in range(len(clip_rels)):
            filter_parts.append(
                f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},fps=30,format=yuv420p,setsar=1,setpts=PTS-STARTPTS[v{index}]"
            )
        if len(clip_rels) == 1:
            filter_parts.append("[v0]null[vbase]")
        else:
            labels = "".join(f"[v{index}]" for index in range(len(clip_rels)))
            filter_parts.append(f"{labels}concat=n={len(clip_rels)}:v=1:a=0[vbase]")

        previous = "vbase"
        if burn_subtitles:
            for index, cue in enumerate(cues):
                source_index = sub_input_start + index
                filter_parts.append(f"[{source_index}:v]format=rgba[sub{index}]")
                filter_parts.append(
                    f"[{previous}][sub{index}]overlay=0:0:enable='between(t,{cue.start:.3f},{cue.end:.3f})'[vsub{index}]"
                )
                previous = f"vsub{index}"
        video_label = previous

        audio_inputs: list[str] = []
        if voice_entries or music_rel is not None:
            filter_parts.append(
                f"anullsrc=r=48000:cl=stereo,atrim=duration={total:.3f},asetpts=PTS-STARTPTS[abase]"
            )
            audio_inputs.append("[abase]")
            for index, (shot_id, start, _, _, _) in enumerate(voice_entries):
                source_index = len(clip_rels) + index
                delay_ms = max(0, int(round(start * 1000)))
                filter_parts.append(
                    f"[{source_index}:a]aresample=48000,aformat=channel_layouts=stereo,"
                    f"adelay={delay_ms}:all=1,volume={float(voice_volume):.3f}[vo{index}]"
                )
                audio_inputs.append(f"[vo{index}]")
            if music_rel is not None:
                source_index = len(clip_rels) + len(voice_entries)
                fade = f",afade=t=out:st={total - 1.0:.3f}:d=1" if total > 1.5 else ""
                filter_parts.append(
                    f"[{source_index}:a]aresample=48000,aformat=channel_layouts=stereo,"
                    f"volume={float(music_volume):.3f},atrim=duration={total:.3f}{fade}[mus]"
                )
                audio_inputs.append("[mus]")
            if len(audio_inputs) == 1:
                filter_parts.append("[abase]anull[aout]")
            else:
                joined = "".join(audio_inputs)
                filter_parts.append(
                    f"{joined}amix=inputs={len(audio_inputs)}:duration=longest:normalize=0,"
                    f"atrim=duration={total:.3f}[aout]"
                )
        else:
            filter_parts.append(
                f"anullsrc=r=48000:cl=stereo,atrim=duration={total:.3f},asetpts=PTS-STARTPTS[aout]"
            )

        filter_graph = ";".join(filter_parts)
        command = (
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
            + input_args
            + [
                "-filter_complex",
                filter_graph,
                "-map",
                f"[{video_label}]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "30",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                "-t",
                f"{total:.3f}",
                video_rel,
            ]
        )
        logger.info(
            "Composing %s with %s clips, %s voice tracks, music=%s, %s subtitle cues",
            project_id,
            len(clip_rels),
            len(voice_entries),
            music_rel is not None,
            len(cues),
        )
        result = _run(command, cwd=root)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "unknown FFmpeg error").strip()[-900:]
            raise ComposeError(
                f"FFmpeg failed while composing the video: {detail}. "
                "Check that the clips play, then call compose_video again."
            )
        video_path = root / video_rel
        if not video_path.is_file():
            raise ComposeError("FFmpeg finished but no video file was created. Call compose_video again.")
        duration, out_width, out_height = probe_video_info(video_path)
    finally:
        shutil.rmtree(subtitle_dir, ignore_errors=True)

    return ComposeResult(
        project_id=project_id,
        video_path=str(video_path),
        srt_path=str(srt_path),
        duration_seconds=round(duration, 3),
        width=out_width,
        height=out_height,
        shot_count=len(shots),
        voice_tracks=len(voice_entries),
        music_used=music_rel is not None,
        subtitle_cues=len(cues),
    )
