from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from openanimate import presets, providers


async def _new_project(client, **overrides) -> dict:
    arguments = {
        "title": "Preset Test",
        "style": "watercolor storybook",
        "spending_limit_usd": 10.0,
    }
    arguments.update(overrides)
    result = await client.call_tool("create_project", arguments)
    return result.structured_content


def test_preset_tables_cover_all_values() -> None:
    for name in ("static", "dolly", "orbit", "pan", "crash_zoom"):
        assert presets.camera_instruction(name, "keyframe")
        assert presets.camera_instruction(name, "motion")
    for style in ("watercolor", "cinematic", "anime", "claymation", "pixel", "3d", "noir", "paper"):
        assert len(presets.resolve_style(style)) > 20
    for mode in ("draft", "standard", "high"):
        for kind in ("keyframe", "keyframe_text", "character", "video", "voice", "music"):
            assert presets.model_key_for(mode, kind)
    with pytest.raises(ValueError, match="Unknown camera preset"):
        presets.camera_instruction("zoom", "motion")
    with pytest.raises(ValueError, match="Unknown mode"):
        presets.model_key_for("ultra", "video")
    with pytest.raises(ValueError, match="Unknown style preset"):
        presets.resolve_style(None, "vaporwave")


async def test_create_project_style_preset_and_mode(mcp_client) -> None:
    preset_project = await _new_project(
        mcp_client, title="Noir Fox", style=None, style_preset="noir", mode="draft"
    )
    assert preset_project["style"] == presets.STYLE_PRESETS["noir"]
    assert preset_project["mode"] == "draft"

    default_project = await _new_project(mcp_client, title="Default Look", style=None)
    assert default_project["style"] == presets.STYLE_PRESETS["watercolor"]
    assert default_project["mode"] == "standard"

    free_project = await _new_project(
        mcp_client, title="Free Look", style="clay stop motion with warm lights"
    )
    assert free_project["style"] == "clay stop motion with warm lights"

    with pytest.raises(ToolError):
        await mcp_client.call_tool(
            "create_project",
            {"title": "Bad", "style": None, "style_preset": "vaporwave"},
        )
    with pytest.raises(ToolError):
        await mcp_client.call_tool(
            "create_project",
            {"title": "Bad", "style": None, "mode": "ultra"},
        )


async def test_draft_mode_uses_cheaper_models(mcp_client) -> None:
    project = await _new_project(mcp_client, style_preset="watercolor", mode="draft")
    project_id = project["id"]

    estimate = (
        await mcp_client.call_tool("estimate_cost", {"project_id": project_id, "duration_seconds": 5})
    ).structured_content
    assert estimate["mode"] == "draft"
    assert estimate["total_usd"] == 0.43
    by_key = {item["model_key"]: item for item in estimate["items"]}
    assert by_key["image.keyframe_draft"]["total_usd"] == 0.08
    assert by_key["video.i2v"]["total_usd"] == 0.35

    character = (
        await mcp_client.call_tool(
            "create_character",
            {
                "project_id": project_id,
                "name": "Mira",
                "description": "A young fox explorer with amber eyes and a green scarf",
            },
        )
    ).structured_content
    assert character["cost_usd"] == 0.08
    character_request = list(providers.get_provider().requests.values())[-1]
    assert character_request["endpoint"] == "fal-ai/nano-banana-2"
    assert character_request["arguments"]["resolution"] == "1K"

    await mcp_client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                {
                    "id": "shot-01",
                    "order": 1,
                    "prompt": "Mira waves at the moon",
                    "duration_seconds": 5,
                    "character_ids": ["mira"],
                }
            ],
        },
    )
    keyframe = (
        await mcp_client.call_tool(
            "generate_keyframe",
            {
                "project_id": project_id,
                "shot_id": "shot-01",
                "prompt": "Mira waves at the moon",
                "character_ids": ["mira"],
            },
        )
    ).structured_content
    assert keyframe["cost_usd"] == 0.08
    keyframe_request = list(providers.get_provider().requests.values())[-1]
    assert keyframe_request["endpoint"] == "fal-ai/nano-banana-2/edit"
    assert keyframe_request["arguments"]["resolution"] == "1K"
    assert len(keyframe_request["arguments"]["image_urls"]) == 1

    line = "Once upon a time a small fox walked into a quiet moonlit garden."
    voice = (
        await mcp_client.call_tool(
            "generate_voice",
            {"project_id": project_id, "shot_id": "shot-01", "text": line},
        )
    ).structured_content
    assert voice["cost_usd"] == round(len(line) * 0.06 / 1000, 4)
    voice_request = list(providers.get_provider().requests.values())[-1]
    assert voice_request["endpoint"] == "fal-ai/minimax/speech-2.8-turbo"

    standard_estimate = (
        await mcp_client.call_tool(
            "estimate_cost",
            {"project_id": project_id, "duration_seconds": 5, "mode": "standard"},
        )
    ).structured_content
    assert standard_estimate["mode"] == "standard"
    standard_items = {item["model_key"]: item for item in standard_estimate["items"]}
    assert standard_items["image.keyframe"]["total_usd"] == 0.15


async def test_high_mode_uses_2k_and_kling_26(mcp_client) -> None:
    project = await _new_project(mcp_client, mode="high")
    project_id = project["id"]

    estimate = (
        await mcp_client.call_tool("estimate_cost", {"project_id": project_id, "duration_seconds": 5})
    ).structured_content
    assert estimate["mode"] == "high"
    assert estimate["total_usd"] == 0.5
    by_key = {item["model_key"]: item for item in estimate["items"]}
    assert by_key["image.keyframe_high"]["total_usd"] == 0.15
    assert by_key["video.i2v_high"]["total_usd"] == 0.35

    character = (
        await mcp_client.call_tool(
            "create_character",
            {
                "project_id": project_id,
                "name": "Mira",
                "description": "A young fox explorer with amber eyes and a green scarf",
            },
        )
    ).structured_content
    assert character["cost_usd"] == 0.15
    character_request = list(providers.get_provider().requests.values())[-1]
    assert character_request["endpoint"] == "fal-ai/nano-banana-pro"
    assert character_request["arguments"]["resolution"] == "2K"

    await mcp_client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                {
                    "id": "shot-01",
                    "order": 1,
                    "prompt": "A paper boat sails on a puddle",
                    "duration_seconds": 5,
                }
            ],
        },
    )
    keyframe = (
        await mcp_client.call_tool(
            "generate_keyframe",
            {"project_id": project_id, "shot_id": "shot-01", "prompt": "A paper boat sails on a puddle"},
        )
    ).structured_content
    assert keyframe["cost_usd"] == 0.15
    keyframe_request = list(providers.get_provider().requests.values())[-1]
    assert keyframe_request["endpoint"] == "fal-ai/nano-banana-pro"
    assert keyframe_request["arguments"]["resolution"] == "2K"

    animation = (
        await mcp_client.call_tool("animate_shot", {"project_id": project_id, "shot_id": "shot-01"})
    ).structured_content
    assert animation["cost_usd"] == 0.35
    video_request = list(providers.get_provider().requests.values())[-1]
    assert video_request["endpoint"] == "fal-ai/kling-video/v2.6/pro/image-to-video"
    arguments = video_request["arguments"]
    assert "start_image_url" in arguments
    assert "image_url" not in arguments
    assert arguments["generate_audio"] is False
    assert arguments["duration"] == "5"
    assert presets.CAMERA_PRESETS["static"]["motion"] in arguments["prompt"]

    finished = await mcp_client.call_tool("get_job", {"job_id": animation["job"]["id"]})
    assert finished.structured_content["status"] == "completed"


async def test_camera_presets_shape_keyframe_and_motion_prompts(mcp_client) -> None:
    project = await _new_project(mcp_client)
    project_id = project["id"]
    await mcp_client.call_tool(
        "save_storyboard",
        {
            "project_id": project_id,
            "shots": [
                {
                    "id": "shot-01",
                    "order": 1,
                    "prompt": "Mira steps into the moonlit garden",
                    "duration_seconds": 5,
                    "camera_preset": "dolly",
                },
                {
                    "id": "shot-02",
                    "order": 2,
                    "prompt": "Mira finds a glowing flower",
                    "duration_seconds": 5,
                    "camera_preset": "crash_zoom",
                },
            ],
        },
    )

    keyframe = (
        await mcp_client.call_tool(
            "generate_keyframe",
            {
                "project_id": project_id,
                "shot_id": "shot-01",
                "prompt": "Mira steps into the moonlit garden",
            },
        )
    ).structured_content
    assert keyframe["shot"]["camera_preset"] == "dolly"
    keyframe_prompt = list(providers.get_provider().requests.values())[-1]["arguments"]["prompt"]
    assert presets.CAMERA_PRESETS["dolly"]["keyframe"] in keyframe_prompt
    assert "Visual style: watercolor storybook." in keyframe_prompt

    animation = (
        await mcp_client.call_tool("animate_shot", {"project_id": project_id, "shot_id": "shot-01"})
    ).structured_content
    video_prompt = list(providers.get_provider().requests.values())[-1]["arguments"]["prompt"]
    assert presets.CAMERA_PRESETS["dolly"]["motion"] in video_prompt
    await mcp_client.call_tool("get_job", {"job_id": animation["job"]["id"]})

    second = (
        await mcp_client.call_tool(
            "generate_keyframe",
            {
                "project_id": project_id,
                "shot_id": "shot-02",
                "prompt": "Mira finds a glowing flower",
            },
        )
    ).structured_content
    assert second["shot"]["camera_preset"] == "crash_zoom"
    second_prompt = list(providers.get_provider().requests.values())[-1]["arguments"]["prompt"]
    assert presets.CAMERA_PRESETS["crash_zoom"]["keyframe"] in second_prompt

    third = (
        await mcp_client.call_tool(
            "generate_keyframe",
            {
                "project_id": project_id,
                "shot_id": "shot-03",
                "prompt": "A paper boat sails on a puddle",
                "camera_preset": "orbit",
            },
        )
    ).structured_content
    assert third["shot"]["camera_preset"] == "orbit"
    assert third["shot"]["order"] == 3
    third_prompt = list(providers.get_provider().requests.values())[-1]["arguments"]["prompt"]
    assert presets.CAMERA_PRESETS["orbit"]["keyframe"] in third_prompt


async def test_prompt_length_guard_includes_style_and_camera(mcp_client) -> None:
    project = await _new_project(mcp_client)
    with pytest.raises(ToolError, match="too long") as error:
        await mcp_client.call_tool(
            "generate_keyframe",
            {
                "project_id": project["id"],
                "shot_id": "shot-01",
                "prompt": "A" * 2490,
            },
        )
    assert "Shorten the prompt" in str(error.value)


def test_skill_file_documents_the_workflow() -> None:
    skill_path = Path(__file__).resolve().parent.parent / "skill" / "SKILL.md"
    text = skill_path.read_text(encoding="utf-8")
    for tool_name in (
        "create_project",
        "create_character",
        "save_storyboard",
        "estimate_cost",
        "generate_keyframe",
        "animate_shot",
        "get_job",
        "generate_voice",
        "add_music",
        "compose_video",
    ):
        assert tool_name in text
    assert "regenerate=true" in text
    assert "Budget refused" in text
    assert "wait for approval" in text.lower() or "Wait for approval" in text
    assert "dolly" in text and "crash_zoom" in text
    assert "watercolor" in text and "cinematic" in text
    assert "draft" in text and "high" in text
