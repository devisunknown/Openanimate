from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from openanimate import db
from openanimate.compose import (
    OUTPUT_NAME_PATTERN,
    ComposeError,
    probe_duration,
    probe_video_info,
    target_size,
)
from openanimate.config import PACKAGE_ROOT
from openanimate.models import (
    EditCanvas,
    EditLayer,
    EditResult,
    EditSpec,
    RenderHistory,
    RenderRecord,
    RenderResult,
    Shot,
)
from openanimate.projects import (
    ProjectError,
    get_project,
    load_music,
    load_shots,
    project_dir,
    resolve_inside,
)

logger = logging.getLogger(__name__)

REMOTION_DIR = PACKAGE_ROOT / "remotion"
RENDER_SCRIPT = REMOTION_DIR / "scripts" / "render.mjs"
COMPOSITION_ID = "OpenAnimate"
DEFAULT_FPS = 30
EDIT_FILE = "edit.json"
RENDER_TIMEOUT_SECONDS = 900
MAX_RENDER_HISTORY = 100
REMOTION_PACKAGES = ("bundler", "media", "renderer")
MAX_TEXT_CHARS = 1000
COLOR_PATTERN = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
ASSET_SUFFIXES: dict[str, set[str]] = {
    "clip": {".mp4", ".mov", ".webm"},
    "image": {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"},
    "audio": {".mp3", ".wav", ".m4a", ".aac", ".ogg"},
}


class EditError(Exception):
    pass


class RenderError(Exception):
    pass


def _edit_path(project_id: str) -> Path:
    return project_dir(project_id) / EDIT_FILE


def _asset(project_id: str, src: str | None, kind: str, index: int) -> str:
    label = f"Layer {index} ({kind})"
    if not isinstance(src, str) or not src.strip():
        raise EditError(f"{label} needs a src path inside the project folder, for example 'shots/shot-01_clip.mp4'.")
    cleaned = src.strip()
    if cleaned.startswith("/") or "\\" in cleaned:
        raise EditError(f"{label} src {cleaned!r} must be a relative path inside the project folder.")
    suffix = Path(cleaned).suffix.lower()
    allowed = ASSET_SUFFIXES[kind]
    if suffix not in allowed:
        raise EditError(
            f"{label} file {cleaned!r} has the wrong file type. Use one of {', '.join(sorted(allowed))}."
        )
    try:
        path = resolve_inside(project_id, cleaned)
    except ProjectError as exc:
        raise EditError(f"{label}: {exc}") from exc
    if not path.is_file():
        raise EditError(f"{label} file {cleaned!r} is missing from the project folder. Add the file or change src.")
    return path.relative_to(project_dir(project_id)).as_posix()


def _check_color(value: str | None, label: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not COLOR_PATTERN.match(value):
        raise EditError(f"{label} must be a hex color such as '#000000' or '#ffcc00'.")


def validate_edit(project_id: str, edit: EditSpec) -> EditSpec:
    try:
        get_project(project_id)
    except ProjectError as exc:
        raise EditError(str(exc)) from exc
    if not edit.layers:
        raise EditError(
            "Edit needs at least one layer. Call get_edit to see the default plan, add or change layers, then call save_edit."
        )
    _check_color(edit.background, "background")
    canvas = edit.canvas
    for index, layer in enumerate(edit.layers):
        label = f"Layer {index} ({layer.type})"
        if layer.start + layer.duration > canvas.duration_frames:
            raise EditError(
                f"{label} ends at frame {layer.start + layer.duration}, after the last frame {canvas.duration_frames}. "
                f"Keep start + duration at or below {canvas.duration_frames}."
            )
        _check_color(layer.color, f"{label} color")
        for field_name in ("x", "y"):
            value = getattr(layer, field_name)
            if value is not None and not math.isfinite(value):
                raise EditError(f"{label} {field_name} must be a finite number.")
        if layer.style != "plain" and layer.type != "text":
            raise EditError(f"{label} cannot use style {layer.style!r}. Only text layers have a style.")
        if layer.type in ("clip", "audio") and layer.animation != "none":
            raise EditError(
                f"{label} does not support animation {layer.animation!r}. Use animation on text, image or shape layers."
            )
        if layer.type == "clip":
            if layer.text is not None:
                raise EditError(f"{label} cannot have text. Use a separate text layer.")
            layer.src = _asset(project_id, layer.src, "clip", index)
        elif layer.type == "image":
            if layer.text is not None:
                raise EditError(f"{label} cannot have text. Use a separate text layer.")
            if layer.height is not None:
                raise EditError(f"{label} uses width only; the height follows the image. Remove height.")
            layer.src = _asset(project_id, layer.src, "image", index)
        elif layer.type == "text":
            if layer.src is not None:
                raise EditError(f"{label} cannot have src. Text layers use the text field.")
            if layer.height is not None:
                raise EditError(f"{label} uses width only. Remove height.")
            if not isinstance(layer.text, str) or not layer.text.strip():
                raise EditError(f"{label} needs text. Write the words to show.")
            if len(layer.text) > MAX_TEXT_CHARS:
                raise EditError(f"{label} text is too long ({len(layer.text)} characters). Keep it at or below {MAX_TEXT_CHARS}.")
        elif layer.type == "audio":
            if layer.text is not None:
                raise EditError(f"{label} cannot have text. Use a separate text layer.")
            if layer.fade_in_frames > layer.duration or layer.fade_out_frames > layer.duration:
                raise EditError(f"{label} fade frames cannot be longer than the layer duration ({layer.duration}).")
            layer.src = _asset(project_id, layer.src, "audio", index)
        elif layer.type == "shape":
            if layer.src is not None or layer.text is not None:
                raise EditError(f"{label} cannot have src or text. Use width, height and color.")
            if layer.width is None or layer.height is None:
                raise EditError(f"{label} needs width and height in pixels.")
    return edit


def _require_shots_with_clips(project_id: str) -> list[Shot]:
    try:
        shots = load_shots(project_id)
    except ProjectError as exc:
        raise EditError(str(exc)) from exc
    if not shots:
        raise EditError(
            f"Project {project_id!r} has no storyboard. Call save_storyboard first, then generate_keyframe, animate_shot and get_job."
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
                f"{shot.id} clip file {shot.clip!r} is missing "
                "(call get_job for the animation job, or animate_shot with regenerate=True)"
            )
    if problems:
        raise EditError("Cannot build the default edit: " + "; ".join(problems) + ".")
    return shots


def build_default_edit(project_id: str) -> EditSpec:
    try:
        project = get_project(project_id)
    except ProjectError as exc:
        raise EditError(str(exc)) from exc
    shots = _require_shots_with_clips(project_id)
    root = project_dir(project_id)
    width, height = target_size(project.aspect_ratio)
    fps = DEFAULT_FPS

    clip_frames: list[int] = []
    for shot in shots:
        try:
            duration = probe_duration(root / shot.clip)
        except ComposeError as exc:
            raise EditError(str(exc)) from exc
        clip_frames.append(max(1, int(round(duration * fps))))
    total_frames = sum(clip_frames)

    layers: list[EditLayer] = []
    shot_starts: list[int] = []
    cursor = 0
    for shot, frames in zip(shots, clip_frames):
        shot_starts.append(cursor)
        layers.append(EditLayer(type="clip", start=cursor, duration=frames, src=shot.clip))
        cursor += frames

    subtitle_size = max(28, int(width * 0.05))
    for shot, start, frames in zip(shots, shot_starts, clip_frames):
        if not shot.voice:
            continue
        try:
            voice_path = resolve_inside(project_id, shot.voice)
        except ProjectError as exc:
            raise EditError(str(exc)) from exc
        if not voice_path.is_file():
            raise EditError(
                f"Voice file {shot.voice!r} for shot {shot.id!r} is missing. "
                "Call generate_voice for that shot with regenerate=True, then call get_edit or render_video again."
            )
        try:
            voice_duration = probe_duration(voice_path)
        except ComposeError as exc:
            raise EditError(str(exc)) from exc
        voice_frames = max(1, int(round(voice_duration * fps)))
        voice_layer_frames = min(voice_frames, frames, total_frames - start)
        if voice_layer_frames > 0:
            layers.append(
                EditLayer(type="audio", start=start, duration=voice_layer_frames, src=shot.voice, volume=1.0)
            )
        text = (shot.voice_text or "").strip()
        if text:
            cue_frames = min(frames, max(voice_frames, 15), total_frames - start)
            if cue_frames > 0:
                layers.append(
                    EditLayer(
                        type="text",
                        start=start,
                        duration=cue_frames,
                        text=text,
                        x=width / 2,
                        y=round(height * 0.86),
                        width=round(width * 0.84),
                        size=subtitle_size,
                        color="#ffffff",
                        style="subtitle",
                        animation="fade",
                        animation_frames=6,
                    )
                )

    try:
        track = load_music(project_id)
    except ProjectError as exc:
        raise EditError(str(exc)) from exc
    if track is not None:
        try:
            music_path = resolve_inside(project_id, track.path)
        except ProjectError as exc:
            raise EditError(str(exc)) from exc
        if not music_path.is_file():
            raise EditError(
                f"Music file {track.path!r} is missing. Call add_music with regenerate=True, then call get_edit or render_video again."
            )
        layers.append(
            EditLayer(
                type="audio",
                start=0,
                duration=total_frames,
                src=track.path,
                volume=0.25,
                fade_out_frames=30 if total_frames > 45 else 0,
            )
        )

    return EditSpec(
        canvas=EditCanvas(width=width, height=height, fps=fps, duration_frames=total_frames),
        background="#000000",
        layers=layers,
    )


def _read_saved_edit(project_id: str) -> EditSpec:
    path = _edit_path(project_id)
    try:
        edit = EditSpec.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise EditError(
            f"edit.json for project {project_id!r} is broken ({exc}). "
            "Call get_edit with rebuild=True to get the default plan from the storyboard, or save_edit to replace it."
        ) from exc
    try:
        return validate_edit(project_id, edit)
    except EditError as exc:
        raise EditError(
            f"Saved edit.json for project {project_id!r} is not valid ({exc}). "
            "Call get_edit with rebuild=True to get the default plan from the storyboard, or save_edit to replace it."
        ) from exc


def get_edit(project_id: str, rebuild: bool = False) -> EditResult:
    try:
        get_project(project_id)
    except ProjectError as exc:
        raise EditError(str(exc)) from exc
    if not rebuild and _edit_path(project_id).is_file():
        return EditResult(project_id=project_id, saved=True, edit=_read_saved_edit(project_id))
    return EditResult(project_id=project_id, saved=False, edit=build_default_edit(project_id))


def save_edit(project_id: str, edit: EditSpec) -> EditResult:
    try:
        get_project(project_id)
    except ProjectError as exc:
        raise EditError(str(exc)) from exc
    checked = validate_edit(project_id, edit)
    path = _edit_path(project_id)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(json.dumps(checked.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)
    return EditResult(project_id=project_id, saved=True, edit=checked)


def _node_executable() -> str | None:
    return shutil.which("node")


def _record_render(
    project_id: str,
    output_name: str,
    status: str,
    render_seconds: float,
    output_path: str | None = None,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
    frame_count: int | None = None,
    duration_seconds: float | None = None,
    error: str | None = None,
) -> None:
    created_at = datetime.now(timezone.utc).isoformat()
    try:
        conn = db.connect()
        try:
            conn.execute(
                """
                INSERT INTO renders (
                    project_id, output_name, output_path, status, width, height, fps,
                    frame_count, duration_seconds, cost_usd, render_seconds, error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?)
                """,
                (
                    project_id,
                    output_name,
                    output_path,
                    status,
                    width,
                    height,
                    fps,
                    frame_count,
                    duration_seconds,
                    render_seconds,
                    error[:1000] if error else None,
                    created_at,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except (sqlite3.Error, OSError) as exc:
        logger.warning("Could not record render history for project %s: %s", project_id, exc)


def list_renders(project_id: str, limit: int = 20) -> RenderHistory:
    try:
        get_project(project_id)
    except ProjectError as exc:
        raise EditError(str(exc)) from exc
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_RENDER_HISTORY:
        raise EditError(f"limit must be a whole number from 1 to {MAX_RENDER_HISTORY}.")
    try:
        conn = db.connect()
        try:
            rows = conn.execute(
                """
                SELECT id, project_id, output_name, output_path, status, width, height, fps,
                       frame_count, duration_seconds, cost_usd, render_seconds, error, created_at
                FROM renders
                WHERE project_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (project_id, limit),
            ).fetchall()
        finally:
            conn.close()
    except (sqlite3.Error, OSError) as exc:
        raise RenderError(f"Could not read render history for project {project_id!r}: {exc}") from exc
    root = project_dir(project_id)
    renders: list[RenderRecord] = []
    for row in rows:
        output_path = row["output_path"]
        renders.append(
            RenderRecord(
                id=row["id"],
                project_id=row["project_id"],
                output_name=row["output_name"],
                output_path=str(root / output_path) if output_path else None,
                status=row["status"],
                width=row["width"],
                height=row["height"],
                fps=row["fps"],
                frame_count=row["frame_count"],
                duration_seconds=row["duration_seconds"],
                cost_usd=row["cost_usd"],
                render_seconds=row["render_seconds"],
                error=row["error"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
        )
    return RenderHistory(project_id=project_id, renders=renders)


def _require_remotion_node() -> str:
    node = _node_executable()
    if node is None:
        raise RenderError(
            "Node.js was not found on PATH. Install Node.js 18 or newer, then call render_video again. "
            "The FFmpeg fallback is compose_video."
        )
    if not RENDER_SCRIPT.is_file():
        raise RenderError(
            f"The Remotion render script is missing at {RENDER_SCRIPT}. Restore the remotion folder, then call render_video again. "
            "The FFmpeg fallback is compose_video."
        )
    if not all((REMOTION_DIR / "node_modules" / "@remotion" / name).exists() for name in REMOTION_PACKAGES):
        raise RenderError(
            "Remotion packages are not installed. Run 'cd remotion && npm ci' in the OpenAnimate folder, "
            "then call render_video again. The FFmpeg fallback is compose_video."
        )
    return node


def render_video(project_id: str, output_name: str = "final") -> RenderResult:
    if not isinstance(output_name, str) or not OUTPUT_NAME_PATTERN.match(output_name):
        raise EditError(
            "output_name must be one name with letters, digits, '-' or '_', for example 'final'. Do not add a folder or extension."
        )
    try:
        get_project(project_id)
    except ProjectError as exc:
        raise EditError(str(exc)) from exc
    used_default = not _edit_path(project_id).is_file()
    edit = build_default_edit(project_id) if used_default else _read_saved_edit(project_id)
    node = _require_remotion_node()

    root = project_dir(project_id)
    exports = root / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    final_path = exports / f"{output_name}.mp4"
    temp_path = exports / f".{output_name}.rendering.mp4"
    if temp_path.exists():
        temp_path.unlink()
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="openanimate-render-") as tmp:
            props_path = Path(tmp) / "props.json"
            props_path.write_text(json.dumps({"edit": edit.model_dump(mode="json")}), encoding="utf-8")
            command = [
                node,
                str(RENDER_SCRIPT),
                "--props",
                str(props_path),
                "--project-root",
                str(root),
                "--output",
                str(temp_path),
                "--composition",
                COMPOSITION_ID,
            ]
            try:
                result = subprocess.run(
                    command,
                    cwd=str(REMOTION_DIR),
                    capture_output=True,
                    text=True,
                    timeout=RENDER_TIMEOUT_SECONDS,
                )
            except FileNotFoundError as exc:
                raise RenderError(
                    "Node.js was not found on PATH. Install Node.js 18 or newer, then call render_video again. "
                    "The FFmpeg fallback is compose_video."
                ) from exc
            except subprocess.TimeoutExpired as exc:
                raise RenderError(
                    f"Remotion took longer than {RENDER_TIMEOUT_SECONDS // 60} minutes and was stopped. "
                    "Shorten the edit or call compose_video. Then call render_video again."
                ) from exc
            if result.returncode != 0:
                detail = (result.stderr or result.stdout or "unknown Remotion error").strip()[-900:]
                raise RenderError(
                    f"Remotion failed while rendering the video: {detail}. "
                    "Check the edit layers and files, then call render_video again. "
                    "If this is the first render, Remotion downloads a headless browser and needs network access. "
                    "The FFmpeg fallback is compose_video."
                )
            if not temp_path.is_file() or temp_path.stat().st_size == 0:
                raise RenderError("Remotion finished but no video file was created. Call render_video again.")
            try:
                duration, out_width, out_height = probe_video_info(temp_path)
            except ComposeError as exc:
                raise RenderError(str(exc)) from exc
            if out_width != edit.canvas.width or out_height != edit.canvas.height:
                raise RenderError(
                    f"Remotion exported {out_width}x{out_height} instead of {edit.canvas.width}x{edit.canvas.height}. "
                    "Call render_video again."
                )
            os.replace(temp_path, final_path)
    except RenderError as exc:
        _record_render(
            project_id=project_id,
            output_name=output_name,
            status="failed",
            width=edit.canvas.width,
            height=edit.canvas.height,
            fps=edit.canvas.fps,
            frame_count=edit.canvas.duration_frames,
            render_seconds=round(time.monotonic() - started, 2),
            error=str(exc),
        )
        raise
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass

    render_seconds = round(time.monotonic() - started, 2)
    duration_seconds = round(duration, 3)
    _record_render(
        project_id=project_id,
        output_name=output_name,
        status="completed",
        output_path=f"exports/{output_name}.mp4",
        width=out_width,
        height=out_height,
        fps=edit.canvas.fps,
        frame_count=edit.canvas.duration_frames,
        duration_seconds=duration_seconds,
        render_seconds=render_seconds,
    )
    return RenderResult(
        project_id=project_id,
        video_path=str(final_path),
        duration_seconds=duration_seconds,
        width=out_width,
        height=out_height,
        fps=edit.canvas.fps,
        frame_count=edit.canvas.duration_frames,
        shot_count=len(load_shots(project_id)),
        layer_count=len(edit.layers),
        used_default_edit=used_default,
        render_seconds=render_seconds,
    )
