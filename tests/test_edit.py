from __future__ import annotations

import logging
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError
from PIL import Image, ImageDraw

from openanimate import db, projects, remotion as remotion_module
from openanimate.models import MusicTrack
from tests.media_helpers import make_audio, make_clip, probe_media

REMOTION_DIR = Path(__file__).resolve().parent.parent / "remotion"
requires_remotion = pytest.mark.skipif(
    shutil.which("node") is None
    or not all(
        (REMOTION_DIR / "node_modules" / "@remotion" / name).exists()
        for name in ("bundler", "media", "renderer")
    ),
    reason="Remotion packages or Node.js are not installed",
)


async def _new_project(client, limit: float = 10.0, aspect_ratio: str = "9:16") -> str:
    result = await client.call_tool(
        "create_project",
        {
            "title": "Edit Test",
            "style": "watercolor storybook",
            "aspect_ratio": aspect_ratio,
            "spending_limit_usd": limit,
        },
    )
    return result.structured_content["id"]


async def _board(client, project_id: str, shot_ids: list[str]) -> None:
    shots = [
        {
            "id": shot_id,
            "order": index,
            "prompt": f"A paper boat sails across puddle {index}",
            "duration_seconds": 5,
        }
        for index, shot_id in enumerate(shot_ids, start=1)
    ]
    await client.call_tool("save_storyboard", {"project_id": project_id, "shots": shots})


def _make_alpha_png(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((40, 40, 160, 160), fill=(240, 138, 36, 255))
    image.save(path, "PNG")


def _prepare_media(project_id: str) -> None:
    root = projects.project_dir(project_id)
    make_clip(root / "shots" / "shot-01_clip.mp4", duration=1.0, color="red")
    make_clip(root / "shots" / "shot-02_clip.mp4", duration=1.5, color="blue")
    make_audio(root / "audio" / "shot-01_voice.mp3", duration=0.8, freq=440)
    make_audio(root / "audio" / "shot-02_voice.mp3", duration=0.6, freq=660)
    make_audio(root / "audio" / "music.mp3", duration=1.0, freq=220)
    _make_alpha_png(root / "characters" / "luna_alpha.png")
    shots = projects.load_shots(project_id)
    shots[0] = shots[0].model_copy(
        update={
            "clip": "shots/shot-01_clip.mp4",
            "voice": "audio/shot-01_voice.mp3",
            "voice_text": "A paper boat sails on a puddle.",
            "status": "animated",
        }
    )
    shots[1] = shots[1].model_copy(
        update={
            "clip": "shots/shot-02_clip.mp4",
            "voice": "audio/shot-02_voice.mp3",
            "voice_text": "It reaches a warm stone.",
            "status": "animated",
        }
    )
    projects.save_shots(project_id, shots)
    projects.save_music(project_id, MusicTrack(path="audio/music.mp3", prompt="gentle music box"))


def _render_rows(project_id: str):
    conn = db.connect()
    try:
        return conn.execute("SELECT * FROM renders WHERE project_id = ? ORDER BY id", (project_id,)).fetchall()
    finally:
        conn.close()


def _custom_edit() -> dict:
    return {
        "version": 1,
        "canvas": {"width": 1080, "height": 1920, "fps": 30, "duration_frames": 75},
        "background": "#101820",
        "layers": [
            {"type": "clip", "start": 0, "duration": 30, "src": "shots/shot-01_clip.mp4"},
            {"type": "clip", "start": 30, "duration": 45, "src": "shots/shot-02_clip.mp4"},
            {
                "type": "image",
                "start": 0,
                "duration": 30,
                "src": "characters/luna_alpha.png",
                "x": 540,
                "y": 1200,
                "width": 480,
                "animation": "zoom_in",
                "animation_frames": 10,
            },
            {
                "type": "shape",
                "start": 5,
                "duration": 20,
                "x": 540,
                "y": 300,
                "width": 300,
                "height": 80,
                "color": "#ffcc00",
                "opacity": 0.5,
                "animation": "fade_up",
            },
            {
                "type": "text",
                "start": 0,
                "duration": 30,
                "text": "Luna wakes up",
                "style": "subtitle",
                "animation": "fade",
                "animation_frames": 6,
            },
            {
                "type": "audio",
                "start": 0,
                "duration": 24,
                "src": "audio/shot-01_voice.mp3",
                "volume": 0.9,
                "fade_in_frames": 4,
                "fade_out_frames": 4,
            },
            {
                "type": "audio",
                "start": 0,
                "duration": 75,
                "src": "audio/music.mp3",
                "volume": 0.25,
                "fade_out_frames": 15,
            },
        ],
    }


async def test_get_edit_builds_default_plan(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    _prepare_media(project_id)

    result = await mcp_client.call_tool("get_edit", {"project_id": project_id})
    data = result.structured_content
    assert data["saved"] is False
    edit = data["edit"]
    assert edit["canvas"] == {"width": 1080, "height": 1920, "fps": 30, "duration_frames": 75}
    layers = edit["layers"]
    clips = [layer for layer in layers if layer["type"] == "clip"]
    voices = [layer for layer in layers if layer["type"] == "audio" and layer["src"].startswith("audio/shot")]
    music = [layer for layer in layers if layer["type"] == "audio" and layer["src"] == "audio/music.mp3"]
    subtitles = [layer for layer in layers if layer["type"] == "text"]

    assert [(clip["start"], clip["duration"], clip["src"]) for clip in clips] == [
        (0, 30, "shots/shot-01_clip.mp4"),
        (30, 45, "shots/shot-02_clip.mp4"),
    ]
    assert [(voice["start"], voice["duration"]) for voice in voices] == [(0, 24), (30, 18)]
    assert len(subtitles) == 2
    assert subtitles[0]["text"] == "A paper boat sails on a puddle."
    assert subtitles[0]["style"] == "subtitle"
    assert subtitles[0]["start"] == 0
    assert subtitles[0]["duration"] == 24
    assert subtitles[0]["animation"] == "fade"
    assert subtitles[1]["start"] == 30
    assert subtitles[1]["duration"] == 18
    assert len(music) == 1
    assert music[0]["start"] == 0
    assert music[0]["duration"] == 75
    assert music[0]["volume"] == 0.25
    assert music[0]["fade_out_frames"] == 30
    assert not (projects.project_dir(project_id) / "edit.json").exists()


async def test_save_edit_and_get_edit_roundtrip(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    _prepare_media(project_id)

    saved = await mcp_client.call_tool("save_edit", {"project_id": project_id, "edit": _custom_edit()})
    assert saved.structured_content["saved"] is True
    edit_path = projects.project_dir(project_id) / "edit.json"
    assert edit_path.is_file()

    loaded = await mcp_client.call_tool("get_edit", {"project_id": project_id})
    assert loaded.structured_content["saved"] is True
    edit = loaded.structured_content["edit"]
    assert edit["background"] == "#101820"
    image_layer = next(layer for layer in edit["layers"] if layer["type"] == "image")
    assert image_layer["src"] == "characters/luna_alpha.png"
    assert image_layer["animation"] == "zoom_in"
    assert len(edit["layers"]) == 7


async def test_save_edit_rejects_bad_plans_and_keeps_old_edit(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    _prepare_media(project_id)
    await mcp_client.call_tool("save_edit", {"project_id": project_id, "edit": _custom_edit()})

    def with_layer(layer: dict) -> dict:
        edit = _custom_edit()
        edit["layers"] = [layer]
        return edit

    cases = [
        (
            {"version": 1, "canvas": _custom_edit()["canvas"], "layers": []},
            "at least one layer",
        ),
        (
            with_layer({"type": "image", "duration": 10, "src": "characters/missing.png"}),
            "is missing",
        ),
        (
            with_layer({"type": "image", "duration": 10, "src": "../outside.png"}),
            "outside project",
        ),
        (
            with_layer({"type": "clip", "start": 70, "duration": 10, "src": "shots/shot-01_clip.mp4"}),
            "after the last frame",
        ),
        (
            with_layer({"type": "text", "duration": 10, "text": "Hi", "color": "red"}),
            "hex color",
        ),
        (
            with_layer({"type": "text", "duration": 10, "text": "   "}),
            "needs text",
        ),
        (
            with_layer({"type": "text", "duration": 10, "text": "Hi", "src": "shots/shot-01_clip.mp4"}),
            "cannot have src",
        ),
        (
            with_layer({"type": "image", "duration": 10, "src": "characters/luna_alpha.png", "height": 100}),
            "width only",
        ),
        (
            with_layer(
                {
                    "type": "clip",
                    "duration": 10,
                    "src": "shots/shot-01_clip.mp4",
                    "animation": "fade",
                }
            ),
            "does not support animation",
        ),
        (
            with_layer({"type": "shape", "duration": 10, "width": 100}),
            "needs width and height",
        ),
        (
            with_layer(
                {
                    "type": "audio",
                    "duration": 10,
                    "src": "audio/music.mp3",
                    "fade_out_frames": 20,
                }
            ),
            "fade frames",
        ),
        (
            with_layer({"type": "audio", "duration": 10, "src": "audio/music.mp3", "animaton": "fade"}),
            "animaton",
        ),
    ]
    for bad_edit, pattern in cases:
        with pytest.raises(ToolError, match=pattern):
            await mcp_client.call_tool("save_edit", {"project_id": project_id, "edit": bad_edit})

    with pytest.raises(ToolError, match="output_name"):
        await mcp_client.call_tool("render_video", {"project_id": project_id, "output_name": "../evil"})
    with pytest.raises(ToolError, match="list_projects"):
        await mcp_client.call_tool("get_edit", {"project_id": "missing-project"})

    loaded = await mcp_client.call_tool("get_edit", {"project_id": project_id})
    assert len(loaded.structured_content["edit"]["layers"]) == 7


async def test_edit_errors_without_storyboard_or_clips(mcp_client) -> None:
    empty_project = await _new_project(mcp_client)
    with pytest.raises(ToolError, match="save_storyboard"):
        await mcp_client.call_tool("get_edit", {"project_id": empty_project})
    with pytest.raises(ToolError, match="save_storyboard"):
        await mcp_client.call_tool("render_video", {"project_id": empty_project})

    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01"])
    with pytest.raises(ToolError, match="shot-01 has no clip"):
        await mcp_client.call_tool("get_edit", {"project_id": project_id})


async def test_render_video_requires_remotion_setup_and_keeps_old_export(
    mcp_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    _prepare_media(project_id)
    await mcp_client.call_tool("save_edit", {"project_id": project_id, "edit": _custom_edit()})
    old_export = projects.project_dir(project_id) / "exports" / "final.mp4"
    old_export.write_bytes(b"old export")

    monkeypatch.setattr(remotion_module, "_node_executable", lambda: None)
    with pytest.raises(ToolError, match="Node.js was not found") as error:
        await mcp_client.call_tool("render_video", {"project_id": project_id})
    assert "compose_video" in str(error.value)
    assert old_export.read_bytes() == b"old export"
    assert _render_rows(project_id) == []


async def test_render_video_failure_keeps_old_export_and_cleans_temp(
    mcp_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    _prepare_media(project_id)
    await mcp_client.call_tool("save_edit", {"project_id": project_id, "edit": _custom_edit()})
    root = projects.project_dir(project_id)
    old_export = root / "exports" / "final.mp4"
    old_export.write_bytes(b"old export")
    monkeypatch.setattr(remotion_module, "_require_remotion_node", lambda: "node")

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "render broke")

    monkeypatch.setattr(remotion_module.subprocess, "run", fake_run)
    with pytest.raises(ToolError, match="Remotion failed while rendering the video: render broke") as error:
        await mcp_client.call_tool("render_video", {"project_id": project_id})
    assert "compose_video" in str(error.value)
    assert old_export.read_bytes() == b"old export"
    assert not (root / "exports" / ".final.rendering.mp4").exists()
    rows = _render_rows(project_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "failed"
    assert row["output_name"] == "final"
    assert row["output_path"] is None
    assert row["width"] == 1080
    assert row["height"] == 1920
    assert row["fps"] == 30
    assert row["frame_count"] == 75
    assert row["duration_seconds"] is None
    assert row["cost_usd"] == 0.0
    assert row["render_seconds"] >= 0
    assert "render broke" in row["error"]
    assert row["created_at"]


def test_record_render_truncates_long_error_and_ignores_db_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    remotion_module._record_render(
        project_id="project-1",
        output_name="final",
        status="failed",
        render_seconds=1.0,
        error="x" * 1500,
    )
    rows = _render_rows("project-1")
    assert len(rows) == 1
    assert len(rows[0]["error"]) == 1000
    assert rows[0]["cost_usd"] == 0.0

    real_connect = remotion_module.db.connect

    def broken_connect():
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(remotion_module.db, "connect", broken_connect)
    with caplog.at_level(logging.WARNING):
        remotion_module._record_render(
            project_id="project-1",
            output_name="final",
            status="failed",
            render_seconds=1.0,
            error="second",
        )
    assert "Could not record render history" in caplog.text
    monkeypatch.setattr(remotion_module.db, "connect", real_connect)
    assert len(_render_rows("project-1")) == 1


async def test_list_renders_shows_completed_and_failed_attempts(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    other_project = await _new_project(mcp_client)
    root = projects.project_dir(project_id)
    (root / "exports").mkdir(parents=True, exist_ok=True)
    (root / "exports" / "first.mp4").write_bytes(b"video")

    remotion_module._record_render(
        project_id=project_id,
        output_name="first",
        status="completed",
        output_path="exports/first.mp4",
        width=1080,
        height=1920,
        fps=30,
        frame_count=150,
        duration_seconds=5.0,
        render_seconds=12.5,
    )
    remotion_module._record_render(
        project_id=project_id,
        output_name="second",
        status="failed",
        width=1080,
        height=1920,
        fps=30,
        frame_count=180,
        render_seconds=3.25,
        error="Remotion failed while rendering the video: boom",
    )
    remotion_module._record_render(
        project_id=other_project,
        output_name="other",
        status="completed",
        output_path="exports/other.mp4",
        render_seconds=1.0,
    )

    other = await mcp_client.call_tool("list_renders", {"project_id": other_project, "limit": 1})
    assert other.structured_content["project_id"] == other_project
    assert len(other.structured_content["renders"]) == 1

    result = await mcp_client.call_tool("list_renders", {"project_id": project_id})
    data = result.structured_content
    assert data["project_id"] == project_id
    renders = data["renders"]
    assert [item["output_name"] for item in renders] == ["second", "first"]

    failed, completed = renders
    assert failed["status"] == "failed"
    assert failed["output_path"] is None
    assert failed["error"] == "Remotion failed while rendering the video: boom"
    assert failed["render_seconds"] == 3.25
    assert failed["duration_seconds"] is None
    assert failed["width"] == 1080
    assert failed["height"] == 1920
    assert failed["fps"] == 30
    assert failed["frame_count"] == 180
    assert failed["cost_usd"] == 0.0
    assert failed["created_at"]

    assert completed["status"] == "completed"
    assert completed["output_path"] == str(root / "exports" / "first.mp4")
    assert completed["error"] is None
    assert completed["render_seconds"] == 12.5
    assert completed["duration_seconds"] == 5.0
    assert completed["cost_usd"] == 0.0

    limited = await mcp_client.call_tool("list_renders", {"project_id": project_id, "limit": 1})
    assert [item["output_name"] for item in limited.structured_content["renders"]] == ["second"]

    fresh_project = await _new_project(mcp_client)
    none = await mcp_client.call_tool("list_renders", {"project_id": fresh_project})
    assert none.structured_content["renders"] == []

    with pytest.raises(ToolError, match="list_projects"):
        await mcp_client.call_tool("list_renders", {"project_id": "missing-project"})
    with pytest.raises(ToolError):
        await mcp_client.call_tool("list_renders", {"project_id": project_id, "limit": 0})
    with pytest.raises(ToolError):
        await mcp_client.call_tool("list_renders", {"project_id": project_id, "limit": 101})


def test_list_renders_reports_db_read_error(monkeypatch: pytest.MonkeyPatch) -> None:
    projects.create_project(title="History Test", style="watercolor")
    created = projects.list_projects()[0]
    real_connect = db.connect

    def broken_connect():
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(db, "connect", broken_connect)
    with pytest.raises(remotion_module.RenderError, match="Could not read render history"):
        remotion_module.list_renders(created.id)
    monkeypatch.setattr(db, "connect", real_connect)


async def test_get_edit_rebuilds_default_when_saved_edit_is_broken(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    _prepare_media(project_id)
    await mcp_client.call_tool("save_edit", {"project_id": project_id, "edit": _custom_edit()})
    root = projects.project_dir(project_id)
    edit_path = root / "edit.json"

    (root / "characters" / "luna_alpha.png").unlink()
    with pytest.raises(ToolError, match="rebuild=True") as error:
        await mcp_client.call_tool("get_edit", {"project_id": project_id})
    assert "save_edit" in str(error.value)
    with pytest.raises(ToolError, match="rebuild=True"):
        await mcp_client.call_tool("render_video", {"project_id": project_id})

    rebuilt = await mcp_client.call_tool("get_edit", {"project_id": project_id, "rebuild": True})
    data = rebuilt.structured_content
    assert data["saved"] is False
    assert data["edit"]["background"] == "#000000"
    assert [layer["type"] for layer in data["edit"]["layers"]].count("clip") == 2

    await mcp_client.call_tool("save_edit", {"project_id": project_id, "edit": data["edit"]})
    loaded = await mcp_client.call_tool("get_edit", {"project_id": project_id})
    assert loaded.structured_content["saved"] is True

    edit_path.write_text("{broken", encoding="utf-8")
    with pytest.raises(ToolError, match="rebuild=True"):
        await mcp_client.call_tool("get_edit", {"project_id": project_id})
    assert edit_path.read_text(encoding="utf-8") == "{broken"
    rebuilt_again = await mcp_client.call_tool("get_edit", {"project_id": project_id, "rebuild": True})
    assert rebuilt_again.structured_content["saved"] is False
    assert edit_path.read_text(encoding="utf-8") == "{broken"


@requires_remotion
async def test_render_video_with_remotion_uses_saved_edit(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    _prepare_media(project_id)
    await mcp_client.call_tool("save_edit", {"project_id": project_id, "edit": _custom_edit()})

    result = await mcp_client.call_tool("render_video", {"project_id": project_id, "output_name": "remotion"})
    data = result.structured_content
    root = projects.project_dir(project_id)
    video_path = root / "exports" / "remotion.mp4"
    assert data["engine"] == "remotion"
    assert data["video_path"] == str(video_path)
    assert data["width"] == 1080
    assert data["height"] == 1920
    assert data["fps"] == 30
    assert data["frame_count"] == 75
    assert data["shot_count"] == 2
    assert data["layer_count"] == 7
    assert data["used_default_edit"] is False
    assert data["cost_usd"] == 0.0
    assert data["render_seconds"] >= 0
    assert video_path.is_file()
    assert not (root / "exports" / ".remotion.rendering.mp4").exists()

    media = probe_media(video_path)
    streams = {stream["codec_type"]: stream for stream in media["streams"]}
    assert streams["video"]["codec_name"] == "h264"
    assert streams["video"]["width"] == 1080
    assert streams["video"]["height"] == 1920
    assert streams["audio"]["codec_name"] == "aac"
    assert 2.3 <= float(media["format"]["duration"]) <= 2.7

    rows = _render_rows(project_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "completed"
    assert row["output_name"] == "remotion"
    assert row["output_path"] == "exports/remotion.mp4"
    assert row["width"] == 1080
    assert row["height"] == 1920
    assert row["fps"] == 30
    assert row["frame_count"] == 75
    assert row["duration_seconds"] == data["duration_seconds"]
    assert row["cost_usd"] == 0.0
    assert row["render_seconds"] == data["render_seconds"]
    assert row["error"] is None
    assert row["created_at"]
