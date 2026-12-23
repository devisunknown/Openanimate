from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from openanimate import projects
from openanimate.compose import target_size
from openanimate.models import MusicTrack
from tests.media_helpers import make_audio, make_clip, probe_media


async def _new_project(client, limit: float = 10.0, aspect_ratio: str = "9:16") -> str:
    result = await client.call_tool(
        "create_project",
        {
            "title": "Compose Test",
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


def test_target_size_mapping() -> None:
    assert target_size("9:16") == (1080, 1920)
    assert target_size("16:9") == (1920, 1080)
    assert target_size("1:1") == (1080, 1080)
    with pytest.raises(Exception, match="Unsupported aspect ratio"):
        target_size("3:2")


async def test_compose_with_voice_music_and_subtitles(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    root = projects.project_dir(project_id)
    make_clip(root / "shots" / "shot-01_clip.mp4", duration=2.0, color="red")
    make_clip(root / "shots" / "shot-02_clip.mp4", duration=2.5, color="blue")
    make_audio(root / "audio" / "shot-01_voice.mp3", duration=1.2, freq=440)
    make_audio(root / "audio" / "shot-02_voice.mp3", duration=1.0, freq=660)
    make_audio(root / "audio" / "music.mp3", duration=3.0, freq=220)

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

    result = await mcp_client.call_tool("compose_video", {"project_id": project_id})
    data = result.structured_content
    assert data["width"] == 1080
    assert data["height"] == 1920
    assert data["shot_count"] == 2
    assert data["voice_tracks"] == 2
    assert data["music_used"] is True
    assert data["subtitle_cues"] == 2
    assert 4.2 <= data["duration_seconds"] <= 4.8

    video_path = Path(data["video_path"])
    srt_path = Path(data["srt_path"])
    assert video_path == root / "exports" / "final.mp4"
    assert srt_path == root / "exports" / "final.srt"
    assert video_path.is_file()
    assert srt_path.is_file()

    srt_text = srt_path.read_text(encoding="utf-8")
    assert "1\n00:00:00,000 --> 00:00:01,200\nA paper boat sails on a puddle.\n" in srt_text
    assert "2\n00:00:02,000 --> 00:00:03,000\nIt reaches a warm stone.\n" in srt_text

    media = probe_media(video_path)
    streams = {stream["codec_type"]: stream for stream in media["streams"]}
    assert streams["video"]["codec_name"] == "h264"
    assert streams["video"]["width"] == 1080
    assert streams["video"]["height"] == 1920
    assert streams["audio"]["codec_name"] == "aac"
    assert 4.2 <= float(media["format"]["duration"]) <= 4.8
    assert not (root / "exports" / ".subs_final").exists()


async def test_compose_without_audio_adds_silent_track(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01"])
    root = projects.project_dir(project_id)
    make_clip(root / "shots" / "shot-01_clip.mp4", duration=1.5, color="green")
    shot = projects.load_shots(project_id)[0].model_copy(update={"clip": "shots/shot-01_clip.mp4"})
    projects.save_shots(project_id, [shot])

    result = await mcp_client.call_tool(
        "compose_video",
        {"project_id": project_id, "output_name": "silent", "burn_subtitles": False},
    )
    data = result.structured_content
    assert data["video_path"].endswith("exports/silent.mp4")
    assert data["srt_path"].endswith("exports/silent.srt")
    assert data["voice_tracks"] == 0
    assert data["music_used"] is False
    assert data["subtitle_cues"] == 0
    assert Path(data["srt_path"]).read_text(encoding="utf-8") == ""
    media = probe_media(Path(data["video_path"]))
    codecs = {stream["codec_type"]: stream["codec_name"] for stream in media["streams"]}
    assert codecs["video"] == "h264"
    assert codecs["audio"] == "aac"


async def test_compose_aspect_ratio_16_9(mcp_client) -> None:
    project_id = await _new_project(mcp_client, aspect_ratio="16:9")
    await _board(mcp_client, project_id, ["shot-01"])
    root = projects.project_dir(project_id)
    make_clip(root / "shots" / "shot-01_clip.mp4", duration=1.0, color="yellow")
    shot = projects.load_shots(project_id)[0].model_copy(update={"clip": "shots/shot-01_clip.mp4"})
    projects.save_shots(project_id, [shot])

    result = await mcp_client.call_tool("compose_video", {"project_id": project_id})
    data = result.structured_content
    assert data["width"] == 1920
    assert data["height"] == 1080


async def test_compose_errors_are_actionable(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await _board(mcp_client, project_id, ["shot-01", "shot-02"])
    with pytest.raises(ToolError, match="animate_shot") as error:
        await mcp_client.call_tool("compose_video", {"project_id": project_id})
    assert "shot-01 has no clip" in str(error.value)
    assert "shot-02 has no clip" in str(error.value)

    with pytest.raises(ToolError, match="output_name"):
        await mcp_client.call_tool(
            "compose_video",
            {"project_id": project_id, "output_name": "../evil"},
        )
    with pytest.raises(ToolError, match="voice_volume"):
        await mcp_client.call_tool(
            "compose_video",
            {"project_id": project_id, "voice_volume": -1},
        )
    with pytest.raises(ToolError, match="list_projects"):
        await mcp_client.call_tool("compose_video", {"project_id": "missing-project"})

    empty_project = await _new_project(mcp_client)
    with pytest.raises(ToolError, match="save_storyboard"):
        await mcp_client.call_tool("compose_video", {"project_id": empty_project})
