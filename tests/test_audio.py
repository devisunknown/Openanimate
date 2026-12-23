from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from openanimate import jobs, projects, providers

VOICE_LINE = "The fox steps into the moonlit garden and looks around."
MUSIC_PROMPT = "Gentle music box lullaby, soft and warm, slow tempo"


async def _new_project(client, limit: float = 10.0) -> str:
    result = await client.call_tool(
        "create_project",
        {"title": "Audio Test", "style": "watercolor storybook", "spending_limit_usd": limit},
    )
    return result.structured_content["id"]


async def _with_storyboard(client, limit: float = 10.0) -> str:
    project_id = await _new_project(client, limit)
    await client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                {
                    "id": "shot-01",
                    "order": 1,
                    "prompt": "Mira steps into a moonlit garden",
                    "duration_seconds": 5,
                },
                {
                    "id": "shot-02",
                    "order": 2,
                    "prompt": "Mira finds a glowing flower",
                    "duration_seconds": 5,
                },
            ],
        },
    )
    return project_id


async def test_generate_voice_saves_and_dedupes(mcp_client) -> None:
    project_id = await _with_storyboard(mcp_client)
    result = await mcp_client.call_tool(
        "generate_voice",
        {"project_id": project_id, "shot_id": "shot-01", "text": VOICE_LINE},
    )
    data = result.structured_content
    expected_cost = round(len(VOICE_LINE) * 0.10 / 1000, 4)
    assert data["cost_usd"] == expected_cost
    assert data["deduplicated"] is False
    assert data["job"]["status"] == "completed"
    assert data["job"]["endpoint"] == "fal-ai/minimax/speech-2.8-hd"
    assert data["shot"]["voice"] == "audio/shot-01_voice.mp3"
    assert data["shot"]["voice_text"] == VOICE_LINE
    assert Path(data["audio_path"]).is_file()
    assert Path(data["audio_path"]).name == "shot-01_voice.mp3"

    requests = list(providers.get_provider().requests.values())
    assert len(requests) == 1
    arguments = requests[0]["arguments"]
    assert arguments["prompt"] == VOICE_LINE
    assert arguments["output_format"] == "url"
    assert arguments["voice_setting"] == {"voice_id": "Wise_Woman", "speed": 1.0}
    assert arguments["audio_setting"]["format"] == "mp3"
    assert arguments["audio_setting"]["sample_rate"] == "44100"
    assert jobs.budget_state(project_id) == (expected_cost, 0.0)

    repeated = await mcp_client.call_tool(
        "generate_voice",
        {"project_id": project_id, "shot_id": "shot-01", "text": VOICE_LINE},
    )
    repeated_data = repeated.structured_content
    assert repeated_data["deduplicated"] is True
    assert repeated_data["cost_usd"] == 0.0
    assert repeated_data["job"]["id"] == data["job"]["id"]
    assert len(providers.get_provider().requests) == 1
    assert jobs.budget_state(project_id) == (expected_cost, 0.0)

    regenerated = await mcp_client.call_tool(
        "generate_voice",
        {"project_id": project_id, "shot_id": "shot-01", "text": VOICE_LINE, "regenerate": True},
    )
    assert regenerated.structured_content["job"]["id"] != data["job"]["id"]
    assert regenerated.structured_content["cost_usd"] == expected_cost
    assert jobs.budget_state(project_id) == (round(expected_cost * 2, 4), 0.0)


async def test_generate_voice_with_settings(mcp_client) -> None:
    project_id = await _with_storyboard(mcp_client)
    result = await mcp_client.call_tool(
        "generate_voice",
        {
            "project_id": project_id,
            "shot_id": "shot-02",
            "text": "Look at this glowing flower!",
            "voice_id": "Woman_Clear",
            "speed": 1.2,
            "emotion": "happy",
        },
    )
    assert result.structured_content["shot"]["voice"] == "audio/shot-02_voice.mp3"
    arguments = list(providers.get_provider().requests.values())[0]["arguments"]
    assert arguments["voice_setting"] == {"voice_id": "Woman_Clear", "speed": 1.2, "emotion": "happy"}


async def test_generate_voice_validation_and_budget(mcp_client) -> None:
    project_id = await _with_storyboard(mcp_client)
    with pytest.raises(ToolError, match="save_storyboard"):
        await mcp_client.call_tool(
            "generate_voice",
            {"project_id": project_id, "shot_id": "shot-99", "text": VOICE_LINE},
        )
    with pytest.raises(ToolError, match="Text must not be empty"):
        await mcp_client.call_tool(
            "generate_voice",
            {"project_id": project_id, "shot_id": "shot-01", "text": "  "},
        )
    with pytest.raises(ToolError, match="too long"):
        await mcp_client.call_tool(
            "generate_voice",
            {"project_id": project_id, "shot_id": "shot-01", "text": "a" * 2001},
        )
    with pytest.raises(ToolError):
        await mcp_client.call_tool(
            "generate_voice",
            {"project_id": project_id, "shot_id": "shot-01", "text": VOICE_LINE, "speed": 3.0},
        )
    assert len(providers.get_provider().requests) == 0

    tiny_project = await _with_storyboard(mcp_client, limit=0.001)
    with pytest.raises(ToolError, match="Budget refused") as error:
        await mcp_client.call_tool(
            "generate_voice",
            {"project_id": tiny_project, "shot_id": "shot-01", "text": VOICE_LINE},
        )
    assert "Nothing was submitted" in str(error.value)
    assert jobs.budget_state(tiny_project) == (0.0, 0.0)


async def test_add_music_saves_and_dedupes(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    result = await mcp_client.call_tool(
        "add_music",
        {"project_id": project_id, "prompt": MUSIC_PROMPT},
    )
    data = result.structured_content
    assert data["cost_usd"] == 0.03
    assert data["deduplicated"] is False
    assert data["job"]["status"] == "completed"
    assert data["job"]["endpoint"] == "fal-ai/minimax-music/v2"
    assert data["music"]["path"] == "audio/music.mp3"
    assert data["music"]["prompt"] == MUSIC_PROMPT
    assert Path(data["audio_path"]).is_file()
    assert (projects.project_dir(project_id) / "audio" / "music.json").is_file()

    requests = list(providers.get_provider().requests.values())
    assert len(requests) == 1
    arguments = requests[0]["arguments"]
    assert arguments["prompt"] == MUSIC_PROMPT
    assert "[Instrumental]" in arguments["lyrics_prompt"]
    assert jobs.budget_state(project_id) == (0.03, 0.0)

    repeated = await mcp_client.call_tool("add_music", {"project_id": project_id, "prompt": MUSIC_PROMPT})
    assert repeated.structured_content["deduplicated"] is True
    assert repeated.structured_content["cost_usd"] == 0.0
    assert repeated.structured_content["job"]["id"] == data["job"]["id"]
    assert len(providers.get_provider().requests) == 1

    custom = await mcp_client.call_tool(
        "add_music",
        {
            "project_id": project_id,
            "prompt": MUSIC_PROMPT,
            "lyrics_prompt": "[Verse]\nMoonlight on the garden wall\n[Outro]",
            "regenerate": True,
        },
    )
    assert custom.structured_content["deduplicated"] is False
    assert custom.structured_content["cost_usd"] == 0.03
    assert "Moonlight on the garden wall" in list(providers.get_provider().requests.values())[-1]["arguments"]["lyrics_prompt"]
    assert jobs.budget_state(project_id) == (0.06, 0.0)


async def test_add_music_validation_and_budget(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    with pytest.raises(ToolError, match="at least 10 characters"):
        await mcp_client.call_tool("add_music", {"project_id": project_id, "prompt": "short"})
    with pytest.raises(ToolError, match="lyrics_prompt must have at least 10 characters"):
        await mcp_client.call_tool(
            "add_music",
            {"project_id": project_id, "prompt": MUSIC_PROMPT, "lyrics_prompt": "la la"},
        )
    assert len(providers.get_provider().requests) == 0

    tiny_project = await _new_project(mcp_client, limit=0.02)
    with pytest.raises(ToolError, match="Budget refused"):
        await mcp_client.call_tool("add_music", {"project_id": tiny_project, "prompt": MUSIC_PROMPT})
    assert jobs.budget_state(tiny_project) == (0.0, 0.0)


async def test_storyboard_keeps_voice_when_shot_is_saved_again(mcp_client) -> None:
    project_id = await _with_storyboard(mcp_client)
    await mcp_client.call_tool(
        "generate_voice",
        {"project_id": project_id, "shot_id": "shot-01", "text": VOICE_LINE},
    )
    saved = await mcp_client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                {
                    "id": "shot-01",
                    "order": 1,
                    "prompt": "Mira steps into a moonlit garden",
                    "duration_seconds": 5,
                },
                {
                    "id": "shot-02",
                    "order": 2,
                    "prompt": "Mira finds a glowing flower",
                    "duration_seconds": 5,
                },
            ],
        },
    )
    shot = saved.structured_content["shots"][0]
    assert shot["voice"] == "audio/shot-01_voice.mp3"
    assert shot["voice_text"] == VOICE_LINE
